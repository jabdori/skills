"""Behavioral controls for the current standard. All participants and hosts here are fixtures."""
from pathlib import Path
from copy import deepcopy
import io
import json
import os
import shutil
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_flow as f
from test_flow import (
    Workspace,
    boot,
    draft,
    record,
    op,
    task,
    launch,
    signal,
    collect,
    cost,
    signed_signal,
    core,
    signed_run,
    review,
    panel,
    decide,
    stamp,
    consent,
    grant,
    intent,
    broad_panel,
)
from test_flow import study, lead, experiment, product, orca_probe, dispatch, standards, overlap


def lookup(a="L", status="reported", resource="exited", n=1, time="11:10"):
    return op(
        "State" + str(n),
        "snapshot",
        host="desktop",
        run="lab",
        generation=n,
        observed="2026-01-02T" + time + ":00Z",
        complete=True,
        rows=[dict(remote="host-" + a, state=status, resource=resource)],
    )


def reviewed(t, prefix="A", goal="G", source="U1", prereq=()):
    # Separate reviewers. All IDs are specific to this edition.
    proof = prefix + "-assessment"
    sign = "peer-" + prefix
    current = prefix + "-candidate"
    plan = prefix + "-plan"
    pin = "subject-" + prefix
    t.save(pin, "edition " + prefix)
    t.save(proof, "reviewed " + prefix)
    t.save("run-" + prefix, "distinct verification " + prefix)
    t.save("usage-" + prefix, "charge " + prefix)
    t.save("signed-" + prefix, "signed " + prefix)
    ident = {k: k + prefix for k in ("T", "L", "S", "C", "M", "B", "Q", "V", "D")}
    s = signed_signal(
        owner=sign,
        subject=(t.root / pin).read_bytes(),
        run=None,
        name=ident["S"],
        attempt=ident["L"],
    )
    s["data"]["assessment"]["target"] = current
    s["files"][0]["path"] = proof
    ch = cost(ident["M"], ident["L"], n=0)
    ch["files"][0]["path"] = "usage-" + prefix
    board = panel(ident["B"], [ident["T"]], ident["C"])
    board["data"]["target"] = current
    proof_refs = " ".join([current, ident["B"], ident["S"], ident["C"]])
    values = [
        record(plan, "plan", refs=" ".join([source] + list(prereq))),
        record(current, "candidate", by="writer", refs=plan, files=pin),
        task(ident["T"], owner=sign, target=current),
        launch(ident["L"], ident["T"], reserve=0),
        s,
        collect(ident["C"], ident["L"], ident["S"]),
        ch,
        board,
        record(
            ident["Q"],
            "review",
            by=sign,
            refs=proof_refs,
            files="signed-" + prefix,
            target=current,
            result="pass",
        ),
        record(
            ident["V"], "verify", refs=current, files="run-" + prefix, target=current, result="pass"
        ),
        decide(ident["D"], " ".join([source, ident["V"], ident["B"], ident["Q"]] + list(prereq))),
    ]
    for row in values:
        row["goal"] = goal
    return values


class Completion(Workspace):
    def test_floor_applies_even_when_author_chose_zero(self):
        spec = boot(controls=["product"], needs=["apply", "use", "verify"])
        events, index = lead.proposal(self.save("project.json", spec))
        contract = index["contracts"]["G"]
        self.assertEqual((2, 2), (contract["reviews"], contract["families"]))
        self.assertEqual(set(contract["controls"]), {"product", "audit", "critic", "overlap"})
        self.assertIn("review", index["goals"][0]["needs"])
        for mode in ("review", "audit", "critic", "overlap", "product", "version"):
            edit = deepcopy(events)
            rule = next(e["data"] for e in edit if e["kind"] == "contract")
            if mode == "review":
                rule.update(reviews=0, families=0)
            elif mode == "version":
                next(e["data"] for e in edit if e["kind"] == "charter").pop("standard")
            else:
                rule["controls"].remove(mode)
            # Even the submitter supplying a correspondingly lowered inventory cannot weaken the floor.
            fake = deepcopy(index)
            fake["contracts"]["G"] = rule
            self.instance(
                "start",
                self.book,
                self.save("changed", edit),
                "--observed",
                self.save("forged", fake),
                code=2,
            )
            self.assertFalse(self.book.exists())

    def test_no_default_self_acceptance(self):
        self.open_book()
        self.append(core())
        self.append([decide(refs="U1 R")], 2)
        self.append(
            [
                record(
                    "self",
                    "review",
                    by="lead",
                    target="V",
                    refs="R V",
                    files="verified",
                    result="pass",
                )
            ],
            2,
        )
        self.done(1)

    def test_plain_review_does_not_certify_implementation(self):
        self.open_book()
        self.append(signed_run())
        self.append(
            [
                record(
                    "deploy",
                    "apply",
                    by="lead",
                    target="V",
                    refs="V A B",
                    files="verified",
                    result="pass",
                )
            ],
            2,
        )
        self.append([decide(), stamp()])
        self.done()

    def test_no_completion_without_distinct_restored_bytes(self):
        self.open_book()
        self.append(signed_run() + [decide(), stamp()])
        args = (
            "check",
            self.book,
            "--expect",
            self.current["head"],
            "--observed",
            self.index,
            "--require-complete",
        )
        self.assertIn(
            "recovery:independent-copy-required", self.instance(*args, code=1)["acceptance_blocked"]
        )
        self.instance(*args, "--restored", self.book, code=2)
        destination = self.copy_for_check()
        self.instance(*args, "--restored", destination)
        view = destination / "RESEARCH.md"
        view.unlink()
        os.link(self.book / "RESEARCH.md", view)
        self.instance(*args, "--restored", destination, code=2)

    def test_decision_actor_may_not_be_the_author(self):
        self.open_book()
        r = signed_run()
        r[1]["by"] = "ＬＥＡＤ"
        self.append(r, 2)
        self.append([*core(), task(owner="Ａuthor"), launch(), signed_signal(owner="Ａuthor")])
        self.append([collect()], 2)

    def test_unresolved_findings_survive_handoff(self):
        self.open_book()
        self.append(
            [
                record(
                    "MissingUserReceipt",
                    "gap",
                    owner="operator",
                    next="retrieve actual response",
                    files="proof",
                )
            ]
        )
        self.assertIn("MissingUserReceipt", self.instance("brief", self.book))
        self.assertTrue(any("MissingUserReceipt" in r for r in self.current["pipeline"]["checks"]))

    def test_dependent_decision_reopens_only_downstream(self):
        spec = boot(needs=["verify"])
        goals = ["G", "StepA", "StepB", "StepC", "Other"]
        for gid, prereqs in zip(goals[1:], [[], ["StepA"], ["StepB"], []]):
            spec["goals"].append(dict(spec["goals"][0], id=gid, parent="G", after=prereqs))
        spec["sources"][0]["goals"] = goals
        events, inv = lead.proposal(self.save("project.json", spec))
        self.index = self.save("inventory", inv)
        self.current = self.instance(
            "start", self.book, self.save("initial", events), "--observed", self.index
        )
        self.append([record("premature", "plan", g="StepB")], 2)
        for subject, prereqs in zip(goals[1:], [[], ["DStepA"], ["DStepB"], []]):
            self.append(reviewed(self, subject, subject, prereq=prereqs))
        top = reviewed(self, "Root")
        top[-1]["refs"] += ["DStepA", "DStepB", "DStepC", "DOther"]
        self.append(top)
        self.append(reviewed(self, "newA", "StepA"))
        self.assertEqual(self.current["unresolved"], ["G", "StepB", "StepC"])
        body = {g["id"]: g for g in self.current["goals"]}
        self.assertIsNone(body["StepB"]["target"])
        self.assertIsNone(body["StepC"]["plan"])
        self.assertEqual(body["Other"]["decision"], "DOther")
        detail = self.instance("impact", self.book, "DnewA")
        self.assertIn("StepB", detail["affected_goals"])
        self.assertIn("StepC", detail["affected_goals"])
        self.append([record("badPlan", "plan", "StepB", refs="DStepA")], 2)
        self.append([record("goodPlan", "plan", "StepB", refs="DnewA")])


