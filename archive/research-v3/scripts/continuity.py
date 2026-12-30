"""Derive lead actions at an interruption. Never dispatch, change priorities or edit history."""
from collections import defaultdict
from pathlib import Path

from coord import active, artifacts
from research import checksum, local, require
from resources import estimate, roles_needed
from standards import evidence_key


# These are prompts for the responsible person. None authorizes execution.
STEPS = {
    "observe": "결과·호스트 상태부터 대조, 다시 보내지 않기",
    "collect": "도착한 회신과 원문의 판을 대조하고 회수",
    "adjudicate": "회수한 지적과 대조 자료를 판정",
    "recheck": "미결 이견·반례의 근거 확인과 재검증",
    "edition": "바뀐 대상판 등록과 재검토 범위 확인",
    "settle": "남은 비용과 자원 회수 근거 확인",
    "assign": "예약·선행·승인과 실제 착수 여부 확인",
    "review": "현행 판에서 부족한 검토 역할·계열 근거 확인",
    "sign": "수락권자의 판정과 독립 검토 서명 확인",
    "act": "담당자가 남은 다음 행동 진행",
    "wait": "실행 중인 담당의 다음 결과와 기한 확인",
    "blocked": "막힌 사유·해제 조건 확인",
    "dependency": "선행·하위 업무부터 확인",
    "stop": "중지 범위 유지, 이미 발생한 결과만 정리",
}
DEFERRED = {"stop", "dependency", "blocked", "wait", "observe"}


def next_tasks(team, tickets):
    """A dispute with one worker need not hide a separate returned result."""
    collect, observe = [], []
    for t in tickets:
        if (
            t["attempt"] in team.disputes
            or t["state"] in ("submitting", "unknown")
            or (t["state"] == "running" and (t["resource"] != "active" or t["stale"]))
        ):
            observe.append(t["task"])
        elif t["state"] in ("reported", "failed", "stopped"):
            collect.append(t["task"])
    return collect, observe


def action(book, g, row, tickets, coverage, mismatch, collect, observe):
    flow = book.flow
    goal = book.goals[g]
    issues = row["issues"]
    states = {x["state"] for x in tickets}
    if flow.stopped(book, g):
        return "stop"
    if collect:
        return "collect"
    # A separate uncertain attempt cannot erase a received objection.
    if any(
        task not in observe
        for (gid, _), claims in flow.team.unjudged.items()
        if gid == g
        for _, task, _, _ in claims
    ):
        return "adjudicate"
    if (
        observe
        or any(not x.startswith("budget:") for x in flow.team.runtime_blocks(g))
        or any(v.startswith(("unsettled:", "conflict:")) for v in issues)
    ):
        return "observe"
    if mismatch:
        return "edition"
    if goal["state"] == "blocked":
        return "blocked"
    if row["dependencies"]:
        return "dependency"
    if goal["gaps"] or any(v.startswith("finding:") for v in issues):
        return "recheck"
    if any(t["stale"] for t in tickets):
        return "observe"
    if states.intersection({"reserved", "queued", "retry"}):
        return "assign"
    if "running" in states:
        return "observe" if flow.team.missing_host(g) else "wait"
    if any(v.startswith(("resource:", "unmetered:")) for v in issues):
        return "settle"
    if goal["target"] and (
        "run" not in goal["needs"]
        or book.events.get(goal["latest"].get("run"), {}).get("result") == "pass"
    ):
        if coverage["remaining"] or coverage["overlapping"]:
            return "review"
        if book.events.get(goal["latest"].get("review"), {}).get("result") != "pass":
            return "sign"
    return "act"


def progress(book, start, prior, registered, rules):
    """Use first-hand event evidence. A new heading, plan or administrative note is not progress."""
    moved = defaultdict(list)
    for number, e in book.history:
        g = e.get("goal")
        if number <= start or g not in registered:
            continue
        k = e["kind"]
        if k in ("run", "verify", "apply", "use", "review"):
            if e["result"] in ("unknown", "skip") or book.goals[g]["latest"].get(k) != e["id"]:
                continue
        elif k == "board":
            if e["data"]["target"] != book.goals[g]["target"]:
                continue
            if rules.get(g, {}).get("panel") != e["id"]:
                continue
        elif k == "decision":
            if (
                g in prior
                and e["state"] == "met"
                and book.goals[g]["state"] == "met"
                and book.goals[g]["decision"] == e["id"]
            ):
                moved[g].append(e["id"])
            continue
        elif k != "resolve":
            continue
        if artifacts(e):
            moved[g].append(e["id"])
    return moved


