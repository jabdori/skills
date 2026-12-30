#!/usr/bin/env python3
"""Local research history. A verified sequence of immutable batches and a derived reading view."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import html
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unicodedata

# Only load the companion from the installed skill, including under python -I.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from research import checksum, local, obj, parse, require, sha, string  # noqa: E402
from standards import completion_issues
from workflow import Workflow, CONTROL  # noqa: E402

FORMAT = "evidence-research/1"
VIEW = "RESEARCH.md"
STAGES = ("run", "review", "apply", "verify", "use")
SPECIAL = ("instruction", "correction", "pause", "resume", "withdraw")
NOTES = ("plan", "note", "proposal", "assignment", "objection", "handoff", "gap", "resolve")
RESULTS = ("pass", "fail", "partial", "unknown", "skip")
STATES = ("open", "blocked", "unverified", "withdrawn", "met")
ZERO = "0" * 64


def encode(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def ident(value):
    require(
        isinstance(value, str)
        and value
        and value[0].isalnum()
        and all(c.isalnum() or c in "._-" for c in value)
        and value == unicodedata.normalize("NFC", value),
        "use NFC letters or numbers for IDs with optional . _ -",
    )
    return value


def words(value, key):
    text = string(value, key)
    require(
        not any(unicodedata.category(c) in ("Cc", "Cf") and c not in "\n\t" for c in text),
        key + ": unsupported control character",
    )
    return text


def safe_folder(path):
    require(path.is_dir() and not path.is_symlink(), "expected an existing study directory")
    return path.resolve()


def items(path):
    return {f.name for f in path.iterdir()}


def private_file(path, data):
    with path.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def added_files(records, src, tmp, blobs):
    """Import only named local regular files. Preserve each reference even if bytes recur."""
    for event in records:
        require(isinstance(event, dict), "expected a record object")
        refs = event.get("files", [])
        require(isinstance(refs, list), "files must be a list")
        for ref in refs:
            require(isinstance(ref, dict), "invalid file entry")
            obj(ref, "path part" + (" sha256" if "sha256" in ref else ""), "file")
            f = local(src, ref["path"])
            digest = checksum(f)
            require(digest == ref.get("sha256", digest), "input differs from pinned edition")
            if digest not in blobs and not (tmp / digest).exists():
                with f.open("rb") as i, (tmp / digest).open("xb") as o:
                    shutil.copyfileobj(i, o)
                    o.flush()
                    os.fsync(o.fileno())
                require(checksum(tmp / digest) == digest, "input changed during copy")
            ref["sha256"] = digest


class Study:
    def __init__(self):
        self.initial_goals = set()
        self.events = {}
        self.goals = {}
        self.heads = [ZERO]
        self.files = {}
        self.times = {}
        self.used_proofs = {}
        self.history = []
        self.counts = Counter()
        self.flow = Workflow()
        self.writing = False
        self.attachments = {}

    def ancestors(self, gid):
        while gid:
            yield gid
            gid = self.goals[gid]["parent"]

    def paused(self, gid):
        return any(self.goals[k]["pause"] for k in self.ancestors(gid))

    def apply(self, event, number):
        require(isinstance(event, dict), "expected an event object")
        eid = ident(event.get("id"))
        require(eid not in self.events, "duplicate ID: " + eid)
        kind = event.get("kind")
        require(
            kind in ("goal", "candidate", "decision") + SPECIAL + NOTES + STAGES + CONTROL,
            eid + ": unknown event kind",
        )
        fields = "id kind by text"
        if kind == "goal":
            fields += " criterion needs next origin"
            if not self.goals:
                fields += " scope"
                names = event.get("scope")
                require(
                    isinstance(names, list)
                    and names
                    and all(ident(n) for n in names)
                    and len(set(names)) == len(names)
                    and eid in names,
                    "invalid initial scope",
                )
                self.initial_goals = set(names)
            if self.goals:
                fields += " parent"
        else:
            fields += " goal"
        if kind in CONTROL:
            fields += " data"
        if kind in SPECIAL:
            fields += " origin"
        if kind in STAGES:
            fields += " target result"
        if kind == "decision":
            fields += " state owner next"
            if self.flow.standard and "conclusion" in event:
                fields += " conclusion"
        if kind in ("assignment", "pause", "gap"):
            fields += " owner next"
        for optional in ("refs", "files", "at"):
            if optional in event:
                fields += " " + optional
        obj(event, fields, eid)
        for key in ("by", "text", "next", "criterion", "owner", "origin", "at"):
            if key in event:
                words(event[key], eid + "." + key)
        refs = event.get("refs", [])
        require(
            isinstance(refs, list)
            and all(ident(r) in self.events for r in refs)
            and len(set(refs)) == len(refs),
            eid + ": duplicate or missing earlier reference",
        )
        if kind == "goal":
            gid = eid
            parent = event.get("parent")
            if self.goals:
                require(
                    ident(parent) in self.goals and not self.paused(parent),
                    "missing or paused parent",
                )
                require(
                    any(self.events[r].get("goal", r) == parent for r in refs),
                    eid + ": link the parent observation or goal",
                )
            needed = event["needs"]
            require(
                isinstance(needed, list)
                and needed
                and all(s in STAGES for s in needed)
                and len(set(needed)) == len(needed),
                eid + ": set distinct required stages",
            )
            self.goals[gid] = dict(
                parent=parent,
                children=[],
                owner=event["by"],
                next=event["next"],
                needs=needed,
                state="open",
                pause=None,
                withdrawal=None,
                gaps=set(),
                latest={},
                decision=None,
                target=None,
                pending=[],
                plan=None,
                last=eid,
            )
            if parent:
                self.goals[parent]["children"].append(gid)
        else:
            gid = ident(event["goal"])
            require(gid in self.goals, eid + ": unknown goal")
        g = self.goals[gid]
        if kind in CONTROL:
            self.flow.update(self, event, number)
            self.record(event, number)
            return
        self.flow.before(self, event)
        same = [r for r in refs if self.events[r].get("goal", r) == gid]
        for ancestor in self.ancestors(gid):
            prior = self.goals[ancestor]
            if prior["withdrawal"]:
                finalized = prior["state"] == "withdrawn"
                receipt = prior["decision"] if finalized else prior["withdrawal"]
                if ancestor == gid and kind == "instruction" and receipt in refs:
                    prior["withdrawal"] = None
                elif not finalized and (
                    kind in ("note", "gap", "resolve", "objection", "withdraw")
                    or (kind == "decision" and event["state"] != "met")
                ):
                    continue
                else:
                    require(
                        kind == "handoff",
                        ancestor + ": withdrawn, link new explicit instructions before proceeding",
                    )
        if self.paused(gid):
            require(
                kind
                in (
                    "pause",
                    "resume",
                    "instruction",
                    "correction",
                    "withdraw",
                    "note",
                    "gap",
                    "handoff",
                    "objection",
                ),
                gid + ": work is paused",
            )
        if kind in ("decision", "resolve"):
            require(
                same or (kind == "decision" and g["children"] and g["last"] in refs),
                eid + ": link the basis in this goal",
            )
        if kind in SPECIAL:
            g["pending"].append(eid)
        if kind in ("instruction", "correction", "withdraw", "candidate", "plan"):
            g["target"] = None
            g["latest"] = {}
        if kind in ("instruction", "correction", "withdraw"):
            g["plan"] = None
        if kind == "plan":
            g["plan"] = eid
        if kind == "candidate":
            require(
                any(f["sha256"] != sha(b"") for f in event.get("files", [])),
                eid + ": pin an exact non-empty candidate",
            )
            g["target"] = eid
        if kind == "withdraw":
            g["withdrawal"] = eid
            g["next"] = "철회 근거와 잔여 의무 확인"
        if kind == "pause":
            require(not g["pause"], gid + ": already paused")
            g["pause"] = eid
        if kind == "resume":
            require(g["pause"] in same, gid + ": link the actual pause")
            g["pause"] = None
        if kind in ("gap", "objection") or event.get("result") == "unknown":
            g["gaps"].add(eid)
        if kind == "resolve":
            closed = g["gaps"].intersection(same)
            old = {f["sha256"] for ref in closed for f in self.events[ref].get("files", [])}
            fresh = {f["sha256"] for f in event.get("files", [])} - old - {sha(b"")}
            require(closed and fresh, eid + ": match recorded gaps and supply new evidence")
            g["gaps"].difference_update(closed)
        if kind in STAGES:
            target = ident(event["target"])
            require(target == g["target"], eid + ": stale or wrong candidate")
            require(
                event["result"] in RESULTS and event.get("files"),
                eid + ": result and recorded observation required",
            )
            proof = {f["sha256"] for f in event["files"]}
            candidate = {f["sha256"] for f in self.events[target]["files"]}
            proof.discard(sha(b""))
            seen = self.used_proofs.setdefault((gid, kind), set())
            distinct = proof - candidate
            if kind == "review":
                run = g["latest"].get("run")
                if run:
                    require(run in same, eid + ": review must identify the current run")
                distinct -= self.used_proofs.get((gid, "run"), set())
                name = lambda v: unicodedata.normalize("NFKC", v).strip().casefold()
                require(
                    name(event["by"]) != name(self.events[target]["by"]),
                    eid + ": author cannot be reviewer",
                )
            # One observation must satisfy every freshness condition together.
            if event["result"] == "pass":
                distinct -= seen
            require(distinct, eid + ": supply fresh evidence of this observation")
            seen.update(proof)
            if self.flow.standard and (event["result"] != "skip" or kind in g["needs"]):
                downstream = {
                    "run": ["review", "apply", "verify", "use"],
                    "review": ["apply", "verify", "use"],
                    "apply": ["verify", "use"],
                    "verify": ["use"],
                    "use": [],
                }
                for stage in downstream[kind]:
                    g["latest"].pop(stage, None)
            if kind == "run" and event["result"] != "skip":
                g["latest"].pop("review", None)
            if kind == "apply" and event["result"] != "skip":
                # Reapplying an edition invalidates prior checks on the installed copy.
                for k in ("use", "verify"):
                    g["latest"].pop(k, None)
            if event["result"] != "skip" or kind in g["needs"]:
                g["latest"][kind] = eid
            else:
                g["pending"].append(eid)
        if kind == "resume":
            g["next"] = "최신 지시와 미결 항목 대조"
        if "next" in event:
            g["owner"] = event.get("owner", event["by"])
            g["next"] = event["next"]
        if kind == "handoff":
            # Transfer notes do not, on their own, change a judgment or the material being judged.
            self.record(event, number)
            return
        if kind == "decision":
            state = event["state"]
            require(state in STATES, eid + ": invalid state")
            absent = set(g["pending"]) - set(refs)
            require(
                not absent, eid + ": address intervening instructions " + ", ".join(sorted(absent))
            )
            require(
                g["last"] in refs, eid + ": address the last event or child outcome " + g["last"]
            )
            for child in g["children"]:
                sub = self.goals[child]
                if sub["decision"] and sub["last"] == sub["decision"]:
                    require(
                        sub["decision"] in refs, eid + ": cite current child decision for " + child
                    )
                if state in ("met", "withdrawn"):
                    require(
                        sub["state"] in ("met", "withdrawn"),
                        eid + ": resolve the child goal first: " + child,
                    )
            if state in ("met", "withdrawn"):
                require(not g["gaps"], eid + ": unresolved evidence gaps")
            if state == "withdrawn":
                require(g["withdrawal"] in same, eid + ": cite the withdrawal directive")
                directive = self.events[g["withdrawal"]]
                require(
                    g["parent"]
                    and directive["kind"] == "withdraw"
                    and directive.get("goal") == gid
                    and any(f["sha256"] != sha(b"") for f in directive.get("files", [])),
                    eid + ": only a directly evidenced child withdrawal may change scope",
                )
            if state == "met":
                require(g["plan"], eid + ": supply the study plan before closing")
                require(set(g["needs"]) <= set(g["latest"]), eid + ": missing required stage")
                for s, rid in g["latest"].items():
                    require(
                        rid in refs and self.events[rid]["result"] == "pass",
                        eid + ": no current passing evidence for " + s,
                    )
            g["state"], g["decision"], g["pending"] = state, eid, []
        else:
            if g["state"] == "met" and "next" not in event:
                g["next"] = "새 근거와 종전 판단 대조"
            g["state"] = "open"
        for node in self.ancestors(gid):
            a = self.goals[node]
            a["last"] = eid
            if a["decision"] and a["state"] == "met" and node != gid:
                a["next"] = "하위 결과 반영 후 상위 결정 재검증"
            if node != gid:
                # A child is a declared dependency. Re-evaluate its parent; keep siblings intact.
                a["state"] = "open"
                a["latest"] = {}
        self.flow.observe(self, event)
        self.record(event, number)

    def record(self, event, number):
        self.events[event["id"]] = event
        self.history.append((number, event))
        self.counts[event["kind"]] += 1

    def read_batch(self, path):
        index = len(self.heads)
        required = {"batch.json"}
        path = safe_folder(path)
        raw = local(path, "batch.json").read_bytes()
        batch = obj(parse(raw.decode()), "format sequence previous recorded events", "batch")
        require(
            batch["format"] == FORMAT
            and type(batch["sequence"]) is int
            and batch["sequence"] == index
            and batch["previous"] == self.heads[-1],
            "broken batch order or parent",
        )
        require(
            isinstance(batch["recorded"], str)
            and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", batch["recorded"]),
            "invalid record time",
        )
        self.times[index] = batch["recorded"]
        events = batch["events"]
        require(isinstance(events, list) and events, "supply a non-empty JSON event array")
        for e in events:
            require(isinstance(e, dict), "invalid event")
            require(isinstance(e.get("files", []), list), "invalid files")
            for f in e.get("files", []):
                obj(f, "path part sha256", "stored file")
                words(f["path"], "file path")
                words(f["part"], "file section")
                digest = f["sha256"]
                require(
                    isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest),
                    "invalid artifact fingerprint",
                )
                if digest not in self.files:
                    blob = local(path, digest)
                    require(checksum(blob) == digest, "changed evidence")
                    self.files[digest] = index
                    self.attachments[digest] = blob
                    required.add(digest)
            self.apply(e, index)
        if index == 1 and self.initial_goals:
            require(
                self.initial_goals == set(self.goals), "initial scope differs from registered goals"
            )
        require(items(path) == required, "unexpected or missing files inside batch")
        self.heads.append(sha(raw))

    def summary(self):
        result = []
        for gid, g in self.goals.items():
            state = "paused" if self.paused(gid) else g["state"]
            if state != "withdrawn" and any(
                self.goals[k]["withdrawal"] for k in self.ancestors(gid)
            ):
                state = "withdrawal_pending"
            result.append(
                dict(
                    id=gid,
                    parent=g["parent"],
                    state=state,
                    owner=g["owner"],
                    next=g["next"],
                    decision=g["decision"],
                    last=g["last"],
                    plan=g["plan"],
                    target=g["target"],
                    pending=g["pending"],
                    gaps=sorted(g["gaps"]),
                    needs=g["needs"],
                    stages=g["latest"],
                )
            )
        result_summary = dict(
            head=self.heads[-1],
            batches=len(self.heads) - 1,
            events=len(self.events),
            artifacts=len(self.files),
            counts=dict(self.counts),
            goals=result,
            unresolved=[g["id"] for g in result if g["state"] not in ("met", "withdrawn")],
            withdrawn=[g["id"] for g in result if g["state"] == "withdrawn"],
            scope="Record consistency only. Recheck facts, authority and actual use.",
        )
        if self.flow.team:
            result_summary["pipeline"] = self.flow.status(self)
        return result_summary

    def render(self):
        def show(t):
            text = html.escape(t).replace("\n", " ").replace("\t", " ")
            return re.sub(r"([\\|\[\]\x60*_])", r"\\\1", text)

        a = self.summary()
        out = [
            "# 연구 현황",
            "",
            show(self.events[a["goals"][0]["id"]]["text"]),
            "",
            "기록판 " + a["head"],
            "",
            "기록에서 다시 만든 읽기용 문서입니다. 수정은 다음 기록으로 추가합니다.",
            "미결 목표 "
            + str(len(a["unresolved"]))
            + "개."
            + (" 별도 철회 " + str(len(a["withdrawn"])) + "개." if a["withdrawn"] else "")
            + " 실제 완료와 권한은 별도로 확인합니다.",
            "",
            "## 목표와 다음 행동",
            "",
            "| 목표 | 상위 | 원래 목표와 완료 기준 | 상태 | 담당 | 최근 판단 | 다음 행동 |",
            "|---|---|---|---|---|---|---|",
        ]
        for row in a["goals"]:
            f = self.events[row["id"]]
            last = row["decision"]
            reason = last + " · " + self.events[last]["text"] if last else "아직 판단 없음"
            if last and row["last"] != last:
                reason = "재검토 필요 (" + row["last"] + ") · 직전 " + reason
            line = [
                row["id"],
                row["parent"] or "—",
                f["text"] + " / " + f["criterion"],
                row["state"],
                row["owner"],
                reason,
                row["next"],
            ]
            out.append("| " + " | ".join(show(x) for x in line) + " |")
        out.extend(["", "## 검증과 미결 조건", ""])
        for row in a["goals"]:
            stages = [k + " " + row["stages"].get(k, "미확인") for k in row["needs"]]
            pending = row["pending"] + row["gaps"]
            out.append(
                "- "
                + show(
                    row["id"]
                    + " · 대상 "
                    + (row["target"] or "미지정")
                    + " · "
                    + ", ".join(stages)
                    + (" · 처리할 기록 " + ", ".join(pending) if pending else "")
                )
            )
        out.extend(["", "## 변경 이력과 근거", ""])
        if self.flow.team:
            out = self.flow.render(self) + out[out.index("## 검증과 미결 조건") :]
        for number, e in self.history:
            if self.flow.team:
                out.append('<a id="ref-' + e["id"] + '"></a>')
            parts = [str(number), e["id"], e["kind"], e.get("goal", e.get("parent", "—")), e["by"]]
            out.append(" · ".join([self.times[number]] + [show(x) for x in parts]))
            out.append("")
            out.append(show(e["text"]))
            if "conclusion" in e:
                c = e["conclusion"]
                out.append(
                    "- "
                    + show(
                        "연구 판단 · " + c["outcome"] + " · " + str(c["variant"]) + " · " + c["reason"]
                    )
                )
            for k in ("origin", "at", "criterion", "target", "result", "state", "owner", "next"):
                if k in e:
                    out.append("- " + k + " — " + show(e[k]))
            for k in ("scope", "needs", "refs"):
                if e.get(k):
                    out.append("- " + k + " — " + ", ".join(show(r) for r in e[k]))
            for f in e.get("files", []):
                digest = f["sha256"]
                path = f"history/{self.files[digest]:08d}/{digest}"
                out.append("- [" + show(f["path"]) + "](" + path + ") · " + show(f["part"]))
            out.append(f"- [원기록](history/{number:08d}/batch.json)")
            out.append("")
        return "\n".join(out).encode()


def load(root, check_view=True, *, pivot=None):
    root = safe_folder(root)
    require(items(root) <= {"history", VIEW}, "unexpected files in study root")
    history = safe_folder(root / "history")
    dirs = sorted(history.iterdir())
    require(dirs, "empty history")
    book = Study()
    for i, d in enumerate(dirs, 1):
        require(d.name == f"{i:08d}", "gap in history")
        book.read_batch(d)
        if pivot is not None and book.heads[-1] == pivot:
            book.flow.pivot = (pivot, book.flow.open_goals(book))
    if check_view:
        require(local(root, VIEW).read_bytes() == book.render(), "stale or edited reading view")
    return book


def compare_scope(book, observed):
    require(book.flow.team, "a managed project is required")
    observed_data = parse(
        local(observed.parent.resolve(), observed.name).read_text(encoding="utf8")
    )
    require(
        encode(observed_data) == encode(book.flow.scope(book)),
        "observed objectives or input receipts differ",
    )


def observed_goal(book, source, raw, closing):
    """Read one host observation. A matching text does not authenticate the sender."""
    payload = parse(raw)
    require(
        isinstance(payload, dict) and isinstance(payload.get("goal"), dict), "expected a host goal"
    )
    host = payload["goal"]
    text = string(host.get("objective"), "host objective")
    status = host.get("status")
    require(
        status in ("active", "paused", "complete", "blocked", "usage_limited", "budget_limited"),
        "unknown host status",
    )
    row = book.flow.sources.get(ident(source))
    require(
        row
        and row["channel"] in ("original", "followup", "correction")
        and next(iter(book.goals)) in row["goals"]
        and not any(source in other["supersedes"] for other in book.flow.sources.values()),
        "use the current root objective source",
    )
    digest = sha(text.encode("utf-8"))
    require(row["files"] == [digest], "host objective differs from the pinned source")
    if status == "complete":
        summary = book.summary()
        require(
            not summary["unresolved"] and not summary["withdrawn"] and not book.flow.issues(book),
            "host marked the goal complete before full acceptance",
        )
    if closing:
        require(status in ("active", "complete"), "host is on hold")
    return dict(source=source, status=status, sha256=digest)


def fresh(root, book, source, observed=None, *, abort_before_call=False):
    source = source.absolute()
    entries = parse(local(source.parent.resolve(), source.name).read_bytes().decode())
    require(isinstance(entries, list) and entries, "input must be a non-empty JSON event array")
    for entry in entries:
        if (
            isinstance(entry, dict)
            and entry.get("kind") == "cancel"
            and "submission" in entry.get("data", {})
        ):
            require(
                abort_before_call,
                "only the dispatcher's failed preflight may certify non-invocation",
            )
    moment = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    batch = dict(
        format=FORMAT,
        sequence=len(book.heads),
        previous=book.heads[-1],
        recorded=moment,
        events=entries,
    )
    dst = root / "history" / f"{len(book.heads):08d}"
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".research-") as staging:
        temp = Path(staging)
        payload = temp / "data"
        payload.mkdir()
        added_files(entries, source.parent.resolve(), payload, book.files)
        private_file(payload / "batch.json", encode(batch))
        book.writing = True
        book.read_batch(payload)
        book.writing = False
        if book.flow.standard and any(
            e["kind"]
            in (
                "charter",
                "upgrade",
                "contract",
                "launch",
                "submit",
                "grant",
                "consent",
                "intent",
                "board",
                "review",
                "apply",
                "use",
                "budget",
            )
            or (e["kind"] == "decision" and e["state"] in ("met", "withdrawn"))
            for e in entries
        ):
            require(
                observed is not None,
                "attach the independently retained inventory before committing this step",
            )
        if observed is not None:
            compare_scope(book, observed)
        private_file(temp / "view", book.render())
        require(not os.path.lexists(dst), "concurrent append, check the head")
        # A non-empty numbered batch cannot be replaced by a racing writer.
        payload.rename(dst)
        try:
            os.replace(temp / "view", root / VIEW)
        except OSError as e:
            raise ValueError("batch saved, check history before rebuilding the view") from e


def expected(book, digest):
    require(book.heads[-1] == digest, "different head, re-read current study before writing")


def publish(src, dest, seal):
    src = safe_folder(src)
    expected(load(src), seal)
    require(
        not os.path.lexists(dest) and src not in dest.resolve().parents,
        "use a new destination outside this study",
    )
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".restore-") as tmp:
        copy = Path(tmp) / "study"
        shutil.copytree(src, copy, symlinks=True)
        expected(load(copy), seal)
        require(not os.path.lexists(dest), "destination exists")
        copy.rename(dest)
    return load(dest)


def rebuild(root, book, save_old):
    view = root / VIEW
    if os.path.lexists(view):
        require(
            save_old is not None and root.resolve() not in save_old.resolve().parents,
            "preserve the old view outside the study with --save-old",
        )
        previous = local(root.resolve(), VIEW).read_bytes()
        private_file(save_old, previous)
        require(previous == view.read_bytes(), "view changed during repair")
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".render-") as tmp:
        ready = Path(tmp) / "view"
        private_file(ready, book.render())
        expected(load(root, check_view=False), book.heads[-1])
        os.replace(ready, view)


def compare_recovery(root, book, path):
    src = safe_folder(root)
    dest = safe_folder(path)
    require(
        src != dest and src not in dest.parents and dest not in src.parents,
        "use an independently restored location",
    )
    other = load(dest)
    require(
        book.heads == other.heads and book.summary() == other.summary(),
        "different restored decisions",
    )
    for p in src.rglob("*"):
        if p.is_file():
            f = dest / p.relative_to(src)
            require(
                not f.samefile(p) and checksum(f) == checksum(p),
                "restore must preserve independent files",
            )
    require(
        load(src).heads == book.heads and load(dest).heads == book.heads,
        "changed during recovery check",
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    subs = ap.add_subparsers(dest="command", required=True)
    for verb in (
        "init",
        "start",
        "append",
        "check",
        "backup",
        "restore",
        "rebuild-view",
        "next",
        "intake",
        "impact",
        "brief",
        "progress",
    ):
        c = subs.add_parser(verb)
        c.add_argument("study", type=Path)
        if verb in ("init", "start", "append"):
            c.add_argument("batch", type=Path)
        if verb in ("backup", "restore"):
            c.add_argument("destination", type=Path)
        if verb not in ("init", "start"):
            c.add_argument(
                "--expect", required=verb in ("append", "backup", "restore", "rebuild-view")
            )
        if verb == "impact":
            c.add_argument("event")
        if verb == "next":
            c.add_argument("--focus", help="goal addressed by an additional request")
            c.add_argument("--since", help="check other work since the pre-request head")
            c.add_argument(
                "--observed", type=Path, help="independent inventory of the current scope"
            )
            c.add_argument(
                "--forecast", type=Path, help="unreserved work and estimated resource units"
            )
            c.add_argument(
                "--edition",
                nargs=2,
                action="append",
                metavar=("GOAL", "FILE"),
                help="compare the current primary file or a newly pinned manifest",
            )
        if verb in ("start", "append"):
            c.add_argument("--observed", type=Path)
        if verb == "rebuild-view":
            c.add_argument("--save-old", type=Path)
        if verb == "check":
            c.add_argument("--history-only", action="store_true")
            c.add_argument(
                "--restored",
                type=Path,
                help="check the same record and pending work in an independently restored study",
            )
            c.add_argument("--managed", action="store_true")
            c.add_argument("--observed", type=Path)
            c.add_argument(
                "--observed-goal",
                metavar="SOURCE",
                help="compare a host goal on standard input with its pinned full original",
            )
            c.add_argument("--since")
            c.add_argument("--goal", action="append")
            mode = c.add_mutually_exclusive_group()
            mode.add_argument("--require-complete", action="store_true")
            mode.add_argument("--require-active-complete", action="store_true")
    args = ap.parse_args()
    root = args.study.absolute()
    root = root.parent.resolve() / root.name
    command = args.command
    os.umask(0o077)
    try:
        if command in ("init", "start"):
            require(not os.path.lexists(root), "use a new empty location")
            with tempfile.TemporaryDirectory(dir=root.parent, prefix=".init-") as tmp:
                d = Path(tmp) / "study"
                d.mkdir()
                (d / "history").mkdir()
                fresh(d, Study(), args.batch, getattr(args, "observed", None))
                book = load(d)
                if command == "start":
                    require(
                        book.flow.team and book.flow.revision and not book.flow.dirty,
                        "start requires the complete charter, sources and current direction",
                    )
                require(not os.path.lexists(root), "destination exists")
                d.rename(root)
        else:
            raw_only = command == "check" and args.history_only
            if raw_only:
                require(
                    not (
                        args.require_complete
                        or args.require_active_complete
                        or args.goal
                        or args.since
                        or args.restored
                        or args.observed_goal
                    ),
                    "history-only cannot verify completion or updates",
                )
            book = load(
                root,
                check_view=command != "rebuild-view" and not raw_only,
                pivot=args.since if command == "next" else None,
            )
            if args.expect is not None:
                expected(book, args.expect)
            if command in ("next", "intake", "impact", "brief", "progress"):
                require(book.flow.team, "load a project charter before operational checks")
                flow = book.flow
                if command in ("brief", "progress"):
                    print(flow.brief(book, command))
                    return 0
                code = 0
                if command == "next":
                    if args.observed:
                        compare_scope(book, args.observed)
                    if any(
                        v is not None for v in (args.focus, args.since, args.edition, args.forecast)
                    ):
                        require(
                            args.expect and args.observed,
                            "supply --expect and --observed for this comparison",
                        )
                        result = flow.status(
                            book,
                            focus=args.focus,
                            since=args.since,
                            editions=args.edition or (),
                            forecast=args.forecast,
                        )
                        expected(load(root), args.expect)
                        code = int(bool(result["continuity"]["issues"]))
                    else:
                        result = flow.status(book)
                else:
                    result = (
                        flow.scope(book) if command == "intake" else flow.trace(book, args.event)
                    )
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return code
            if command == "append":
                fresh(root, book, args.batch, args.observed)
                book = load(root)
            elif command in ("backup", "restore"):
                book = publish(root, args.destination, args.expect)
            elif command == "rebuild-view":
                rebuild(root, book, args.save_old)
                book = load(root)
            elif command == "check" and (args.since or args.goal):
                require(
                    args.since in book.heads[1:-1] and args.goal,
                    "name an earlier head and the goals to verify",
                )
                pos = book.heads.index(args.since)
                if book.flow.team:
                    require(
                        book.flow.direction_number > pos and not book.flow.dirty,
                        "refresh the lead's current judgment before handoff",
                    )
                changed = {
                    e["goal"] for n, e in book.history if n > pos and e["kind"] == "decision"
                }
                for gid in args.goal:
                    require(
                        gid in changed and book.goals[gid]["decision"] == book.goals[gid]["last"],
                        "missing current decision for " + gid,
                    )
        summary = book.summary()
        if command == "check":
            if args.managed or args.observed is not None:
                require(book.flow.team and not args.history_only, "a managed project is required")
            if args.observed is not None:
                compare_scope(book, args.observed)
            if book.flow.session and (
                args.require_complete
                or args.require_active_complete
                or args.observed_goal is not None
            ):
                require(
                    args.observed_goal == book.flow.session, "supply the declared current host goal"
                )
            if args.observed_goal is not None:
                require(
                    args.observed is not None and args.expect and not sys.stdin.isatty(),
                    "use --observed, --expect and one host observation on standard input",
                )
                summary["observed_goal"] = observed_goal(
                    book,
                    args.observed_goal,
                    sys.stdin.read(),
                    args.require_complete or args.require_active_complete,
                )
            if args.managed:
                require(
                    book.flow.revision and not book.flow.dirty, "current direction not reconciled"
                )
        if command == "check" and args.history_only:
            summary["view_unchecked"] = True
        if (
            command == "check"
            and book.flow.team
            and (args.require_complete or args.require_active_complete)
        ):
            require(
                args.observed is not None, "compare the separately kept goal and source inventory"
            )
        if command == "check" and args.restored:
            compare_recovery(root, book, args.restored)
        if command == "check" and (args.require_complete or args.require_active_complete):
            gaps = completion_issues(book)
            if book.flow.standard:
                require(args.expect, "pin the exact head before current acceptance")
                if not args.restored:
                    gaps.append("recovery:independent-copy-required")
            if gaps:
                summary["acceptance_blocked"] = gaps
                print(json.dumps(summary, ensure_ascii=False, indent=2))
                return 1
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        if command == "check":
            if args.require_complete or args.require_active_complete:
                if book.flow.team:
                    if book.flow.issues(book):
                        return 1
            if args.require_complete and summary["withdrawn"]:
                return 1
            if (args.require_complete or args.require_active_complete) and summary["unresolved"]:
                return 1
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
    ) as exc:
        print("invalid study: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