class Independent(Workspace):
    def test_wrong_role_cannot_sign_a_formal_review(self):
        self.open_book()
        self.append(
            core()
            + [
                task(role="critic"),
                launch(),
                signed_signal(role="critic"),
                collect(),
                cost(),
                panel(),
            ]
        )
        self.append([review()], 2)
        self.done(1)

    def test_report_is_tied_to_role_actor_and_edition(self):
        self.open_book()
        self.append(core() + [task(), launch()])
        for msg in (
            signed_signal(owner="someone"),
            signed_signal(subject=b"previous"),
            signed_signal(role="auditor"),
            signed_signal(run=None),
            signal(),
        ):
            self.append([msg, collect()], 2)
        self.append([signed_signal(), collect(), cost(), panel()])
        entry = review()
        entry["refs"].remove("B")
        self.append([entry], 2)
        self.append([review(), decide(), stamp()])
        self.done()

    def test_approved_work_cannot_drop_a_collected_objection(self):
        self.open_book()
        msg = signed_signal(findings=["F"])
        self.append(core() + [task(), launch(), msg, collect(), cost()])
        self.append([panel()], 2)
        finding = dict(
            id="F",
            reports=["T"],
            verdict="confirmed",
            evidence=study.sha(b"new verified"),
            reason="reproduced",
        )
        self.append([panel(findings=[finding])])
        self.append(
            [
                panel(
                    "fixed",
                    refs="B C",
                    findings=[dict(finding, verdict="fixed", evidence=study.sha(b"new third"))],
                    proof="third",
                )
            ],
            2,
        )
        self.append([review(), decide()], 2)
        self.assertIn("finding:F", self.instance("brief", self.book))

    def test_different_primary_file_cannot_mask_reused_actor_or_review(self):
        self.open_book()
        self.append(signed_run())
        other = signed_signal(owner="other", name="S2", attempt="L2", model="two")
        other["files"] = [dict(path="second", part="prior"), dict(path="third", part="added")]
        self.append([task("T2", owner="other"), launch("L2", "T2", model="two"), other])
        self.append([collect("C2", "L2", "S2")], 2)
        self.done(1)

    def test_screen_cannot_be_skipped(self):
        self.open_book(controls=["screen"])
        self.append(
            core()
            + [
                task(),
                launch(),
                signed_signal(controls=["screen"]),
                collect(),
                cost(),
                panel(),
                review(),
            ]
        )
        self.append([decide()], 2)


