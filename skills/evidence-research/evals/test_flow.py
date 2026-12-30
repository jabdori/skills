"""End-to-end coordinator checks using temporary workspaces and synthetic sources."""
import argparse
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import study
import lead
import product
import vault
import experiment
import orca_probe
import dispatch
import overlap
import standards


def data(o):
    return (json.dumps(o, ensure_ascii=False, indent=2) + "\n").encode()


def record(i, k, g="G", by="lead", refs="", files="", **more):
    o = dict(id=i, kind=k, by=by, text="judgment " + i, goal=g, refs=refs.split(), **more)
    if files:
        o["files"] = [dict(path=f, part="whole file") for f in files.split()]
    return o


def op(i, k, refs="", files="proof", by="lead", g="G", **payload):
    return record(i, k, g, by, refs, files, data=payload)


def boot(controls=None, reviews=0, families=0, needs=None, cap=10):
    return dict(
        lead="lead",
        models=["local", "two"],
        limits=dict(calls=cap),
        goals=[
            dict(
                id="G",
                owner="writer",
                text="One correct answer",
                next="inspect",
                origin="request",
                criterion="trace answer to the approved file",
                approval="lead",
                needs=needs or ["run"],
                reviews=reviews,
                families=families,
                controls=controls or [],
            )
        ],
        sources=[
            dict(
                id="U1",
                goals=["G"],
                text="User request",
                channel="original",
                origin="intake",
                file="request",
                part="paragraph one",
            )
        ],
        direction=dict(
            file="draft",
            text="initial choices",
            effects={"U1": "retain the full question"},
            next="review one real case",
        ),
    )


def draft(n):
    text = (SKILL / "assets/manuscript.md").read_text(encoding="utf8")
    return study.re.sub(r"\{\{[^}]+\}\}", "answer " + str(n), text) + "\n[request](event:U1)\n"


def core():
    return [
        record("P", "plan", refs="U1"),
        record("V", "candidate", by="author", refs="P", files="subject"),
        record("R", "run", refs="V", files="measured", target="V", result="pass"),
    ]


def decide(i="D", refs="U1 R A B", state="met"):
    return record(i, "decision", refs=refs, state=state, owner="lead", next="check evidence")


def stamp(i="End", refs="D", **effects):
    return op(
        i,
        "direction",
        refs,
        "next",
        goals=["G"],
        effects=effects,
        next="recheck the original decision",
    )


class Workspace(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.book = self.root / "study"
        self.first = self.root / "first.json"
        self.step = self.root / "step.json"
        for f in (
            "request",
            "subject",
            "proof",
            "measured",
            "verified",
            "observation",
            "review",
            "second",
            "third",
            "cost-M",
            "cost-M2",
            "cost-M3",
            "cost-M4",
            "cost-ch",
            "cost-credit",
        ):
            (self.root / f).write_bytes(("new " + f).encode())
        self.save("draft", draft(1))
        self.save("next", draft(2))

    def save(self, f, txt):
        (self.root / f).write_bytes(txt.encode() if isinstance(txt, str) else data(txt))
        return self.root / f

    def instance(self, *args, code=0, tool=study):
        out, err = io.StringIO(), io.StringIO()
        mask = os.umask(0o077)
        try:
            with patch.object(sys, "argv", [tool.__name__, *map(str, args)]):
                with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
                    status = tool.main()
        finally:
            os.umask(mask)
        self.assertEqual(status, code, (args, err.getvalue(), out.getvalue()[:300]))
        if code == 2:
            self.assertFalse(out.getvalue())
            return err.getvalue()
        if args[0] in ("progress", "brief"):
            return out.getvalue()
        return json.loads(out.getvalue())

    def open_book(self, **kw):
        fn = self.save("scope.json", boot(**kw))
        self.index = self.root / "observed.json"
        self.instance("prepare", fn, self.first, tool=lead)
        self.instance("index", fn, self.index, tool=lead)
        self.current = self.instance("start", self.book, self.first, "--observed", self.index)
        self.initial = self.current["head"]

    def append(self, rows, code=0):
        self.save(self.step, rows)
        critical = any(
            r["kind"]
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
                "decision",
            )
            for r in rows
        )
        v = self.instance(
            "append",
            self.book,
            self.step,
            "--expect",
            self.current["head"],
            *(["--observed", self.index] if critical else []),
            code=code,
        )
        if code == 0:
            self.current = v
        else:
            self.assertEqual(self.current["head"], self.instance("check", self.book)["head"])
        return v

    def copy_for_check(self):
        dst = self.root / ("restored-" + self.current["head"][:14])
        if not dst.exists():
            self.instance("restore", self.book, dst, "--expect", self.current["head"])
        return dst

    def done(self, code=0):
        return self.instance(
            "check",
            self.book,
            "--expect",
            self.current["head"],
            "--observed",
            self.index,
            "--require-complete",
            "--restored",
            self.copy_for_check(),
            code=code,
        )


