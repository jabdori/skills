"""Create a managed study or reconcile the lead's signed-off manuscript with its history."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from research import require, label, parse, local, checksum, indexed
from study import load, encode, expected, private_file, compare_scope
from standards import STANDARD, strengthen, promote
from coord import amounts
from workflow import check_references


def file_ref(home, path, part):
    return dict(path=path, part=part, sha256=checksum(local(home, path)))


def proposal(path):
    home = path.parent.resolve()
    spec = parse(local(home, path.name).read_text(encoding="utf8"))
    require(
        set(spec) - {"session"} == {"lead", "models", "limits", "goals", "sources", "direction"},
        "unexpected definition",
    )
    # Do not issue a matching batch and inventory that the ledger would reject.
    if isinstance(spec["limits"], dict) and "tokens" in spec["limits"]:
        raise ValueError("invalid resource unit: use input_tokens and output_tokens separately")
    amounts(spec["limits"])
    author = label(spec["lead"])
    goals = indexed(spec["goals"], "goals")
    root = next(iter(goals))
    sources = indexed(spec["sources"], "sources")
    session = spec.get("session")
    if session is not None:
        require(
            session in sources
            and sources[session]["channel"] in ("original", "followup", "correction")
            and root in sources[session]["goals"],
            "select the authorized root goal source",
        )
    events = []
    observed = dict(
        **(dict(session=session) if session else {}),
        goals=[],
        sources=[],
        lead=author,
        models=spec["models"],
        limits=spec["limits"],
        contracts={},
        standard=STANDARD,
    )
    for gid, g in goals.items():
        require(
            set(g)
            <= {
                "id",
                "text",
                "criterion",
                "owner",
                "needs",
                "parent",
                "next",
                "origin",
                "after",
                "priority",
                "approval",
                "reviews",
                "families",
                "controls",
            },
            "unknown goal field",
        )
        parent = g.get("parent")
        require(bool(parent) == (gid != root), "only the initial goal is the root")
        row = dict(
            id=gid,
            kind="goal",
            text=g["text"],
            by=g["owner"],
            origin=g["origin"],
            criterion=g["criterion"],
            needs=g["needs"],
            next=g["next"],
        )
        if parent:
            row.update(parent=parent, refs=[parent])
        else:
            row.update(scope=list(goals))
        requested = {k: g[k] for k in ("reviews", "families", "controls")}
        row["needs"], rule = strengthen(row["needs"], requested, spec["models"])
        g.update(rule, needs=row["needs"])
        events.append(row)
        observed["goals"].append(
            dict(
                id=gid,
                parent=parent,
                needs=g["needs"],
                criterion=g["criterion"],
                text=g["text"],
                origin=g["origin"],
                owner=g["owner"],
                next=g["next"],
            )
        )
    events.append(
        dict(
            kind="charter",
            id="Charter",
            text="최초 목표와 역할·자원 기준",
            goal=root,
            by=author,
            refs=[root],
            files=[file_ref(home, path.name, "기준과 입력 순서")],
            data=dict(
                models=spec["models"],
                limits=spec["limits"],
                sources=list(sources),
                standard=STANDARD,
                **(dict(session=session) if session else {}),
            ),
        )
    )
    for gid, g in goals.items():
        controls = list(g["controls"])
        if "product" in controls and "overlap" not in controls:
            controls.append("overlap")
        events.append(
            dict(
                kind="contract",
                id="Rule." + gid,
                goal=gid,
                by=author,
                text="승인과 증거 기준",
                refs=[gid],
                data=dict(
                    priority=g.get("priority", 1),
                    after=g.get("after", []),
                    approval=g["approval"],
                    reviews=g["reviews"],
                    families=g["families"],
                    controls=controls,
                ),
            )
        )
        observed["contracts"][gid] = events[-1]["data"]
    for key, s in sources.items():
        require(
            set(s)
            <= {"id", "text", "goals", "channel", "origin", "file", "part", "supersedes", "at"},
            "unknown source field",
        )
        f = file_ref(home, s["file"], s["part"])
        row = dict(
            kind="source",
            id=key,
            goal=s["goals"][0],
            text=s["text"],
            by=author,
            files=[f],
            refs=s["goals"] + s.get("supersedes", []),
            data=dict(
                goals=s["goals"],
                channel=s["channel"],
                origin=s["origin"],
                supersedes=s.get("supersedes", []),
            ),
        )
        if "at" in s:
            row["at"] = s["at"]
        events.append(row)
        observed["sources"].append(
            dict(
                id=key,
                channel=s["channel"],
                goals=s["goals"],
                files=[f["sha256"]],
                origin=s["origin"],
                supersedes=s.get("supersedes", []),
                parts=[f["part"]],
            )
        )
    direct = spec["direction"]
    events.append(
        dict(
            kind="direction",
            id="Opening",
            goal=root,
            by=author,
            text=direct["text"],
            files=[file_ref(home, direct["file"], "직접 작성한 전체 본문")],
            refs=list(goals) + list(sources),
            data=dict(goals=list(goals), effects=direct["effects"], next=direct["next"]),
        )
    )
    return events, observed


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    for k in ("prepare", "index"):
        p = sub.add_parser(k)
        p.add_argument("definition", type=Path)
        p.add_argument("output", type=Path)
    u = sub.add_parser("upgrade", help="prepare an additive reassessment of an older managed study")
    u.add_argument("study", type=Path)
    u.add_argument("batch", type=Path)
    u.add_argument("inventory", type=Path)
    u.add_argument("--expect", required=True)
    u.add_argument(
        "--tighten",
        type=Path,
        help="optional extra controls, dependencies and minimum reviews by goal",
    )
    u.add_argument("--observed", type=Path, required=True)
    p = sub.add_parser("direction")
    p.add_argument("study", type=Path)
    p.add_argument("revision", type=Path)
    p.add_argument("batch", type=Path)
    p.add_argument("--expect", required=True)
    args = cli.parse_args()
    os.umask(0o077)
    try:
        if args.command in ("prepare", "index"):
            rows, obs = proposal(args.definition)
            require(
                args.command != "prepare"
                or args.definition.parent.resolve() == args.output.parent.resolve(),
                "put batch beside definition",
            )
            output = args.output
            data = rows if args.command == "prepare" else obs
        elif args.command == "upgrade":
            book = load(args.study)
            expected(book, args.expect)
            compare_scope(book, args.observed)
            require(
                args.observed.parent.resolve() == args.batch.parent.resolve(),
                "keep previous inventory beside batch",
            )
            require(
                not os.path.lexists(args.batch)
                and not os.path.lexists(args.inventory)
                and args.inventory.resolve() != args.batch.resolve(),
                "choose two distinct unused outputs",
            )
            top = next(iter(book.goals))
            refs = list(dict.fromkeys([g["last"] for g in book.goals.values()]))
            key = "Upgrade." + args.expect[:12]
            data = [
                dict(
                    id=key,
                    kind="upgrade",
                    goal=top,
                    by=book.flow.team.lead,
                    refs=refs,
                    text="이전 판정과 원자료를 보존하고 강화한 독립 검토 기준으로 다시 확인한다.",
                    files=[
                        file_ref(args.observed.parent.resolve(), args.observed.name, "기존 독립 목록")
                    ],
                    data=dict(standard=STANDARD, previous=args.expect),
                )
            ]
            extra = {}
            if args.tighten is not None:
                require(
                    args.tighten.parent.resolve() == args.batch.parent.resolve(),
                    "keep new controls beside batch",
                )
                extra = parse(
                    local(args.tighten.parent.resolve(), args.tighten.name).read_text(
                        encoding="utf8"
                    )
                )
                data[0]["files"].append(
                    file_ref(
                        args.tighten.parent.resolve(),
                        args.tighten.name,
                        "additional responsibilities",
                    )
                )
            promote(book, extra)
            private_file(args.inventory, encode(book.flow.scope(book)))
            output = args.batch
        else:
            book = load(args.study)
            expected(book, args.expect)
            require(book.flow.team, "no managed project")
            d = args.revision
            home = d.parent.resolve()
            require(home == args.batch.parent.resolve(), "put batch beside revision")
            plan = parse(local(home, d.name).read_text(encoding="utf-8"))
            require(
                set(plan) == {"id", "by", "text", "next", "file", "effects", "goals"},
                "revision fields",
            )
            draft = local(home, plan["file"]).read_text(encoding="utf8")
            check_references(draft, book)
            goals = plan["goals"]
            refs = list(
                dict.fromkeys([book.goals[k]["last"] for k in goals] + list(plan["effects"]))
            )
            data = [
                dict(
                    kind="direction",
                    id=plan["id"],
                    goal=next(iter(book.goals)),
                    by=plan["by"],
                    text=plan["text"],
                    files=[file_ref(home, plan["file"], "전체 본문")],
                    refs=refs,
                    data=dict(goals=goals, next=plan["next"], effects=plan["effects"]),
                )
            ]
            output = args.batch
        private_file(output, encode(data))
        print(json.dumps(dict(file=output.name, sha256=checksum(output)), ensure_ascii=False))
        return 0
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        OverflowError,
        RuntimeError,
    ) as e:
        print("invalid record:", str(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