class Safety(Workspace):
    def test_resolution_cannot_rewind_newer_resource_evidence(self):
        self.open_book()
        later = op(
            "Resource", "cleanup", "L", attempt="L", time="2026-01-02T11:20:00Z", state="released"
        )
        self.append(
            core()
            + [
                task(),
                launch(),
                signed_signal(),
                signal("opposite", phase="failed", resource="active", minute=32),
                lookup(),
                later,
            ]
        )

        def resolve(k):
            return op(
                "X",
                "resolve_signal",
                "L S opposite " + k,
                files="verified",
                attempt="L",
                conflict="opposite",
                snapshot=k,
            )

        self.append([resolve("State1")], 2)
        self.assertIn("conflict:L", self.current["pipeline"]["checks"])
        self.append([lookup(n=2, time="11:30"), resolve("State2")])
        self.assertNotIn("conflict:L", self.current["pipeline"]["checks"])

    def test_newer_conflict_is_held_until_explicitly_reconciled(self):
        self.open_book()
        self.append(core() + [task(), launch(), signed_signal()])
        self.append([signal("earlier", phase="running", resource="active", minute=17)])
        self.assertEqual(self.current["pipeline"]["late"], ["earlier"])
        self.append([signal("opposite", phase="failed", resource="active", minute=32)])
        self.assertIn("conflict:L", self.current["pipeline"]["checks"])
        self.append([collect()], 2)
        self.append(
            [
                op(
                    "confirm",
                    "resolve_signal",
                    "L S opposite",
                    attempt="L",
                    conflict="opposite",
                    snapshot="State1",
                )
            ],
            2,
        )
        self.append(
            [
                lookup(),
                op(
                    "confirm",
                    "resolve_signal",
                    "L S opposite State1",
                    files="verified",
                    attempt="L",
                    conflict="opposite",
                    snapshot="State1",
                ),
            ]
        )
        self.assertNotIn("conflict:L", self.current["pipeline"]["checks"])
        self.append(
            [collect()], 2
        )  # Old edition was reopened, request a new independent assessment.
        self.append([collect(verdict="rejected"), cost()])
        self.done(1)

    def test_no_second_reservation_from_contradictory_failure(self):
        self.open_book()
        self.append(
            core() + [task(), launch(), signal(phase="failed"), collect(verdict="retry"), cost()]
        )
        self.append([signal("live", phase="running", minute=42, resource="active")])
        self.append([launch("later", retry="L")], 2)
        self.assertIn("conflict:L", self.current["pipeline"]["checks"])

    def test_authority_and_explicit_no_issue(self):
        self.open_book()
        self.append(core() + [task(), launch()])
        self.append(
            [record("stop", "pause", owner="lead", next="confirm", origin="owner", files="request")]
        )
        self.append(
            [record("bad", "resume", by="stranger", origin="other", refs="stop", files="verified")],
            2,
        )
        self.append([op("cancel", "cancel", "T L", files="verified", task="T", unissued="L")])
        self.assertEqual(self.current["pipeline"]["tasks"]["T"], "cancelled")
        self.assertEqual(self.current["pipeline"]["costs"]["calls"]["reserved"], 0)
        self.assertEqual(self.current["pipeline"]["costs"]["calls"]["measured"], 0)

    def test_cannot_release_an_attempted_action_as_unissued(self):
        self.open_book()
        self.append(core() + [task(), launch(), signal(phase="unknown", resource="unknown")])
        self.append([op("cancel", "cancel", "T L", files="verified", task="T", unissued="L")], 2)
        self.append(
            [record("X", "withdraw", by="critic", files="proof", origin="recommendation")], 2
        )

    def test_budget_does_not_wait_for_final_check(self):
        self.open_book()
        self.append(signed_run() + [consent(), grant()])
        self.append([op("extra", "charge", reference=None, items=dict(calls=9))])
        self.append([intent()], 2)
        self.append([decide()], 2)
        self.done(1)

    def test_mismatch_blocks_action_and_acceptance_but_receipts_still_arrive(self):
        self.open_book()
        self.append(
            signed_run() + [consent(), grant(), lookup(status="running", resource="active")]
        )
        self.append([intent()], 2)
        self.append([decide()], 2)
        self.append([lookup(n=2, time="11:15"), intent()])
        self.append([op("Revoked", "revoke", "Grant", grant="Grant")])
        self.append(
            [op("ok", "receipt", "Go", files="second", intent="Go", key="once", status="confirmed")]
        )
        self.append([cost("ch", "Go"), decide(), stamp()])
        self.done()

    def test_duplicate_effect_with_supplementary_file(self):
        self.open_book()
        self.append(
            signed_run()
            + [
                consent(),
                grant(),
                intent(),
                op(
                    "ok",
                    "receipt",
                    "Go",
                    files="second",
                    intent="Go",
                    key="once",
                    status="confirmed",
                ),
                cost("ch", "Go"),
            ]
        )
        next_version = reviewed(self, "New")
        next_version[1]["files"] = [
            dict(path="subject", part="primary"),
            dict(path="third", part="comment"),
        ]
        next_version[4]["data"]["assessment"]["edition"] = study.sha(b"new subject")
        next_version[4]["data"]["assessment"]["run"] = "RunAgain"
        next_version[8]["refs"].append("RunAgain")
        next_version[9]["refs"].append("RunAgain")
        next_version.insert(
            2,
            record(
                "RunAgain",
                "run",
                refs="New-candidate",
                target="New-candidate",
                files="cost-credit",
                result="pass",
            ),
        )
        self.append(
            next_version[:-1]
            + [
                consent("Auth2", target="New-candidate", requires=["QNew", "VNew", "RunAgain"]),
                op(
                    "G2",
                    "grant",
                    "Auth2",
                    authorization="Auth2",
                    target="New-candidate",
                    action="send",
                    destination="sandbox",
                    expires="2099-10-01T00:00:00Z",
                    requires=["QNew", "VNew", "RunAgain"],
                ),
            ]
        )
        again = intent("Again", "G2", "different")
        again["data"]["target"] = "New-candidate"
        again["refs"] = ["G2", "BNew"]
        self.append([again], 2)