class Editorial(Workspace):
    def test_reject_invalid_limits_before_writing_either_registration(self):
        for limits in ({"tokens": 4}, {"calls": -1}, {"calls": True}, {"micros": None}):
            definition = self.save("scope.json", dict(boot(), limits=limits))
            for command in ("index", "prepare"):
                with self.subTest(limits=limits, command=command):
                    path = self.root / (command + ".json")
                    message = self.instance(command, definition, path, code=2, tool=lead)
                    self.assertIn("resource", message)
                    self.assertFalse(path.exists())

    def test_registered_units_survive_start_including_zero(self):
        limits = {"input_tokens": 0, "output_tokens": 10}
        definition = self.save("scope.json", dict(boot(), limits=limits))
        inventory = self.root / "inventory.json"
        self.instance("index", definition, inventory, tool=lead)
        self.instance("prepare", definition, self.first, tool=lead)
        current = self.instance("start", self.book, self.first, "--observed", inventory)
        available = current["pipeline"]["costs"]
        self.assertEqual({k: v["available"] for k, v in available.items()}, limits)

    def test_original_assignment_must_match_the_independent_inventory(self):
        fn = self.save("scope.json", boot())
        self.index = self.root / "observed"
        self.instance("prepare", fn, self.first, tool=lead)
        self.instance("index", fn, self.index, tool=lead)
        for key in ("by", "next"):
            batch = json.loads(self.first.read_bytes())
            batch[0][key] = "substitution"
            self.instance(
                "start",
                self.book,
                self.save("substitution", batch),
                "--observed",
                self.index,
                code=2,
            )
            self.assertFalse(self.book.exists())

    def test_full_operating_sections_and_six_distinct_judgments(self):
        self.open_book()
        self.append(signed_run() + [decide()])
        valid = draft(2)
        for label in (
            "최종 복원 확인",
            "전체 목표와 단계별 완료 조건",
            "총괄이 매번 확인할 일",
            "현장에서 확인할 여섯 가지 판단",
            "처음 찾을 자료",
            "관계의 의미",
            "조사 종료 조건",
            "주장을 지지하는 범위",
            "판단과 수락의 책임",
            "개선과 철회",
        ):
            self.assertIn(label, valid)
            self.save("next", valid.replace(label, "항목 누락"))
            self.append([stamp()], 2)
        for extra in ("- 처음 찾을 자료 · repeated", "- 개선과 철회 ·   "):
            self.save("next", valid + "\n" + extra + "\n")
            self.append([stamp()], 2)
        self.save("next", valid)
        self.append([stamp()])
        self.done()
        raw = (self.book / "RESEARCH.md").read_text(encoding="utf8")
        first = raw.split("## 1.")[0]
        self.assertIn("#ref-U1", first)
        contract = raw.split("## 목표별 결정과 완료 기준")[1].split("## ")[0]
        self.assertIn("#ref-D", contract)
        self.assertIn("#ref-R", contract)
        for target in study.re.findall(r"\]\(#ref-([^)]+)\)", raw):
            self.assertIn('<a id="ref-' + target + '"></a>', raw)
        for section, key in (("지시·정정·검토 의견과 실제 영향", "U1"), ("판단 변경 기록", "End")):
            self.assertIn("#ref-" + key, raw.split("## " + section)[1].split("## ")[0])

    def goal_check(self, status, code=0, text="new request", source="U1", flags=()):
        import sys

        with patch.object(
            sys, "stdin", io.StringIO(json.dumps({"goal": {"status": status, "objective": text}}))
        ):
            return self.instance(
                "check",
                self.book,
                "--observed",
                self.index,
                "--expect",
                self.current["head"],
                "--observed-goal",
                source,
                "--restored",
                self.copy_for_check(),
                *flags,
                code=code,
            )

    def test_observed_goal_is_exact_and_not_an_early_completion(self):
        self.open_book()
        r = self.goal_check("active")
        self.assertEqual(r["observed_goal"]["source"], "U1")
        self.assertNotIn("new request", json.dumps(r["observed_goal"]))
        self.goal_check("complete", 2)
        self.goal_check("active", 2, text="new request\n")
        self.goal_check("active", 2, source="missing")
        self.goal_check("unknown", 2)
        self.append(signed_run() + [decide()])
        self.goal_check("complete", 2)
        self.append([stamp()])
        self.goal_check("complete", flags=("--require-complete",))
        self.goal_check("active", flags=("--require-complete",))
        self.goal_check("paused", 2, flags=("--require-complete",))
        self.goal_check("blocked", 2, flags=("--require-complete",))

    def test_superseded_observed_objective_is_rejected(self):
        self.open_book()
        self.append(
            [
                op(
                    "U2",
                    "source",
                    "U1",
                    files="second",
                    channel="correction",
                    origin="owner",
                    goals=["G"],
                    supersedes=["U1"],
                )
            ]
        )
        original = json.loads(self.index.read_bytes())
        original["sources"].append(
            dict(
                id="U2",
                channel="correction",
                goals=["G"],
                files=[hashlib.sha256((self.root / "second").read_bytes()).hexdigest()],
                origin="owner",
                supersedes=["U1"],
                parts=["whole file"],
            )
        )
        self.save(self.index, original)
        self.goal_check("active", 2)
        self.goal_check("active", text="new second", source="U2")

    def test_preserve_full_content_and_machine_views(self):
        self.open_book()
        self.assertEqual(self.current["pipeline"]["next"][0]["state"], "owner-action")
        self.done(1)
        self.append(signed_run() + [decide()])
        self.done(1)
        self.instance("check", self.book, "--managed", code=2)
        self.append([stamp()])
        v = self.done()
        self.assertEqual(v["unresolved"], [])
        self.instance("check", self.book, "--since", self.initial, "--goal", "G", "--managed")
        raw = (self.book / "RESEARCH.md").read_text(encoding="utf8")
        self.assertIn("answer 2", raw)
        self.assertIn("#ref-U1", raw)
        self.assertIn("retain the full question", raw)
        self.assertEqual(self.instance("intake", self.book), json.loads(self.index.read_bytes()))
        self.assertIn("End", self.instance("brief", self.book))
        self.assertIn("End", self.instance("progress", self.book))
        self.assertIn("R", self.instance("impact", self.book, "U1")["downstream"])
        self.assertIn("U1", self.instance("impact", self.book, "R")["upstream"])

    def test_omission_stale_manuscript_and_invalid_link(self):
        self.open_book()
        self.append(signed_run() + [decide()])
        for bad in (
            draft(1),
            draft(2).split("## 11.")[0],
            draft(2).replace("event:U1", "event:missing"),
            draft(2).replace("## 3.", "## 1."),
            draft(2).replace("현재 작업 ·", ""),
        ):
            self.save("next", bad)
            self.append([stamp()], 2)
        self.save("next", draft(2))
        self.append([stamp()])
        self.save("observed.json", dict(goals=[], sources=[]))
        self.done(2)
        self.instance("check", self.book, "--require-complete", code=2)

    def test_sources_and_approval_reopened(self):
        self.open_book()
        self.append(signed_run() + [decide(), stamp()])
        self.done()
        self.append(
            [
                op(
                    "U2",
                    "source",
                    "U1",
                    channel="correction",
                    origin="new",
                    supersedes=["U1"],
                    goals=["G"],
                )
            ]
        )
        self.assertIsNone(self.current["goals"][0]["target"])
        self.save("next", draft(3))
        self.append([stamp("End2", "U2")], 2)
        self.append([stamp("End2", "U2", U2="invalidate old report")])
        self.done(2)
        self.assertIn("G", self.current["unresolved"])

    def test_upgrade_never_inherits_completion(self):
        v = boot()
        events, obs = lead.proposal(self.save("project", v))
        self.index = self.save("observed", obs)
        old = [dict(events[0], needs=["run"]), record("P", "plan"), *core()[1:], decide(refs="R")]
        self.current = self.instance("init", self.book, self.save("legacy", old))
        self.instance("check", self.book, "--managed", code=2)
        self.assertFalse(self.current["unresolved"])
        self.append(events[1:], 2)
        self.assertNotIn("pipeline", self.instance("check", self.book))

    def test_updated_draft_from_editor(self):
        self.open_book()
        self.append(signed_run() + [decide()])
        fn = self.save(
            "editor",
            dict(
                id="Edited",
                by="lead",
                file="next",
                text="new basis",
                next="verify",
                effects={},
                goals=["G"],
            ),
        )
        self.instance(
            "direction",
            self.book,
            fn,
            self.root / "revision",
            "--expect",
            self.initial,
            code=2,
            tool=lead,
        )
        self.instance(
            "direction",
            self.book,
            fn,
            self.root / "revision",
            "--expect",
            self.current["head"],
            tool=lead,
        )
        self.append(json.loads((self.root / "revision").read_bytes()))
        self.done()


def task(name="T", role="reviewer", target="V", deps=None, owner="peer"):
    return op(
        name,
        "task",
        role=role,
        target=target,
        done="check every item",
        owner=owner,
        deps=deps or [],
    )


