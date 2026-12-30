"""Replay assignments, role separation, measured usage and one-shot external intents."""
from datetime import datetime, timezone
from collections import defaultdict
import unicodedata

from research import require, obj, string, label, sha


ROLES = ("author", "critic", "reviewer", "auditor", "screen", "operator", "judge")
UNITS = (
    "calls",
    "input_tokens",
    "output_tokens",
    "micros",
    "estimated_micros",
    "millis",
    "person_minutes",
    "disk_bytes",
)
TYPES = (
    "task",
    "launch",
    "signal",
    "collect",
    "charge",
    "budget",
    "grant",
    "revoke",
    "intent",
    "receipt",
    "snapshot",
    "board",
    "cleanup",
    "cancel",
    "consent",
    "reconcile",
    "submit",
    "resolve_signal",
)
QUIET = (
    "signal",
    "collect",
    "snapshot",
    "charge",
    "receipt",
    "revoke",
    "cleanup",
    "cancel",
    "reconcile",
    "resolve_signal",
)
LEVELS = ("unspecified", "configured", "admitted", "provider", "observed")


def identity(x):
    return unicodedata.normalize("NFKC", label(x)).casefold()


def compatible_model(pairs, model, family):
    key = identity(model)
    normalized = identity(family)
    return pairs.setdefault(key, normalized) == normalized


def instant(text):
    dt = datetime.fromisoformat(string(text, "time").replace("Z", "+00:00"))
    require(dt.tzinfo is not None, "timezone required")
    return dt.astimezone(timezone.utc)


def keys(items, what):
    require(
        isinstance(items, list)
        and all(label(i) == i for i in items)
        and len(set(items)) == len(items),
        "invalid or duplicate " + what,
    )
    return items


def amounts(d, unknown=False):
    require(
        isinstance(d, dict)
        and all(
            k in UNITS and ((v is None and unknown) or (type(v) is int and v >= 0))
            for k, v in d.items()
        ),
        "bad resource amount",
    )
    return d


def same_goal(event, records, key):
    require(
        key in records and records[key]["goal"] == event["goal"], "unknown or wrong goal reference"
    )
    require(key in event.get("refs", []), "include reference " + str(key))
    return records[key]


def artifacts(event):
    return {f["sha256"] for f in event.get("files", []) if f["sha256"] != sha(b"")}


def active(task):
    return task["state"] not in ("accepted", "rejected", "cancelled")