class Host(Workspace):
    def test_nested_page_metadata_and_utc_worker_status(self):
        raw = f.Runtime.transcript(self)
        first, last = raw["pages"]
        for page in (first, last):
            b = page["body"]
            b["scope"] = dict(run="demo", source="run")
            c = b.pop("nextCursor", None)
            b["page"] = dict(nextCursor=c, total=2, hasMore=bool(c))
            for w in b["workers"]:
                w["workerState"] = w.pop("state")
                w["projection"] = dict(liveness=dict(verdict=w.pop("liveness", "exited")))
        expected = orca_probe.normalize(raw, "orca", 1)
        self.assertEqual(expected["rows"][0]["resource"], "active")
        self.assertEqual(expected["rows"][1]["resource"], "exited")
        for key in ["missing", "run", "count", "more", "truncated", "scope"]:
            trial = deepcopy(raw)
            if key == "missing":
                trial["pages"].pop()
            elif key == "run":
                trial["tasks"]["tasks"][0]["run_id"] = "other"
            elif key == "count":
                trial["pages"][0]["body"]["page"]["total"] = 3
            elif key == "more":
                trial["pages"][1]["body"]["page"]["hasMore"] = True
            elif key == "truncated":
                trial["tasks"]["truncated"] = True
            else:
                trial["pages"][0]["body"]["scope"]["run"] = "other"
            with self.assertRaises(ValueError):
                orca_probe.normalize(trial, "orca", 1)

    def test_false_orca_summary_does_not_override_host(self):
        self.open_book()
        t = f.Runtime.transcript(self)
        self.save("raw", t)
        d = orca_probe.normalize(t, "orca", 1)
        d["tasks"]["t2"] = "completed"
        self.append([op("wrong", "snapshot", files="raw", **d)], 2)
        self.assertNotIn("wrong", self.current["pipeline"]["checks"])

    def test_dispatch_normalizes_full_task_list_and_never_reissues_a_retry(self):
        t = f.Issue.prepare(self)
        fake = lambda cmd, **kw: f.subprocess.CompletedProcess(
            cmd,
            0,
            f.data(
                dict(
                    ok=True,
                    result=(
                        dict(runId="lab")
                        if cmd[2] == "run-current"
                        else dict(
                            tasks=[dict(id="elsewhere", task_title="different", run_id="lab")]
                        )
                    ),
                )
            ),
        )
        with patch.object(dispatch.subprocess, "run", side_effect=fake):
            self.assertTrue(dispatch.invoke(t)["preflight"])
        self.append(
            [signal(phase="failed"), collect(verdict="retry"), cost(), launch("L2", retry="L")]
        )
        t.expect = self.current["head"]
        t.attempt = "L2"
        self.save("permit", dict(self.permit, attempt="L2", head=t.expect))
        with patch.object(dispatch.subprocess, "run") as external:
            with self.assertRaisesRegex(ValueError, "initial attempt"):
                dispatch.invoke(t)
            external.assert_not_called()

    def test_empty_receipt_is_not_a_confirmed_dispatch(self):
        args = f.Issue.prepare(self)
        args.send = True
        self.sent = 0
        self.timeout = False

        def empty(cmd, **opts):
            r = f.Issue.fake(self, cmd, **opts)
            if cmd[2] == "worker-start":
                r.stdout = f.data(dict(ok=True, result={}))
            return r

        with patch.object(dispatch.subprocess, "run", side_effect=empty):
            with self.assertRaises(ValueError):
                dispatch.invoke(args)
        self.assertEqual(self.sent, 1)
        self.assertEqual(study.load(self.book).flow.team.attempts["L"]["state"], "submitting")


class LateChanges(Workspace):
    def test_received_counterargument_invalidates_the_entire_previous_decision(self):
        self.open_book()
        self.append(signed_run() + [consent(), grant(), decide(), stamp()])
        self.done()
        response = signed_signal(
            role="critic", owner="critic", findings=["new"], name="S2", attempt="L2"
        )
        self.append([task("T2", role="critic", owner="critic"), launch("L2", "T2"), response])
        self.append([collect("C2", "L2", "S2", "rejected")], 2)
        self.append([collect("C2", "L2", "S2"), cost("M2", "L2")])
        self.assertNotIn("review", self.current["goals"][0]["stages"])
        self.append([decide("D2", "D T2 R B A")], 2)
        self.append([intent()], 2)
        self.append([panel("B2", ["T", "T2"], "C C2")], 2)
        self.assertIn("G", self.done(1)["unresolved"])

    def test_latest_report_confirmed_failed_can_be_resolved_but_not_signed(self):
        self.open_book()
        self.append(
            core()
            + [
                task(),
                launch(),
                signed_signal(),
                signal("newer", phase="failed", resource="exited", minute=32),
            ]
        )
        entry = op(
            "X",
            "resolve_signal",
            "L S newer State1",
            files="verified",
            attempt="L",
            conflict="newer",
            snapshot="State1",
        )
        self.append([lookup(status="failed"), entry])
        self.assertNotIn("conflict:L", self.current["pipeline"]["checks"])
        self.assertEqual(self.current["pipeline"]["tasks"]["T"], "failed")
        self.append([collect(s="newer")], 2)
        self.append([collect(s="newer", verdict="rejected"), cost()])

    def test_new_activity_on_a_prior_attempt_is_never_ignored(self):
        self.open_book()
        self.append(
            core()
            + [
                task(),
                launch(),
                signal(phase="failed"),
                collect(verdict="retry"),
                cost(),
                launch("L2", retry="L"),
            ]
        )
        self.append([signal("updated", phase="failed", resource="active", minute=25)])
        self.assertIn("conflict:L", self.current["pipeline"]["checks"])
        self.assertEqual(self.current["pipeline"]["tasks"]["T"], "reserved")

    def test_false_no_issue_receipt_can_be_corrected(self):
        self.open_book()
        self.append(
            core()
            + [
                task(),
                launch(),
                op("nosend", "cancel", "T L", files="second", task="T", unissued="L"),
            ]
        )
        self.append([signal("later", phase="failed", resource="exited", minute=31)])
        self.assertIn("conflict:L", self.current["pipeline"]["checks"])
        self.append(
            [
                lookup(status="failed"),
                op(
                    "settle",
                    "resolve_signal",
                    "L nosend later State1",
                    files="verified",
                    attempt="L",
                    conflict="later",
                    snapshot="State1",
                ),
                collect(s="later", verdict="rejected"),
                cost(),
            ]
        )
        self.assertNotIn("conflict:L", self.current["pipeline"]["checks"])
        self.assertEqual(self.current["pipeline"]["costs"]["calls"]["measured"], 2)

    def test_prior_task_cannot_validate_a_new_edition(self):
        self.open_book()
        self.append(signed_run())
        self.append(
            [
                record("V2", "candidate", refs="P", files="third", by="writer"),
                record("r2", "run", refs="V2", files="cost-credit", target="V2", result="pass"),
                task("T2", target="V2", deps=["T"]),
            ]
        )
        reason = self.append([launch("L2", "T2")], 2)
        self.assertIn("prerequisite", reason)

    def test_different_host_in_independent_goal_can_proceed(self):
        spec = boot()
        item = dict(spec["goals"][0], id="Sibling", parent="G")
        spec["goals"].append(item)
        spec["sources"][0]["goals"].append(item["id"])
        rows, observed = lead.proposal(self.save("setup", spec))
        self.index = self.save("index", observed)
        self.current = self.instance(
            "start", self.book, self.save("events", rows), "--observed", self.index
        )
        self.append(
            core()
            + [
                task(),
                launch(),
                signed_signal(),
                signal("change", phase="failed", resource="active", minute=36),
            ]
        )
        independent = op(
            "independent",
            "task",
            g="Sibling",
            role="operator",
            target=None,
            deps=[],
            owner="second",
            done="control",
        )
        go = launch("SiblingL", "independent")
        go["goal"] = "Sibling"
        self.append([independent])
        self.append([go], 2)
        go["data"].update(host="other", run="independent", reserve={"calls": 1})
        self.append([go])

    def test_no_wrong_retry_if_second_preflight_is_incomplete(self):
        args = f.Issue.prepare(self)
        args.send = True
        self.sent = 0
        self.timeout = False
        seen = []

        def bad(cmd, **opts):
            r = f.Issue.fake(self, cmd, **opts)
            if cmd[2] == "task-list":
                seen.append(1)
                if len(seen) == 2:
                    r.stdout = f.data(dict(ok=True, result=dict(tasks=[], page=dict(total=1))))
            return r

        with patch.object(dispatch.subprocess, "run", side_effect=bad):
            with self.assertRaisesRegex(ValueError, "missing tasks"):
                dispatch.invoke(args)
        self.assertEqual(self.sent, 0)
        b = study.load(self.book)
        self.assertEqual(b.flow.team.tasks["T"]["state"], "cancelled")
        self.assertEqual(b.flow.team.balance()["calls"]["reserved"], 0)