def launch(name="L", t="T", retry=None, reserve=4, model="local"):
    return op(
        name,
        "launch",
        t,
        task=t,
        host="desktop",
        run="lab",
        model=model,
        family=model + "-family",
        reserve=dict(calls=reserve),
        retry=retry,
    )


def signal(
    name="S",
    attempt="L",
    phase="reported",
    resource="exited",
    minute=20,
    model="local",
    level="observed",
):
    return op(
        name,
        "signal",
        attempt,
        files="second" if attempt == "L" else "third",
        attempt=attempt,
        remote="host-" + attempt,
        state=phase,
        resource=resource,
        model=model,
        family=model + "-family",
        source=level,
        time=f"2026-01-02T10:{minute}:00Z",
    )


def collect(name="C", a="L", s="S", verdict="accepted"):
    return op(name, "collect", a + " " + s, attempt=a, disposition=verdict)


def cost(name="M", ref="L", n=2):
    return op(name, "charge", ref, files="cost-" + name, reference=ref, items=dict(calls=n))


def panel(name="B", reports=None, refs="C", findings=None, proof="verified"):
    return op(
        name,
        "board",
        refs,
        files=proof,
        target="V",
        reports=reports or ["T"],
        findings=findings or [],
        decision="adjudicate original evidence",
    )


def review(name="A", board="B", run="R", file="review"):
    return record(
        name,
        "review",
        by="peer",
        refs=" ".join(x for x in ["V", run, "C", "S", board] if x),
        files=file,
        target="V",
        result="pass",
    )


def signed_signal(
    role="reviewer", owner="peer", subject=b"new subject", run="R", findings=(), controls=(), **kw
):
    msg = signal(**kw)
    msg["by"] = owner
    msg["data"]["assessment"] = dict(
        target="V",
        edition=study.sha(subject),
        role=role,
        run=run,
        findings=list(findings),
        checks={k: "checked " + k for k in standards.panel_topics(dict(controls=controls), role)},
    )
    return msg


def signed_run():
    return core() + [task(), launch(), signed_signal(), collect(), cost(), panel(), review()]


def broad_panel(test, subject, flags, run=None):
    tasks = []
    refs = []
    rows = []
    for j, (owner, role, model) in enumerate(
        (
            ("peer", "reviewer", "local"),
            ("independent", "reviewer", "two"),
            ("opponent", "critic", "local"),
            ("checker", "auditor", "two"),
        ),
        1,
    ):
        suffix = "" if j == 1 else str(j)
        t, a, s, c, k = [z + suffix for z in ("T", "L", "S", "C", "M")]
        tasks.append(t)
        refs.append(c)
        msg = signed_signal(
            role, owner, subject, run, controls=flags, name=s, attempt=a, model=model
        )
        test.save("report-" + s, owner + " report")
        msg["files"][0]["path"] = "report-" + s
        rows.extend(
            [
                task(t, role, owner=owner),
                launch(a, t, reserve=1, model=model),
                msg,
                collect(c, a, s),
                cost(k, a, n=1),
            ]
        )
    return rows + [panel(reports=tasks, refs=" ".join(refs)), review(run=run)]


def consent(grant="Auth", event="consent", **kw):
    values = dict(
        action="send",
        destination="sandbox",
        target="V",
        expires="2099-10-01T00:00:00Z",
        requires=["R", "A"],
    )
    values.update(kw)
    return op(grant, event, **values)


def grant(i="Grant"):
    return op(
        i,
        "grant",
        "Auth",
        authorization="Auth",
        action="send",
        destination="sandbox",
        target="V",
        expires="2099-10-01T00:00:00Z",
        requires=["R", "A"],
    )


def intent(i="Go", grant_id="Grant", key="once"):
    return op(
        i,
        "intent",
        grant_id + " B",
        grant=grant_id,
        action="send",
        destination="sandbox",
        target="V",
        key=key,
        reserve=dict(calls=2),
    )


