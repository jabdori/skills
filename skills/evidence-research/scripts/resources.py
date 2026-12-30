"""Project-specific resource estimates. No debits, reservations or assumed conversion rates."""
from collections import Counter, defaultdict
from coord import amounts, identity
from research import require, obj, label, local, parse, sha
from standards import PANEL, accepted_reports, review_digest


def roles_needed(book, goal, rule, changed):
    """Only credit distinct roles on this run. Reservations are conditional, not certifications."""
    team = book.flow.team
    row = book.goals[goal]
    current = accepted_reports(book, goal) if not changed else set()
    coverage, pending = Counter(), Counter()
    people, workers, reports = {}, {}, set()
    model_families, family_spellings = defaultdict(set), defaultdict(set)
    reviewers, pending_reviewers, conflicts = set(), set(), set()
    uncertain, overlaps, unusable = [], [], []
    disputed_roles = set()
    tickets = [
        (i, t)
        for i, t in team.tasks.items()
        if t["role"] in PANEL and t["goal"] == goal and t["current"] and not changed
    ]
    # A provisional reservation cannot take precedence over an independent returned report.
    for ticket, task in sorted(
        tickets,
        key=lambda x: (
            x[0] not in current,
            x[1]["state"] != "reported",
            x[1]["role"],
            identity(x[1]["owner"]),
            x[0],
        ),
    ):
        role = task["role"]
        a = team.attempts[task["current"]]
        if (
            task.get("stale")
            or a.get("stale")
            or task["target"] != row["target"]
            or a["evaluated_run"] != row["latest"].get("run")
        ):
            continue
        if task["current"] in team.disputes or a["state"] in ("unknown", "submitting"):
            uncertain.append(ticket)
            continue
        if ticket not in current and task["state"] not in ("reserved", "running", "reported"):
            continue
        actor = identity(task["owner"])
        prior = {people.get(actor), workers.get(a["remote"])} - {None}
        if prior:
            overlaps.append(ticket)
            if prior - {role}:
                conflicts.add("role")
                disputed_roles.update(prior | {role})
            continue
        if task["state"] == "reported":
            try:
                pin = review_digest(book, goal, task, a)
                require(
                    a["runtime"] == a["model"]
                    and a["actual_family"] == a["family"]
                    and pin not in reports,
                    "different or repeated response",
                )
                reports.add(pin)
            except (ValueError, KeyError, TypeError):
                unusable.append(ticket)
                continue
        if task["state"] in ("reserved", "running"):
            owner = book.events[task["target"]]["by"]
            if actor in {identity(owner), identity(team.lead), identity(rule["approval"])}:
                unusable.append(ticket)
                continue
        people[actor] = role
        if a["remote"] is not None:
            workers[a["remote"]] = role
        if ticket in current:
            coverage[role] += 1
        else:
            pending[role] += 1
        if a["host"] == "human":
            continue
        # An admitted or configured result cannot cover an observation requirement.
        if a["state"] == "reported" and a["model_source"] != "observed":
            continue
        model, family = identity(a["model"]), identity(a["family"])
        model_families[model].add(family)
        if len(model_families[model]) > 1:
            conflicts.add("model-family")
            overlaps.append(ticket)
        if role != "reviewer":
            continue
        family_spellings[family].add(a["family"])
        if len(family_spellings[family]) > 1:
            conflicts.add("family-name")
            overlaps.append(ticket)
        (reviewers if ticket in current else pending_reviewers).add((model, family))

    # Count each reviewer model and family at most once. A contradiction can give only
    # a lower bound on remaining work, never a positive finding of sufficient budget.
    def minimum_gap(claims):
        distinct = min(len({m for m, _ in claims}), len({f for _, f in claims}))
        return max(0, rule["minimum_families"] - distinct)

    short = minimum_gap(reviewers)
    need = {
        role: max(0, count - coverage[role] - pending[role])
        for role, count in rule["roles"].items()
    }
    # One new reviewer may meet both an unfilled position and a family requirement.
    need["reviewer"] = max(need["reviewer"], minimum_gap(reviewers | pending_reviewers))
    return dict(
        collected=dict(coverage),
        pending=dict(pending),
        family_gap=short,
        uncertain=uncertain,
        overlapping=sorted(set(overlaps)),
        conflicts=sorted(conflicts),
        disputed_roles=sorted(disputed_roles),
        unusable=unusable,
        remaining={k: v for k, v in need.items() if v and k not in disputed_roles},
    )