class Trials(Workspace):
    prepare = f.Comparison.prepare
    grade = f.Comparison.grade

    def start_trial(self, costs):
        self.prepare()
        plan = json.loads(self.planfile.read_bytes())
        plan["cost_unit"] = "micros"
        self.save(self.planfile, plan)
        self.lock = self.root / "frozen2"
        self.seal = self.instance("freeze", self.planfile, self.lock, tool=experiment)["seal"]
        for row, c in zip(self.rows, costs):
            row.update(seal=self.seal, cost=c)
        result = self.grade()
        self.save("grades", result)
        spec = boot(controls=["experiment"])
        spec["limits"] = {"micros": 100}
        start, check = lead.proposal(self.save("proj", spec))
        self.index = self.save("check", check)
        self.current = self.instance(
            "start", self.book, self.save("steps", start), "--observed", self.index
        )
        self.append(
            [
                record(
                    "P",
                    "plan",
                    files="plan.json cases.jsonl grader.py frozen2 subject second request",
                ),
                record("V", "candidate", refs="P", by="creator", files="subject second"),
            ]
        )
        return record(
            "R", "run", refs="V", files="grades observed.jsonl", target="V", result="pass"
        )

    def test_failed_data_is_expensed_and_not_reintroduced(self):
        r = self.start_trial([100, 2, 3, 28])
        self.append([dict(r, result="fail")])
        self.assertEqual(self.current["pipeline"]["costs"]["micros"]["measured"], 133)
        self.assertIn("budget:micros", self.current["pipeline"]["checks"])
        self.assertIn("earlier attempt", self.repacked(r))
        self.assertEqual(self.current["pipeline"]["costs"]["micros"]["available"], -33)

    def repacked(self, r):
        raw = self.observed.read_bytes()
        self.observed.write_bytes(raw + b"\n\n")
        newgrade = self.instance(
            "evaluate",
            self.lock,
            self.observed,
            "--checker",
            self.root / "grader.py",
            "--seal",
            self.seal,
            tool=experiment,
        )
        self.save("grades", newgrade)
        return self.append([dict(r, id="R2")], 2)

    def test_partial_charges_require_a_separate_receipt(self):
        r = self.start_trial([0, None, 2, 0])
        self.append([r])
        acct = self.current["pipeline"]["costs"]["micros"]
        self.assertEqual((acct["missing"], acct["available"], acct["measured"]), (1, None, 2))
        self.append(
            [
                op(
                    "recon",
                    "reconcile",
                    "R",
                    files="observed.jsonl",
                    charge="R",
                    items=dict(micros=8),
                )
            ],
            2,
        )
        self.append(
            [op("recon", "reconcile", "R", files="verified", charge="R", items=dict(micros=8))]
        )
        self.assertEqual(self.current["pipeline"]["costs"]["micros"]["available"], 92)

    def test_correction_invalidates_partial_comparison_before_evidence_replay(self):
        receipt = self.start_trial([0, 1, 2, 3])
        self.append([record("Update", "correction", origin="owner", files="observation")])
        receipt["result"] = "partial"
        reason = self.append([receipt], code=2)
        self.assertIn("plan", reason)
        self.assertNotIn("R", study.load(self.book).events)

    def test_comparison_cannot_authorize_untested_work(self):
        r = self.start_trial([0, 1, 2, 3])
        self.append([r])
        b = study.load(self.book)
        opts = dict(goal="G", refs=["R"])
        with self.assertRaises(ValueError):
            standards.adoption(b, opts)
        with self.assertRaises(ValueError):
            standards.adoption(
                b, dict(opts, conclusion=dict(outcome="adopt", variant="C", reason="different"))
            )
        standards.adoption(
            b, dict(opts, conclusion=dict(outcome="adopt", variant="B", reason="control"))
        )
        self.assertEqual(b.flow.trials["R"]["adopted"], study.sha(b"new second"))
        standards.adoption(
            b,
            dict(
                opts, conclusion=dict(outcome="inconclusive", variant=None, reason="cost uncertain")
            ),
        )
        self.assertIsNone(b.flow.trials["R"]["adopted"])

    def test_posthoc_regrade_preserves_both_methods_and_does_not_repeat(self):
        r = self.start_trial([1, 2, 3, 4])
        old = self.root / "grades"
        before = old.read_bytes()
        new = self.root / "edited"
        new.mkdir()
        for fpath in ("plan.json", "cases.jsonl", "grader.py", "subject", "second", "request"):
            shutil.copy(self.root / fpath, new / fpath)
        grader = new / "grader.py"
        grader.write_text(
            grader.read_text().replace('correct=x["payload"]["v"]', 'correct=not x["payload"]["v"]')
        )
        seal = experiment.freeze(new / "plan.json")
        lock = new / "lock"
        lock.write_bytes(seal)
        args = [
            "regrade",
            lock,
            self.observed,
            "--checker",
            grader,
            "--seal",
            study.sha(seal),
            "--original-lock",
            self.lock,
            "--prior-result",
            old,
            "--prior-seal",
            study.sha(before),
        ]
        out = self.instance(*args, tool=experiment)
        self.assertEqual(out["before"]["paired"]["B"].get("gain"), 1)
        self.assertEqual(out["after"]["paired"]["B"].get("loss"), 1)
        self.assertEqual(out["additional_attempts"], 0)
        self.assertEqual(old.read_bytes(), before)
        self.save(new / "subject", "changed")
        self.instance(*args, code=2, tool=experiment)
        self.append([r])
        self.save("post", out)
        self.append([dict(r, id="claimed", files=[dict(path="post", part="not fresh")])], 2)


