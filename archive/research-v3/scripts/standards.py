"""Minimum responsibilities for a managed study. No event creates external permission."""
from research import require, label, string, obj
from coord import identity, artifacts

STANDARD = "independent/1"
PANEL = {"reviewer", "critic", "auditor", "screen"}


def strengthen(needs, rule, models):
    """One rule for generated inputs, low-level admission, upgrades and final checks."""
    needed = list(needs)
    updated = dict(rule)
    controls = list(rule["controls"])
    for k in ("families", "reviews"):
        require(type(rule[k]) is int and rule[k] >= 0, "invalid review minimum")
    require(
        len(needed) == len(set(needed)) and len(controls) == len(set(controls)),
        "duplicate stage or control",
    )

    def include(seq, *values):
        for value in values:
            if value not in seq:
                seq.append(value)

    if {"apply", "use"}.intersection(needed) or "overlap" in controls:
        include(controls, "product")
    if "product" in controls:
        include(controls, "overlap")
        include(needed, "apply", "verify", "use")
    if "experiment" in controls:
        include(needed, "run")
    require(set(needed) - {"review"}, "a review alone cannot establish an outcome")
    if "review" not in needed:
        needed.append("review")
    substantial = bool({"product", "experiment"}.intersection(controls))
    if substantial:
        include(controls, "critic", "audit")
    if "improvement" in controls:
        require("product" in controls, "an improvement must be checked in a following application")
    minimum = 2 if substantial else 1
    if substantial and models:
        updated["families"] = max(2, rule["families"])
    updated.update(controls=controls, reviews=max(minimum, rule["reviews"], updated["families"]))
    return needed, updated


def verify_rule(book, gid, rule):
    needed = book.goals[gid]["needs"]
    stronger = strengthen(needed, rule, book.flow.team.models)
    require(
        (needed, rule) == stronger,
        "insufficient independent review or evidence requirements: " + gid,
    )


def evidence_key(candidate):
    """The first payload identifies the edition. Auxiliary documents are not new actions."""
    return candidate["files"][0]["sha256"]


def panel_topics(rule, role):
    topics = {
        "reviewer": {"scope", "counterexample", "claims"},
        "critic": {"counterexample", "assumptions"},
        "auditor": {"denominators", "cost", "reproduction"},
        "screen": {"keyboard", "locales", "narrow", "claims"},
    }[role]
    flags = rule["controls"]
    if role == "reviewer" and "product" in flags:
        topics.update(["comments", "regression", "installation"])
    if role == "reviewer" and "experiment" in flags:
        topics.update(["baseline", "blind", "stopping", "criteria"])
    if role == "reviewer" and "screen" in flags:
        topics.add("accessibility")
    if role == "auditor" and "product" in flags:
        topics.update(["overlap", "recovery"])
    if "improvement" in flags and role == "reviewer":
        topics.update(["unused", "overblocking", "rollback", "effect"])
    return topics


def review_digest(book, gid, task, attempt):
    """Compare the signer's report with the actual task, candidate and observed attempt."""
    response = book.events[attempt["proof"]]
    candidate = book.events[task["target"]]
    role = task["role"]
    author = identity(candidate["by"])
    reviewer = identity(task["owner"])
    policy = book.flow.contracts[gid]
    require(
        reviewer not in (author, identity(policy["approval"]), identity(book.flow.team.lead)),
        "review roles must be independent from author, coordinator and final acceptance",
    )
    require(identity(response["by"]) == reviewer, "report signer does not match assigned reviewer")
    require(
        attempt["evaluated_run"] == book.goals[gid]["latest"].get("run"),
        "new run needs a new review",
    )
    require(
        artifacts(response) and response["files"][0]["sha256"] in artifacts(response),
        "missing signed review file",
    )
    attestation = response["data"].get("assessment")
    obj(attestation, "target edition role run findings checks", "role assessment")
    require(
        attestation["target"] == candidate["id"]
        and attestation["role"] == role
        and attestation["edition"] == evidence_key(candidate)
        and attestation["run"] == attempt["evaluated_run"],
        "report for another candidate, role or run",
    )
    ids = attestation["findings"]
    require(
        isinstance(ids, list) and all(label(i) == i for i in ids) and len(set(ids)) == len(ids),
        "list each reviewer finding once",
    )
    checks = attestation["checks"]
    require(
        isinstance(checks, dict)
        and panel_topics(policy, role) <= checks.keys()
        and all(label(k) and string(v, "scope of independent check") for k, v in checks.items()),
        "incomplete independent check coverage",
    )
    digest = response["files"][0]["sha256"]
    seed = set(artifacts(candidate))
    if attempt["evaluated_run"]:
        seed.update(artifacts(book.events[attempt["evaluated_run"]]))
    require(
        all(
            not (role == "reviewer" and reviewer == identity(book.events[rid]["by"]))
            for rid in (attempt["evaluated_run"],)
            if rid
        ),
        "the run operator cannot be the independent reviewer",
    )
    seed.update(artifacts(book.events[attempt["task"]]))
    require(
        digest not in seed and digest not in book.flow.team.report_digests,
        "a report cannot reuse an input or an earlier review",
    )
    return digest