def rates(data):
    require(isinstance(data, dict) and data.keys() <= PANEL, "unknown review role")
    for units in data.values():
        require(amounts(units, unknown=True), "supply costs per role, null for unknown units")
    return data


def estimate(book, requirements, forecast, suspended):
    """Estimate unreserved work only. Known subtotals can already exceed a limit."""
    team = book.flow.team
    rows = []
    plan, fingerprint = dict(rates={}, overrides={}, work=[]), None
    if forecast is not None:
        raw = local(forecast.parent.resolve(), forecast.name).read_bytes()
        plan = parse(raw.decode())
        fingerprint = sha(raw)
        require(
            isinstance(plan, dict)
            and "work" in plan
            and plan.keys() <= {"rates", "work", "overrides"},
            "provide remaining work and optional rates or overrides",
        )
    common = rates(plan.get("rates", {}))
    specific = plan.get("overrides", {})
    require(
        isinstance(specific, dict) and specific.keys() <= requirements.keys(),
        "rates for unknown or closed goal",
    )
    for key, data in specific.items():
        require(
            rates(data) and data.keys() <= requirements[key]["roles"].keys(),
            "override for unrelated role",
        )
    conflicts = []
    disputed = {}
    for g, rule in requirements.items():
        if g in suspended:
            continue
        if rule["coverage"]["conflicts"]:
            conflicts.append(g)
        # Assigning either of two duties to the same person can change which rate applies.
        # Keep those duties visible but price only work independent of that decision.
        if rule["coverage"]["disputed_roles"]:
            disputed[g] = rule["coverage"]["disputed_roles"]
        for role, count in rule["coverage"]["remaining"].items():
            unit_cost = specific.get(g, {}).get(role, common.get(role, {}))
            rows.append(dict(goal=g, role=role, count=count, items=unit_cost))
    require(isinstance(plan["work"], list), "list additional unreserved work once")
    seen = set()
    for item in plan["work"]:
        obj(item, "goal id items", "work estimate")
        name = label(item["id"])
        g = item["goal"]
        require(g in requirements and g not in suspended, "estimate open work only")
        require(
            name not in seen and name not in book.events, "duplicate or already registered work"
        )
        seen.add(name)
        require(amounts(item["items"], unknown=True), "empty work estimate")
        rows.append(dict(item, count=1))
    balance = team.balance()
    units = set(balance).union(*(set(r["items"]) for r in rows))
    totals = {}
    for unit in sorted(units):
        free = balance.get(unit, {}).get("available")
        known = missing = 0
        for row in rows:
            v = row["items"].get(unit)
            if v is None:
                missing += row["count"]
            else:
                known += v * row["count"]
        # Unknown use cannot erase a known overrun. Never advertise the upper bound as available.
        used = balance.get(unit, {})
        ceiling = used.get("limit")
        maximum = (
            (ceiling - (used["measured"] or 0) - used["reserved"]) if ceiling is not None else None
        )
        gap = known - maximum if maximum is not None else None
        totals[unit] = dict(
            available=free,
            known=known,
            unpriced=missing,
            shortfall=None
            if gap is None or (gap <= 0 and (missing or free is None or conflicts))
            else max(0, gap),
        )
    return dict(
        forecast_sha256=fingerprint,
        disputed_roles=disputed,
        conflicts=sorted(conflicts),
        unreserved=rows,
        units=totals,
        shortfalls=[u for u, t in totals.items() if t["shortfall"]],
        unpriced_roles=sum(r["count"] for r in rows if not r["items"]),
    )