class Team(Workspace):
    def test_model_exit_is_not_acceptance(self):
        self.open_book()
        self.append(core() + [task(), launch(), signed_signal()])
        self.append([decide(refs="U1 R")], 2)
        self.append([collect()])
        self.append([decide(refs="U1 R")], 2)
        self.append([cost(), panel(), review(), decide(), stamp()])
        self.done()

    def test_unassigned_work_and_cancel_on_stop(self):
        self.open_book()
        self.append(core() + [task()])
        self.assertIn("task:T:queued", self.current["pipeline"]["checks"])
        self.append(
            [record("stop", "pause", owner="lead", next="owner", origin="owner", files="request")]
        )
        self.append([launch()], 2)
        self.append([op("K", "cancel", "T", task="T")])
        self.assertEqual(self.current["pipeline"]["next"][0]["state"], "stopped")
        self.append([record("back", "resume", refs="stop", origin="owner", files="second")])
        self.append([decide(refs="U1 stop back R")], 2)
        self.assertEqual(self.instance("next", self.book)["next"][0]["state"], "update")

    def test_budget_and_allowed_models(self):
        self.open_book(cap=5)
        self.append(core() + [task()])
        self.append([launch(model="other")], 2)
        self.append([launch(), task("T2")])
        self.append([launch("L2", "T2")], 2)
        self.append([signal(), cost(n=None)])
        self.append([launch("L2", "T2", reserve=1)], 2)
        self.append(
            [op("amount", "reconcile", "M", files="cost-M", charge="M", items=dict(calls=2))], 2
        )
        self.append(
            [op("amount", "reconcile", "M", files="verified", charge="M", items=dict(calls=2))]
        )
        self.append([launch("L2", "T2", reserve=3)])
        self.assertEqual(self.current["pipeline"]["costs"]["calls"]["available"], 0)

    def test_retry_abort_not_authorized_by_silence(self):
        self.open_book()
        self.append(core() + [task(), launch(), signal(phase="unknown", resource="unknown")])
        self.append([collect(verdict="retry")], 2)
        self.append([signal("S2", phase="stopped", resource="active", minute=28)])
        self.append([collect(s="S2", verdict="retry")], 2)
        self.append(
            [
                op(
                    "cleanup",
                    "cleanup",
                    "L",
                    attempt="L",
                    state="exited",
                    time="2026-01-02T10:30:00Z",
                ),
                collect(s="S2", verdict="retry"),
                cost(),
                launch("L2", retry="L"),
            ]
        )
        self.append([signal("late", minute=20)])
        self.assertEqual(self.current["pipeline"]["late"], ["late"])
        self.assertEqual(self.current["pipeline"]["tasks"]["T"], "reserved")

    def test_process_cleanup_and_report_have_different_timestamps(self):
        self.open_book()
        self.append(
            core()
            + [
                task(),
                launch(),
                signal(phase="unknown", resource="unknown", minute=10),
                op(
                    "cleanup",
                    "cleanup",
                    "L",
                    attempt="L",
                    state="released",
                    time="2026-01-02T10:30:00Z",
                ),
                signed_signal(name="end", minute=12, resource="active"),
                collect(s="end"),
                cost(),
            ]
        )
        self.assertFalse(
            [x for x in self.current["pipeline"]["checks"] if x.startswith("resource:")]
        )

    def test_stale_invalid_and_partial_page(self):
        self.open_book()

        def snap(i, n, complete=True):
            return op(
                i,
                "snapshot",
                host="desktop",
                run="lab",
                generation=n,
                complete=complete,
                observed=f"2026-01-02T11:{n}:00Z",
                rows=[],
            )

        self.append(
            core() + [task(), launch(), signed_signal(), collect(), cost(), snap("S1", 15, False)]
        )
        self.append([snap("S0", 12)])
        self.assertEqual(self.current["pipeline"]["late"], ["S0"])
        self.assertIn("incomplete:S1", self.current["pipeline"]["checks"])
        self.append([snap("S2", 16)])
        self.assertIn("mismatch:S2:L", self.current["pipeline"]["checks"])

    def test_requires_different_observed_families_and_fresh_review(self):
        self.open_book(reviews=2, families=2, needs=["run", "review"])
        self.append(
            core() + [task(), launch(), signed_signal(), collect(), cost(), panel(), review()]
        )
        self.append([decide(refs="U1 R A B")], 2)
        self.append(
            [
                task("T2", owner="other"),
                launch("L2", "T2", model="two"),
                signed_signal(
                    owner="other", name="S2", attempt="L2", model="two", level="admitted"
                ),
                collect("C2", "L2", "S2"),
                cost("M2", "L2"),
                panel("B2", ["T", "T2"], "C C2"),
                review("A2", "B2", file="cost-credit"),
            ]
        )
        self.append([decide(refs="U1 R A2 B2")], 2)

    def test_reviewer_cannot_accept_without_independent_process(self):
        self.open_book()
        self.append(core() + [task(owner="author"), launch(), signed_signal(owner="author")])
        self.append([collect()], 2)

    def test_common_singleton_and_unresolved_persist(self):
        self.open_book(reviews=1, needs=["run", "review"])
        pin = lambda f: hashlib.sha256((self.root / f).read_bytes()).hexdigest()
        first = dict(
            id="finding",
            reports=["T"],
            verdict="unresolved",
            evidence=pin("verified"),
            reason="compare",
        )
        self.append(
            core()
            + [
                task(),
                launch(),
                signed_signal(findings=["finding"]),
                collect(),
                cost(),
                panel(findings=[first]),
                review(),
            ]
        )
        self.append([decide(refs="U1 R A B")], 2)
        self.append([panel("B2")], 2)
        self.append(
            [
                panel(
                    "B2",
                    refs="C B",
                    proof="third",
                    findings=[dict(first, verdict="false_positive", evidence=pin("third"))],
                ),
                review("A2", "B2", file="cost-credit"),
                decide(refs="U1 R A2 B2"),
                stamp(),
            ]
        )
        self.done()

    def test_no_new_assignment_on_unmet_dependency(self):
        self.open_book()
        self.append(core() + [task(), task("T2", deps=["T"])])
        self.append([launch("L2", "T2")], 2)
        self.append([launch(), signed_signal(), collect(), cost(), launch("L2", "T2")])

    def test_external_action_requires_exact_authority_and_receipt(self):
        self.open_book()
        self.append(signed_run() + [consent(), grant()])
        bad = intent()
        bad["data"]["destination"] = "different"
        self.append([bad], 2)
        self.append([intent()])
        self.append(
            [op("U", "receipt", "Go", files="second", intent="Go", key="once", status="unknown")]
        )
        self.append([intent("dup", key="twice")], 2)
        self.append([decide()], 2)
        self.append(
            [
                op(
                    "OK",
                    "receipt",
                    "Go",
                    files="verified",
                    intent="Go",
                    key="once",
                    status="confirmed",
                ),
                cost("ch", "Go"),
                decide(),
                stamp(),
            ]
        )
        self.done()

    def test_revoked_grant_and_consent_reuse(self):
        self.open_book()
        self.append(
            signed_run() + [consent(), grant(), op("stop", "revoke", "Grant", grant="Grant")]
        )
        self.append([grant("again")], 2)
        self.append([intent()], 2)

    def test_changed_candidate_rejects_old_permission(self):
        self.open_book()
        self.append(
            signed_run() + [consent(), grant(), record("V2", "candidate", refs="P", files="second")]
        )
        self.append([intent()], 2)

    def test_expired_grant(self):
        self.open_book()
        self.append(core())
        self.append([consent(expires="2001-01-01T00:00:00Z")], 2)


class ProtocolGuard(Workspace):
    def test_independent_inventory_includes_release_requirements(self):
        spec = boot(controls=["experiment"])
        spec["goals"][0]["approval"] = "owner"
        fn = self.save("scope.json", spec)
        self.index = self.root / "index"
        self.instance("prepare", fn, self.first, tool=lead)
        self.instance("index", fn, self.index, tool=lead)
        intake = json.loads(self.first.read_bytes())
        target = next(r for r in intake if r["kind"] == "contract")
        target["data"].update(approval="lead", controls=[])
        self.instance(
            "start", self.book, self.save("reduced", intake), "--observed", self.index, code=2
        )
        self.assertFalse(self.book.exists())
        self.instance("start", self.book, self.save("reduced", intake), code=2)
        self.assertFalse(self.book.exists())

    def test_supplementary_source_revokes_previous_budget_directive(self):
        self.open_book(cap=2)
        self.append(
            [
                record("U2", "instruction", files="second", origin="owner"),
                op(
                    "U3",
                    "source",
                    "U2",
                    files="third",
                    channel="correction",
                    goals=["G"],
                    origin="later",
                    supersedes=["U2"],
                ),
            ]
        )
        self.append([op("Budget", "budget", "U2", authorization="U2", limits={"calls": 10})], 2)

    def test_reported_exit_with_running_task_is_unresolved(self):
        self.open_book()
        a = launch()
        a["data"]["host"] = "orca"
        self.append(core() + [task(), a, signed_signal(), collect(), cost(), panel(), review()])
        frame = dict(
            host="orca",
            run="lab",
            generation=1,
            observed="2026-01-02T11:30:00Z",
            pages=1,
            rows=[dict(task="t", remote="host-L", state="reported", resource="exited")],
            tasks=dict(t="running"),
            complete=True,
        )

        def pages(name):
            raw = dict(
                run="lab",
                observed=frame["observed"],
                tasks=dict(tasks=[dict(id="t", status=frame["tasks"]["t"])]),
                pages=[
                    dict(
                        cursor=None,
                        body=dict(
                            workers=[
                                dict(
                                    dispatchId="host-L",
                                    taskId="t",
                                    state="succeeded",
                                    liveness="exited",
                                )
                            ]
                        ),
                    )
                ],
            )
            self.save(name, raw)
            return name

        self.append([op("F", "snapshot", files=pages("observed-1"), **frame)])
        self.append([decide(), stamp()], 2)
        self.done(1)
        self.assertTrue(self.instance("next", self.book)["checks"])
        self.assertEqual(self.instance("next", self.book)["next"][0]["state"], "reconcile")
        self.save("next", draft(3))
        frame.update(tasks=dict(t="completed"), generation=2, observed="2026-01-02T11:40:00Z")
        self.append(
            [op("F2", "snapshot", files=pages("observed-2"), **frame), decide(), stamp("Last")]
        )
        self.done()


