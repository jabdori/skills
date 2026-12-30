"""Cross-domain interruptions, current evidence and bounded work. All input is synthetic."""
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_flow import (
    Workspace,
    boot,
    cost,
    core,
    decide,
    draft,
    lead,
    op,
    record,
    study,
    task,
    launch,
    signal,
    signed_run,
    signed_signal,
    collect,
    panel,
    review,
    stamp,
)
from test_principles import reviewed


class TeamCase(Workspace):
    def prepare(self, spec):
        events, inv = lead.proposal(self.save("project.json", spec))
        self.index = self.save("catalog", inv)
        self.current = self.instance(
            "start", self.book, self.save("init", events), "--observed", self.index
        )
        self.initial = self.current["head"]

    def branch(self, wait=False):
        spec = boot(needs=["verify"])
        spec["goals"] += [
            dict(
                spec["goals"][0], id="Map", parent="G", owner="planner", next="check zoning history"
            ),
            dict(
                spec["goals"][0],
                id="Invite",
                parent="G",
                owner="organizer",
                next="verify the reading copy",
                after=["Map"] if wait else [],
            ),
        ]
        spec["sources"][0]["goals"] = ["G", "Map", "Invite"]
        self.prepare(spec)

    def plan(self, *pairs, code=0):
        return self.instance(
            "next",
            self.book,
            "--expect",
            self.current["head"],
            "--observed",
            self.index,
            *pairs,
            code=code,
        )

    def check_return(self, prior, code=1):
        return self.plan("--focus", "Invite", "--since", prior, code=code)["continuity"]

    def update(self, label="Revisit", **effects):
        refs = list(dict.fromkeys([g["last"] for g in self.current["goals"]] + list(effects)))
        self.save(label, draft(label))
        self.append(
            [
                op(
                    label,
                    "direction",
                    " ".join(refs),
                    files=label,
                    goals=["G", "Map", "Invite"],
                    effects=effects,
                    next="return to the primary decision",
                )
            ]
        )

    def track(self, goal="G", v=None):
        return next(
            r for r in (v or self.current["pipeline"]["continuity"])["tracks"] if r["goal"] == goal
        )