class Coordinator:
    def __init__(self, policy, lead):
        self.lead = lead
        self.limits = amounts(policy["limits"])
        self.models = keys(policy["models"], "model ID")
        self.tasks, self.attempts, self.reports = {}, {}, {}
        self.grants, self.intents, self.effects = {}, {}, {}
        self.usage, self.snapshots, self.batches = {}, {}, {}
        self.invalid, self.consents = set(), {}
        self.findings = {}
        self.unjudged = defaultdict(list)
        self.last_snapshot = None
        self.extra = {}
        self.standard = None
        self.disputes = {}
        self.report_digests = set()
        self.debits = {}
        self.trial_usage = {}

    def balance(self):
        actual, pending, missing = defaultdict(int), defaultdict(int), defaultdict(int)
        units = set(self.limits).union(
            *(set(row) for row in self.usage.values()),
            *(set(row) for row in self.trial_usage.values()),
        )
        for values in self.usage.values():
            for k in units:
                if values.get(k) is None:
                    missing[k] += 1
                else:
                    actual[k] += values[k]
        for row in self.trial_usage.values():
            for k, (n, incomplete) in row.items():
                if n is not None:
                    actual[k] += n
                missing[k] += incomplete
        for a in list(self.attempts.values()) + list(self.intents.values()):
            if a["charge"] is None:
                for k, v in a["reserve"].items():
                    pending[k] += v
        return {
            k: dict(
                limit=self.limits.get(k),
                measured=actual.get(k),
                missing=missing[k],
                reserved=pending[k],
                available=(
                    self.limits[k] - actual[k] - pending[k]
                    if k in self.limits and not missing[k]
                    else None
                ),
            )
            for k in sorted(self.limits.keys() | actual.keys() | missing.keys() | pending.keys())
        }

    def reserve(self, data):
        cost = amounts(data["reserve"])
        each = self.balance()
        for k in self.limits:
            free = each[k]["available"]
            require(
                free is not None and k in cost and cost[k] <= free, "insufficient or unknown " + k
            )
        return cost

    def lead_only(self, event):
        require(identity(event["by"]) == identity(self.lead), "coordinator required")

    def apply(self, book, e, d, recorded):
        k, i, g = e["kind"], e["id"], e["goal"]
        goal = book.goals[g]
        if k not in ("signal", "charge", "receipt", "consent"):
            if self.standard and k == "board":
                require(
                    identity(e["by"]) == identity(book.flow.contracts[g]["approval"]),
                    "named adjudicator required",
                )
            else:
                self.lead_only(e)
        if k not in ("task", "launch"):
            require(artifacts(e), k + " requires separate evidence")
        if k == "cancel":
            t = same_goal(e, self.tasks, d["task"])
            if self.standard and "unissued" in d:
                obj(d, "task unissued" + (" submission" if "submission" in d else ""), k)
                a = same_goal(e, self.attempts, d["unissued"])
                require(
                    t["current"] == d["unissued"]
                    and t["state"] == a["state"]
                    and a["remote"] is None
                    and not a.get("proof"),
                    "cannot infer non-issuance after dispatch",
                )
                if "submission" in d:
                    from research import parse

                    marker = parse(
                        book.attachments[e["files"][0]["sha256"]].read_text(encoding="utf8")
                    )
                    require(
                        a["state"] == "submitting"
                        and a.get("submission") == d["submission"]
                        and d["submission"] in e["refs"]
                        and marker
                        == dict(attempt=d["unissued"], head=book.heads[-1], invoked=False),
                        "only a proven failed final preflight can release this submission",
                    )
                else:
                    require(
                        a["state"] == "reserved" and not a.get("submission"),
                        "a sent request cannot be cancelled as unissued",
                    )
                require(
                    artifacts(e) - artifacts(book.events[d["task"]]),
                    "independent no-issue receipt required",
                )
                a.update(state="cancelled", resource="released", charge=i, proof=i)
                self.usage[i] = {u: 0 for u in a["reserve"]}
            else:
                obj(d, "task", k)
                require(t["state"] in ("queued", "retry"), "running work requires confirmed stop")
            t.update(state="cancelled", receipt=i)
        elif k == "task":
            obj(d, "role owner deps target done", k)
            require(d["role"] in ROLES, "unknown role")
            for dep in keys(d["deps"], "task dependency"):
                require(dep in self.tasks, "unknown prerequisite")
            if d["target"] is not None:
                require(d["target"] == goal["target"], "task for a stale edition")
            label(d["owner"])
            if self.standard and d["role"] in ("reviewer", "critic", "auditor", "screen"):
                require(artifacts(e), "pin the assigned scope and task instructions")
                require(d["target"] and goal["plan"], "review needs a current plan and edition")
            string(d["done"], "expected result")
            if d["role"] in ("reviewer", "critic", "auditor", "screen"):
                require(d["target"], "review task must name its edition")
            self.tasks[i] = dict(d, goal=g, current=None, state="queued", receipt=None)
        elif k == "launch":
            obj(d, "task host run model family reserve retry", k)
            t = same_goal(e, self.tasks, d["task"])
            require(
                t["state"] in ("queued", "retry") and d["retry"] == t["current"],
                "duplicate launch or wrong prior attempt",
            )
            require(
                all(
                    self.tasks[n]["state"] == "accepted" and not self.tasks[n].get("stale")
                    for n in t["deps"]
                ),
                "prerequisite not accepted",
            )
            if t["target"] is not None:
                require(goal["target"] == t["target"], "old candidate")
            for h in ("host", "run", "model", "family"):
                label(d[h])
            if self.standard and d["host"] == "human":
                require(
                    d["model"] == d["family"] == "human", "a human review is not model evidence"
                )
            else:
                require(d["model"] in self.models, "model outside configured policy")
            if self.standard:
                require(
                    (d["host"] == "human") == (d["model"] == "human" and d["family"] == "human"),
                    "do not claim a human model through an automated host",
                )
                require(
                    d["host"] == "human" or self.limits, "declare resource limits before dispatch"
                )
                require(
                    not any(
                        x in self.disputes
                        for x, a in self.attempts.items()
                        if a["task"] == d["task"]
                    ),
                    "settle contradictory results before retry",
                )
                require(
                    not self.runtime_blocks(g, (d["host"], d["run"])) and not t.get("stale"),
                    "host state or assignment changed",
                )
                if d["retry"] is not None:
                    prior = self.attempts[d["retry"]]
                    require(
                        prior["resource"] in ("released", "exited")
                        and prior["charge"] is not None
                        and prior["state"] in ("failed", "stopped"),
                        "reconcile prior attempt and cost before retry",
                    )
                if t["role"] in ("reviewer", "auditor", "screen", "critic"):
                    require(
                        "run" not in goal["needs"]
                        or (
                            goal["latest"].get("run")
                            and book.events[goal["latest"]["run"]]["result"] == "pass"
                        ),
                        "review follows the evaluated run",
                    )
            self.attempts[i] = dict(
                d,
                goal=g,
                state="reserved",
                charge=None,
                reserve=self.reserve(d),
                remote=None,
                stamp=None,
                resource_stamp=None,
                resource="pending",
                proof=None,
                evaluated_run=goal["latest"].get("run"),
                model_source="configured",
            )
            t.update(current=i, state="reserved")
        elif k == "submit":
            obj(d, "attempt spec agent", k)
            a = same_goal(e, self.attempts, d["attempt"])
            t = self.tasks[a["task"]]
            require(
                a["host"] == "orca" and a["state"] == "reserved" and t["current"] == d["attempt"],
                "only a fresh, local supervised attempt may be submitted",
            )
            require(d["spec"] in artifacts(book.events[a["task"]]), "unbound task instructions")
            require(
                t["target"] is None or t["target"] == goal["target"], "edition no longer available"
            )
            require(
                all(
                    self.tasks[x]["state"] == "accepted" and not self.tasks[x].get("stale")
                    for x in t["deps"]
                ),
                "dependency changed",
            )
            label(d["agent"])
            require(
                not any(
                    m["limit"] is not None and (m["available"] is None or m["available"] < 0)
                    for m in self.balance().values()
                ),
                "budget changed before dispatch",
            )
            a.update(state="submitting", submission=i)
            t["state"] = "submitting"
        elif k == "signal":
            obj(
                d,
                "attempt remote state resource model family source time"
                + (" assessment" if self.standard and "assessment" in d else ""),
                k,
            )
            a = same_goal(e, self.attempts, d["attempt"])
            t = self.tasks[a["task"]]
            stamp = instant(d["time"])
            label(d["remote"])
            require(a["remote"] in (None, d["remote"]), "dispatch identity changed")
            if self.standard and a["host"] == "human":
                require(d["source"] == "human", "a human report must not claim a provider")
            require(
                not any(
                    x is not a and x["host"] == a["host"] and x["remote"] == d["remote"]
                    for x in self.attempts.values()
                ),
                "reused remote dispatch",
            )
            require(
                d["state"] in ("running", "reported", "failed", "unknown", "stopped"),
                "invalid state",
            )
            require(
                d["resource"] in ("active", "unknown", "exited", "released"), "invalid liveness"
            )
            require(
                (
                    d["source"] in LEVELS
                    or (self.standard and a["host"] == "human" and d["source"] == "human")
                )
                and label(d["model"])
                and label(d["family"]),
                "model source",
            )
            stale = (a["stamp"] is not None and stamp <= a["stamp"]) or t["current"] != d["attempt"]
            settled = a["state"] in ("reported", "failed", "stopped", "cancelled")
            if self.standard and settled and (a["stamp"] is None or stamp >= a["stamp"]):
                collision = (
                    (
                        a.get("resource_stamp")
                        and stamp > a["resource_stamp"]
                        and a["resource"] in ("released", "exited")
                        and d["resource"] in ("active", "unknown")
                    )
                    or a["state"] != d["state"]
                    or (d["model"], d["family"]) != (a.get("runtime"), a.get("actual_family"))
                    or (a["stamp"] == stamp and a["resource"] != d["resource"])
                    or (
                        a["state"] == "reported"
                        and "assessment" in d
                        and d.get("assessment") != book.events[a["proof"]]["data"].get("assessment")
                    )
                )
                if collision:
                    if a["remote"] is None:
                        a.update(remote=d["remote"], charge=None, resource="unknown")
                        self.usage.pop(a["proof"], None)
                    prior = self.disputes.get(d["attempt"])
                    if not prior or stamp >= prior[1]:
                        self.disputes[d["attempt"]] = (i, stamp)
                    self.reports[i] = dict(status="conflict", goal=g)
                    return
            if stale or (settled and a["state"] != d["state"]):
                self.reports[i] = dict(status="late", goal=g)
                return
            if a["resource_stamp"] is None or a["resource_stamp"] < stamp:
                a.update(resource_stamp=stamp, resource=d["resource"])
            if settled:
                a["stamp"] = stamp
                return
            a.update(
                stamp=stamp,
                state=d["state"],
                remote=d["remote"],
                proof=i,
                model_source=d["source"],
                runtime=d["model"],
                actual_family=d["family"],
            )
            t["state"] = d["state"]
        elif k == "resolve_signal":
            obj(d, "attempt conflict snapshot", k)
            key = d["attempt"]
            a = same_goal(e, self.attempts, key)
            prior = self.disputes.get(key)
            latest = self.snapshots.get((a["host"], a["run"]))
            require(
                prior
                and prior[0] == d["conflict"]
                and latest
                and latest[2]
                and latest[4] == d["snapshot"]
                and latest[1] > prior[1]
                and all(
                    stamp is None or latest[1] >= stamp
                    for stamp in (a["stamp"], a["resource_stamp"])
                )
                and {d["snapshot"], prior[0], a["proof"]} <= set(e["refs"]),
                "fresh host reconciliation required",
            )
            row = latest[3].get(a["remote"])
            reported = book.events[prior[0]]
            require(
                row
                and row["state"] in (a["state"], reported["data"]["state"])
                and row["state"] in ("reported", "failed", "stopped")
                and row["resource"] in ("released", "exited")
                and not self.extra.get((a["host"], a["run"])),
                "unresolved host state",
            )
            require(
                artifacts(e)
                - artifacts(book.events[prior[0]])
                - artifacts(book.events[a["proof"]]),
                "new reconciliation evidence required",
            )
            if row["state"] != a["state"]:
                t = self.tasks[a["task"]]
                a.update(
                    state=row["state"],
                    proof=prior[0],
                    model_source=reported["data"]["source"],
                    runtime=reported["data"]["model"],
                    actual_family=reported["data"]["family"],
                )
                if t["current"] == key:
                    t.update(state=row["state"], receipt=None, stale=True)
            a.update(stamp=latest[1], resource=row["resource"], resource_stamp=latest[1])
            del self.disputes[key]
        elif k == "collect":
            obj(
                d,
                "attempt disposition"
                + (" exclusion" if self.standard and "exclusion" in d else ""),
                k,
            )
            a = same_goal(e, self.attempts, d["attempt"])
            t = self.tasks[a["task"]]
            require(
                t["current"] == d["attempt"]
                and t["state"] in ("reported", "failed", "stopped")
                and a["proof"] in e["refs"],
                "not the latest settled response",
            )
            require(
                d["attempt"] not in self.disputes, "contradictory outcome requires reconciliation"
            )
            outcome = d["disposition"]
            require(outcome in ("accepted", "rejected", "retry", "cancelled"), "disposition")
            require(
                artifacts(e) - artifacts(book.events[a["proof"]]),
                "review the receipt independently",
            )
            if outcome == "accepted":
                require(not book.flow.stopped(book, g), "do not accept a result during stop")
                require(
                    a["state"] == "reported"
                    and a["model"] == a["runtime"]
                    and a["family"] == a["actual_family"],
                    "failed or different model",
                )
                require(t["target"] is None or t["target"] == goal["target"], "stale result")
                if self.standard:
                    require(not a.get("stale") and not t.get("stale"), "assignment invalidated")
                    if t["role"] in ("reviewer", "critic", "auditor", "screen"):
                        from standards import review_input

                        review_input(book, g, t, a, e)
            if self.standard and t["role"] in ("reviewer", "critic", "auditor", "screen"):
                response = book.events[a["proof"]]
                report = response["data"].get("assessment") or {}
                ids = keys(report.get("findings", []), "finding origins")
                if "exclusion" in d:
                    require(
                        outcome == "rejected"
                        and string(d["exclusion"], "why the report cannot count"),
                        "exclusion only applies to a rejected response",
                    )
                if ids:
                    require(
                        outcome == "accepted" or (outcome == "rejected" and "exclusion" in d),
                        "adjudicate reported objections; do not discard a negative review",
                    )
                    # A new run invalidates positive approval, never an unexamined objection.
                    for key in ids:
                        self.unjudged[g, key].append((i, a["task"], t["target"], a["proof"]))
            if outcome in ("retry", "cancelled"):
                require(
                    a["resource"] in ("exited", "released") and a["state"] in ("failed", "stopped"),
                    "do not retry uncertain or successful work",
                )
            t.update(state=outcome, receipt=i)
            self.reports[i] = dict(status=outcome, goal=g)
        elif k == "charge":
            obj(d, "reference items", k)
            ref = d["reference"]
            usage = amounts(d["items"], unknown=True)
            require(usage, "explicit usage or unknown required")
            if ref is not None:
                a = same_goal(e, self.attempts if ref in self.attempts else self.intents, ref)
                require(
                    a["state"] not in ("reserved", "submitting", "running", "unknown", "pending"),
                    "unsettled work keeps its reservation",
                )
                require(a["charge"] is None, "cost already recorded")
                a["charge"] = i
            if self.standard:
                pin = e["files"][0]["sha256"]
                require(
                    pin not in self.debits and pin != sha(b""),
                    "duplicate or empty primary cost receipt",
                )
                self.debits[pin] = i
            self.usage[i] = usage
        elif k == "reconcile":
            obj(d, "charge items", k)
            prior = d["charge"]
            if self.standard and prior in self.trial_usage:
                require(
                    prior in e.get("refs", []) and book.events[prior]["goal"] == g,
                    "link the original trial",
                )
                expense = self.trial_usage[prior]
                settled = amounts(d["items"])
                pin = e["files"][0]["sha256"]
                require(
                    set(settled) == set(expense)
                    and pin not in self.debits
                    and pin != sha(b"")
                    and pin not in artifacts(book.events[prior]),
                    "distinct consolidated trial receipt required",
                )
                for unit, value in settled.items():
                    tracked, unknown = expense[unit]
                    require(unknown > 0 and value >= (tracked or 0), "only settle missing amounts")
                    expense[unit] = (value, 0)
                self.debits[pin] = i
                return
            require(
                prior in e.get("refs", [])
                and prior in self.usage
                and book.events[prior]["goal"] == g,
                "link unresolved usage",
            )
            previous = self.usage[prior]
            values = amounts(d["items"])
            require(
                values and all(previous.get(u) is None for u in values),
                "do not overwrite measured usage",
            )
            if self.standard:
                pin = e["files"][0]["sha256"]
                require(
                    pin not in self.debits
                    and pin != sha(b"")
                    and pin not in artifacts(book.events[prior]),
                    "distinct reconciliation receipt required",
                )
                self.debits[pin] = i
            previous.update(values)
        elif k == "budget":
            obj(d, "limits authorization", k)
            self.authority(book, e, d)
            limits = amounts(d["limits"])
            if self.standard:
                require(
                    set(self.limits) <= set(limits) and limits,
                    "budget change cannot erase a tracked ceiling",
                )
                self.invalidate(set(book.goals))
            self.limits = limits
        elif k == "cleanup":
            obj(d, "attempt time state", k)
            a = same_goal(e, self.attempts, d["attempt"])
            require(
                a["resource_stamp"] is not None and instant(d["time"]) > a["resource_stamp"],
                "stale resource check",
            )
            require(d["state"] in ("released", "exited"), "unverified resource state")
            a.update(resource=d["state"], resource_stamp=instant(d["time"]))
        elif k == "snapshot":
            if self.standard and d["host"] == "orca":
                from orca_probe import normalize
                from research import parse

                data = book.attachments[e["files"][0]["sha256"]].read_text(encoding="utf-8")
                require(
                    normalize(parse(data), "orca", d["generation"]) == d,
                    "Orca summary must agree with the preserved task and worker pages",
                )
            self.snapshot(e, d)
        elif k == "board":
            self.board(book, e, d)
        else:
            self.action(book, e, d, recorded)

    def authority(self, book, e, d):
        key = d["authorization"]
        require(key in e.get("refs", []) and key in book.events, "authority not linked")
        src = book.events[key]
        require(
            src["kind"] in ("instruction", "resume", "correction")
            and src["goal"] == e["goal"]
            and artifacts(src)
            and key not in self.invalid
            and identity(src["by"]) == identity(book.flow.contracts[e["goal"]]["approval"]),
            "record current explicit authorization",
        )
        latest = next(
            (
                r["id"]
                for r in reversed(list(book.events.values()))
                if r.get("goal") == e["goal"]
                and r["kind"] in ("pause", "resume", "instruction", "correction", "withdraw")
            ),
            None,
        )
        require(key == latest, "budget authority superseded")
        self.invalid.add(key)

    def snapshot(self, e, d):
        extended = "tasks" in d
        require(
            extended or d.get("host") != "orca", "include task and worker states from every page"
        )
        obj(
            d,
            "host run generation observed complete rows" + (" tasks pages" if extended else ""),
            "runtime snapshot",
        )
        key = (label(d["host"]), label(d["run"]))
        prev = self.snapshots.get(key)
        require(
            type(d["generation"]) is int
            and d["generation"] > 0
            and isinstance(d["rows"], list)
            and type(d["complete"]) is bool,
            "bad runtime snapshot",
        )
        stamp = instant(d["observed"])
        if prev and (d["generation"] <= prev[0] or stamp <= prev[1]):
            self.reports[e["id"]] = dict(status="late", goal=e["goal"])
            return
        rows = {}
        for r in d["rows"]:
            obj(r, "remote state resource" + (" task" if extended else ""), "worker status")
            ident = label(r["remote"])
            require(ident not in rows, "duplicate dispatch on runtime pages")
            label(r["state"])
            label(r["resource"])
            rows[ident] = r
        if extended:
            require(
                type(d["tasks"]) is dict
                and type(d["pages"]) is int
                and d["pages"] > 0
                and all(r["task"] in d["tasks"] for r in rows.values()),
                "unknown tasks or no pages",
            )
            missing = set(d["tasks"]) - {r["task"] for r in rows.values()}
            self.extra[key] = [
                "no-dispatch:" + t
                for t in sorted(missing)
                if d["tasks"][t] not in ("cancelled", "canceled")
            ]
            settled = {"completed", "succeeded", "failed", "stopped", "cancelled", "canceled"}
            for tid, state in d["tasks"].items():
                phases = {r["state"] for r in rows.values() if r["task"] == tid}
                if state not in settled or phases.intersection({"running", "unknown"}):
                    self.extra[key].append("task-unsettled:" + tid)
                elif (state in ("completed", "succeeded")) != ("reported" in phases):
                    self.extra[key].append("task-mismatch:" + tid)
        else:
            self.extra[key] = []
        self.snapshots[key] = (d["generation"], stamp, d["complete"], rows, e["id"])
        self.last_snapshot = e["id"]

    def board(self, book, e, d):
        obj(d, "target reports findings decision", "board")
        goal = book.goals[e["goal"]]
        require(d["target"] and d["target"] == goal["target"], "board on old edition")
        cand = book.events[d["target"]]
        require(identity(cand["by"]) != identity(e["by"]), "author may not adjudicate")
        string(d["decision"], "adjudication")
        actors, workers, families, sources = set(), set(), set(), set()
        receipts, role_counts = set(), defaultdict(int)
        results = set()
        for tid in keys(d["reports"], "review tasks"):
            t = self.tasks[tid]
            require(
                t["role"] in ("critic", "reviewer", "auditor", "screen")
                and t["goal"] == e["goal"]
                and t["target"] == d["target"]
                and t["state"] == "accepted"
                and t["receipt"] in e.get("refs", []),
                "report not collected for this edition",
            )
            a = self.attempts[t["current"]]
            require(
                a["evaluated_run"] == book.goals[e["goal"]]["latest"].get("run"),
                "review attempt must cover latest experiment",
            )
            actor = identity(t["owner"])
            require(
                actor
                not in actors
                | {
                    identity(e["by"]),
                    identity(cand["by"]),
                    identity(book.flow.contracts[e["goal"]]["approval"]),
                }
                and a["remote"] not in workers,
                "review roles must be independent",
            )
            files = artifacts(book.events[a["proof"]])
            require(files - results - artifacts(cand), "reviewers must return distinct evidence")
            results.update(files)
            actors.add(actor)
            workers.add(a["remote"])
            receipts.add(tid)
            role_counts[t["role"]] += 1
            if (
                a["model_source"] == "observed"
                and t["role"] == "reviewer"
                and (not self.standard or a["host"] != "human")
            ):
                families.add(a["actual_family"])
            sources.add(a["model_source"])
        require(receipts and type(d["findings"]) is list, "no review panel")
        ids = set()
        for f in d["findings"]:
            obj(f, "id reports verdict evidence reason", "finding")
            require(label(f["id"]) not in ids, "duplicate finding")
            ids.add(f["id"])
            authors = set(keys(f["reports"], "finding origins"))
            require(authors and authors <= receipts, "unattributed finding")
            require(
                f["verdict"] in ("confirmed", "false_positive", "unresolved", "fixed", "advice"),
                "unknown finding verdict",
            )
            require(f["evidence"] in artifacts(e), "adjudication evidence not pinned")
            string(f["reason"], "basis")
        gid = e["goal"]
        before_findings = dict(self.findings)
        pending = {key for (goal, key) in self.findings if goal == gid}
        require(pending <= ids, "carry every unresolved finding into the decision")
        for f in d["findings"]:
            pair = (gid, f["id"])
            if f["verdict"] in ("confirmed", "unresolved"):
                self.findings[pair] = (e["id"], f["evidence"])
            elif pair in self.findings:
                old, proof = self.findings[pair]
                require(
                    old in e.get("refs", [])
                    and proof != f["evidence"]
                    and f["verdict"] in ("fixed", "false_positive"),
                    "resolve prior finding with new evidence",
                )
                del self.findings[pair]
        signers = {}
        if self.standard:
            pairs = {}
            for tid in receipts:
                review = self.attempts[self.tasks[tid]["current"]]
                if review["model_source"] == "observed":
                    require(
                        compatible_model(pairs, review["runtime"], review["actual_family"]),
                        "one observed model cannot count as two families",
                    )
            from standards import panel_evidence

            signers = panel_evidence(book, e, receipts, before_findings)
            require(
                len(families) == len({identity(n) for n in families}), "ambiguous family labels"
            )
        self.batches[e["id"]] = dict(
            **(dict(signers=signers) if self.standard else {}),
            goal=e["goal"],
            target=d["target"],
            run=book.goals[e["goal"]]["latest"].get("run"),
            actors=sorted(actors),
            roles=dict(role_counts),
            observed_families=len(families),
            sources=sorted(sources),
            common=[f["id"] for f in d["findings"] if len(f["reports"]) > 1],
            single=[f["id"] for f in d["findings"] if len(f["reports"]) == 1],
            pending=[f["id"] for f in d["findings"] if f["verdict"] in ("confirmed", "unresolved")],
        )

    def action(self, book, e, d, recorded):
        i, k, g = e["id"], e["kind"], e["goal"]
        if k == "consent":
            obj(d, "target action destination expires requires", k)
            instant(d["expires"])
            keys(d["requires"], "current checks")
            require(
                identity(e["by"]) == identity(book.flow.contracts[g]["approval"]),
                "record consent from the designated authority",
            )
            require(d["target"] and d["target"] == book.goals[g]["target"], "wrong consent target")
            require(instant(d["expires"]) > instant(recorded), "authorization has expired")
            self.consents[i] = dict(d, goal=g)
        elif k == "grant":
            obj(d, "authorization target action destination expires requires", k)
            permit = same_goal(e, self.consents, d["authorization"])
            require(
                d["authorization"] not in self.invalid
                and all(permit[a] == d[a] for a in permit if a != "goal"),
                "scope changed or consent already consumed",
            )
            self.invalid.add(d["authorization"])
            goal = book.goals[g]
            require(d["target"] and d["target"] == goal["target"], "grant target mismatch")
            label(d["action"])
            label(d["destination"])
            instant(d["expires"])
            keys(d["requires"], "prerequisites")
            require(
                all(
                    r in goal["latest"].values() and book.events[r]["result"] == "pass"
                    for r in d["requires"]
                ),
                "invalid prerequisite",
            )
            if self.standard:
                require(
                    d["requires"] and all(x in d["requires"] for x in goal["latest"].values()),
                    "approve all current checks explicitly",
                )
            self.grants[i] = dict(d, goal=g, revoked=False, spent=False)
        elif k == "revoke":
            obj(d, "grant", k)
            grant = same_goal(e, self.grants, d["grant"])
            grant["revoked"] = True
        elif k == "intent":
            obj(d, "grant action destination target key reserve", k)
            grant = same_goal(e, self.grants, d["grant"])
            require(
                not grant["revoked"]
                and not grant["spent"]
                and instant(recorded) < instant(grant["expires"]),
                "grant unavailable",
            )
            goal = book.goals[g]
            require(
                d["target"] == goal["target"]
                and all(d[k] == grant[k] for k in ("target", "action", "destination")),
                "scope changed",
            )
            require(
                not goal["gaps"] and all(r in goal["latest"].values() for r in grant["requires"]),
                "missing or stale prerequisite",
            )
            require(
                all(
                    goal["latest"].get(k) in grant["requires"]
                    for k in ("run", "review")
                    if k in goal["needs"]
                ),
                "required checks before action",
            )
            key = label(d["key"])
            if self.standard:
                require(
                    set(goal["needs"]) <= goal["latest"].keys()
                    and all(
                        v in grant["requires"] and book.events[v]["result"] == "pass"
                        for v in goal["latest"].values()
                    ),
                    "all required stages need current approval",
                )
            logical = self.logical(book, d)
            if self.standard:
                for prev in self.intents.values():
                    if prev["state"] != "not_performed":
                        require(
                            self.logical(book, prev) != logical,
                            "recorded action already effective or unconfirmed",
                        )
            require(
                key not in self.effects and logical not in self.effects,
                "action already reserved, reconcile first",
            )
            self.effects[key] = self.effects[logical] = i
            grant["spent"] = True
            self.intents[i] = dict(d, goal=g, charge=None, state="pending", reserve=self.reserve(d))
        elif k == "receipt":
            obj(d, "intent key status", k)
            a = same_goal(e, self.intents, d["intent"])
            require(
                a["key"] == d["key"]
                and a["state"] in ("pending", "unknown")
                and d["status"] in ("confirmed", "unknown", "not_performed"),
                "invalid action receipt",
            )
            if self.standard:
                require(
                    artifacts(e)
                    - artifacts(book.events[d["intent"]])
                    - artifacts(book.events[a["grant"]]),
                    "an instruction is not an external receipt",
                )
            if a["state"] == "unknown":
                require(
                    artifacts(e) - artifacts(book.events[a["observation"]]),
                    "new reconciliation evidence required",
                )
            a.update(state=d["status"], observation=i)
            if a["state"] == "not_performed":
                self.effects.pop(self.logical(book, a), None)
        else:
            raise ValueError("unrecognized operational event")

    def logical(self, book, d):
        candidate = book.events[d["target"]]
        if self.standard:
            from standards import evidence_key

            pin = evidence_key(candidate)
            if "product" in book.flow.contracts[candidate["goal"]]["controls"]:
                import json
                from research import parse

                m = parse(book.attachments[pin].read_text(encoding="utf-8"))
                require(m.get("format") == "edition/1" and m.get("files"), "unverified product")
                pin = sha(json.dumps(m["files"], ensure_ascii=False, sort_keys=True).encode())
            return (pin, label(d["action"]), label(d["destination"]))
        return tuple(sorted(artifacts(candidate))), d["action"], d["destination"]

    def missing_host(self, goal):
        return [
            key
            for key, a in self.attempts.items()
            if a["goal"] == goal
            and a["host"] == "orca"
            and a["state"] != "cancelled"
            and (a["host"], a["run"]) not in self.snapshots
        ]

    def runtime_blocks(self, goal, scope=None):
        # Enforce shared quotas globally. A different goal on an unrelated host can still progress.
        relevant = {(a["host"], a["run"]) for a in self.attempts.values() if a["goal"] == goal}
        if scope:
            relevant.add(scope)
        blocked = [
            "budget:" + unit
            for unit, value in self.balance().items()
            if value["limit"] is not None and (value["missing"] or value["available"] < 0)
        ]
        for key in self.disputes:
            a = self.attempts[key]
            if (a["host"], a["run"]) in relevant:
                blocked.append("conflict:" + key)
        return blocked + self.host_issues(relevant)

    def invalidate(self, goals):
        self.invalid.update(key for key, r in self.consents.items() if r["goal"] in goals)
        for grant in self.grants.values():
            if grant["goal"] in goals:
                grant["revoked"] = True

    def gaps(self, goal=None):
        issues = ["finding:" + k for (g, k) in self.findings if not goal or g == goal]
        for (gid, issue), claims in self.unjudged.items():
            if goal is None or goal == gid:
                issues.extend(
                    "awaiting-judgment:" + gid + ":" + issue + ":" + claim[0] for claim in claims
                )
        issues.extend(
            "conflict:" + k
            for k in self.disputes
            if goal is None or self.attempts[k]["goal"] == goal
        )
        for key, t in self.tasks.items():
            if (not goal or goal == t["goal"]) and active(t):
                issues.append("task:" + key + ":" + t["state"])
        for key, a in self.attempts.items():
            if goal and a["goal"] != goal:
                continue
            if a["resource"] not in ("released", "exited"):
                issues.append("resource:" + key)
            if a["charge"] is None:
                issues.append("unmetered:" + key)
        for key, a in self.intents.items():
            if goal and a["goal"] != goal:
                continue
            if a["state"] in ("pending", "unknown"):
                issues.append("unsettled:" + key)
            if a["charge"] is None:
                issues.append("unmetered:" + key)
        if not goal:
            issues.extend(self.host_issues())
            for unit, m in self.balance().items():
                if m["limit"] is not None and (m["missing"] or m["available"] < 0):
                    issues.append("budget:" + unit)
            for i, a in self.attempts.items():
                if (
                    a["host"] == "orca"
                    and a["state"] != "cancelled"
                    and (a["host"], a["run"]) not in self.snapshots
                ):
                    issues.append("no-snapshot:" + i)
        return sorted(issues)

    def host_issues(self, only=None):
        issues = []
        for (host, run), (_, stamp, complete, rows, source) in self.snapshots.items():
            if only is not None and (host, run) not in only:
                continue
            issues.extend(self.extra.get((host, run), []))
            known = {
                a["remote"] for a in self.attempts.values() if a["host"] == host and a["run"] == run
            }
            issues.extend("untracked:" + x for x in rows if x not in known)
            if not complete:
                issues.append("incomplete:" + source)
            for key, a in self.attempts.items():
                if a["host"] != host or a["run"] != run or a["remote"] is None:
                    continue
                current = rows.get(a["remote"])
                if (
                    not current
                    or (a["stamp"] and max(a["stamp"], a["resource_stamp"]) > stamp)
                    or (a["resource"] != current["resource"] or a["state"] != current["state"])
                ):
                    issues.append("mismatch:" + source + ":" + key)
        return issues