def compare_editions(book, pairs):
    checked = {}
    for g, path in pairs:
        require(g in book.goals and g not in checked, "name one edition per existing goal")
        target = book.goals[g]["target"]
        require(target, "no recorded edition for " + g)
        path = Path(path)
        pin = checksum(local(path.parent.resolve(), path.name))
        recorded = evidence_key(book.events[target])
        checked[g] = dict(target=target, recorded=recorded, supplied=pin, match=pin == recorded)
    return checked


def overview(book, status, *, focus=None, since=None, editions=(), forecast=None):
    flow = book.flow
    team = flow.team
    require(flow.standard, "upgrade the managed study before comparing active work")
    if focus is not None:
        require(focus in book.goals, "unknown focus goal")
    if since is not None:
        require(focus and since in book.heads[1:-1], "use a focus and the prior recorded head")
    baseline = book.heads.index(since) if since else flow.direction_number
    if since:
        require(flow.pivot and flow.pivot[0] == since, "compare the same saved interruption head")
        present = flow.pivot[1]
    else:
        present = flow.open_at_direction
    # Include previously closed goals if they reopen. A repeated acceptance, on its
    # own, is evidence of progress only for a goal open when the request arrived.
    registered = {
        e["id"] for number, e in book.history if number <= baseline and e["kind"] == "goal"
    }
    moved = progress(book, baseline, present, registered, status["requirements"])
    backlog = defaultdict(list)
    latest = {}
    attention = defaultdict(list)
    for number, e in book.history:
        if e["id"] == flow.revision:
            latest.clear()
            attention.clear()
        elif number >= flow.direction_number and e["kind"] != "direction":
            g = e.get("goal", e["id"])
            latest[g] = dict(id=e["id"], kind=e["kind"], recorded=book.times[number])
            if e["kind"] in (
                "source",
                "instruction",
                "correction",
                "withdraw",
                "pause",
                "resume",
                "board",
                "collect",
                "candidate",
                "decision",
                "gap",
                "objection",
                "run",
                "resolve",
                "review",
                "use",
                "apply",
                "verify",
            ):
                attention[g].append(e["id"])
    for key, task in team.tasks.items():
        if active(task):
            attempt = team.attempts.get(task["current"])
            g = task["goal"]
            stale = bool(
                task.get("stale")
                or (task["target"] and task["target"] != book.goals[g]["target"])
                or (
                    attempt
                    and (
                        attempt.get("stale")
                        or attempt["evaluated_run"] != book.goals[g]["latest"].get("run")
                    )
                )
            )
            backlog[g].append(
                dict(
                    task=key,
                    owner=task["owner"],
                    role=task["role"],
                    state=task["state"],
                    attempt=task["current"],
                    resource=attempt["resource"] if attempt else None,
                    stale=stale,
                )
            )
    checked = compare_editions(book, editions)
    changed = {g for g, x in checked.items() if not x["match"]}
    rules = {}
    suspended = set()
    tracks = []
    queue = [row for row in status["next"] if row.get("scope") != "all"]
    shared = [item for row in status["next"] if row.get("scope") == "all" for item in row["issues"]]
    seen = {row["goal"] for row in queue}
    for gid in sorted(changed - seen):
        goal = book.goals[gid]
        queue.append(
            dict(
                goal=gid,
                owner=goal["owner"],
                priority=flow.contracts[gid]["priority"],
                next="현행 판을 고정해 재검증",
                dependencies=[],
                issues=[],
            )
        )
    for row in queue:
        g = row["goal"]
        if g in rules or g not in status["requirements"]:
            continue
        rule = status["requirements"][g]
        cover = roles_needed(book, g, rule, g in changed)
        rules[g] = dict(roles=rule["roles"], coverage=cover)
        tickets = backlog[g]
        collect, observe = next_tasks(team, tickets)
        step = action(book, g, row, tickets, cover, g in changed, collect, observe)
        if step == "stop":
            suspended.add(g)
        tracks.append(
            dict(
                goal=g,
                owner=row["owner"],
                step=step,
                priority=row["priority"],
                next=row["next"],
                dependencies=row["dependencies"],
                assigned=tickets,
                collect=collect,
                observe=observe,
                coverage=cover,
                evidence=[] if g in changed else moved.get(g, []),
            )
        )
    tracks.sort(
        key=lambda x: (
            x["step"] in DEFERRED,
            x["priority"],
            list(STEPS).index(x["step"]),
            x["goal"],
        )
    )
    work = [x for x in tracks if x["goal"] != focus and x["step"] not in DEFERRED]
    before = [x for x in work if x["goal"] in registered]
    advanced = {
        g: ids
        for g, ids in moved.items()
        if g != focus and g not in changed and not flow.stopped(book, g)
    }
    issues = []
    if since:
        if not flow.revision or flow.dirty:
            issues.append("update-direction")
        if before and not advanced:
            issues.append("return-to-open-work")
    issues.extend("changed-edition:" + g for g in sorted(changed))
    resources = estimate(book, rules, forecast, suspended)
    if forecast is not None:
        issues.extend("review-conflict:" + g for g in resources["conflicts"])
        issues.extend("shortfall:" + u for u in resources["shortfalls"])
        issues.extend("unpriced:" + u for u, t in resources["units"].items() if t["unpriced"])
        if resources["unpriced_roles"] and not resources["units"]:
            issues.append("unpriced:roles")
        issues.extend(
            "unknown-balance:" + u
            for u, r in status["costs"].items()
            if r["limit"] is not None and r["available"] is None
        )
    return dict(
        head=book.heads[-1],
        lead=team.lead,
        focus=focus,
        since=since,
        shared=shared,
        advanced=advanced,
        direction=dict(
            id=flow.revision,
            recorded=book.times.get(flow.direction_number),
            dirty=sorted(flow.dirty),
            unaddressed_sources=[i for i in flow.sources if i not in flow.effects],
            latest=latest,
            events=dict(attention),
        ),
        return_to=[x["goal"] for x in work if not x["evidence"]],
        other_actions=[x["goal"] for x in work],
        tracks=tracks,
        editions=checked,
        resources=resources,
        issues=issues,
    )


