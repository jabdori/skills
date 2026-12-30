"""Run with python3 -IB evals/test_study.py. Only temporary synthetic data is used."""
import contextlib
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


def record(eid, kind, goal="G", by="lead", refs=(), file=None, **kwargs):
    data = dict(id=eid, kind=kind, by=by, text="결정 근거 " + eid, refs=list(refs), **kwargs)
    if kind != "goal":
        data["goal"] = goal
    if file:
        data["files"] = [dict(path=file, part="본문 전체")]
    return data


def goal(gid="G", needs=("run", "review"), parent=None, refs=()):
    row = record(gid, "goal", criterion="이용자가 인수를 마친다", origin="원 요청의 첫 문장",
                 needs=list(needs), next="비교", refs=refs)
    if parent:
        row["parent"] = parent
    else:
        row["scope"] = [gid]
    return row


def decision(eid, *refs, gid="G", state="met"):
    return record(eid, "decision", gid, refs=refs, state=state, owner="lead", next="후속 확인")


def stage(eid, kind, target="v", gid="G", result="pass", refs=(), file=None, by=None):
    return record(eid, kind, gid, by or ("peer" if kind == "review" else "lead"), refs,
                  file or ("assessment" if kind == "review" else "observed"),
                  target=target, result=result)


def first():
    return [goal(), record("p", "plan"), record("v", "candidate", file="candidate"),
            stage("r", "run"), stage("a", "review", refs=["r"])]


class StudyTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.book = self.root / "study"
        self.batch = self.root / "batch.json"
        for k in ("observed", "assessment", "candidate", "other", "record", "review2"):
            (self.root / k).write_text("example " + k, encoding="utf-8")
        self.head = None

    def cli(self, verb, *args, code=0, path=None):
        out, err = io.StringIO(), io.StringIO()
        old = os.umask(0o077)
        try:
            with patch.object(sys, "argv", ["study.py", verb, str(path or self.book), *map(str, args)]):
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    status = study.main()
        finally:
            os.umask(old)
        self.assertEqual(status, code, (verb, err.getvalue(), out.getvalue()[:200]))
        if code == 2:
            self.assertFalse(out.getvalue())
            self.assertTrue(err.getvalue())
            return err.getvalue()
        return json.loads(out.getvalue())

    def recorded_end(self,*args):
        status=self.cli("check",*args,code=1)
        self.assertEqual(status["acceptance_blocked"],["legacy:unmanaged"])
        self.assertEqual(status["unresolved"],[])
        for goal in status["goals"]:
            if goal["state"]=="withdrawn":
                self.assertIn("--require-active-complete",args)
            else:
                self.assertEqual(goal["state"],"met")
                self.assertFalse(goal["gaps"])
                self.assertTrue(set(goal["needs"])<=set(goal["stages"]))
        return status

    def save(self, rows, code=0, head=None):
        self.batch.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf8")
        op = ["init", self.batch] if self.head is None else [
            "append", self.batch, "--expect", self.head if head is None else head]
        reply = self.cli(*op, code=code)
        if code == 0:
            self.head = reply["head"]
        return reply

    def test_empty_expectation_must_not_accept_writes(self):
        self.save(first())
        self.save([record("new", "note")], 2, "")
        self.assertEqual(self.cli("check")["head"], self.head)

    def test_review_cannot_cite_the_candidate_as_its_only_proof(self):
        self.save(first()[:-1])
        self.save([stage("a", "review", refs=["r"], file="candidate"),
                   decision("d", "r", "a")], 2)

    def test_later_trial_cannot_keep_an_earlier_review(self):
        self.save(first())
        self.save([stage("r2", "run", file="record")])
        self.save([decision("d", "a", "r2")], 2)
        self.save([stage("a2", "review", refs=["r2"], file="review2"), decision("d", "a2", "r2")])

    def test_child_revision_needs_a_fresh_parent_check(self):
        self.save(first() + [decision("d", "r", "a")])
        self.save([goal("C", ["run"], "G", ["d"]), record("cp", "plan", "C"),
                   record("cv", "candidate", "C", file="other"),
                   stage("cr", "run", "cv", "C"), decision("cd", "cr", gid="C")])
        self.save([decision("bad", "cd", "r", "a")], 2)
        self.save([stage("new", "run", refs=["cd"], file="record"),
                   stage("review", "review", refs=["new"], file="review2"),
                   decision("good", "cd", "new", "review")])

    def test_optional_skip_must_be_visible_but_not_a_failure(self):
        self.save(first() + [stage("sk", "use", result="skip", file="record"),
                             decision("d", "r", "a", "sk")])
        self.recorded_end( "--require-complete")

    def test_repair_a_crash_after_batch_commit(self):
        self.save(first())
        previous = self.head
        prior_view = (self.book / study.VIEW).read_bytes()
        with patch.object(study.os, "replace", side_effect=OSError("view unavailable")):
            self.save([decision("d", "r", "a")], 2)
        self.cli("check", code=2)
        now = self.cli("check", "--history-only")
        self.assertNotEqual(now["head"], previous)
        self.cli("rebuild-view", "--expect", previous, code=2)
        self.cli("rebuild-view", "--expect", now["head"], "--save-old", self.root / "prior.md")
        self.assertEqual((self.root / "prior.md").read_bytes(), prior_view)
        self.recorded_end( "--expect", now["head"], "--require-complete")

    def test_release_requires_same_candidate_approval_and_actual_use(self):
        rows = first()
        rows[0]["needs"] += ["apply", "verify", "use"]
        self.save(rows)
        self.save([decision("early", "a", "r")], 2)
        live = [stage("install", "apply"), stage("confirm", "verify"), stage("field", "use")]
        self.save(live + [decision("ok", "a", "r", "install", "confirm", "field")])
        self.recorded_end( "--require-complete")
        self.save([stage("again", "apply", file="record")])
        self.save([decision("old", "a", "r", "again", "confirm", "field")], 2)

    def test_scope_missing_goal_and_duplicate(self):
        self.save([dict(goal(), scope=["G", "M"])], 2)
        self.save([dict(goal(), scope=["G", "M"]), goal("M", ["run"], "G", ["G"])])
        self.save([record("older", "note"), record("older", "note")], 2)
        check = self.cli("check", "--require-complete", code=1)
        self.assertEqual(check["unresolved"], ["G", "M"])
        self.assertEqual(check["events"], 2)

    def test_pause_controls_children_and_resume_needs_receipt(self):
        self.save([dict(goal(), scope=["G", "C"]), goal("C", ["run"], "G", ["G"]),
                   record("stop", "pause", owner="lead", origin="direct", next="await scope")])
        self.assertEqual(self.cli("check")["goals"][1]["state"], "paused")
        self.save([record("x", "resume", origin="message")], 2)
        self.save([record("work", "candidate", "C", file="candidate")], 2)
        self.save([record("mail", "note", "C", file="record")])
        self.save([record("back", "resume", origin="new instruction", refs=["stop"])])
        self.save([record("work", "candidate", "C", file="candidate")])
        self.assertEqual(self.cli("check")["goals"][1]["target"], "work")

    def test_no_self_review_and_no_stale_target(self):
        self.save(first()[:-1])
        self.save([stage("a", "review", by="ＬＥＡＤ", refs=["r"])], 2)
        self.save([stage("b", "review")], 2)
        self.save([record("new", "candidate", file="other")])
        self.save([stage("a", "review", refs=["r"])], 2)
        self.save([stage("t", "run", target="new")], 2)

    def test_correction_revokes_old_approval_and_reopens(self):
        self.save(first()+[decision("done", "r", "a")])
        old = self.head
        self.save([record("fix", "correction", origin="second round", refs=["done"])])
        current = self.cli("check", "--require-complete", code=1)
        self.assertIsNone(current["goals"][0]["target"])
        self.save([decision("stale", "fix", "r", "a")], 2)
        self.cli("check", "--since", old, "--goal", "G", code=2)
        self.save([record("v2", "plan"), decision("wait", "fix", "v2", state="blocked")])
        self.cli("check", "--since", old, "--goal", "G")
        self.cli("check", "--since", self.head, "--goal", "G", code=2)
        self.cli("check", "--require-complete", code=1)

    def test_gap_disagreement_and_unknown_outcome(self):
        self.save(first()+[record("miss", "gap", owner="owner", next="check"),
                           record("u", "objection"),stage("lost", "apply", result="unknown")])
        self.save([decision("bad", "a", "r", "lost")], 2)
        self.save([record("resolve", "resolve", refs=["miss", "u"], file="record")])
        self.assertEqual(self.cli("check")["goals"][0]["gaps"], ["lost"])
        self.save([record("resolve2", "resolve", refs=["lost"], file="record"),
                   stage("lookup", "apply", refs=["lost"], file="other"),
                   decision("settle", "r", "a", "lookup", "resolve2")])
        self.recorded_end( "--require-complete")

    def test_failures_and_rejection_before_choice(self):
        self.save(first()[:-1]+[stage("bad", "review", refs=["r"], result="fail")])
        self.save([decision("no", "bad", "r")], 2)
        self.save([record("n", "candidate", file="record"),
                   stage("better", "run", target="n", file="other"),
                   stage("peer", "review", target="n", refs=["better"], file="review2"),
                   decision("accept", "better", "peer")])
        v = self.recorded_end( "--require-complete")
        self.assertEqual(v["counts"]["review"], 2)
        self.assertIn("bad", (self.book / study.VIEW).read_text(encoding="utf8"))

    def test_immutable_archives_and_dedup_keep_every_reference(self):
        self.save([goal(), record("first", "note", file="observed")])
        anchor = self.head
        self.save([record("second", "note", file="observed")])
        self.cli("check", "--expect", anchor, code=2)
        (self.root / "observed").write_text("changed", encoding="utf-8")
        result = self.save([record("third", "note", file="observed")])
        self.assertEqual((result["events"], result["artifacts"]), (4, 2))
        rendered = (self.book / study.VIEW).read_text(encoding="utf-8")
        self.assertEqual(rendered.count("[observed]"), 3)
        hidden = next((self.book / "history/00000001").glob("[0-9a-f]"*64))
        hidden.write_bytes(b"edited")
        self.cli("check", code=2)
        self.cli("backup", self.root / "refuse", "--expect", self.head, code=2)
        self.assertFalse((self.root / "refuse").exists())

    def test_bad_references_and_missing_files(self):
        self.save([goal()])
        for row in [record("G", "note"), record("z", "note", refs=["later"]),
                    record("z", "note", goal="missing"), record("z", "note", file="../other"),
                    record("z", "note", file="none"), record("z", "candidate"),
                    record("z", "note", files=[dict(path="other", part="all", sha256="0"*64)])]:
            self.save([row], 2)
        self.assertEqual(self.cli("check")["events"], 1)

    def test_symlinks_and_duplicate_json_keys_blocked(self):
        self.batch.write_bytes(b'[{"id":"one","id":"two"}]')
        self.assertIn("duplicate", self.cli("init", self.batch, code=2))
        self.save([goal()])
        try:
            (self.root / "sym").symlink_to(self.root / "observed")
        except OSError:
            self.skipTest("symlinks unavailable")
        self.save([record("step", "note", file="sym")], 2)
        p = self.book / "history/00000001/batch.json"
        moved = self.root / "outside"
        p.rename(moved)
        p.symlink_to(moved)
        self.cli("check", code=2)

    def test_restore_to_empty_location_without_original(self):
        self.save(first() + [decision("wait", "a", "r", state="open")])
        backup = self.root / "backup"
        replica = self.root / "restored"
        self.cli("backup", backup, "--expect", self.head)
        self.cli("backup", backup, "--expect", self.head, code=2)
        self.cli("backup", self.book / "unsafe", "--expect", self.head, code=2)
        shutil.rmtree(self.book)
        for f in self.root.iterdir():
            if f.is_file():
                f.unlink()
        self.cli("restore", replica, "--expect", "1"*64, path=backup, code=2)
        self.cli("restore", replica, "--expect", self.head, path=backup)
        self.assertEqual(self.cli("check", path=replica), self.cli("check", path=backup))
        self.cli("restore", replica, "--expect", self.head, path=backup, code=2)
        self.book = replica
        self.save([decision("done", "r", "a", "wait")])
        self.recorded_end( "--require-complete")
        self.assertEqual(self.cli("check", path=backup)["unresolved"], ["G"])

    def test_deleted_tail_and_edited_view(self):
        self.save(first())
        prior = (self.book / study.VIEW).read_bytes()
        self.save([decision("done", "a", "r")])
        (self.book / study.VIEW).write_bytes(prior)
        self.cli("check", code=2)
        self.cli("rebuild-view", "--expect", self.head, code=2)
        self.cli("check", "--history-only", "--require-complete", code=2)
        shutil.rmtree(self.book / "history/00000002")
        self.cli("check", "--expect", self.head, code=2)

    def test_racing_writers_publish_one_update(self):
        self.save([goal()])
        def start(name):
            inp = self.root / (name + ".json")
            inp.write_text(json.dumps([record(name, "note")]), encoding="utf8")
            return subprocess.Popen([sys.executable, "-IB", str(SKILL / "scripts/study.py"),
                                     "append", str(self.book), str(inp), "--expect", self.head],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        a, b = start("one"), start("two")
        res = [p.communicate(timeout=12) for p in (a,b)]
        self.assertEqual(sorted([a.returncode,b.returncode]), [0,2], res)
        self.assertEqual(self.cli("check")["events"], 2)


    def test_preserve_empty_output_but_not_as_pass(self):
        (self.root / "empty").touch()
        self.save(first()[:3]+[record("emptyfile", "note", file="empty")])
        self.save([stage("trial", "run", file="empty")], 2)
        self.assertEqual(self.cli("check")["artifacts"], 2)

    def test_scope_and_plan_are_required_to_close(self):
        g = goal()
        del g["scope"]
        self.save([g], 2)
        self.save([first()[0]]+first()[2:])
        self.save([decision("bad", "r", "a")], 2)

    def test_intervening_instruction_and_unsupported_status(self):
        self.save([goal(), record("fix", "instruction", origin="direct")])
        self.save([record("hint", "note")])
        self.save([decision("open", "hint", state="open")], 2)
        self.save([decision("close", "hint", "fix", state="complete")], 2)
        self.save([decision("hold", "hint", "fix", state="blocked")])
        self.cli("check", "--require-complete", code=1)

    def test_replacing_independent_outcome_without_new_evidence_is_rejected(self):
        self.save(first())
        self.save([stage("later", "run", file="other")])
        self.save([stage("again", "review", refs=["later"])], 2)

    def test_unknown_and_late_output_cannot_complete_a_paused_work_item(self):
        self.save(first()+[record("stop", "pause", owner="lead", origin="owner", next="resume")])
        self.save([record("message", "note", file="record", refs=["a"])])
        self.save([decision("yes", "a", "r", "stop", "message")], 2)
        self.cli("check", "--require-complete", code=1)
        self.assertEqual(self.cli("check")["goals"][0]["state"], "paused")

    def test_longer_study_keeps_original_material_and_every_attempt(self):
        total = 1500
        items = [record("n"+str(i),"note",file="record",refs=["G"]) for i in range(total)]
        summary = self.save([goal()]+items)
        self.assertEqual(summary["events"], 1+total)
        self.assertEqual(summary["artifacts"], 1)
        self.assertEqual(summary, self.cli("check"))
        self.assertEqual((self.book/study.VIEW).read_text(encoding="utf-8").count("[record]"),total)


    def test_admin_handoff_does_not_cancel_intact_decision(self):
        self.save([dict(goal(needs=["run"]), scope=["G","C"]),
                   goal("C", ["run"], "G", ["G"]), record("P", "plan", "C"),
                   record("V", "candidate", "C", file="candidate"), stage("R", "run", "V", "C"),
                   decision("DC", "R", gid="C"), record("pl", "plan"),
                   record("v", "candidate", file="other"), stage("r", "run", refs=["DC"]),
                   decision("D", "r", "DC")])
        before = self.recorded_end( "--require-complete")
        self.save([record("out", "handoff", "C", refs=["DC"])])
        after = self.recorded_end("--require-complete")
        self.assertEqual(before["goals"], after["goals"])
        self.assertEqual(before["events"] + 1, after["events"])
        self.save([record("new", "correction", "C", origin="new instruction")])
        self.assertEqual(self.cli("check", "--require-complete", code=1)["unresolved"], ["G","C"])

    def test_unknown_cannot_resolve_itself_or_pass_as_new(self):
        self.save(first()+[stage("lost", "apply", result="unknown", file="other")])
        self.save([record("resolve", "resolve", refs=["lost"], file="other")], 2)
        self.save([record("resolve", "resolve", refs=["lost"], file="record")])
        self.save([stage("fake", "apply", refs=["lost"], file="other")], 2)

    def test_failed_trial_cannot_be_relabelled_on_new_candidate(self):
        self.save(first()[:3]+[stage("bad", "run", result="fail"),
                               record("v2", "candidate", file="record", refs=["bad"])])
        self.save([stage("pretend", "run", target="v2")], 2)
        self.save([stage("newrun", "run", target="v2", file="other")])

    def test_different_actor_but_same_run_evidence_is_not_review(self):
        self.save(first()[:-1])
        self.save([stage("self", "review", refs=["r"], file="observed")], 2)


    def test_open_parent_must_cite_child_decision(self):
        self.save([dict(goal(), scope=["G","C"]),goal("C", ["run"],"G",["G"]),
                   decision("child", "C", gid="C", state="open"), record("info", "note")])
        self.save([decision("d", "info", state="open")], 2)
        self.save([decision("d", "info", "child", state="open")])

    def test_explicitly_waived_child_is_not_a_pass(self):
        self.save([dict(goal(needs=["run"]), scope=["G", "C"]),
                   goal("C",["run"],"G",["G"]),record("plan","plan")])
        self.save([decision("no", "C", gid="C", state="withdrawn")], 2)
        self.save([record("stop","withdraw","C",origin="owner request",file="record"),
                   decision("withdrawn","stop",gid="C",state="withdrawn"),
                   record("target","candidate",file="candidate"),
                   stage("parent","run","target",refs=["withdrawn"]),
                   decision("finish","parent","withdrawn")])
        v = self.cli("check","--require-complete", code=1)
        self.assertEqual(v["withdrawn"], ["C"])
        self.assertEqual(v["unresolved"], [])
        self.recorded_end("--require-active-complete")
        self.save([record("reopen","plan","C")],2)
        self.save([record("new","instruction","C",origin="owner",refs=["withdrawn"])])
        self.cli("check","--require-active-complete",code=1)

    def test_withdrawal_without_original_evidence_is_not_a_waiver(self):
        self.save([dict(goal(), scope=["G", "C"]),goal("C",["run"],"G",["G"]),
                   record("no","withdraw","C",origin="unsupported")])
        self.save([decision("pretend","no",gid="C",state="withdrawn")],2)

    def test_parent_cannot_drop_open_subgoal(self):
        self.save([dict(goal(), scope=["G","C"]),goal("C",["run"],"G",["G"])])
        self.save([record("w","withdraw",origin="source",file="record"),
                   decision("cancel", "w",state="withdrawn")],2)


    def test_withdrawal_stops_immediately_before_formal_disposition(self):
        self.save([dict(goal(),scope=["G","C"]),goal("C",["run"],"G",["G"]),
                   record("W","withdraw","C",origin="owner",file="record")])
        self.save([record("go","plan","C")], 2)
        self.save([record("change","instruction","C",origin="other task")], 2)
        self.save([goal("X",["run"],"C",["W"])], 2)
        self.save([record("note","note","C",refs=["W"])])
        self.save([decision("no","W","note",gid="C",state="blocked")])
        self.save([record("go","plan","C")], 2)
        self.save([decision("done","W","no",gid="C",state="withdrawn")])
        self.save([record("resume","instruction","C",origin="owner",refs=["done"]),
                   record("go","plan","C",refs=["resume"])])

    def test_parent_withdrawal_cannot_start_child_work(self):
        self.save([dict(goal(),scope=["G","C"]),goal("C",["run"],"G",["G"]),
                   record("W","withdraw",origin="owner",file="record")])
        self.save([record("go","plan","C")],2)
        self.save([record("re","instruction","C",origin="wrong target",refs=["W"])],2)
        self.save([record("re","instruction",origin="received",refs=["W"])])
        self.save([record("go","plan","C")])


    def test_prior_review_and_new_run_together_do_not_make_a_fresh_review(self):
        self.save(first()[:-1]+[stage("a1","review",refs=["r"],result="fail"),
                                  stage("r2","run",file="record")])
        reusing = stage("a2","review",refs=["r2"])
        reusing["files"].append(dict(path="record",part="this run"))
        self.save([reusing, decision("d", "r2", "a2")], 2)
        reusing["files"].append(dict(path="review2",part="fresh independent review"))
        self.save([reusing, decision("d", "r2", "a2")])
        self.recorded_end( "--require-complete")


if __name__ == "__main__":
    unittest.main(verbosity=2)
