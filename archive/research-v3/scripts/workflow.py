"""The shared coordinator. Data is replayed from Study batches, never an external queue."""
from collections import defaultdict
import html
import re
from research import require, obj, label, string
from coord import Coordinator, TYPES, QUIET, keys, artifacts, identity

from standards import (
    STANDARD,
    PANEL,
    verify_rule,
    promote,
    require_current_review,
    completion_issues,
)

CONTROL = TYPES + ("charter", "source", "direction", "contract", "upgrade")
CHANNELS = ("original", "followup", "correction", "side", "independent", "comment", "insight")
FIELDS = ("현재 작업", "왜 이 작업인가", "확인한 범위", "다음 결정", "진행 범위")
INTRO = ("전체 목표와 단계별 완료 조건", "총괄이 매번 확인할 일")
REASONING = "현장에서 확인할 여섯 가지 판단"
QUESTIONS = ("처음 찾을 자료", "관계의 의미", "조사 종료 조건", "주장을 지지하는 범위", "판단과 수락의 책임", "개선과 철회")
MATERIAL = ("instruction", "correction", "withdraw", "candidate", "plan", "pause", "resume")
EDITORS = ("charter", "source", "direction", "contract", "upgrade")


def markdown(value):
    s = html.escape(str(value)).replace("\n", " ").replace("\r", " ")
    return re.sub(r"([\\|\[\]\x60*_])", r"\\\1", s)


def links(doc, known, goals=None):
    require(
        not re.search(r"!\[|<\s*(?:script|img|iframe)\b", doc, re.I),
        "embed only curated source links",
    )

    def render(m):
        key = m[2]
        prefix, sep, dest = key.partition(":")
        if prefix == "current":
            require(goals and dest in goals, "unknown current goal")
            row = goals[dest]
            require(
                row["decision"] and row["decision"] == row["last"],
                "update this goal's decision first",
            )
            dest = row["decision"]
        elif prefix == "past":
            require(dest in known, "unknown historical event")
        else:
            require(prefix == "event", "use event:, current: or past:")
        require(sep and dest in known, "link to an existing record")
        return "[" + markdown(m[1]) + "](#ref-" + dest + ")"

    return re.sub(r"\[([^\]\n]*)\]\(([^)\n]+)\)", render, doc)


def check_references(text, book):
    for rid in re.findall(r"\]\(event:([^)]+)\)", text):
        ref = book.events.get(rid)
        if ref and ref["kind"] == "decision":
            state = book.goals[ref["goal"]]
            require(
                state["decision"] == rid and state["last"] == rid,
                "outdated decision: use current:GOAL or past:EVENT explicitly",
            )


def fields_in(body, fields):
    for field in fields:
        rows = re.findall(r"^- " + field + r"[ \t]*·[ \t]*([^\n]*)$", body, re.M)
        require(len(rows) == 1 and rows[0].strip(), "missing or repeated current field " + field)


def narrative(text, known, titles, goals=None, writing=False):
    require(text.startswith("# ") and not re.search(r"\{\{[^}]+}}", text), "fill the manuscript")
    headings = list(re.finditer(r"^## ([^\n]+)$", text, re.M))
    require(
        len(headings) >= 12 and headings[0][1].strip() == "현재 판단",
        "keep current judgment and the eleven core chapters",
    )
    current = text[headings[0].end() : headings[1].start()]
    # Pre-upgrade records must still reproduce the exact view they sealed.
    full = writing or headings[1][1].strip() == INTRO[0]
    if full:
        fields_in(current, (*FIELDS, "최종 복원 확인"))
        require(
            len(headings) >= 15
            and tuple(h[1].strip() for h in headings[1:3]) == INTRO
            and headings[-1][1].strip() == REASONING,
            "keep the two coordinator sections and six judgments",
        )
        for n in (1, 2):
            require(
                text[headings[n].end() : headings[n + 1].start()].strip(),
                "empty coordinator section",
            )
        fields_in(text[headings[-1].end() :], QUESTIONS)
        body = headings[3:-1]
        end = headings[-1].start()
    else:
        for field in FIELDS:
            rows = re.findall(r"^- " + field + r"\s*·\s*(.+)$", current, re.M)
            require(
                len(rows) == 1 and rows[0].strip(), "missing or repeated current field " + field
            )
        body = headings[1:]
        end = len(text)
    new = []
    for n, h in enumerate(body, 1):
        title = h[1].strip()
        require(
            title.startswith(str(n) + ". ")
            and text[h.end() : (body[n].start() if n < len(body) else end)].strip(),
            "missing, empty or reordered chapter " + str(n),
        )
        new.append(title)
    require(new[: len(titles)] == titles, "historical chapter title removed or reordered")
    return links(text, known, goals), current.strip(), new, full