class Lineage(Workspace):
    def test_no_substituting_old_judgment_as_current(self):
        self.open_book()
        self.append(signed_run() + [decide(), stamp()])
        self.append([decide("new", "D R A B")])
        edited = draft(3) + "\n[latest](event:D)"
        self.save("next", edited)
        path = self.save(
            "amend",
            dict(
                id="Edit",
                by="lead",
                text="why",
                file="next",
                goals=["G"],
                effects={},
                next="read the new decision",
            ),
        )
        cmd = ("direction", self.book, path, self.root / "batch", "--expect", self.current["head"])
        self.instance(*cmd, tool=lead, code=2)
        self.save("next", edited.replace("event:D", "current:G") + "\n[previous](past:D)")
        self.instance(*cmd, tool=lead)
        self.append(json.loads((self.root / "batch").read_bytes()))
        current = (self.book / "RESEARCH.md").read_text(encoding="utf8")
        self.assertIn("[latest](#ref-new)", current)
        self.assertIn("[previous](#ref-D)", current)
        self.done()

    def test_input_correction_cannot_point_backwards(self):
        self.open_book()
        self.append(
            [
                op(
                    "update",
                    "source",
                    "U1",
                    channel="correction",
                    origin="new",
                    supersedes=["U1"],
                    goals=["G"],
                ),
                record("R", "note", refs="update"),
            ]
        )
        trace = self.instance("impact", self.book, "update")
        self.assertEqual(trace["affected_goals"], ["G"])
        self.assertEqual(trace["downstream"], ["R"])
        self.assertIn("U1", trace["upstream"])
        self.save("next", draft(3).replace("answer 3", "[change](event:update)"))
        self.append([stamp("Latest", "R update", update="reassess")])
        summary = self.instance("brief", self.book)
        self.assertIn("change (update)", summary)
        self.assertNotIn("event:update", summary)

    def test_input_identity_not_case_names_or_order_of_json_keys(self):
        old = data([dict(id="one", items=[{"key": "가", "order": 1}])])
        new = data(
            [
                dict(id="two", record=dict(items=[{"order": 1, "key": "\u1100\u1161"}])),
                dict(id="three", record=dict(items=[{"order": 2, "key": "가"}])),
                dict(id="four", record=dict(items=[{"order": 2, "key": "가"}])),
            ]
        )
        r = overlap.run([("items", old)], ("record.items", new))
        self.assertEqual([v["status"] for v in r["cells"]], ["seen", "different", "repeat"])
        self.assertEqual((r["different"], r["unique"]), (1, 2))


class Backups(Workspace):
    def git(self, path, *args):
        return (
            subprocess.check_output(
                [
                    "git",
                    "-c",
                    "user.name=Local Test",
                    "-c",
                    "user.email=review@example.invalid",
                    "-c",
                    "commit.gpgsign=false",
                    "-c",
                    "core.hooksPath=" + os.devnull,
                    "-C",
                    str(path),
                    *args,
                ],
                stderr=subprocess.PIPE,
                timeout=10,
            )
            .decode()
            .strip()
        )

    @unittest.skipUnless(shutil.which("git"), "no Git provider available")
    def test_fresh_restore_both_products_and_incremental(self):
        self.open_book()
        repo = self.root / "app"
        alt = self.root / "helper"
        for d in (repo, alt):
            d.mkdir()
            self.git(d, "init", "-q")
            (d / "text").write_text(d.name)
            self.git(d, "add", "text")
            self.git(d, "commit", "-q", "-m", "first")
        pin = self.current["head"]
        first = self.root / "first"
        args = ["--repo", "app=" + str(repo), "--repo", "helper=" + str(alt)]
        self.instance(
            "backup",
            self.book,
            first,
            "--expect",
            pin,
            *args,
            "--repo",
            "App=" + str(alt),
            tool=vault,
            code=2,
        )
        self.git(repo, "update-index", "--assume-unchanged", "text")
        self.instance("backup", self.book, first, "--expect", pin, *args, tool=vault, code=2)
        self.git(repo, "update-index", "--no-assume-unchanged", "text")
        v = self.instance("backup", self.book, first, "--expect", pin, *args, tool=vault)
        self.append(signed_run() + [decide(), stamp()])
        (repo / "text").write_text("release")
        latest = self.root / "last"
        args2 = [
            "backup",
            self.book,
            latest,
            "--expect",
            self.current["head"],
            *args,
            "--previous",
            first,
            "--prior-seal",
            v["seal"],
        ]
        self.instance(*args2, tool=vault, code=2)
        self.git(repo, "commit", "-a", "-m", "second")
        z = self.instance(*args2, tool=vault)
        self.assertEqual([len(z["products"][key]) for key in ("app", "helper")], [2, 1])
        commit = self.git(repo, "rev-parse", "HEAD")
        for d in (first, repo, alt, self.book):
            shutil.rmtree(d)
        fresh = self.root / "separate"
        check = self.instance("restore", latest, fresh, "--seal", z["seal"], tool=vault)
        self.assertEqual(check["products"]["app"]["commit"], commit)
        self.assertEqual(self.git(fresh / "app.git", "show", "HEAD:text"), "release")
        self.assertEqual(self.git(fresh / "app.git", "show", "HEAD~1:text"), "app")
        self.assertEqual(self.git(fresh / "helper.git", "show", "HEAD:text"), "helper")
        self.assertEqual(check["head"], self.current["head"])
        (latest / "products" / "app-1.bundle").write_bytes(b"damaged")
        self.instance(
            "restore", latest, self.root / "another", "--seal", z["seal"], tool=vault, code=2
        )

    def test_transfer_set_keeps_intake_and_start_without_old_path(self):
        self.open_book()
        before = self.current["head"]
        self.append(signed_run() + [decide(), stamp()])
        saved = self.root / "bundle"
        self.instance(
            "backup",
            self.book,
            saved,
            "--expect",
            self.current["head"],
            "--observed",
            self.index,
            "--since",
            "f" * 64,
            code=2,
            tool=vault,
        )
        v = self.instance(
            "backup",
            self.book,
            saved,
            "--expect",
            self.current["head"],
            "--observed",
            self.index,
            "--since",
            before,
            tool=vault,
        )
        shutil.rmtree(self.book)
        self.index.unlink()
        copy = self.root / "safe"
        self.instance("restore", saved, copy, "--seal", v["seal"], tool=vault)
        a = json.loads((copy / "recovery/baseline.json").read_bytes())
        self.instance(
            "check",
            copy / "study",
            "--since",
            a["start"],
            "--goal",
            "G",
            "--observed",
            copy / "recovery/observed.json",
            "--expect",
            a["head"],
            "--restored",
            saved / "study",
            "--require-complete",
        )
        self.assertIn("End", (copy / "recovery/brief.md").read_text(encoding="utf8"))

    def test_native_archive_no_git(self):
        self.open_book()
        pin = self.current["head"]
        saved = self.root / "saved"
        v = self.instance("backup", self.book, saved, "--expect", pin, tool=vault)
        self.assertFalse(v["products"])
        copy = self.root / "copy"
        self.instance("restore", saved, copy, "--seal", v["seal"], tool=vault)
        self.assertEqual(self.current, self.instance("check", copy / "study"))
        self.instance("restore", saved, copy, "--seal", v["seal"], tool=vault, code=2)
        (saved / "extra").touch()
        self.instance(
            "restore", saved, self.root / "unexpected", "--seal", v["seal"], tool=vault, code=2
        )