class FollowThrough(TeamCase):
    def test_addition_does_not_replace_existing_work(self):
        self.branch()
        self.append(
            [
                record(
                    "missing",
                    "gap",
                    g="Map",
                    files="proof",
                    owner="editor",
                    next="resolve the date",
                )
            ]
        )
        old = self.current["head"]
        self.append([record("layout", "note", g="Invite", files="request")])
        x = self.check_return(old)
        self.assertEqual(x["return_to"], ["Map"])
        self.assertEqual(self.track("Map", x)["owner"], "editor")
        self.assertEqual(self.track("Map", x)["step"], "recheck")
        self.assertEqual(self.current["pipeline"]["next"][0]["goal"], "Map")
        self.assertIn("update-direction", x["issues"])
        self.update()
        self.assertEqual(self.check_return(old)["issues"], ["return-to-open-work"])
        self.append([record("corrected", "resolve", g="Map", refs="missing", files="verified")])
        self.assertEqual(self.check_return(old)["issues"], ["update-direction"])
        self.update("Now")
        done = self.check_return(old, 0)
        self.assertEqual(self.track("Map", done)["evidence"], ["corrected"])
        self.assertEqual(done["return_to"], [])
        self.assertEqual(self.done(1)["unresolved"], ["G", "Map", "Invite"])

    def test_inventory_and_actual_intervening_instructions(self):
        self.branch()
        update = record("More", "instruction", g="Invite", origin="owner", files="observation")
        self.append([update])
        pending = self.current["pipeline"]["continuity"]["direction"]
        self.assertEqual(pending["unaddressed_sources"], ["More"])
        self.assertEqual(pending["events"], {"Invite": ["More"]})
        self.assertIn("input receipts differ", self.plan("--focus", "Invite", code=2))
        inv = json.loads(self.index.read_bytes())
        inv["sources"].append(
            dict(
                id="More",
                goals=["Invite"],
                channel="followup",
                origin="owner",
                supersedes=[],
                parts=["whole file"],
                files=[study.sha(b"new observation")],
            )
        )
        self.save(self.index, inv)
        self.update(More="change only the second deliverable")
        self.assertEqual(self.check_return(self.initial)["return_to"], ["Map"])

    def test_paused_leaf_keeps_control_and_other_work(self):
        self.branch()
        self.append(
            [
                record(
                    "Hold",
                    "pause",
                    g="Map",
                    origin="owner",
                    files="proof",
                    owner="editor",
                    next="wait for sign-off",
                )
            ]
        )
        x = self.current["pipeline"]["continuity"]
        self.assertEqual(self.track("Map")["step"], "stop")
        self.assertEqual(x["other_actions"], ["Invite"])
        self.assertNotIn("Map", [r["goal"] for r in x["resources"]["unreserved"]])

    def test_global_stop_never_looks_like_free_work(self):
        self.branch()
        self.append(
            [record("Hold", "pause", origin="owner", files="request", owner="editor", next="wait")]
        )
        view = self.current["pipeline"]["continuity"]
        self.assertEqual(view["other_actions"], [])
        self.assertTrue(all(r["step"] == "stop" for r in view["tracks"]))
        self.assertEqual(view["resources"]["unreserved"], [])

    def test_dependencies_still_bind_the_new_request(self):
        self.branch(True)
        view = self.plan("--focus", "Invite")["continuity"]
        self.assertEqual(self.track("Invite", view)["step"], "dependency")
        self.assertEqual(self.track("Invite", view)["dependencies"], ["Map"])
        self.assertEqual(view["other_actions"], ["Map"])
        self.assertEqual(view["return_to"], ["Map"])

    def test_no_pretend_progress_from_a_plan_and_a_new_draft(self):
        self.branch()
        self.append(
            [
                record("Plan", "plan", g="Map"),
                record("Copy", "candidate", g="Map", refs="Plan", files="second"),
            ]
        )
        self.update()
        self.assertEqual(self.check_return(self.initial)["issues"], ["return-to-open-work"])

    def test_preserve_failure_and_focus_after_recovery(self):
        self.branch()
        self.append(
            [
                record("Plan", "plan", g="Map"),
                record("Copy", "candidate", g="Map", refs="Plan", files="second"),
                record(
                    "Test",
                    "verify",
                    g="Map",
                    refs="Copy",
                    target="Copy",
                    files="proof",
                    result="fail",
                ),
            ]
        )
        self.update()
        view = self.check_return(self.initial, 0)
        self.assertEqual(self.track("Map", view)["evidence"], ["Test"])
        restored = self.copy_for_check()
        check = self.instance(
            "next",
            restored,
            "--focus",
            "Invite",
            "--since",
            self.initial,
            "--expect",
            view["head"],
            "--observed",
            self.index,
        )
        self.assertEqual(view, check["continuity"])
        self.assertEqual(self.instance("brief", self.book), self.instance("brief", restored))
        self.done(1)

    def test_invalid_pivot_never_looks_like_an_empty_list(self):
        self.branch()
        self.plan("--focus", "Missing", code=2)
        self.plan("--since", "0" * 64, "--focus", "Map", code=2)
        self.plan("--since", self.initial, "--focus", "Map", code=2)
        self.instance("next", self.book, "--focus", "Invite", code=2)
        self.instance(
            "next",
            self.book,
            "--expect",
            "a" * 64,
            "--observed",
            self.index,
            "--focus",
            "Map",
            code=2,
        )

    def test_same_head_and_no_writes_on_edition_comparison(self):
        self.open_book()
        self.append(signed_run())

        def checked(v, code):
            return self.plan("--edition", "G", self.root / v, code=code)["continuity"]

        self.assertTrue(checked("subject", 0)["editions"]["G"]["match"])
        different = checked("third", 1)
        self.assertEqual(different["issues"], ["changed-edition:G"])
        self.assertEqual(self.track(v=different)["step"], "edition")
        self.assertEqual(self.track(v=different)["coverage"]["remaining"], {"reviewer": 1})
        self.assertEqual(self.current, self.instance("check", self.book))
        self.append([decide(), stamp()])
        self.done()
        self.assertEqual(self.track(v=checked("third", 1))["step"], "edition")
        self.assertEqual(self.done()["head"], self.current["head"])

    def test_moved_primary_file_cannot_be_an_implicit_read(self):
        self.open_book()
        self.append(core())
        self.plan("--edition", "G", self.root / "no-such-path", code=2)
        self.plan(
            "--edition", "G", self.root / "subject", "--edition", "G", self.root / "second", code=2
        )
        self.plan("--edition", "absent", self.root / "subject", code=2)

    def test_followup_does_not_reset_a_valid_sibling(self):
        self.branch()
        self.append(reviewed(self, "Earlier", "Map"))
        old = self.current["head"]
        self.append([record("Layout", "note", g="Invite")])
        self.update()
        self.assertEqual(self.check_return(old, 0)["return_to"], [])
        self.assertEqual(self.current["goals"][1]["decision"], "DEarlier")

    def test_queue_is_not_an_execution_and_a_late_reply_is_not_new_work(self):
        self.open_book()
        self.append(core() + [task()])
        self.assertEqual(self.track()["step"], "assign")
        self.assertEqual(self.track()["coverage"]["remaining"], {"reviewer": 1})
        self.append([launch(reserve=1), signal(phase="running", resource="active")])
        self.assertEqual(self.track()["step"], "wait")
        self.assertEqual(self.track()["assigned"][0]["owner"], "peer")
        self.append([signal("old", minute=17)])
        self.assertEqual(self.track()["step"], "wait")
        self.append([signed_signal(name="Reply", minute=29, findings=["F"])])
        self.assertEqual(self.track()["step"], "collect")
        self.append([collect(s="Reply"), cost(n=1)])
        self.assertEqual(self.track()["step"], "adjudicate")
        self.assertIn("C", self.current["pipeline"]["continuity"]["direction"]["events"]["G"])
        self.assertIn("F", self.instance("brief", self.book))
        self.assertEqual(self.current["pipeline"]["tasks"], {"T": "accepted"})

    def test_unknown_is_reconcile_only(self):
        self.open_book()
        self.append(core() + [task(), launch(), signal(phase="unknown", resource="unknown")])
        self.assertEqual(self.track()["step"], "observe")
        self.assertNotIn("G", self.current["pipeline"]["continuity"]["other_actions"])
        self.assertEqual(self.track()["coverage"]["uncertain"], ["T"])

    def test_failed_proof_is_collected_but_not_accepted(self):
        self.open_book()
        self.append(core() + [task(), launch(), signal(phase="failed")])
        self.assertEqual(self.track()["step"], "collect")
        self.assertEqual(self.track()["coverage"]["remaining"], {"reviewer": 1})


