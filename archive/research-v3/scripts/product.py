"""Pin a selected edition and compare installed bytes with observations from real user paths."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parent))
from research import require, parse, obj, string, checksum, local, sha, indexed

FORMAT = "edition/1"
PROOF = "observation/1"


def encode(x):
    return (json.dumps(x, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def git(root, *args):
    return subprocess.check_output(
        ["git", "--no-optional-locks", "-C", str(root), *args], stderr=subprocess.PIPE, timeout=90
    )


def actual(root, files):
    root = root.resolve()
    return {
        key: dict(sha256=checksum(local(root, key)), bytes=local(root, key).stat().st_size)
        for key in files
    }


def seal(root, paths, revision=False):
    require(
        isinstance(paths, list)
        and paths
        and all(isinstance(p, str) for p in paths)
        and len(set(paths)) == len(paths),
        "list unique edition files",
    )
    values = actual(root, paths)
    require(
        len(
            {
                (local(root.resolve(), key).stat().st_dev, local(root.resolve(), key).stat().st_ino)
                for key in values
            }
        )
        == len(values),
        "the same file is listed twice",
    )
    commit = tree = None
    if revision:
        require(
            Path(git(root, "rev-parse", "--show-toplevel").decode().strip()).resolve()
            == root.resolve(),
            "use the repository root",
        )
        commit = git(root, "rev-parse", "HEAD").decode().strip()
        tree = git(root, "rev-parse", "HEAD^{tree}").decode().strip()
        for p, v in values.items():
            require(
                v["sha256"] == sha(git(root, "show", commit + ":" + p)),
                "selected files do not match HEAD",
            )
        require(commit == git(root, "rev-parse", "HEAD").decode().strip(), "HEAD changed")
    return dict(format=FORMAT, files=values, commit=commit, tree=tree)


def verify_observation(o, phase, seal):
    obj(o, "phase manifest operator environment entry cases", "observation")
    require(o["manifest"] == seal, "observation names a different edition")
    require(o["phase"] == phase, "phase mismatch")
    for key in ("operator", "environment", "entry"):
        string(o[key], key)
    cases = indexed(o["cases"], "user cases")
    for c in cases.values():
        obj(
            c,
            "id kind expected actual verdict evidence"
            + (" input_sha256" if "input_sha256" in c else ""),
            "case",
        )
        require(
            c["kind"]
            in ("normal", "counter", "restart", "fresh", "rollback", "handoff", "installed"),
            "case kind",
        )
        for k in ("expected", "actual", "evidence"):
            string(c[k], k)
        require(c["verdict"] == "pass", "unresolved case; save the negative observation")
    wanted = {
        "apply": {"installed"},
        "verify": {"normal", "counter"},
        "use": {"fresh", "restart", "handoff"},
    }
    require(wanted[phase] <= {c["kind"] for c in cases.values()}, "missing user-path checks")


def certify(manifest, seal_value, root, obs, phase):
    desc = local(manifest.parent.resolve(), manifest.name).read_bytes()
    require(sha(desc) == seal_value, "different candidate")
    expected = parse(desc.decode())
    require(
        expected["format"] == FORMAT and expected["files"] and type(expected["files"]) is dict,
        "invalid candidate manifest",
    )
    values = actual(root, expected["files"])
    require(values == expected["files"], "installed edition differs")
    data = local(obs.parent.resolve(), obs.name).read_bytes()
    results = parse(data.decode())
    verify_observation(results, phase, seal_value)
    evidence = {}
    for row in results["cases"]:
        f = local(obs.parent.resolve(), row["evidence"])
        require(
            f.stat().st_size and not f.samefile(obs) and not f.samefile(manifest),
            "raw observation missing",
        )
        evidence[row["evidence"]] = checksum(f)
    require(actual(root, values) == values, "installation changed")
    return dict(
        format=PROOF,
        phase=phase,
        manifest=seal_value,
        files=values,
        observation=sha(data),
        evidence=evidence,
        checked=datetime.now(timezone.utc).isoformat(),
    )


def evidence(book, e):
    def get(h):
        return parse(book.attachments[h].read_text(encoding="utf-8"))

    h = e["files"][0]["sha256"]
    receipt = get(h)
    obj(receipt, "format phase manifest files observation evidence checked", "installation receipt")
    require(receipt["format"] == PROOF and receipt["phase"] == e["kind"], "wrong application phase")
    target = {f["sha256"] for f in book.events[e["target"]]["files"]}
    require(
        receipt["manifest"] == book.events[e["target"]]["files"][0]["sha256"],
        "the first file of the candidate is the selected product manifest",
    )
    m = get(receipt["manifest"])
    if book.flow.standard:
        obj(m, "format files commit tree", "product manifest")
        goal = book.goals[e["goal"]]
        if "experiment" in book.flow.contracts[e["goal"]]["controls"]:
            trial = book.flow.trials.get(goal["latest"].get("run"))
            from standards import deployable_pins

            require(
                trial and deployable_pins(receipt["manifest"], m).intersection(trial["subjects"]),
                "installed edition was not a compared subject",
            )
        from standards import deployable_pins

        for dep in book.flow.contracts[e["goal"]]["after"]:
            prior = book.goals[dep]
            trial = book.flow.trials.get(prior["latest"].get("run"))
            if trial and trial.get("adopted") is not None:
                require(
                    trial["adopted"] in deployable_pins(receipt["manifest"], m),
                    "installed edition differs from adopted prerequisite",
                )
    require(
        m["format"] == FORMAT and m["files"] == receipt["files"] and m["files"],
        "edition file mismatch",
    )
    require(
        all(
            v["sha256"] in target and book.attachments[v["sha256"]].stat().st_size == v["bytes"]
            for v in m["files"].values()
        ),
        "preserve the actual edition in the candidate",
    )
    attached = {f["sha256"] for f in e["files"][1:]}
    require(receipt["observation"] in attached, "missing observation")
    obs = get(receipt["observation"])
    verify_observation(obs, e["kind"], receipt["manifest"])
    seen = book.used_proofs.get((e["goal"], e["kind"]), set())
    require(set(receipt["evidence"].values()) - seen, "a new observation requires new raw evidence")
    if book.flow.standard:
        require(
            not set(receipt["evidence"].values()).intersection(seen),
            "a new observation requires new raw evidence",
        )
        if "improvement" in book.flow.contracts[e["goal"]]["controls"] and e["kind"] == "use":
            require(
                any(c["kind"] == "rollback" for c in obs["cases"]),
                "prove reversible use on a subsequent task",
            )
    require(
        set(receipt["evidence"]) == {c["evidence"] for c in obs["cases"]}
        and set(receipt["evidence"].values())
        <= attached - target - {h, receipt["observation"], sha(b"")},
        "missing separate primary evidence",
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="op", required=True)
    a = modes.add_parser("pin")
    a.add_argument("root", type=Path)
    a.add_argument("manifest", type=Path)
    a.add_argument("paths", nargs="+")
    a.add_argument("--git", action="store_true")
    b = modes.add_parser("check")
    b.add_argument("manifest", type=Path)
    b.add_argument("root", type=Path)
    b.add_argument("observation", type=Path)
    b.add_argument("--phase", choices=("apply", "verify", "use"), required=True)
    b.add_argument("--seal", required=True)
    args = cli.parse_args()
    os.umask(0o077)
    try:
        if args.op == "pin":
            data = encode(seal(args.root, args.paths, args.git))
            with args.manifest.open("xb") as f:
                f.write(data)
            print(json.dumps(dict(seal=sha(data), count=len(args.paths))))
        else:
            print(
                encode(
                    certify(args.manifest, args.seal, args.root, args.observation, args.phase)
                ).decode(),
                end="",
            )
        return 0
    except (
        OSError,
        ValueError,
        OverflowError,
        KeyError,
        TypeError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as exc:
        print("edition refused:", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