class Deliver(Workspace):
    def capture(self):
        mf = self.root / "files.json"
        self.key = self.instance("pin", self.root, mf, "subject", tool=product)["seal"]
        self.mf = mf

    def phase(self, k, types, code=0):
        obs = dict(
            phase=k,
            manifest=self.key,
            operator="qa",
            environment="temporary",
            entry="actual entry",
            cases=[
                dict(
                    id=v,
                    kind=v,
                    expected="complete",
                    actual="complete",
                    verdict="pass",
                    evidence="log-" + k,
                )
                for v in types
            ],
        )
        self.save("log-" + k, "log of " + k)
        o = self.save("obs-" + k, obs)
        out = self.instance(
            "check",
            self.mf,
            self.root,
            o,
            "--phase",
            k,
            "--seal",
            self.key,
            tool=product,
            code=code,
        )
        if code == 0:
            self.save("check-" + k, out)
            return record(
                "stage-" + k,
                k,
                refs="V B A"
                + (" stage-apply" if k != "apply" else "")
                + (" stage-verify" if k == "use" else ""),
                files="check-" + k + " obs-" + k + " log-" + k,
                target="V",
                result="pass",
            )

    def test_live_path_and_edition(self):
        self.capture()
        self.open_book(controls=["product"], needs=["apply", "use", "verify"])
        self.append(
            [
                record("P", "plan"),
                record("V", "candidate", by="author", refs="P", files="files.json subject"),
            ]
            + broad_panel(self, self.mf.read_bytes(), ["product"])
        )
        self.append([self.phase("apply", ["installed"])])
        self.phase("verify", ["normal"], 2)
        self.phase("use", ["fresh", "restart"], 2)
        self.append([self.phase("verify", ["normal", "counter"])])
        log = self.phase("use", ["fresh", "restart", "handoff"])
        self.append([log], 2)
        old = self.save("prior", [dict(id="old", text="a")])
        fresh = self.save("fresh", [dict(id="fresh", text="b")])

        def evidence():
            outcome = overlap.run([("text", old.read_bytes())], ("text", fresh.read_bytes()))
            obs = json.loads((self.root / "obs-use").read_bytes())
            obs["cases"][0]["input_sha256"] = outcome["cells"][0]["input"]
            self.save("comparison", outcome)
            self.save("obs-use", obs)
            proof = self.instance(
                "check",
                self.mf,
                self.root,
                self.root / "obs-use",
                "--phase",
                "use",
                "--seal",
                self.key,
                tool=product,
            )
            self.save("check-use", proof)

        log["files"] += [dict(path=f, part="full") for f in ("comparison", "prior", "fresh")]
        self.save("fresh", [dict(id="fresh", text="a")])
        evidence()
        self.append([log], 2)
        self.save("fresh", [dict(id="fresh", text="b")])
        evidence()
        self.append([log])
        self.append([decide(refs="U1 stage-apply stage-verify stage-use A B"), stamp()])
        self.done()

    def test_extra_file_cannot_revive_old_receipt(self):
        self.capture()
        self.open_book(controls=["product"], needs=["apply", "use", "verify"])
        self.append(
            [
                record("P", "plan"),
                record("V", "candidate", by="author", refs="P", files="files.json subject"),
            ]
            + broad_panel(self, self.mf.read_bytes(), ["product"])
        )
        self.append([self.phase("apply", ["installed"])])
        row = self.phase("verify", ["normal", "counter"])
        self.append(
            [row, record("error", "verify", refs="V", files="third", target="V", result="fail")]
        )
        row["id"] = "fake"
        row["files"].append(dict(path="proof", part="unrelated"))
        self.append([row], 2)

    def test_old_observation_cannot_be_certified_against_new_manifest(self):
        self.capture()
        self.phase("apply", ["installed"])
        self.save("subject", "revision 2")
        new = self.root / "v2.json"
        seal = self.instance("pin", self.root, new, "subject", tool=product)["seal"]
        self.instance(
            "check",
            new,
            self.root,
            self.root / "obs-apply",
            "--phase",
            "apply",
            "--seal",
            seal,
            tool=product,
            code=2,
        )

    def test_only_one_selected_manifest(self):
        self.capture()
        self.instance("pin", self.root, self.root / "notyet", "second", tool=product)
        self.open_book(controls=["product"], needs=["apply", "use", "verify"])
        self.append(
            [
                record("P", "plan"),
                record(
                    "V",
                    "candidate",
                    by="author",
                    refs="P",
                    files="notyet second files.json subject",
                ),
            ]
            + broad_panel(self, (self.root / "notyet").read_bytes(), ["product"])
        )
        self.append([self.phase("apply", ["installed"])], 2)

    def test_edited_install_does_not_match(self):
        self.capture()
        self.save("subject", "another")
        self.phase("apply", ["installed"], 2)

    def test_evidence_without_the_logs_is_not_a_check(self):
        self.capture()
        self.open_book(controls=["product"], needs=["apply", "use", "verify"])
        self.append(
            [
                record("P", "plan"),
                record("V", "candidate", by="author", refs="P", files="files.json subject"),
            ]
            + broad_panel(self, self.mf.read_bytes(), ["product"])
        )
        data = self.phase("apply", ["installed"])
        data["files"].pop()
        self.append([data], 2)