class Delivery(Workspace):
    capture = f.Deliver.capture
    phase = f.Deliver.phase

    def setup_product(self):
        self.capture()
        self.open_book(controls=["product"], needs=["apply", "verify", "use"])
        self.append(
            [
                record("P", "plan"),
                record("V", "candidate", by="author", refs="P", files="files.json subject"),
            ]
            + broad_panel(self, self.mf.read_bytes(), ["product"])
        )

    def test_no_use_before_verifying_the_installation(self):
        self.setup_product()
        a = self.phase("apply", ["installed"])
        v = self.phase("verify", ["normal", "counter"])
        use = self.phase("use", ["restart", "fresh", "handoff"])
        use["refs"].remove("stage-verify")
        self.append([a])
        self.assertIn("earlier passing verify", self.append([use], 2))
        before = study.load(self.book)
        self.append([v])
        b = study.load(self.book)
        b.used_proofs = before.used_proofs
        a = b.events["stage-verify"]
        b.flow.contracts["G"]["after"] = ["Experiment"]
        b.goals["Experiment"] = dict(latest=dict(run="R"))
        b.flow.trials["R"] = dict(adopted=study.sha(b"incorrect choice"))
        with self.assertRaisesRegex(ValueError, "adopted prerequisite"):
            product.evidence(b, a)
        b.flow.trials["R"]["adopted"] = study.sha((self.root / "subject").read_bytes())
        product.evidence(b, a)

    def test_overlap_uses_the_registered_corpus_and_field(self):
        self.setup_product()
        self.append(
            [self.phase("apply", ["installed"]), self.phase("verify", ["normal", "counter"])]
        )
        use = self.phase("use", ["restart", "fresh", "handoff"])
        prior = self.save("d1", [dict(id="old", x=2)])
        other = self.save("d2", [dict(id="other", x=3)])
        sample = self.save("d3", [dict(id="fresh", x=2)])
        b = study.load(self.book)
        b.flow.trials["R"] = dict(
            cases=study.sha(prior.read_bytes()), field="x", sample="x", goal="G"
        )

        def check(history, sample_name):
            report = overlap.run([("x", history.read_bytes())], (sample_name, sample.read_bytes()))
            self.save("outcome", " \n " + json.dumps(report))
            obs = json.loads((self.root / "obs-use").read_bytes())
            next(c for c in obs["cases"] if c["kind"] == "fresh")["input_sha256"] = report["cells"][
                0
            ]["input"]
            self.save("obs-use", obs)
            cert = product.certify(self.mf, self.key, self.root, self.root / "obs-use", "use")
            self.save("check-use", cert)
            use["files"] = [
                dict(path=v, part="whole")
                for v in ["check-use", "obs-use", "log-use", history.name, "d3", "outcome"]
            ]
            for v in use["files"]:
                path = self.root / v["path"]
                v["sha256"] = study.sha(path.read_bytes())
                b.attachments[v["sha256"]] = path
            return overlap.evidence(b, use)

        with self.assertRaisesRegex(ValueError, "carry the prior"):
            check(other, "x")
        with self.assertRaisesRegex(ValueError, "fixed input field"):
            check(prior, "id")
        self.save("d3", [dict(id="fresh", x=3)])
        check(prior, "x")