class ResourcePlans(TeamCase):
    def estimate(self, work=None, rates=None, by_goal=None, code=0):
        path = self.save(
            "rates.json", dict(work=work or [], rates=rates or {}, overrides=by_goal or {})
        )
        return self.plan("--forecast", path, code=code)["continuity"]

    def test_human_only_fieldwork_has_costs_even_without_models(self):
        spec = boot(needs=["verify"])
        spec.update(models=[], limits=dict(person_minutes=90, micros=10000000))
        self.prepare(spec)
        self.append(
            [op("Prior", "charge", reference=None, items=dict(person_minutes=12, micros=2300000))]
        )
        measured = self.current["pipeline"]["costs"]
        work = [dict(goal="G", id="transport", items=dict(micros=6500000, person_minutes=35))]
        result = self.estimate(work, {"reviewer": dict(person_minutes=50, micros=0)}, code=1)
        cost = result["resources"]["units"]
        self.assertEqual(
            cost["person_minutes"], dict(available=78, known=85, unpriced=0, shortfall=7)
        )
        self.assertEqual(
            cost["micros"], dict(available=7700000, known=6500000, unpriced=0, shortfall=0)
        )
        self.assertNotIn("calls", cost)
        self.assertEqual(result["issues"], ["shortfall:person_minutes"])
        self.assertEqual(self.instance("check", self.book)["pipeline"]["costs"], measured)

    def test_non_review_work_and_per_goal_assumptions(self):
        self.branch()
        effort = dict(calls=1)
        result = self.estimate(
            [dict(goal="Invite", id="layout", items=dict(calls=5))],
            {"reviewer": effort},
            {"Map": {"reviewer": dict(calls=4)}},
            code=1,
        )
        self.assertEqual(
            result["resources"]["units"]["calls"],
            dict(known=11, available=10, shortfall=1, unpriced=0),
        )
        self.assertEqual(result["issues"], ["shortfall:calls"])
        self.assertEqual(sum(r["count"] for r in result["resources"]["unreserved"]), 4)
        self.assertIn("forecast_sha256", result["resources"])

    def test_estimated_money_cannot_be_spent_as_an_actual_invoice(self):
        spec = boot()
        spec["limits"] = {"micros": 2500000, "estimated_micros": 3000000}
        self.prepare(spec)
        self.append(
            [op("Bill", "charge", reference=None, items=dict(micros=None, estimated_micros=400000))]
        )
        report = self.estimate(
            [], {"reviewer": dict(micros=500000, estimated_micros=500000)}, code=1
        )
        self.assertEqual(report["issues"], ["unknown-balance:micros"])
        self.assertIsNone(report["resources"]["units"]["micros"]["available"])
        self.assertEqual(report["resources"]["units"]["estimated_micros"]["available"], 2600000)
        self.assertEqual(self.current["pipeline"]["costs"]["micros"]["missing"], 1)

    def test_no_price_or_cap_does_not_mean_free(self):
        spec = boot(needs=["verify"])
        spec.update(models=[], limits={})
        self.prepare(spec)
        default = self.current["pipeline"]["continuity"]
        self.assertEqual(default["resources"]["unpriced_roles"], 1)
        self.assertEqual(default["resources"]["units"], {})
        self.assertEqual(self.estimate(code=1)["issues"], ["unpriced:roles"])
        data = self.estimate([], {"reviewer": dict(person_minutes=20)})
        self.assertEqual(
            data["resources"]["units"]["person_minutes"],
            dict(available=None, known=20, unpriced=0, shortfall=None),
        )
        self.assertNotIn("calls", data["resources"]["units"])

    def test_declared_units_are_priced_separately_and_unknowns_stay_unknown(self):
        spec = boot(needs=["verify"])
        spec["limits"] = dict(
            millis=60, person_minutes=30, input_tokens=2000, output_tokens=1100, disk_bytes=4096
        )
        self.prepare(spec)
        rate = dict(
            millis=30, person_minutes=8, input_tokens=1999, output_tokens=1001, disk_bytes=4000
        )
        test = dict(
            goal="G",
            id="repack",
            items=dict(millis=31, person_minutes=None, input_tokens=2, disk_bytes=98),
        )
        view = self.estimate([test], {"reviewer": rate}, code=1)
        values = view["resources"]["units"]
        self.assertEqual(
            set(view["resources"]["shortfalls"]), {"millis", "input_tokens", "disk_bytes"}
        )
        self.assertEqual(values["person_minutes"]["unpriced"], 1)
        self.assertIsNone(values["person_minutes"]["shortfall"])
        self.assertEqual(values["output_tokens"]["unpriced"], 1)
        self.assertEqual(values["disk_bytes"]["shortfall"], 2)
        self.assertEqual(values["millis"]["known"], 61)
        self.assertEqual(values["person_minutes"]["known"], 8)

    def test_one_review_may_meet_both_requirements(self):
        self.open_book(controls=["experiment"], cap=5)
        data = self.track()["coverage"]
        self.assertEqual(data["remaining"], {"reviewer": 2, "critic": 1, "auditor": 1})
        self.assertEqual(data["family_gap"], 2)
        r = self.estimate(
            [], {"reviewer": {"calls": 2}, "critic": {"calls": 1}, "auditor": {"calls": 0}}
        )
        self.assertEqual(r["resources"]["units"]["calls"]["known"], 5)
        self.assertEqual(r["resources"]["units"]["calls"]["shortfall"], 0)

    def test_screen_coverage_separate_from_ordinary_review(self):
        self.open_book(controls=["screen"], needs=["verify"])
        no_screen = self.estimate([], {"reviewer": {"calls": 0}}, code=1)
        self.assertEqual(no_screen["issues"], ["unpriced:calls"])
        self.assertEqual(no_screen["resources"]["units"]["calls"]["unpriced"], 1)
        self.assertIn("screen", self.track()["coverage"]["remaining"])

    def test_unverified_family_does_not_disappear_when_reviewers_replied(self):
        self.open_book(reviews=2, families=2)
        self.append(
            core()
            + [
                task(),
                launch(reserve=1),
                signed_signal(),
                collect(),
                cost(n=1),
                task("T2", owner="other"),
                launch("L2", "T2", model="two", reserve=1),
                signed_signal(
                    owner="other", name="S2", attempt="L2", model="two", level="configured"
                ),
                collect("C2", "L2", "S2"),
                cost("M2", "L2", n=1),
            ]
        )
        cover = self.track()["coverage"]
        self.assertEqual(cover["collected"], {"reviewer": 2})
        self.assertEqual(cover["family_gap"], 1)
        self.assertEqual(cover["remaining"], {"reviewer": 1})
        self.assertEqual(self.track()["step"], "review")
        self.done(1)

    def test_reserve_once_and_distinguish_replies_from_acceptance(self):
        self.open_book(reviews=2, cap=6)
        rate = {"reviewer": dict(calls=3)}
        self.append(core() + [task(), launch(reserve=3)])
        r = self.estimate([], rate)
        self.assertEqual(
            r["resources"]["units"]["calls"], dict(available=3, known=3, unpriced=0, shortfall=0)
        )
        self.assertEqual(self.track()["coverage"]["pending"], {"reviewer": 1})
        self.assertEqual(self.track()["coverage"]["collected"], {})
        self.append([signed_signal()])
        self.assertEqual(self.track()["step"], "collect")
        self.assertEqual(self.estimate([], rate)["resources"]["units"]["calls"]["known"], 3)
        self.append([collect(), cost(n=2)])
        self.assertEqual(self.track()["coverage"]["pending"], {})
        self.assertEqual(self.track()["coverage"]["collected"], {"reviewer": 1})
        self.assertEqual(self.estimate([], rate)["resources"]["units"]["calls"]["available"], 4)
        self.append([record("Var", "candidate", by="author", refs="P", files="third")])
        r = self.estimate([], rate, code=1)
        self.assertEqual(r["resources"]["units"]["calls"]["shortfall"], 2)
        self.assertEqual(self.track()["coverage"]["collected"], {})

    def test_measured_zero_does_not_create_an_unknown(self):
        self.open_book(cap=0)
        self.append([op("NoCost", "charge", reference=None, items=dict(calls=0))])
        r = self.estimate([], {"reviewer": dict(calls=0)})
        self.assertEqual(r["issues"], [])
        self.assertEqual(r["resources"]["units"]["calls"]["shortfall"], 0)

    def test_reconciliation_is_possible_when_budget_is_exhausted(self):
        self.open_book(cap=2)
        self.append(
            core()
            + [task(), launch(reserve=1), signed_signal(findings=["problem"]), collect(), cost(n=3)]
        )
        self.assertEqual(self.track()["step"], "adjudicate")
        self.assertIn("budget:calls", self.current["pipeline"]["checks"])
        self.assertEqual(self.estimate(code=1)["resources"]["units"]["calls"]["shortfall"], 1)

    def test_no_double_billing_or_invalid_unit(self):
        self.open_book()
        step = dict(goal="G", id="prep", items={"millis": 5})
        for items in [
            [step, step],
            [dict(step, id="G")],
            [dict(step, goal="Other")],
            [dict(step, items={"calls": True})],
            [dict(step, items={"hours": 1})],
            [dict(step, items={"calls": -1})],
        ]:
            with self.subTest(items=items):
                self.plan("--forecast", self.save("bad", dict(work=items)), code=2)
        self.plan(
            "--forecast", self.save("bad", dict(work=[], rates={"ghost": {"calls": 1}})), code=2
        )
        self.plan("--forecast", self.save("bad", '{"work":[],"work":[]}'), code=2)
        self.assertEqual(self.current["head"], self.instance("check", self.book)["head"])