class Comparison(Workspace):
    def prepare(self):
        self.save("cases.jsonl", '{"id":"a","group":"known"}\n{"id":"b","group":"unseen"}')
        self.save(
            "grader.py",
            """import json, sys
v=json.load(sys.stdin)
print(json.dumps([dict(id=x["id"],correct=x["payload"]["v"],supported=None,
    false_positive=False,false_negative=False,blocked=False,basis="check")
    for x in v["records"] if x["status"]=="ok"]))""",
        )
        self.planfile = self.save(
            "plan.json",
            dict(
                decision="choice",
                criterion="more correct",
                stop="false accept",
                cases="cases.jsonl",
                variants=[dict(id="A", path="subject"), dict(id="B", path="second")],
                repeats=1,
                checker="grader.py",
                sources=["request"],
                cost_unit="seconds",
            ),
        )
        self.lock = self.root / "lock"
        self.seal = self.instance("freeze", self.planfile, self.lock, tool=experiment)["seal"]
        self.observed = self.root / "observed.jsonl"
        self.rows = []
        blobs = json.loads(self.lock.read_bytes())["files"]
        for key, file in (("A", "subject"), ("B", "second")):
            for case in ("a", "b"):
                self.rows.append(
                    dict(
                        id=key + case,
                        seal=self.seal,
                        case=case,
                        variant=key,
                        repeat=1,
                        parent=None,
                        status="ok",
                        input=blobs["cases.jsonl"],
                        subject=blobs[file],
                        cost=None if key == "A" else 0,
                        payload=dict(v=(case == "a" or key == "B")),
                    )
                )

    def grade(self, code=0):
        self.save(self.observed, "\n".join(json.dumps(r, ensure_ascii=False) for r in self.rows))
        return self.instance(
            "evaluate",
            self.lock,
            self.observed,
            "--checker",
            self.root / "grader.py",
            "--seal",
            self.seal,
            tool=experiment,
            code=code,
        )

    def test_unknown_and_retry(self):
        self.prepare()
        self.rows[0]["status"] = "unknown"
        self.grade(1)
        self.rows.append(dict(self.rows[0], id="retry", parent="Aa", status="ok"))
        self.grade(2)
        self.rows[0]["status"] = "error"
        res = self.grade()
        self.assertEqual(res["report"]["attempts"], 5)
        self.assertEqual(res["report"]["summary"]["A"]["counts"]["initial_nonresult"], 1)

    def test_denominators_and_replay(self):
        self.prepare()
        res = self.grade()
        self.assertEqual(res["report"]["paired"]["B"], dict(unchanged=1, gain=1))
        self.assertIsNone(res["report"]["summary"]["A"]["measured_cost"])
        self.assertEqual(res["report"]["summary"]["B"]["measured_cost"], 0)
        self.save("grades", res)
        self.open_book(controls=["experiment"], needs=["run"])
        self.append(
            [
                record(
                    "P", "plan", files="plan.json cases.jsonl grader.py lock subject second request"
                ),
                record("V", "candidate", refs="P", by="author", files="subject second"),
            ]
        )
        trial = record(
            "R", "run", refs="V", files="grades observed.jsonl", target="V", result="pass"
        )
        self.save("grades", dict(res, report=dict(res["report"], planned=0)))
        self.append([trial], 2)
        self.save("grades", res)
        outcome = dict(
            decide(),
            conclusion=dict(
                outcome="adopt", variant="B", reason="Compare the control and recorded errors"
            ),
        )
        self.append(
            [trial] + broad_panel(self, b"new subject", ["experiment"], "R") + [outcome, stamp()]
        )
        self.done()
        self.rows.pop()
        self.assertEqual(self.grade(1)["report"]["unresolved"], 1)
        self.rows.append(self.rows[1])
        self.grade(2)

    def test_raw_fractional_observations_and_frozen_plan(self):
        self.prepare()
        self.rows[0]["payload"]["elapsed"] = 0.375
        self.rows[1]["payload"]["display"] = "여기\u2028구간"
        self.grade()
        self.rows[0]["seal"] = "0" * 64
        self.grade(2)

    def test_cross_platform_unicode_totals(self):
        import unicodedata

        self.prepare()
        plan = json.loads(self.planfile.read_bytes())
        plan["variants"][0]["id"] = "가"
        plan["variants"][1]["id"] = "나"
        self.save(self.planfile, plan)
        self.lock = self.root / "second-lock"
        self.seal = self.instance("freeze", self.planfile, self.lock, tool=experiment)["seal"]
        for r in self.rows:
            r["seal"] = self.seal
            r["variant"] = unicodedata.normalize("NFD", "가" if r["variant"] == "A" else "나")
            r["cost"] = 2
            r["id"] = r["variant"] + r["case"]
        self.assertEqual(self.grade()["report"]["summary"]["가"]["measured_cost"], 4)

    def test_changed_checker_and_edition(self):
        self.prepare()
        self.rows[0]["subject"] = "0" * 64
        self.grade(2)
        self.save("grader.py", "print([])")
        self.grade(2)


class Issue(Workspace):
    def prepare(self):
        self.open_book()
        t = task()
        t["files"] = [dict(path="request", part="approved spec")]
        a = launch()
        a["data"]["host"] = "orca"
        self.append(core() + [t, a])
        self.permit = dict(
            agent="codex",
            model=None,
            effort=None,
            owner="lead",
            attempt="L",
            run="lab",
            spec=study.sha((self.root / "request").read_bytes()),
            head=self.current["head"],
            expires="2099-01-01T00:00:00Z",
            directory=study.sha(os.fsencode(Path.cwd().resolve())),
        )
        return argparse.Namespace(
            study=self.book,
            attempt="L",
            cli="local-agent-test",
            observed=self.index,
            expect=self.current["head"],
            spec=self.root / "request",
            permit=self.save("permit", self.permit),
            send=False,
            receipt=self.root / "out.json",
        )

    def fake(self, args, **kw):
        kind = args[2]
        f = {
            "run-current": {"runId": "lab"},
            "task-list": {"tasks": []},
            "worker-start": {"dispatchId": "stub", "taskId": "T", "runId": "lab", "state": "ready"},
        }
        self.assertIn("local", args)
        if kind == "worker-start":
            self.sent += 1
            self.assertEqual(Path(args[-1]).read_bytes(), (self.root / "request").read_bytes())
            self.assertNotIn("--model", args)
            if self.timeout:
                raise subprocess.TimeoutExpired("stub", 1)
        return subprocess.CompletedProcess(args, 0, data(dict(ok=True, result=f[kind])))

    def test_start_and_duplicate_no_real_process(self):
        args = self.prepare()
        self.sent = 0
        self.timeout = False
        with patch.object(dispatch.subprocess, "run", side_effect=self.fake):
            self.assertFalse(dispatch.invoke(args)["submitted"])
            self.assertEqual(self.sent, 0)
            args.send = True
            result = dispatch.invoke(args)
            self.assertTrue(result["submitted"])
            self.assertEqual(study.load(self.book).flow.team.attempts["L"]["state"], "submitting")
            with self.assertRaises(ValueError):
                dispatch.invoke(args)
        self.assertEqual(self.sent, 1)

    def test_timeout_rechecks_state_even_with_a_new_permit(self):
        args = self.prepare()
        args.send = True
        self.timeout = True
        self.sent = 0
        with patch.object(dispatch.subprocess, "run", side_effect=self.fake):
            with self.assertRaises(subprocess.TimeoutExpired):
                dispatch.invoke(args)
            after = study.load(self.book)
            self.assertIn("task:T:submitting", after.summary()["pipeline"]["checks"])
            args.expect = after.heads[-1]
            self.save("permit", dict(self.permit, head=args.expect))
            with self.assertRaises(ValueError):
                dispatch.invoke(args)
        self.assertEqual(self.sent, 1)

    def test_wrong_target_denied_before_host_access(self):
        args = self.prepare()
        args.send = True
        self.save("permit", dict(self.permit, directory="bad"))
        with patch.object(dispatch.subprocess, "run") as run:
            with self.assertRaises(ValueError):
                dispatch.invoke(args)
            run.assert_not_called()