def review_input(book, gid, task, attempt, event):
    book.flow.team.report_digests.add(review_digest(book, gid, task, attempt))


def accepted_reports(book, gid):
    team = book.flow.team
    goal = book.goals[gid]
    return {
        tid
        for tid, t in team.tasks.items()
        if t["goal"] == gid
        and t["target"] == goal["target"]
        and t["role"] in PANEL
        and t["state"] == "accepted"
        and not t.get("stale")
        and team.attempts[t["current"]]["evaluated_run"] == goal["latest"].get("run")
    }


def panel_evidence(book, event, selected, previous):
    team = book.flow.team
    gid = event["goal"]
    candidate = book.events[event["data"]["target"]]
    expected = accepted_reports(book, gid)
    require(selected == expected, "include every accepted review for this edition")
    origins = {}
    signers = {}
    for tid in sorted(selected):
        t = team.tasks[tid]
        a = team.attempts[t["current"]]
        msg = book.events[a["proof"]]
        if t["role"] == "reviewer":
            signers[identity(t["owner"])] = dict(collection=t["receipt"], proof=a["proof"])
        for fid in msg["data"]["assessment"]["findings"]:
            origins.setdefault(fid, set()).add(tid)
    findings = {row["id"]: row for row in event["data"]["findings"]}
    raised = {key: claims for (g, key), claims in team.unjudged.items() if g == gid}
    require((origins.keys() | raised.keys()) <= findings.keys(), "a reported objection disappeared")
    # A new reviewer saying nothing is not proof that an earlier finding was resolved.
    if any(row["verdict"] in ("fixed", "false_positive") for row in findings.values()):
        prior_material = {
            pin
            for prior in book.events.values()
            if prior.get("goal") == gid
            and prior.get("id") != event["id"]
            and prior["kind"] in ("task", "candidate", "signal", "collect", "review", "board")
            for pin in artifacts(prior)
        }
        for row in findings.values():
            if row["verdict"] in ("fixed", "false_positive"):
                require(
                    row["evidence"] not in prior_material,
                    "support the verdict with separate observations",
                )
    for key, claims in raised.items():
        item = findings[key]
        for receipt, tid, target, proof in claims:
            require(
                receipt in event["refs"], "cite every earlier collection carrying this objection"
            )
            if tid not in selected:
                require(
                    proof in event["refs"] and item["verdict"] != "advice",
                    "resolve the earlier report explicitly",
                )
            if item["verdict"] == "fixed":
                require(
                    evidence_key(book.events[target]) != evidence_key(candidate),
                    "a fix needs a different edition",
                )
    for fid, row in findings.items():
        if fid in origins:
            require(origins[fid] == set(row["reports"]), "incorrect finding attribution")
        else:
            require((gid, fid) in previous or fid in raised, "finding does not occur in a report")
        if row["verdict"] == "fixed":
            if (gid, fid) not in previous:
                require(fid in raised, "fix without a reported finding")
                continue
            old_id, old_proof = previous[gid, fid]
            old = book.events[old_id]
            prior = book.events[old["data"]["target"]]
            require(
                evidence_key(prior) != evidence_key(candidate)
                and not set(old["data"]["reports"]).intersection(row["reports"])
                and all(team.tasks[x]["role"] in PANEL for x in row["reports"])
                and old_proof != row["evidence"],
                "a fix needs a changed edition and fresh independent reports",
            )
    for key in raised:
        del team.unjudged[gid, key]
    return signers