class CarryAcrossDecisions(TeamCase):
    def test_finishing_a_prior_goal_does_not_erase_its_progress(self):
        spec = boot(needs=["verify"])
        names = ["G", "Map", "Access", "Invite"]
        spec["goals"] += [dict(spec["goals"][0], id=g, parent="G") for g in names[1:]]
        spec["sources"][0]["goals"] = names
        self.prepare(spec)
        self.append([record("Style", "note", g="Invite")] + reviewed(self, "Topic", "Map"))
        self.append(
            [
                op(
                    "Direction",
                    "direction",
                    "DTopic U1 Style",
                    files="next",
                    goals=names,
                    effects={},
                    next="address the remaining audit",
                )
            ]
        )
        out = self.check_return(self.initial, 0)
        self.assertEqual(out["return_to"], ["Access"])
        self.assertIn("DTopic", out["advanced"]["Map"])
        self.assertNotIn("Map", out["other_actions"])

    def test_a_confirmed_block_takes_priority_over_an_earlier_gap(self):
        self.branch()
        self.append(
            [
                record(
                    "Missing",
                    "gap",
                    g="Map",
                    owner="planner",
                    next="wait for samples",
                    files="proof",
                ),
                record(
                    "Blocked",
                    "decision",
                    g="Map",
                    refs="Missing U1",
                    state="blocked",
                    owner="planner",
                    next="on receipt inspect the samples",
                ),
            ]
        )
        self.update()
        start = self.current["head"]
        self.append([record("Style", "note", g="Invite")])
        self.update("Again")
        view = self.check_return(start, 0)
        self.assertEqual(self.track("Map", view)["step"], "blocked")
        self.assertEqual(view["return_to"], [])

    def test_known_reply_not_hidden_by_unknown_other_attempt(self):
        self.branch()
        seq = reviewed(self, "Group", "Map")
        self.append(seq[:4])
        self.update()
        old = self.current["head"]
        self.append(
            [record("Style", "note", g="Invite"), seq[4]]
            + [
                dict(x, goal="Map")
                for x in [
                    task("Another", target="Group-candidate", owner="z"),
                    launch("L2", "Another", reserve=1),
                    signal("S2", "L2", phase="unknown", resource="unknown"),
                ]
            ]
        )
        self.update("Follow")
        view = self.check_return(old, 1)
        row = self.track("Map", view)
        self.assertEqual(row["step"], "collect")
        self.assertEqual(row["collect"], ["TGroup"])
        self.assertEqual(row["observe"], ["Another"])
        self.assertEqual(view["return_to"], ["Map"])
        self.append(seq[5:7])
        self.assertEqual(self.track("Map")["step"], "observe")

    def test_issued_conflict_does_not_look_like_a_collectable_report(self):
        self.open_book()
        self.append(
            core() + [task(), launch(), signed_signal(), signal("X", phase="failed", minute=32)]
        )
        self.assertEqual(self.track()["step"], "observe")
        self.assertEqual(self.track()["collect"], [])