class Upgrade(Workspace):
    def old_snapshot(self):
        """Write a byte-accurate pre-standard batch without invoking current admission."""
        start, inventory = lead.proposal(self.save("initial", boot()))
        inventory.pop("standard")
        inventory["goals"][0]["needs"] = ["run"]
        inventory["contracts"]["G"].update(reviews=0)
        start[0]["needs"] = ["run"]
        for r in start:
            if r["kind"] == "charter":
                r["data"].pop("standard")
            if r["kind"] == "contract":
                r["data"]["reviews"] = 0
        stage = core()
        stage[1]["by"] = "lead"
        start += stage + [decide(refs="U1 R"), stamp()]
        block = dict(
            format=study.FORMAT,
            sequence=1,
            previous=study.ZERO,
            recorded="2020-01-02T00:00:00Z",
            events=start,
        )
        path = self.book / "history/00000001"
        path.mkdir(parents=True)
        for e in start:
            for entry in e.get("files", []):
                raw = (self.root / entry["path"]).read_bytes()
                entry["sha256"] = study.sha(raw)
                (path / entry["sha256"]).write_bytes(raw)
        stored = study.encode(block)
        (path / "batch.json").write_bytes(stored)
        self.index = self.save("original", inventory)
        self.initial = study.sha(stored)
        self.current = self.instance("rebuild-view", self.book, "--expect", self.initial)
        return stored

    def test_archived_self_pass_does_not_authorize_continuation(self):
        stored = self.old_snapshot()
        old = self.done(1)
        self.assertIn("legacy:review-required", old["acceptance_blocked"])
        self.assertEqual(old["unresolved"], [])
        self.append([record("new", "plan")], 2)
        batch = self.root / "upgrade"
        index = self.root / "current"
        args = [
            "upgrade",
            self.book,
            batch,
            index,
            "--observed",
            self.index,
            "--expect",
            self.initial,
        ]
        self.instance(
            *args, "--tighten", self.save("changed", {"G": {"approval": "self"}}), tool=lead, code=2
        )
        self.assertFalse(index.exists())
        self.instance(*args, tool=lead)
        self.instance(
            "append", self.book, batch, "--observed", self.index, "--expect", self.initial, code=2
        )
        self.current = self.instance(
            "append", self.book, batch, "--observed", index, "--expect", self.initial
        )
        self.index = index
        self.assertEqual(self.current["unresolved"], ["G"])
        self.assertIsNone(self.current["goals"][0]["target"])
        self.assertFalse(self.current["goals"][0]["stages"])
        self.assertEqual(self.current["pipeline"]["requirements"]["G"]["roles"], {"reviewer": 1})
        self.assertEqual((self.book / "history/00000001/batch.json").read_bytes(), stored)
        self.assertIn("review-required:G", self.done(1)["pipeline"]["checks"])
        key = json.loads(batch.read_bytes())[0]["id"]
        self.save("next", draft(3))
        stages = reviewed(self, "again")
        stages.insert(
            -1,
            record(
                "more",
                "run",
                refs="again-candidate",
                target="again-candidate",
                files="cost-credit",
                result="pass",
            ),
        )
        self.append(stages, 2)
        self.append([record("P2", "plan", refs=key)])
        self.assertNotIn("met", [r["state"] for r in self.current["goals"]])

    def test_an_unmanaged_end_is_never_current_acceptance(self):
        legacy = boot(needs=["run"])
        raw = lead.proposal(self.save("initial", legacy))[0][0]
        raw["needs"] = ["run"]
        self.current = self.instance("init", self.book, self.save("history", [raw]))
        for flag in ("--require-complete", "--require-active-complete"):
            self.assertIn(
                "legacy:unmanaged",
                self.instance("check", self.book, flag, code=1)["acceptance_blocked"],
            )

    def test_formal_goal_observation_cannot_be_omitted(self):
        spec = dict(boot(), session="U1")
        events, index = lead.proposal(self.save("scope.json", spec))
        self.index = self.save("index", index)
        self.current = self.instance(
            "start", self.book, self.save("events", events), "--observed", self.index
        )
        self.append(signed_run() + [decide(), stamp()])
        self.done(2)
        with patch.object(
            sys,
            "stdin",
            io.StringIO(json.dumps(dict(goal=dict(status="complete", objective="new request")))),
        ):
            v = self.instance(
                "check",
                self.book,
                "--observed",
                self.index,
                "--expect",
                self.current["head"],
                "--observed-goal",
                "U1",
                "--restored",
                self.copy_for_check(),
                "--require-complete",
            )
        self.assertEqual(v["observed_goal"]["status"], "complete")

    def test_real_people_do_not_count_as_observed_model_families(self):
        spec = boot()
        spec["models"] = []
        spec["limits"] = {}
        events, index = lead.proposal(self.save("scope.json", spec))
        self.index = self.save("index", index)
        self.current = self.instance(
            "start", self.book, self.save("events", events), "--observed", self.index
        )
        rows = signed_run() + [decide(), stamp()]
        for e in rows:
            if e["kind"] == "launch":
                e["data"].update(host="human", model="human", family="human", reserve={})
            if e["kind"] == "signal":
                e["data"].update(model="human", family="human", source="human")
            if e["kind"] == "charge":
                e["data"]["items"] = {"calls": 0}
        self.append(rows)
        self.assertEqual(self.done()["pipeline"]["panels"]["B"]["observed_families"], 0)

    def test_later_observation_must_not_make_a_new_budget_unlimited(self):
        self.open_book()
        self.append([record("grant-change", "instruction", origin="decision", files="request")])
        ch = op("Budget", "budget", "grant-change", authorization="grant-change", limits={})
        self.assertIn("ceiling", self.append([ch], 2))

    def test_upgrade_policy_may_only_add_obligations(self):
        self.old_snapshot()
        previous = self.current["head"]
        args = [
            "upgrade",
            self.book,
            self.root / "upgrade",
            self.root / "inventory",
            "--observed",
            self.index,
            "--expect",
            previous,
        ]
        self.instance(
            *args,
            "--tighten",
            self.save("controls", {"G": {"controls": ["screen", "audit"]}}),
            tool=lead,
        )
        inv = json.loads((self.root / "inventory").read_bytes())
        self.assertEqual(set(inv["contracts"]["G"]["controls"]), {"screen", "audit"})
        self.assertIn("review", inv["goals"][0]["needs"])
        self.assertEqual(self.instance("check", self.book)["head"], previous)