class Workflow:
    def __init__(self):
        self.team = None
        self.standard = None
        self.session = None
        self.inputs = {}
        self.replayed = set()
        self.trials = {}
        self.affected = defaultdict(set)
        self.sources = {}
        self.catalog = []
        self.contracts = {}
        self.chapters = []
        self.text = self.current = self.brief_text = ""
        self.changes = []
        self.dirty = set()
        self.effects = {}
        self.by_goal = defaultdict(list)
        self.relations = defaultdict(set)
        self.full = False
        self.revision = None
        self.direction_number = 0
        self.open_at_direction = set()
        self.pivot = None

    @staticmethod
    def open_goals(book):
        return {g for g, row in book.goals.items() if row["state"] not in ("met", "withdrawn")}

    def scope(self, book):
        return dict(
            **(dict(standard=self.standard) if self.standard else {}),
            **(dict(session=self.session) if self.session else {}),
            lead=self.team.lead,
            models=self.team.models,
            limits=self.team.limits,
            contracts=self.contracts,
            goals=[
                dict(
                    id=gid,
                    text=book.events[gid]["text"],
                    origin=book.events[gid]["origin"],
                    criterion=book.events[gid]["criterion"],
                    needs=g["needs"],
                    parent=g["parent"],
                    **(
                        dict(owner=book.events[gid]["by"], next=book.events[gid]["next"])
                        if self.full
                        else {}
                    ),
                )
                for gid, g in book.goals.items()
            ],
            sources=[
                dict(
                    id=i,
                    channel=s["channel"],
                    goals=s["goals"],
                    files=s["files"],
                    origin=s["origin"],
                    supersedes=s["supersedes"],
                    parts=[f["part"] for f in book.events[i]["files"]],
                )
                for i, s in self.sources.items()
            ],
        )

    def bind(self, a, b):
        self.relations[a].add(b)

    def owner(self, e):
        self.team.lead_only(e)

    def register(self, book, e, d):
        g = e["goal"]
        obj(d, "after priority approval reviews families controls", "goal contract")
        after = keys(d["after"], "prerequisite goals")
        require(g not in after and all(x in book.goals for x in after), "bad prerequisite")
        require(g not in self.contracts, "keep original gate; add a supplementary goal")
        for f in ("priority", "reviews", "families"):
            require(type(d[f]) is int and d[f] >= 0, "nonnegative priority or review count")
        require(d["families"] <= d["reviews"], "family count exceeds required reviewers")
        label(d["approval"])
        require(
            set(keys(d["controls"], "controls"))
            <= {"experiment", "product", "audit", "screen", "overlap", "critic", "improvement"},
            "unknown control",
        )
        if d["reviews"]:
            require("review" in book.goals[g]["needs"], "require review in goal")
        if "experiment" in d["controls"]:
            require("run" in book.goals[g]["needs"], "experiment requires run")
        if "overlap" in d["controls"]:
            require("product" in d["controls"], "link overlap to the observed delivery")
        if "product" in d["controls"]:
            require(
                {"apply", "verify", "use"} <= set(book.goals[g]["needs"]),
                "delivery requires apply, verify and use",
            )
        if self.standard:
            verify_rule(book, g, d)
        self.contracts[g] = d
        stack = list(after)
        seen = set()
        while stack:
            item = stack.pop()
            require(item != g, "circular dependency")
            if item not in seen:
                seen.add(item)
                stack.extend(self.contracts.get(item, {}).get("after", []))
                stack.extend(book.goals[item]["children"])

    def dependencies(self, book, gid):
        dep = self.contracts.get(gid, {}).get("after", [])
        return [x for x in dep if book.goals[x]["state"] != "met" or book.paused(x)]

    def propagate(self, book, changed, eid):
        """A new prerequisite cannot silently validate old work, including indirect dependents."""
        if not self.standard:
            return
        impacted = set(changed)
        for g in tuple(impacted):
            impacted.update(book.ancestors(g))
        queue = list(impacted)
        while queue:
            before = queue.pop()
            for gid, spec in self.contracts.items():
                if gid in impacted or before not in spec["after"]:
                    continue
                for item in book.ancestors(gid):
                    if item in impacted:
                        continue
                    queue.append(item)
                    impacted.add(item)
                    self.affected[eid].add(item)
                    row = book.goals[item]
                    if row["state"] == "withdrawn" or (
                        row["plan"] is None
                        and not row["latest"]
                        and not row["target"]
                        and not row["decision"]
                    ):
                        continue
                    for task in self.team.tasks.values():
                        if task["goal"] == item:
                            task["stale"] = True
                    row.update(
                        state="open",
                        last=eid,
                        plan=None,
                        target=None,
                        latest={},
                        next="선행 목표의 새 판단을 대조하고 이에 의존한 단계 재검증",
                    )
                    self.dirty.add(item)
                    self.team.invalidate({item})

    def live_gate(self, book, g):
        require(
            not self.team.gaps(g)
            and not self.team.runtime_blocks(g)
            and not self.team.missing_host(g),
            "outstanding assignments, conflicting host state, resources or accounting",
        )
        require(not self.dependencies(book, g), "prerequisite incomplete")

    def observe(self, book, e):
        if not self.team:
            return
        k, i = e["kind"], e["id"]
        g = e.get("goal", i)
        if k == "handoff":
            self.by_goal[g].append(i)
            for ref in e.get("refs", []):
                self.bind(ref, i)
            return
        if self.standard:
            self.propagate(book, {g}, i)
            if k in ("plan", "candidate", "run", "decision"):
                for dep in self.contracts.get(g, {}).get("after", []):
                    current = book.goals[dep]["decision"]
                    if current:
                        self.bind(current, i)
            if k in ("plan", "candidate", "withdraw", "correction", "instruction"):
                for t in self.team.tasks.values():
                    if t["goal"] == g and t["target"] is not None:
                        t["stale"] = True
            if k in ("run", "review", "verify", "apply", "use"):
                self.team.invalidate({g})
            for parent in book.ancestors(g):
                if parent != g:
                    book.goals[parent]["target"] = None
        if k in MATERIAL or k in ("run", "review", "objection", "gap"):
            self.team.invalidate([gid for gid in book.goals if g in book.ancestors(gid)])
        for q in book.ancestors(g):
            if q != g:
                self.team.invalidate({q})
        self.dirty.update(book.ancestors(g))
        if k == "goal":
            self.by_goal[i] = []
            if e.get("parent"):
                self.bind(e["parent"], i)
        if k in ("instruction", "correction", "withdraw", "pause", "resume"):
            self.add_source(
                e,
                dict(
                    channel="correction" if k == "correction" else "followup",
                    goals=[g],
                    origin=e["origin"],
                    supersedes=[],
                ),
            )
        for ref in e.get("refs", []):
            self.bind(ref, i)
        if k in ("run", "review", "apply", "verify", "use"):
            self.bind(e["target"], i)
        self.by_goal[g].append(i)

    def add_source(self, e, d):
        obj(d, "channel goals origin supersedes", "source record")
        require(
            d["channel"] in CHANNELS and string(d["origin"], "source location") and artifacts(e),
            "attach authorized source bytes and origin",
        )
        keys(d["goals"], "mapped goals")
        require(e["goal"] in d["goals"], "unmapped source goal")
        for ref in keys(d["supersedes"], "superseded sources"):
            require(ref in self.sources and ref in e.get("refs", []), "unknown superseded input")
        if self.session in d["supersedes"]:
            self.session = e["id"]
        self.sources[e["id"]] = dict(d, files=[f["sha256"] for f in e["files"]])
        self.dirty.update(d["goals"])

    def update(self, book, e, number):
        k, i, g = e["kind"], e["id"], e["goal"]
        d = e["data"]
        require(isinstance(d, dict), "operational data object required")
        if k == "charter":
            self.standard = d.get("standard")
            if self.standard is not None or book.writing:
                require(self.standard == STANDARD, "use lead prepare for new studies")
            obj(
                d,
                "sources models limits"
                + (" standard" if self.standard else "")
                + (" session" if self.standard and "session" in d else ""),
                "charter",
            )
            if "session" in d:
                self.session = label(d["session"])
            require(
                self.team is None and g == next(iter(book.goals)) and artifacts(e),
                "pin the original instructions once on the top goal",
            )
            self.catalog = keys(d["sources"], "ordered initial source IDs")
            require(self.catalog, "declare initial source inventory")
            self.team = Coordinator(d, e["by"])
            self.team.standard = self.standard
            self.dirty.update(book.goals)
            for row in book.goals.values():
                if row["state"] == "met":
                    row["state"] = "open"
                    row["next"] = "운영 기준에 맞춰 다시 검증"
                    row["latest"] = {}
            for n, old in book.history:
                if old["kind"] == "instruction" and artifacts(old):
                    self.add_source(
                        old,
                        dict(
                            channel="original",
                            goals=[old["goal"]],
                            origin=old["origin"],
                            supersedes=[],
                        ),
                    )
                for ref in old.get("refs", []):
                    self.bind(ref, old["id"])
                self.by_goal[old.get("goal", old["id"])].append(old["id"])
        else:
            require(self.team, "declare the charter first")
            if k in EDITORS:
                self.owner(e)
            if book.writing and not self.standard:
                require(
                    k in ("upgrade", *QUIET), "upgrade the legacy agreement before new activity"
                )
            if k == "upgrade":
                from study import encode

                obj(d, "standard previous", "upgrade")
                require(
                    not self.standard
                    and d["standard"] == STANDARD
                    and d["previous"] == book.heads[-1]
                    and not any(n == number for n, _ in book.history)
                    and g == next(iter(book.goals)),
                    "upgrade one new revision on the original head",
                )
                require(
                    {v["last"] for v in book.goals.values()} <= set(e["refs"]),
                    "link prior obligations",
                )
                pin = book.attachments[e["files"][0]["sha256"]]
                from research import parse

                require(
                    encode(parse(pin.read_text(encoding="utf8"))) == encode(self.scope(book)),
                    "wrong previous inventory",
                )
                require(len(e["files"]) in (1, 2), "unexpected upgrade source")
                extra = (
                    {}
                    if len(e["files"]) == 1
                    else parse(book.attachments[e["files"][1]["sha256"]].read_text(encoding="utf8"))
                )
                promote(book, extra)
                self.reopen(book, set(book.goals), i, True)
            elif k == "contract":
                self.register(book, e, d)
            elif k == "source":
                require(all(x in book.goals for x in d.get("goals", [])), "source target missing")
                self.add_source(e, d)
                self.team.invalid.update(d["supersedes"])
                affected = set(d["goals"])
                for old in d["supersedes"]:
                    affected.update(self.sources[old]["goals"])
                revoke = bool(d["supersedes"] or d["channel"] == "correction")
                if revoke:
                    self.team.invalid.update(
                        k
                        for k, r in book.events.items()
                        if r.get("goal") in affected
                        and r["kind"] in ("instruction", "correction", "resume")
                    )
                self.reopen(
                    book, affected, i, reset=revoke or bool(self.standard and self.revision)
                )
                self.propagate(book, affected, i)
            elif k == "direction":
                self.edit(book, e, d, number)
            else:
                if k not in QUIET:
                    require(not self.stopped(book, g), "paused or withdrawn scope")
                if k in ("launch", "intent", "submit"):
                    if k == "intent":
                        if self.standard:
                            self.live_gate(book, g)
                            require(
                                not any(
                                    book.goals[n]["state"] not in ("met", "withdrawn")
                                    for n in book.goals[g]["children"]
                                ),
                                "open child work",
                            )
                        self.review_gate(book, e, g, self.contracts[g])
                        require(
                            not self.team.gaps(g), "unsettled prerequisites before external action"
                        )
                    require(
                        g in self.contracts and not self.dependencies(book, g),
                        "contract or prerequisite needed",
                    )
                self.team.apply(book, e, d, book.times[number])
                if self.standard:
                    if k == "collect" and d["disposition"] == "accepted":
                        task = self.team.tasks[self.team.attempts[d["attempt"]]["task"]]
                        if task["role"] in PANEL:
                            self.team.invalidate({g})
                            for phase in ("review", "verify", "use", "apply"):
                                book.goals[g]["latest"].pop(phase, None)
                    if k == "board":
                        self.team.invalidate({g})
                        for phase in ("review", "verify", "use", "apply"):
                            book.goals[g]["latest"].pop(phase, None)
                    if k == "signal" and self.team.reports.get(i, {}).get("status") == "conflict":
                        self.reopen(book, {g}, i, True)
                        self.propagate(book, {g}, i)
                    if k in ("task", "board", "intent"):
                        self.propagate(book, {g}, i)
                    if k in (
                        "budget",
                        "grant",
                        "revoke",
                        "consent",
                        "submit",
                        "receipt",
                        "charge",
                        "reconcile",
                        "launch",
                    ):
                        for event in e.get("refs", []):
                            self.bind(event, i)
                if (k == "task" or k == "board" or k == "intent") and book.goals[g][
                    "state"
                ] == "met":
                    self.reopen(book, {g}, i, reset=False)
        for r in e.get("refs", []):
            self.bind(r, i)
        if k in ("task", "board", "consent", "grant", "intent") and d.get("target"):
            self.bind(d["target"], i)
        # Source membership is a label, not a backwards dependency onto its original goal.
        self.by_goal[g].append(i)
        if k != "direction":
            self.dirty.update(book.ancestors(g))

    def reopen(self, book, goals, eid, reset):
        affected = set()
        for gid in goals:
            affected.update(book.ancestors(gid))
            if reset:
                book.goals[gid].update(target=None, plan=None)
                if self.standard:
                    for t in self.team.tasks.values():
                        if t["goal"] == gid:
                            t["stale"] = True
        self.dirty.update(affected)
        self.team.invalidate(affected)
        for gid in affected:
            a = book.goals[gid]
            if a["state"] != "withdrawn":
                a.update(state="open", last=eid)
                if self.revision:
                    a["next"] = "새 근거와 기존 결정 대조"
                if reset or gid not in goals:
                    a["latest"] = {}
                if eid not in a["pending"]:
                    a["pending"].append(eid)

    def stopped(self, book, g):
        return book.paused(g) or any(book.goals[k]["withdrawal"] for k in book.ancestors(g))

    def edit(self, book, e, d, n):
        obj(d, "goals effects next", "direction change")
        require(
            e["goal"] == next(iter(book.goals)) and artifacts(e),
            "attach the lead's full manuscript",
        )
        touched = set(keys(d["goals"], "changed decisions"))
        require(
            touched and self.dirty <= touched <= book.goals.keys(),
            "include every affected goal and its ancestors, missing "
            + ", ".join(sorted(self.dirty - touched)),
        )
        require(
            isinstance(d["effects"], dict) and d["effects"].keys() <= self.sources.keys(),
            "unknown source effect",
        )
        for key, effect in d["effects"].items():
            string(effect, "explain how the source changed or preserved the decision")
            self.effects[key] = effect
        unseen = self.sources.keys() - self.effects.keys()
        require(not unseen, "unreconciled source " + ", ".join(sorted(unseen)))
        require(set(d["effects"]) <= set(e.get("refs", [])), "link each new source judgment")
        require(
            list(self.sources)[: len(self.catalog)] == self.catalog,
            "initial source order or coverage mismatch",
        )
        require(
            any(s["channel"] == "original" for s in self.sources.values()),
            "original request not recorded",
        )
        if self.session is not None:
            sel = self.sources.get(self.session)
            require(
                sel
                and sel["channel"] in ("original", "followup", "correction")
                and next(iter(book.goals)) in sel["goals"]
                and len(sel["files"]) == 1,
                "the current session must reference the full root objective",
            )
        require(set(book.goals) == set(self.contracts), "goal contract missing")
        covered = set(x for src in self.sources.values() for x in src["goals"])
        require(book.initial_goals <= covered, "not all original goals mapped to input")
        for gid in touched:
            goal = book.goals[gid]
            require(goal["last"] in e.get("refs", []), "cite the current record of " + gid)
            if goal["decision"] and goal["last"] == goal["decision"]:
                self.bind(goal["decision"], e["id"])
        chapter = book.attachments[e["files"][0]["sha256"]].read_text(encoding="utf-8")
        if book.writing:
            check_references(chapter, book)
        content, current, titles, self.full = narrative(
            chapter, book.events, self.chapters, book.goals, writing=book.writing
        )
        require(
            current != self.current,
            "update the current judgment including the reason for retaining it",
        )
        self.text, self.current, self.chapters = content, current, titles
        self.brief_text = re.sub(
            r"\[([^\]]+)\]\(#ref-([^)]+)\)", r"\1 (\2)", links(current, book.events, book.goals)
        )
        self.changes.append((n, e["id"], d["goals"], e["text"], string(d["next"], "next action")))
        self.revision = e["id"]
        self.direction_number = n
        self.open_at_direction = self.open_goals(book)
        self.dirty.clear()

    def before(self, book, e):
        if not self.team or e["kind"] == "goal":
            return
        k, g = e["kind"], e["goal"]
        goal = book.goals[g]
        if book.writing and not self.standard:
            require(
                k in ("pause", "withdraw", "note", "gap", "objection", "handoff"),
                "legacy work needs reassessment",
            )
        if k == "assignment":
            raise ValueError("use a tracked task in a managed project")
        if self.standard:
            if k in ("resume", "withdraw") or (k == "instruction" and goal["withdrawal"]):
                require(
                    identity(e["by"]) == identity(self.contracts[g]["approval"]) and artifacts(e),
                    "named current authority required for a change of scope or resumption",
                )
            if k in ("plan", "candidate"):
                require(g in self.contracts, "register obligations before choosing a plan")
                require(not self.dependencies(book, g), "prerequisite not ready")
                if k == "candidate":
                    require(
                        goal["plan"] and goal["plan"] in e.get("refs", []),
                        "candidate must cite its active plan",
                    )
                    require(
                        e.get("files") and e["files"][0]["sha256"] in artifacts(e),
                        "first file must identify a non-empty subject",
                    )
                else:
                    require(
                        all(
                            book.goals[dep]["decision"] in e.get("refs", [])
                            for dep in self.contracts.get(g, {}).get("after", [])
                        ),
                        "name current prerequisite decisions",
                    )
            if k in ("run", "verify", "review", "apply", "use"):
                require(e["target"] in e.get("refs", []), "link the examined candidate")
                if e["result"] == "pass":
                    require(
                        k not in ("apply", "use") or "product" in self.contracts[g]["controls"],
                        "record implementation under a product goal",
                    )
                    require(not self.dependencies(book, g), "prerequisite incomplete")
                    current = goal["latest"]
                    requires = []
                    if k == "review":
                        require_current_review(book, e)
                        if "run" in goal["needs"]:
                            requires.append("run")
                    if k in ("apply", "use") or (
                        k == "verify" and "product" in self.contracts[g]["controls"]
                    ):
                        self.live_gate(book, g)
                        requires.append("review")
                    if k == "verify" and "apply" in goal["needs"]:
                        requires.append("apply")
                    if k == "use":
                        requires.extend(["apply", "verify"])
                    if k == "verify" and "run" in goal["needs"]:
                        requires.append("run")
                    for stage in requires:
                        prev = current.get(stage)
                        require(
                            prev and prev in e["refs"] and book.events[prev]["result"] == "pass",
                            "missing earlier passing " + stage,
                        )
            if k == "decision" and e["state"] == "met":
                self.live_gate(book, g)
                verify_rule(book, g, self.contracts[g])
                if "experiment" in self.contracts[g]["controls"]:
                    from standards import adoption

                    adoption(book, e)
                else:
                    require("conclusion" not in e, "no comparison on this goal")
                require(
                    goal["target"]
                    and identity(e["by"]) != identity(book.events[goal["target"]]["by"]),
                    "author may not give final acceptance",
                )
                require(
                    all(
                        book.goals[dep]["decision"] in e.get("refs", [])
                        for dep in self.contracts[g]["after"]
                    ),
                    "name prerequisite decisions",
                )
        if k in ("apply", "use", "decision", "run", "verify", "review"):
            if k == "review" and e["result"] == "pass":
                require(
                    identity(e["by"]) != identity(self.contracts[g]["approval"]),
                    "review must not be signed by the final approver",
                )
            rule = self.contracts.get(g)
            require(rule, "missing project contract")
            if k == "decision" and e["state"] in ("met", "withdrawn"):
                require(identity(e["by"]) == identity(rule["approval"]), "incorrect final approver")
                require(not self.team.gaps(g), "outstanding assignments, resources or accounting")
                if e["state"] == "met":
                    require(not self.dependencies(book, g), "prerequisite incomplete")
                    self.review_gate(book, e, g, rule)
            if (
                k in ("apply", "use")
                or (self.standard and k == "verify" and "product" in rule["controls"])
            ) and e["result"] == "pass":
                require(not self.dependencies(book, g) and not goal["gaps"], "open conditions")
                if "review" in goal["needs"]:
                    r = goal["latest"].get("review")
                    require(
                        r and r in e.get("refs", []) and book.events[r]["result"] == "pass",
                        "check the reviewed edition before adoption",
                    )
                self.review_gate(book, e, g, rule)
            if (
                k == "run"
                and "experiment" in rule["controls"]
                and (self.standard or e["result"] == "pass")
            ):
                from experiment import evidence, VERSION

                if self.standard and e["result"] != "pass":
                    from research import parse

                    try:
                        meta = parse(
                            book.attachments[e["files"][0]["sha256"]].read_text(encoding="utf8")
                        )
                    except (ValueError, KeyError, IndexError):
                        meta = None
                    if isinstance(meta, dict) and meta.get("format") == VERSION:
                        evidence(book, e)
                    else:
                        self.team.trial_usage[e["id"]] = {
                            k: (None, 1) for k in self.team.limits or {"calls": None}
                        }
                else:
                    evidence(book, e)
            if k != "decision" and e["result"] == "pass":
                if k in ("apply", "use", "verify") and "product" in rule["controls"]:
                    from product import evidence

                    evidence(book, e)
                    if k == "use" and "overlap" in rule["controls"]:
                        from overlap import evidence as coverage

                        coverage(book, e)
        if k == "decision":
            require(
                identity(e["by"])
                in (identity(self.team.lead), identity(self.contracts[g]["approval"])),
                "coordinator or decision authority required",
            )

    def review_gate(self, book, e, g, rule):
        controls = rule["controls"]
        if self.standard:
            verify_rule(book, e["goal"], rule)
        if not rule["reviews"] and not {"audit", "screen"}.intersection(controls):
            return
        v = book.goals[g]["target"]
        last = next(
            (
                (key, b)
                for key, b in reversed(list(self.team.batches.items()))
                if b["goal"] == g and b["target"] == v
            ),
            None,
        )
        require(last and last[0] in e.get("refs", []), "cite collected findings for this edition")
        key, b = last
        require(b["run"] == book.goals[g]["latest"].get("run"), "board precedes latest run")
        require(
            not b["pending"]
            and b["roles"].get("reviewer", 0) >= rule["reviews"]
            and b["observed_families"] >= rule["families"],
            "unresolved findings or insufficient reviews",
        )
        if rule["reviews"]:
            rid = book.goals[g]["latest"].get("review")
            require(
                rid and identity(book.events[rid]["by"]) in b["actors"],
                "review must correspond to the collected panel",
            )
        if self.standard:
            from standards import accepted_reports

            require(
                accepted_reports(book, g) == set(book.events[key]["data"]["reports"]),
                "new review received; adjudicate the complete set",
            )
            require(
                key in book.events[rid].get("refs", [])
                and identity(book.events[rid]["by"]) in b["signers"],
                "current reviewer must cite the independent panel",
            )
            if "critic" in controls:
                require(b["roles"].get("critic", 0), "separate counterargument required")
            require(
                all(
                    self.team.tasks[t]["receipt"] in book.events[key]["refs"]
                    for t in book.events[key]["data"]["reports"]
                ),
                "stale panel receipt",
            )
        if "audit" in controls:
            require(b["roles"].get("auditor", 0), "separate audit required")
        if "screen" in controls:
            require(b["roles"].get("screen", 0), "separate user-surface review required")

    def late(self, book):
        return [k for k, v in self.team.reports.items() if v["status"] == "late"]

    def issues(self, book):
        missing = ["direction:" + x for x in sorted(self.dirty)]
        if not self.revision:
            missing.append("no-current-manuscript")
        for goal, g in book.goals.items():
            if goal not in self.contracts:
                missing.append("contract:" + goal)
            if g["state"] == "met":
                if self.dependencies(book, goal):
                    missing.append("changed-prerequisite:" + goal)
                if goal in self.contracts:
                    try:
                        self.review_gate(
                            book, book.events[g["decision"]], goal, self.contracts[goal]
                        )
                    except ValueError:
                        missing.append("panel:" + goal)
        if self.standard:
            for goal, row in book.goals.items():
                missing.extend("unresolved:" + goal + ":" + v for v in sorted(row["gaps"]))
                if row["state"] != "withdrawn" and (
                    not row.get("latest", {}).get("review")
                    or book.events[row["latest"]["review"]].get("result") != "pass"
                ):
                    missing.append("review-required:" + goal)
        return sorted(set(missing + self.team.gaps() + completion_issues(book)))

    def worklist(self, book):
        todo = []
        for goal, g in book.goals.items():
            priority = self.contracts.get(goal, {}).get("priority", 0)
            missing = self.dependencies(book, goal)
            current = [
                x
                for x, t in self.team.tasks.items()
                if t["goal"] == goal and t["state"] not in ("accepted", "rejected", "cancelled")
            ]
            incomplete = [
                key for key in g["children"] if book.goals[key]["state"] not in ("met", "withdrawn")
            ]
            action = g["next"]
            if (
                self.standard
                and g["state"] not in ("met", "withdrawn")
                and not self.stopped(book, goal)
            ):
                if not g["plan"]:
                    action = "계획과 필수 검토 역할 확인 · " + action
                elif g["target"] and "review" not in g["latest"]:
                    action = "현행 판 독립 검토·지적 판정 필요 · " + action
            if g["withdrawal"] and g["state"] == "withdrawn":
                continue
            if self.stopped(book, goal):
                state = "stopped"
            elif self.team.gaps(goal) or (self.standard and g["gaps"]):
                state = "reconcile"
            elif missing or incomplete:
                state = "prerequisite"
            elif goal in self.dirty or not self.revision:
                state = "update"
            elif g["state"] in ("blocked", "unverified"):
                state = "resolve"
            elif g["state"] in ("met", "withdrawn"):
                continue
            else:
                state = "owner-action"
            todo.append(
                dict(
                    goal=goal,
                    owner=g["owner"],
                    priority=priority,
                    state=state,
                    next=action,
                    dependencies=missing + incomplete,
                    tasks=current,
                    issues=self.team.gaps(goal)
                    + (
                        ["unresolved:" + goal + ":" + v for v in sorted(g["gaps"])]
                        if self.standard
                        else []
                    ),
                )
            )
        if not self.standard:
            for row in todo:
                row["issues"].append("legacy:review-required")
            for key in book.goals:
                if key not in {r["goal"] for r in todo} and book.goals[key]["state"] != "withdrawn":
                    todo.append(
                        dict(
                            goal=key,
                            owner=self.team.lead,
                            state="reconcile",
                            priority=0,
                            dependencies=[],
                            tasks=[],
                            issues=["legacy:review-required"],
                            next="구판의 근거를 보존하고 독립 검토 조건으로 새 판 열기",
                        )
                    )
        global_items = self.issues(book) if not self.standard else self.team.gaps()
        missing = sorted(set(global_items) - {item for row in todo for item in row["issues"]})
        if missing:
            todo.append(
                dict(
                    goal=next(iter(book.goals)),
                    owner=self.team.lead,
                    priority=0,
                    state="reconcile",
                    next="전체 배정 목록과 원자료·미결 상태 대조",
                    **(dict(scope="all") if self.standard else {}),
                    dependencies=[],
                    tasks=[],
                    issues=missing,
                )
            )
        order = ["reconcile", "owner-action", "resolve", "update", "prerequisite", "stopped"]
        return sorted(todo, key=lambda r: (order.index(r["state"]), r["priority"], r["goal"]))

    def trace(self, book, token):
        require(token in book.events, "unknown event")
        back = defaultdict(set)
        for key, v in self.relations.items():
            for dst in v:
                back[dst].add(key)

        def walk(graph):
            seen = set([token])
            frontier = [token]
            while frontier:
                for new in graph.get(frontier.pop(), ()):
                    if new not in seen:
                        seen.add(new)
                        frontier.append(new)
            return [r for r in book.events if r in seen and r != token]

        related = walk(self.relations)
        affected = {book.events[k].get("goal", k) for k in related}
        affected.update(self.sources.get(token, {}).get("goals", []))
        for event in [token, *related]:
            affected.update(self.affected.get(event, ()))
        return dict(
            event=token, upstream=walk(back), downstream=related, affected_goals=sorted(affected)
        )

    def outstanding(self, book):
        from standards import panel_topics, latest_panel, accepted_reports

        requirements = {}
        for gid, rule in self.contracts.items():
            row = book.goals[gid]
            if row["state"] == "withdrawn":
                continue
            roles = {"reviewer": rule["reviews"]}
            for kind, role in (("audit", "auditor"), ("critic", "critic"), ("screen", "screen")):
                if kind in rule["controls"]:
                    roles[role] = 1
            key, verified = latest_panel(book, gid)
            if key and (
                verified["run"] != row["latest"].get("run")
                or set(book.events[key]["data"]["reports"]) != accepted_reports(book, gid)
            ):
                key = None
            requirements[gid] = dict(
                approval=rule["approval"],
                roles=roles,
                checks={r: sorted(panel_topics(rule, r)) for r in roles},
                minimum_families=rule["families"],
                panel=key,
                open_stages=[
                    k
                    for k in row["needs"]
                    if k not in row["latest"] or book.events[row["latest"][k]]["result"] != "pass"
                ],
            )
        return requirements

    def status(self, book, **options):
        status = dict(
            **(
                dict(standard=self.standard, requirements=self.outstanding(book))
                if self.standard
                else {}
            ),
            manuscript=self.revision,
            source_count=len(self.sources),
            checks=self.issues(book),
            dispatches={
                key: {
                    field: row.get(field)
                    for field in (
                        "task",
                        "host",
                        "run",
                        "remote",
                        "state",
                        "resource",
                        "model",
                        "model_source",
                        "runtime",
                        "family",
                        "actual_family",
                        "retry",
                        "charge",
                    )
                }
                for key, row in self.team.attempts.items()
            },
            next=self.worklist(book),
            costs=self.team.balance(),
            late=self.late(book),
            tasks={i: t["state"] for i, t in self.team.tasks.items()},
            panels=self.team.batches,
            actions={i: v["state"] for i, v in self.team.intents.items()},
        )
        if self.standard or options:
            from continuity import overview

            guide = overview(book, status, **options)
            status = {"continuity": guide, **status}
        return status

    def render(self, book):
        text = self.text.rstrip() if self.text else "# 현재 판단 작성 전"

        # Only trusted event IDs may become links. Other cell content stays escaped.
        def link(key):
            require(key in book.events, "unknown event in operating table")
            return "[" + markdown(key) + "](#ref-" + key + ")"

        if self.full:
            requests = " · ".join(
                link(k) for k, v in self.sources.items() if v["channel"] == "original"
            )
            header = "## " + INTRO[0]
            text = re.sub(
                r"^##[ \t]+" + re.escape(INTRO[0]) + r"[ \t]*$",
                lambda _: header + "\n\n최초 지시 " + requests,
                text,
                count=1,
                flags=re.M,
            )
        lines = [text, "", "기록판 " + book.heads[-1], ""]
        if self.dirty:
            lines += ["**본문과 대조가 필요한 목표**  " + ", ".join(sorted(self.dirty)), ""]

        def table(title, columns, rows, references=None):
            lines.extend(
                [
                    "## " + title,
                    "",
                    "| " + " | ".join(columns) + " |",
                    "|" + ("---|" * len(columns)),
                ]
            )
            for index, row in enumerate(rows):
                cells = list(map(markdown, row))
                if self.full and references:
                    for col, target in references[index].items():
                        cells[col] = target
                lines.append("| " + " | ".join(cells) + " |")
            lines.append("")

        def goal_links(g):
            item = g["decision"]
            ref = link(item) + " " + markdown(book.events[item]["text"]) if item else "미판정"
            if item and item != g["last"]:
                ref = "직전 판단 " + ref
            deps = ", ".join(link(k) for k in self.contracts.get(g["id"], {}).get("after", []))
            stages = ", ".join(k + " " + link(v) for k, v in g["stages"].items())
            return {
                0: link(g["id"]) + " " + markdown(book.events[g["id"]]["text"]),
                1: ref + " · 최근 " + link(g["last"]),
                3: (deps or "선행 없음") + " / " + (stages or "단계 근거 대기"),
                6: markdown(g["state"])
                + (" · " + link(item) if item and item == g["last"] else ""),
            }

        table(
            "목표별 결정과 완료 기준",
            ["목표", "근거와 현재 판단", "담당", "선행 조건과 상태", "완료 기준", "다음 행동", "판정"],
            [
                [
                    g["id"] + " " + book.events[g["id"]]["text"],
                    (
                        g["decision"] + " " + book.events[g["decision"]]["text"]
                        if g["decision"]
                        else "미판정"
                    )
                    + " · 최근 "
                    + g["last"],
                    g["owner"],
                    ", ".join(self.contracts.get(g["id"], {}).get("after", []))
                    + " / "
                    + str(g["stages"]),
                    book.events[g["id"]]["criterion"],
                    g["next"],
                    g["state"],
                ]
                for g in book.summary()["goals"]
            ],
            [goal_links(g) for g in book.summary()["goals"]] if self.full else None,
        )
        if self.standard:
            table(
                "독립 검토와 남은 단계",
                ["목표", "판정 권한", "역할별 최소 인원", "필수 관측 계열", "현재 판정", "미검증 단계"],
                [
                    [
                        g,
                        rule["approval"],
                        ", ".join(k + " " + str(v) for k, v in rule["roles"].items()),
                        rule["minimum_families"],
                        rule["panel"] or "대기",
                        ", ".join(rule["open_stages"]) or "없음",
                    ]
                    for g, rule in self.outstanding(book).items()
                ],
            )
        table(
            "지시·정정·검토 의견과 실제 영향",
            ["ID", "종류", "출처", "목표", "변경 또는 유지 이유"],
            [
                [k, x["channel"], x["origin"], ", ".join(x["goals"]), self.effects.get(k, "미대조")]
                for k, x in self.sources.items()
            ],
            [
                {0: link(k), 3: ", ".join(link(t) for t in x["goals"])}
                for k, x in self.sources.items()
            ]
            if self.full
            else None,
        )
        table(
            "실제 배정과 회수",
            ["과제", "목표", "역할", "담당", "최근 시도", "회수 판정"],
            [
                [i, t["goal"], t["role"], t["owner"], t["current"] or "미배정", t["state"]]
                for i, t in self.team.tasks.items()
            ],
        )
        table(
            "자원과 비용",
            ["단위", "상한", "실측 합계", "미보고 건수", "예약", "가용"],
            [
                [
                    k,
                    *[
                        v[f] if v[f] is not None else "미확인"
                        for f in ("limit", "measured", "missing", "reserved", "available")
                    ],
                ]
                for k, v in self.team.balance().items()
            ],
        )
        table(
            "판단 변경 기록",
            ["시각·판", "목표", "판단과 이유", "다음 책임과 행동"],
            [
                [book.times[n] + " " + i, ", ".join(g), t, next_]
                for n, i, g, t, next_ in self.changes
            ],
            [{0: book.times[n] + " " + link(i)} for n, i, *_ in self.changes]
            if self.full
            else None,
        )
        return lines

    def brief(self, book, mode):
        if mode == "progress":
            return "\n\n".join(
                book.times[n]
                + " · "
                + i
                + " · "
                + ", ".join(goals)
                + "\n\n"
                + txt
                + "\n\n"
                + action
                for n, i, goals, txt, action in reversed(self.changes)
            )
        lines = [
            "# 인수인계",
            "",
            "기준판 " + book.heads[-1],
            "",
            self.brief_text,
            "",
            "## 남은 일과 실제 담당",
            "",
        ]
        for item in self.worklist(book):
            lines.append(
                "- "
                + markdown(" · ".join((item["goal"], item["owner"], item["state"], item["next"])))
            )
        if self.standard and not lines[-1]:
            lines.append("- 남은 일 없음")
        if self.standard:
            from continuity import handoff

            lines += ["", handoff(self.status(book)["continuity"])]
        lines += ["", "## 차단·불명·회수할 결과", ""]
        lines += ["- " + markdown(x) for x in self.issues(book)]
        if self.standard:
            for gid, rule in self.outstanding(book).items():
                if rule["open_stages"]:
                    lines.append(
                        "- "
                        + markdown(
                            gid
                            + " · "
                            + ", ".join(rule["open_stages"])
                            + " · "
                            + ", ".join(role + " " + str(n) for role, n in rule["roles"].items())
                        )
                    )
            for item in self.worklist(book):
                if item["issues"]:
                    lines.append("- " + markdown(item["goal"] + " · " + ", ".join(item["issues"])))
            for gid, row in book.goals.items():
                if row["gaps"]:
                    lines.append("- " + markdown(gid + " · " + ", ".join(sorted(row["gaps"]))))
            if not lines[-1]:
                lines.append("- 확인된 차단·불명·회수할 결과 없음")
        lines += ["", "## 비용과 잔여 한도", ""]
        for unit, row in self.team.balance().items():
            display = ", ".join(
                key + " " + ("미확인" if v is None else str(v)) for key, v in row.items()
            )
            lines.append("- " + markdown(unit + " · " + display))
        lines += ["", "## 변경 이력", ""]
        for n, i, goals, txt, action in self.changes:
            lines.append(
                "- " + markdown(" · ".join((book.times[n], i, ", ".join(goals), txt, action)))
            )
        return "\n".join(lines)