def handoff(data):
    from workflow import markdown

    who = data["lead"]
    context = data["direction"]
    lines = [
        "## 총괄이 이어갈 일",
        "",
        "- "
        + markdown(
            "총괄 "
            + who
            + " · 본문 "
            + str(context["id"] or "작성 전")
            + " · 갱신 대상 "
            + (", ".join(context["dirty"]) or "없음")
        ),
    ]
    for row in data["tracks"]:
        positions = ", ".join(r + " " + str(v) for r, v in row["coverage"]["remaining"].items())
        stages = [row["goal"], row["owner"], STEPS[row["step"]]]
        if positions and row["step"] != "stop":
            stages.append("추가 역할 " + positions)
        if row["coverage"]["family_gap"] and row["step"] != "stop":
            stages.append("관측 계열 부족 " + str(row["coverage"]["family_gap"]))
        if row["coverage"]["conflicts"]:
            stages.append("검토 정보 충돌 · 단위별 부족분 재확인")
        if row["coverage"]["disputed_roles"]:
            stages.append("비용 계산 보류 " + ", ".join(row["coverage"]["disputed_roles"]))
        if row["collect"]:
            stages.append("회수 대상 " + ", ".join(row["collect"]))
        if row["observe"]:
            stages.append("재발급 없이 조회 " + ", ".join(row["observe"]))
        if row["assigned"]:
            stages.append(", ".join(t["owner"] + " " + t["state"] for t in row["assigned"]))
        lines.append("- " + markdown(" · ".join(stages)))
    if not data["tracks"]:
        lines.append("- 열린 목표 없음. 전체 수락 여부는 별도 확인")
    return "\n".join(lines)