class ForecastBounds(TeamCase):
    def test_unknown_debit_preserves_minimum_shortfall(self):
        spec = boot(needs=["verify"])
        spec["limits"] = {"person_minutes": 100}
        self.prepare(spec)
        self.append(
            [
                op("Booked", "charge", reference=None, items={"person_minutes": 15}),
                op("U", "charge", files="third", reference=None, items={"person_minutes": None}),
            ]
        )
        plan = self.save("rate", dict(work=[], rates={"reviewer": {"person_minutes": 90}}))
        c = self.plan("--forecast", plan, code=1)["continuity"]
        report = c["resources"]["units"]["person_minutes"]
        self.assertIsNone(report["available"])
        self.assertEqual(report["shortfall"], 5)
        self.assertEqual(
            set(c["issues"]), {"shortfall:person_minutes", "unknown-balance:person_minutes"}
        )

    def test_same_reviewer_in_two_pending_positions_is_not_independent(self):
        self.open_book(reviews=2, cap=4)
        self.append(
            core()
            + [
                task(),
                launch(reserve=1),
                signed_signal(),
                collect(),
                cost(n=1),
                task("T2", owner="PEER"),
                launch("L2", "T2", reserve=1),
                signed_signal(owner="PEER", name="S2", attempt="L2"),
            ]
        )
        c = self.track()["coverage"]
        self.assertEqual(c["overlapping"], ["T2"])
        self.assertEqual(c["remaining"], {"reviewer": 1})
        plan = self.save("scenario", dict(work=[], rates={"reviewer": {"calls": 3}}))
        self.assertEqual(
            self.plan("--forecast", plan, code=1)["continuity"]["resources"]["units"]["calls"][
                "shortfall"
            ],
            1,
        )

    def test_same_pending_family_cannot_cover_a_distinct_family(self):
        self.open_book(reviews=2, families=2)
        self.append(
            core()
            + [
                task(),
                launch(reserve=1),
                signed_signal(),
                collect(),
                cost(n=1),
                task("T2", owner="additional"),
                launch("L2", "T2", reserve=1),
                signed_signal(owner="additional", name="S2", attempt="L2"),
            ]
        )
        c = self.track()["coverage"]
        self.assertEqual(c["remaining"], {"reviewer": 1})
        self.assertEqual(c["family_gap"], 1)

    def test_rejected_or_unsigned_response_does_not_fill_a_role(self):
        self.open_book()
        self.append(core() + [task(), launch(), signal()])
        self.assertEqual(self.track()["step"], "collect")
        self.assertEqual(self.track()["coverage"]["remaining"], {"reviewer": 1})
        self.append([collect(verdict="rejected"), cost()])
        self.assertEqual(self.track()["coverage"]["remaining"], {"reviewer": 1})

    def test_one_model_cannot_count_as_two_families_before_adjudication(self):
        self.open_book(reviews=2, families=2)
        other = launch("L2", "T2", reserve=1)
        other["data"]["family"] = "different"
        response = signed_signal(owner="additional", name="S2", attempt="L2")
        response["data"]["family"] = "different"
        self.append(
            core()
            + [
                task(),
                launch(reserve=1),
                signed_signal(),
                collect(),
                cost(n=1),
                task("T2", owner="additional"),
                other,
                response,
                collect("C2", "L2", "S2"),
                cost("M2", "L2", 1),
            ]
        )
        c = self.track()["coverage"]
        self.assertEqual(c["family_gap"], 1)
        self.assertEqual(c["remaining"], {"reviewer": 1})
        self.assertNotEqual(self.track()["step"], "sign")
        self.assertIn("one observed model", self.append([panel("B", ["T", "T2"], "C C2")], 2))