class ObjectionHistory(Workspace):
    def new_review(self, run="R2", target="V", payload=b"new subject"):
        report = signed_signal(owner="different", name="S2", attempt="L2", run=run, subject=payload)
        report["data"]["assessment"]["target"] = target
        return [
            task("T2", owner="different", target=target),
            launch("L2", "T2"),
            report,
            collect("C2", "L2", "S2"),
            cost("M2", "L2"),
        ]

    def pending(self):
        self.open_book()
        self.append(
            core() + [task(), launch(), signed_signal(findings=["Fault"]), collect(), cost()]
        )
        self.assertIn("awaiting-judgment:G:Fault:C", self.instance("brief", self.book))

    def board_for(self, verdict, target="V"):
        item = dict(
            id="Fault",
            verdict=verdict,
            reports=["T2"],
            evidence=study.sha(b"new verified"),
            reason="independent repeat with the original control",
        )
        e = panel("B2", ["T2"], "C2 S C", findings=[item])
        e["data"]["target"] = target
        return e

    def test_another_report_is_not_a_fresh_observation(self):
        self.pending()
        self.append(
            [record("R2", "run", target="V", refs="V", result="pass", files="cost-credit")]
            + self.new_review()
        )
        for old in ["third", "subject", "proof", "second"]:
            item = self.board_for("false_positive")
            item["data"]["findings"][0]["evidence"] = study.sha((self.root / old).read_bytes())
            item["files"][0]["path"] = old
            with self.subTest(file=old):
                self.assertIn("separate observations", self.append([item], 2))
        self.append([self.board_for("false_positive")])

    def test_confirmed_issue_requires_more_than_a_review_receipt(self):
        self.pending()
        finding = dict(
            id="Fault",
            verdict="confirmed",
            reports=["T"],
            reason="contradiction",
            evidence=study.sha(b"new verified"),
        )
        self.append([panel(findings=[finding])])
        for old in ["second", "proof", "subject", "third"]:
            item = panel(
                "Resolve",
                refs="B C",
                proof=old,
                findings=[
                    dict(
                        finding,
                        verdict="false_positive",
                        evidence=study.sha((self.root / old).read_bytes()),
                    )
                ],
            )
            if old == "third":
                self.append([item])
            else:
                with self.subTest(file=old):
                    self.assertIn("separate observations", self.append([item], 2))

    def test_pending_acceptance_and_empty_inbox_are_distinct(self):
        self.open_book()
        self.append(signed_run())
        brief = self.instance("brief", self.book)
        self.assertNotIn("확인된 미결 없음", brief)
        self.assertNotIn("남은 일 없음", brief)
        self.done(1)
        self.append([decide(), stamp()])
        self.done()
        self.assertIn("남은 일 없음", self.instance("brief", self.book))

    def test_unjudged_objection_survives_new_execution(self):
        self.pending()
        self.append(
            [record("R2", "run", target="V", refs="V", result="pass", files="cost-credit")]
            + self.new_review()
        )
        self.assertIn("objection", self.append([panel("B2", ["T2"], "C2")], 2))
        self.assertIn("different edition", self.append([self.board_for("fixed")], 2))
        self.append(
            [
                self.board_for("false_positive"),
                record(
                    "A2",
                    "review",
                    by="different",
                    refs="S2 C2 R2 V B2",
                    files="review",
                    target="V",
                    result="pass",
                ),
                decide(refs="U1 R2 A2 B2"),
                stamp(),
            ]
        )
        self.done()

    def test_unjudged_report_moves_with_changed_edition(self):
        self.pending()
        self.save("revision", "new edition")
        self.append(
            [
                record("NewPlan", "plan", refs="R"),
                record("V2", "candidate", by="writer", refs="NewPlan", files="revision"),
                record("R2", "run", target="V2", refs="V2", files="cost-credit", result="pass"),
            ]
            + self.new_review(target="V2", payload=b"new edition")
        )
        self.assertIn("awaiting-judgment:G:Fault:C", self.instance("brief", self.book))
        b = self.board_for("fixed", "V2")
        b["refs"].remove("S")
        self.append([b], 2)
        self.append(
            [
                self.board_for("fixed", "V2"),
                record(
                    "A2",
                    "review",
                    by="different",
                    target="V2",
                    refs="V2 R2 S2 C2 B2",
                    files="review",
                    result="pass",
                ),
                decide(refs="U1 R2 A2 B2"),
                stamp(),
            ]
        )
        self.done()

    def test_quarantine_invalid_signer_without_losing_the_finding(self):
        self.open_book()
        msg = signed_signal(owner="unassigned", findings=["Fault"])
        self.append(core() + [task(), launch(), msg])
        self.assertIn("signer", self.append([collect()], 2))
        bad = collect(verdict="rejected")
        self.append([bad], 2)
        bad["data"]["exclusion"] = "signer mismatch, report is not a vote"
        self.append([bad, cost()] + self.new_review(run="R"))
        self.assertIn("awaiting-judgment:G:Fault:C", self.instance("brief", self.book))
        self.append([panel("B2", ["T2"], "C2")], 2)
        self.append(
            [
                self.board_for("false_positive"),
                record(
                    "A2",
                    "review",
                    by="different",
                    target="V",
                    refs="V R S2 C2 B2",
                    files="review",
                    result="pass",
                ),
                decide(refs="U1 R A2 B2"),
                stamp(),
            ]
        )
        self.done()

    def test_conflicting_host_identity_on_preflight_stops_before_start(self):
        args = f.Issue.prepare(self)
        args.send = True

        def ambiguous(cmd, **opts):
            self.assertEqual(cmd[2], "run-current")
            return f.subprocess.CompletedProcess(
                cmd, 0, f.data(dict(ok=True, result=dict(runId="lab", run_id="other")))
            )

        with patch.object(dispatch.subprocess, "run", side_effect=ambiguous):
            with self.assertRaisesRegex(ValueError, "wrong run"):
                dispatch.invoke(args)

    def test_after_dispatch_uncertainty_cannot_be_written_away(self):
        args = f.Issue.prepare(self)
        args.send = True
        self.sent = 0
        self.timeout = True
        with patch.object(
            dispatch.subprocess, "run", side_effect=lambda *x, **y: f.Issue.fake(self, *x, **y)
        ):
            with self.assertRaises(f.subprocess.TimeoutExpired):
                dispatch.invoke(args)
        self.current = self.instance("check", self.book)
        self.save("claim", dict(head=self.current["head"], attempt="L", invoked=False))
        cancel = op(
            "Cancel",
            "cancel",
            "T L submit.L",
            files="claim",
            task="T",
            unissued="L",
            submission="submit.L",
        )
        self.assertIn("preflight", self.append([cancel], 2))
        self.assertEqual(self.current["pipeline"]["tasks"]["T"], "submitting")
        self.assertEqual(self.sent, 1)