def require_current_review(book, e):
    flow = book.flow
    g = e["goal"]
    goal = book.goals[g]
    i, panel = latest_panel(book, g)
    signer = identity(e["by"])
    require(
        i
        and i in e.get("refs", [])
        and panel["run"] == goal["latest"].get("run")
        and set(book.events[i]["data"]["reports"]) == accepted_reports(book, g),
        "link the latest panel and run",
    )
    require(signer in panel["signers"], "only a formal reviewer may sign")
    own = panel["signers"][signer]
    require(
        own["collection"] in e["refs"] and own["proof"] in e["refs"],
        "link the signing reviewer's collected response",
    )
    require(artifacts(e) - artifacts(book.events[i]), "separate signed assessment required")
    return i


def latest_panel(book, gid):
    v = book.goals[gid]["target"]
    return next(
        (
            (k, b)
            for k, b in reversed(list(book.flow.team.batches.items()))
            if b["goal"] == gid and b["target"] == v
        ),
        (None, None),
    )


def completion_issues(book):
    if not book.flow.team:
        return ["legacy:unmanaged"]
    if not book.flow.standard:
        return ["legacy:review-required"]
    return []


def promote(book, tighten=None):
    """Keep past verdicts in the journal. Never promote an old self-report as current evidence."""
    flow = book.flow
    require(flow.team and not flow.standard, "only a legacy managed study can be upgraded")
    strengthen_by_goal = {} if tighten is None else tighten
    require(
        type(strengthen_by_goal) is dict and strengthen_by_goal.keys() <= book.goals.keys(),
        "only strengthen known goals",
    )
    flow.standard = STANDARD
    flow.team.standard = STANDARD
    flow.team.invalidate(set(book.goals))
    for gid, goal in book.goals.items():
        require(gid in flow.contracts, "legacy goal has no contract")
        rule = dict(flow.contracts[gid])
        changes = strengthen_by_goal.get(gid, {})
        require(
            isinstance(changes, dict)
            and changes.keys() <= {"after", "controls", "reviews", "families"},
            "upgrade cannot replace the approver, limits or authority",
        )
        for key in ("after", "controls"):
            values = changes.get(key, [])
            require(
                isinstance(values, list)
                and all(label(v) == v for v in values)
                and len(values) == len(set(values)),
                "provide distinct additions",
            )
            rule[key] = list(dict.fromkeys(rule[key] + values))
        for key in ("reviews", "families"):
            if key in changes:
                require(
                    type(changes[key]) is int and changes[key] >= rule[key],
                    "cannot reduce review requirements",
                )
                rule[key] = changes[key]
        needs, rule = strengthen(goal["needs"], rule, flow.team.models)
        goal["needs"] = needs
        del flow.contracts[gid]
        flow.register(book, dict(goal=gid), rule)
        if goal["state"] != "withdrawn":
            goal.update(
                state="open",
                latest={},
                plan=None,
                target=None,
                next="독립 검토 요건과 기존 근거를 대조하고 같은 판의 반례부터 확인",
            )
    for task in flow.team.tasks.values():
        task["stale"] = True
    flow.dirty.update(book.goals)


def adoption(book, event):
    """Do not silently turn a successful comparison into a deployment decision."""
    from research import parse

    gid = event["goal"]
    row = book.goals[gid]
    key = row["latest"].get("run")
    result = book.flow.trials.get(key)
    require(result and key in event["refs"], "the trial must be complete")
    decision = event.get("conclusion")
    obj(decision, "outcome variant reason", "research decision")
    outcome = decision["outcome"]
    string(decision["reason"], "decision basis")
    require(
        outcome in ("adopt", "reject", "inconclusive"),
        "separate adoption from a completed comparison",
    )
    subject = decision["variant"]
    if outcome == "adopt":
        require(subject in result["choices"], "name a tested choice")
        result["adopted"] = result["choices"][subject]
        if "product" in book.flow.contracts[gid]["controls"]:
            pin = evidence_key(book.events[row["target"]])
            data = parse(book.attachments[pin].read_text(encoding="utf8"))
            require(
                result["adopted"] in deployable_pins(pin, data),
                "selected subject differs from the installation",
            )
    else:
        require(subject is None, "do not select a winner on a rejected or inconclusive outcome")
        result["adopted"] = None


def deployable_pins(pin, manifest):
    pins = {pin}
    if len(manifest["files"]) == 1:
        pins.add(next(iter(manifest["files"].values()))["sha256"])
    return pins