class DocumentedSession(TeamCase):
    def test_supplement_preserves_old_scope_and_lists_missing_sources(self):
        spec = boot(needs=["verify"])
        spec.update(models=[], limits=dict(person_minutes=140, micros=5000000))
        spec["goals"][0]["id"] = "Survey"
        spec["sources"][0]["goals"] = ["Survey"]
        self.prepare(spec)
        prev = json.loads(self.index.read_text())
        docs = Path(__file__).resolve().parents[1] / "references"

        def example(title):
            return json.loads(
                (docs / title).read_text(encoding="utf8").split("```json\n")[-1].split("\n```")[0]
            )

        supplement = example("continuity.md")
        forecast = example("coordination.md")
        material = self.save("extra.txt", "please supply the additional copy")
        self.append(supplement, 2)
        inv = json.loads(self.index.read_text())
        inv["goals"].append(
            dict(
                id="Plain",
                parent="Survey",
                owner="editor",
                origin="직접 추가 지시",
                criterion="원래 조건과 예외가 모두 보존됨",
                text="쉬운 언어본 제공",
                needs=["verify", "review"],
                next="원문과 예외 대조",
            )
        )
        inv["contracts"]["Plain"] = dict(
            after=[], priority=2, approval="acceptor", reviews=1, families=0, controls=[]
        )
        inv["sources"].append(
            dict(
                id="User2",
                channel="followup",
                goals=["Plain"],
                origin="직접 추가 지시",
                parts=["전문"],
                files=[study.sha(material.read_bytes())],
                supersedes=[],
            )
        )
        self.save(self.index, inv)
        self.append(supplement)
        broken = op(
            "D1",
            "direction",
            "User2",
            files="next",
            g="Survey",
            goals=["Survey", "Plain"],
            effects={},
            next="compare",
        )
        self.assertIn("User2", self.append([broken], 2))
        broken["data"]["effects"] = {"User2": "add a readable copy"}
        self.append([broken])
        self.assertEqual(self.instance("intake", self.book)["goals"][0], prev["goals"][0])
        self.assertEqual(len(self.current["goals"]), 2)
        plan = self.plan("--forecast", self.save("plan.json", forecast), code=0)["continuity"]
        self.assertEqual(plan["resources"]["units"]["person_minutes"]["known"], 135)
        self.assertEqual(plan["issues"], [])