class Runtime(Workspace):
    def transcript(self):
        return dict(
            run="demo",
            observed="2026-01-02T10:58:00Z",
            tasks=dict(tasks=[dict(id="t1", status="completed"), dict(id="t2", status="running")]),
            pages=[
                dict(
                    cursor=None,
                    body=dict(
                        workers=[
                            dict(
                                taskId="t1",
                                dispatchId="local-1",
                                state="succeeded",
                                liveness="live",
                            )
                        ],
                        nextCursor="next",
                    ),
                ),
                dict(
                    cursor="next",
                    body=dict(workers=[dict(taskId="t2", dispatchId="local-2", state="ready")]),
                ),
            ],
        )

    def test_separate_task_state_resource_and_unknown(self):
        t = self.transcript()
        d = orca_probe.normalize(t, "orca", 1)
        self.assertEqual(d["rows"][0]["resource"], "active")
        self.assertEqual(d["rows"][1]["resource"], "unknown")
        self.assertEqual(d["pages"], 2)
        self.open_book()
        self.save("transcript", t)
        self.append([op("snap", "snapshot", files="transcript", **d)])
        self.assertIn("untracked:local-1", self.current["pipeline"]["checks"])

    def test_incomplete_misordered_duplicate_and_cross_run(self):
        def bad(change):
            t = self.transcript()
            change(t)
            with self.assertRaises(ValueError):
                orca_probe.normalize(t, "orca", 1)

        bad(lambda t: t["pages"].pop())
        bad(lambda t: t["pages"].reverse())
        bad(lambda t: t["pages"][1]["body"]["workers"][0].update(runId="different"))
        bad(lambda t: t["pages"][0]["body"].update(scope=dict(source="all")))
        bad(lambda t: t["pages"][1]["body"]["workers"][0].update(dispatchId="local-1"))

    def test_command_respects_binding_and_pages(self):
        t = self.transcript()
        vals = [
            dict(runId="demo"),
            t["tasks"],
            *[v["body"] for v in t["pages"]],
            dict(runId="demo"),
        ]

        def run(args, **kwargs):
            return subprocess.CompletedProcess(args, 0, data(dict(ok=True, result=vals.pop(0))))

        with patch.object(orca_probe.subprocess, "run", side_effect=run) as calls:
            raw = orca_probe.gather("orca", "demo")
            self.assertEqual(
                orca_probe.normalize(raw, "orca", 1)["rows"],
                orca_probe.normalize(t, "orca", 1)["rows"],
            )
            self.assertFalse(vals)
            self.assertIn("--cursor", calls.call_args_list[3].args[0])
            self.assertTrue(all("local" in e.args[0] for e in calls.call_args_list))
        with patch.object(
            orca_probe.subprocess,
            "run",
            return_value=subprocess.CompletedProcess(
                ["orca"], 0, data(dict(ok=True, result=dict(runId=None)))
            ),
        ) as calls:
            with self.assertRaises(ValueError):
                orca_probe.gather("orca", "demo")
            self.assertEqual(calls.call_count, 1)

    def test_multiple_reviewers_and_observed_sources(self):
        self.open_book(reviews=2, families=2, needs=["run", "review"], controls=["audit"])
        results = core() + [task(), launch(), signed_signal(findings=["shared"]), collect(), cost()]
        for j, m, role in (("2", "two", "reviewer"), ("3", "local", "auditor")):
            reply = signed_signal(
                role=role,
                owner="person" + j,
                name="S" + j,
                attempt="L" + j,
                model=m,
                findings=["shared" if j == "2" else "single"],
            )
            f = "report-" + j
            self.save(f, "report " + j)
            reply["files"][0]["path"] = f
            results += [
                task("T" + j, role=role, owner="person" + j),
                launch("L" + j, "T" + j, reserve=1, model=m),
                reply,
                collect("C" + j, "L" + j, "S" + j),
                cost("M" + j, "L" + j, n=1),
            ]
        pin = hashlib.sha256((self.root / "verified").read_bytes()).hexdigest()
        common = dict(
            id="shared", reports=["T", "T2"], verdict="advice", evidence=pin, reason="not blocking"
        )
        unique = dict(
            id="single", reports=["T3"], verdict="false_positive", evidence=pin, reason="other case"
        )
        self.append(
            results
            + [
                panel(reports=["T", "T2", "T3"], refs="C C2 C3", findings=[common, unique]),
                review(),
                decide(refs="U1 R A B"),
                stamp(),
            ]
        )
        got = self.done()["pipeline"]["panels"]["B"]
        self.assertEqual(
            (got["common"], got["single"], got["observed_families"]), (["shared"], ["single"], 2)
        )

    def test_21_goals_with_unassigned_and_registered_sources(self):
        spec = boot()
        for number in range(1, 21):
            g = dict(spec["goals"][0], id="G" + str(number), parent="G")
            spec["goals"].append(g)
            spec["sources"][0]["goals"].append(g["id"])
        for num, kind in enumerate(
            (
                "side",
                "side",
                "independent",
                "independent",
                "independent",
                "independent",
                "comment",
                "comment",
                "comment",
                "comment",
                "insight",
            )
        ):
            i = "S" + str(num)
            spec["sources"].append(dict(spec["sources"][0], id=i, channel=kind, goals=["G"]))
            spec["direction"]["effects"][i] = "keep requirement " + i
        fn = self.save("scope.json", spec)
        self.index = self.root / "index"
        self.instance("prepare", fn, self.first, tool=lead)
        self.instance("index", fn, self.index, tool=lead)
        self.current = self.instance("start", self.book, self.first, "--observed", self.index)
        self.assertEqual(len(self.done(1)["pipeline"]["next"]), 21)
        self.assertEqual(self.current["goals"][0]["next"], "inspect")
        self.assertFalse(self.current["pipeline"]["tasks"])
        obs = json.loads(self.index.read_bytes())
        obs["sources"].pop(4)
        self.save(self.index, obs)
        self.done(2)

    def test_existing_unmanaged_record_unchanged_by_check(self):
        book = self.instance("init", self.book, self.save("base", [boot_goal()]))
        self.assertNotIn("pipeline", book)
        self.instance("check", self.book, "--managed", code=2)
        self.assertEqual(self.instance("check", self.book), book)


def boot_goal():
    return dict(
        kind="goal",
        id="G",
        by="owner",
        origin="source",
        text="initial goal",
        criterion="verify",
        scope=["G"],
        next="do",
        needs=["run"],
    )


if __name__ == "__main__":
    unittest.main(verbosity=2)