class Interruptions(TeamCase):
    def test_reviewed_at_start_cannot_be_counted_again_with_a_new_id(self):
        spec = boot(needs=["verify"])
        names = ["G", "Map", "Access", "Invite"]
        spec["goals"] += [dict(spec["goals"][0], id=g, parent="G") for g in names[1:]]
        spec["sources"][0]["goals"] = names
        self.prepare(spec)
        rows = reviewed(self, "Topic", "Map")
        self.append(rows)
        start = self.current["head"]
        old = rows[-1]
        copy = dict(old, id="Copy", refs=old["refs"] + [old["id"]])
        self.append([record("Style", "note", g="Invite"), copy])
        self.append(
            [
                op(
                    "Edit",
                    "direction",
                    "Copy U1 Style",
                    files="next",
                    goals=names,
                    effects={},
                    next="handle the open result",
                )
            ]
        )
        out = self.check_return(start, 1)
        self.assertEqual(out["advanced"], {})
        self.assertEqual(out["return_to"], ["Access"])

    def test_original_decision_still_needed_at_start_is_real_progress(self):
        self.branch()
        rows = reviewed(self, "Topic", "Map")
        self.append(rows[:-1])
        start = self.current["head"]
        self.append([record("Style", "note", g="Invite"), rows[-1]])
        self.update()
        self.assertEqual(self.check_return(start, 0)["advanced"], {"Map": ["DTopic"]})

    def test_open_objection_is_not_hidden_by_an_unrelated_uncertain_attempt(self):
        self.branch()
        rows = reviewed(self, "Topic", "Map")
        rows[4]["data"]["assessment"]["findings"] = ["F"]
        self.append(rows[:4])
        start = self.current["head"]
        self.append(
            rows[4:7]
            + [
                dict(x, goal="Map")
                for x in [
                    task("Other", target="Topic-candidate", owner="other"),
                    launch("L2", "Other", reserve=1),
                    signal("S2", "L2", phase="unknown", resource="unknown"),
                ]
            ]
        )
        self.update()
        v = self.check_return(start, 1)
        self.assertEqual(self.track("Map", v)["step"], "adjudicate")
        self.assertEqual(self.track("Map", v)["observe"], ["Other"])
        self.assertIn("Map", v["return_to"])

    def test_missing_intervening_source_is_named(self):
        self.open_book()
        self.append(
            [
                record("Uextra", "instruction", files="request", origin="owner"),
                record("Draft", "note"),
            ]
        )
        x = self.append(
            [
                record(
                    "Defer",
                    "decision",
                    state="unverified",
                    owner="lead",
                    next="inspect the request",
                    refs="U1 Draft",
                )
            ],
            2,
        )
        self.assertIn("Uextra", x)

    def pair(self, second, model="local", family="other"):
        self.open_book(reviews=2 if second == "reviewer" else 1, families=1)
        b = launch("L2", "T2", model=model, reserve=1)
        b["data"]["family"] = family
        r = signed_signal(role=second, owner="other", name="S2", attempt="L2", model=model)
        r["data"]["family"] = family
        self.append(
            core()
            + [
                task(),
                launch(reserve=1),
                signed_signal(),
                collect(),
                cost(n=1),
                task("T2", role=second, owner="other"),
                b,
                r,
                collect("C2", "L2", "S2"),
                cost("M2", "L2", 1),
            ]
        )
        return panel("B", ["T", "T2"], "C C2")

    def test_model_identity_applies_across_panel_roles(self):
        b = self.pair("critic")
        self.assertNotEqual(self.track()["step"], "sign")
        self.assertIn("one observed model", self.append([b], 2))

    def test_ambiguous_family_spelling_blocked_before_signature(self):
        b = self.pair("reviewer", model="two", family="LOCAL-FAMILY")
        self.assertNotEqual(self.track()["step"], "sign")
        self.assertIn("ambiguous family labels", self.append([b], 2))

    def test_honest_shared_family_is_usable_when_allowed(self):
        b = self.pair("reviewer", model="two", family="local-family")
        self.assertEqual(self.track()["step"], "sign")
        self.append([b, review(), decide(), stamp()])
        self.done()


class ReopenedAndConflicting(TeamCase):
    def test_reopened_old_experiment_must_get_a_return_visit(self):
        self.branch()
        self.append(reviewed(self, "First", "Map"))
        self.update()
        old = self.current["head"]
        self.append(
            [record("Style", "note", g="Invite"), record("NewPlan", "plan", g="Map", refs="U1")]
        )
        self.update("ReviewAgain")
        check = self.check_return(old, 1)
        self.assertEqual(check["return_to"], ["Map"])
        self.assertEqual(check["advanced"], {})
        self.append(reviewed(self, "Fresh", "Map"))
        self.update("Fixed")
        result = self.check_return(old, 0)
        self.assertIn("VFresh", result["advanced"]["Map"])
        self.assertEqual(result["return_to"], [])
        self.assertEqual(
            self.instance(
                "next",
                self.copy_for_check(),
                "--focus",
                "Invite",
                "--since",
                old,
                "--expect",
                result["head"],
                "--observed",
                self.index,
            )["continuity"],
            result,
        )

    def test_conflicting_family_evidence_does_not_depend_on_report_order(self):
        def estimate(reverse):
            t = TeamCase()
            t.setUp()
            self.addCleanup(t.doCleanups)
            t.open_book(families=1, cap=5, controls=["critic"])
            first = [task(), launch(reserve=1), signed_signal(), collect(), cost(n=1)]
            other = launch("L2", "T2", reserve=1)
            other["data"]["family"] = "different"
            response = signed_signal(role="critic", owner="other", name="S2", attempt="L2")
            response["data"]["family"] = "different"
            second = [
                task("T2", role="critic", owner="other"),
                other,
                response,
                collect("C2", "L2", "S2"),
                cost("M2", "L2", 1),
            ]
            t.append(core() + (second + first if reverse else first + second))
            f = t.save(
                "budget",
                dict(
                    rates={"reviewer": {"calls": 2}, "critic": {"calls": 1}},
                    work=[dict(id="field", goal="G", items=dict(calls=3))],
                ),
            )
            v = t.plan("--forecast", f, code=1)["continuity"]
            coverage = t.track(v=v)["coverage"]
            money = v["resources"]["units"]["calls"]
            self.assertIn("review-conflict:G", v["issues"])
            self.assertIsNone(money["shortfall"])
            self.assertEqual(money["known"], 3)
            self.assertEqual(money["available"], 3)
            self.assertTrue(coverage["conflicts"])
            self.assertNotEqual(t.track(v=v)["step"], "sign")
            return money, coverage["remaining"], coverage["family_gap"]

        self.assertEqual(estimate(False), estimate(True))

    def test_forecast_keeps_independent_overrun_during_a_model_conflict(self):
        self.open_book(families=1, cap=5)
        other = launch("L2", "T2", reserve=1)
        other["data"]["family"] = "another"
        response = signed_signal(role="critic", owner="colleague", name="S2", attempt="L2")
        response["data"]["family"] = "another"
        self.append(
            core()
            + [
                task(),
                launch(reserve=1),
                signed_signal(),
                collect(),
                cost(n=1),
                task("T2", role="critic", owner="colleague"),
                other,
                response,
                collect("C2", "L2", "S2"),
                cost("M2", "L2", 1),
            ]
        )
        f = self.save("forecast", dict(work=[dict(id="fresh", goal="G", items=dict(calls=7))]))
        result = self.plan("--forecast", f, code=1)["continuity"]
        self.assertEqual(result["resources"]["units"]["calls"]["shortfall"], 4)
        self.assertEqual(set(result["issues"]), {"review-conflict:G", "shortfall:calls"})


class DisputedRoles(TeamCase):
    def check_conflict(self, reverse, visit):
        t = TeamCase()
        t.setUp()
        self.addCleanup(t.doCleanups)
        t.open_book(controls=["critic"], cap=100)
        first = [task(), launch(reserve=0), signed_signal()]
        second = [
            task("T2", role="critic", owner="PEER"),
            launch("L2", "T2", reserve=0),
            signed_signal(role="critic", owner="PEER", name="S2", attempt="L2"),
        ]
        t.append(core() + (second + first if reverse else first + second))
        budget = t.save(
            "budget",
            dict(
                work=[dict(goal="G", id="field", items={"calls": visit})],
                rates={"reviewer": {"calls": 20}, "critic": {"calls": 5}},
            ),
        )
        result = t.plan("--forecast", budget, code=1)["continuity"]
        amount = result["resources"]["units"]["calls"]
        self.assertEqual(amount["known"], visit)
        self.assertEqual(result["resources"]["disputed_roles"], {"G": ["critic", "reviewer"]})
        self.assertEqual(amount["shortfall"], visit - 100 if visit > 100 else None)
        self.assertIn("review-conflict:G", result["issues"])
        if visit == 95:
            t.append(
                [
                    collect(),
                    cost("M", "L", 0),
                    collect("C2", "L2", "S2", "rejected"),
                    cost("M2", "L2", 0),
                ]
            )
            after = t.plan("--forecast", budget)["continuity"]
            self.assertEqual(after["resources"]["disputed_roles"], {})
            self.assertEqual(after["resources"]["units"]["calls"]["known"], 100)
            self.assertEqual(after["resources"]["units"]["calls"]["shortfall"], 0)
        return amount

    def test_two_possible_roles_do_not_force_the_more_expensive_choice(self):
        self.assertEqual(self.check_conflict(False, 95), self.check_conflict(True, 95))

    def test_conflict_does_not_hide_excess_from_unrelated_work(self):
        self.assertEqual(self.check_conflict(False, 101), self.check_conflict(True, 101))
