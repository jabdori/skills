"""Lock a study-specific evaluator and recompute a planned comparison locally."""
from collections import Counter
from decimal import Decimal
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from research import require, obj, indexed, string, label, integer, parse, local, sha, checksum

VERSION = "comparison/1"


def encode(v):
    # Keep numeric observations exact when round-tripping through an external checker.
    def dump(x):
        if isinstance(x, Decimal):
            require(x.is_finite(), "invalid decimal")
            return str(x)
        if isinstance(x, dict):
            return "{" + ",".join(dump(k) + ":" + dump(x[k]) for k in sorted(x)) + "}"
        if isinstance(x, list):
            return "[" + ",".join(map(dump, x)) + "]"
        return json.dumps(x, ensure_ascii=False, allow_nan=False)

    return (dump(v) + "\n").encode()


def read_rows(raw):
    return [parse(line) for line in raw.decode().split("\n") if line.strip()]


def inputs(plan, get):
    obj(
        plan,
        "decision criterion stop cases variants repeats checker sources cost_unit"
        + (" input_field" if "input_field" in plan else "")
        + (" sample_field" if "sample_field" in plan else ""),
        "comparison",
    )
    if "input_field" in plan:
        label(plan["input_field"])
    if "sample_field" in plan:
        label(plan["sample_field"])
    for k in ("decision", "criterion", "stop", "cost_unit"):
        string(plan[k], k)
    integer(plan["repeats"])
    cases = indexed(read_rows(get(plan["cases"])), "cases")
    variants = indexed(plan["variants"], "variants")
    for c in cases.values():
        label(c.get("group"))
    paths = [plan["checker"], plan["cases"]]
    for v in variants.values():
        obj(v, "id path", "variant")
        paths.append(v["path"])
    require(type(plan["sources"]) == list, "pinned study sources")
    paths.extend(plan["sources"])
    files = {p: sha(get(p)) for p in paths}
    for c in cases.values():
        c["group"] = label(c["group"])
    return cases, variants, files


def freeze(path):
    path = Path(path)
    get = lambda n: local(path.parent.resolve(), n).read_bytes()
    raw = get(path.name)
    plan = parse(raw.decode())
    _, _, files = inputs(plan, get)
    return encode(dict(version=VERSION, plan=path.name, sha256=sha(raw), files=files))


def validate(plan, cases, variants, files, rows, seal):
    seen = {}
    data = {}
    for r in rows:
        obj(r, "id seal case variant repeat parent status input subject cost payload", "attempt")
        require(r["seal"] == seal, "attempt was collected under a different plan")
        i, v, c = label(r["id"]), label(r["variant"]), label(r["case"])
        require(
            i not in seen and v in variants and c in cases, "duplicate ID or unknown case/variant"
        )
        require(r["status"] in ("ok", "error", "unknown", "skip"), "invalid attempt status")
        key = (c, v, integer(r["repeat"]))
        require(key[2] <= plan["repeats"], "unplanned repeat")
        group = data.setdefault(key, [])
        parent = label(r["parent"]) if r["parent"] is not None else None
        require(
            parent == (label(group[-1]["id"]) if group else None), "unlinked or duplicate attempt"
        )
        if group:
            require(
                group[-1]["status"] not in ("ok", "unknown"),
                "no replay of completed or unknown action",
            )
        for attr, fn in (("input", plan["cases"]), ("subject", variants[v]["path"])):
            require(
                (r[attr] is None and r["status"] != "ok") or r[attr] == files[fn],
                "wrong edition for " + attr,
            )
        require(
            r["cost"] is None or (type(r["cost"]) is int and r["cost"] >= 0),
            "nonnegative whole cost units",
        )
        require(type(r["payload"]) is dict, "preserve the received answer or failure")
        group.append(r)
        seen[i] = r
    return data


def evaluate(plan, cases, variants, files, rows, grades, seal):
    data = validate(plan, cases, variants, files, rows, seal)
    require(type(grades) is list, "return an array of judgments")
    by_id = {}
    for r in grades:
        obj(r, "id correct supported false_positive false_negative blocked basis", "case verdict")
        i = label(r["id"])
        require(i not in by_id and string(r["basis"], "rationale"), "duplicate verdict")
        for key in ("correct", "false_positive", "false_negative", "blocked"):
            require(type(r[key]) is bool, "judgment must be boolean")
        require(r["supported"] is None or type(r["supported"]) is bool, "support boolean or null")
        by_id[i] = r
    require(
        set(by_id) == {label(r["id"]) for r in rows if r["status"] == "ok"},
        "missing or extraneous verdict",
    )
    total = len(cases) * plan["repeats"]
    summary = {}
    output = []
    for v in variants:
        counts = Counter()
        group = {}
        for c, case in cases.items():
            subset = group.setdefault(case["group"], Counter())
            for n in range(1, plan["repeats"] + 1):
                series = data.get((c, v, n), [])
                last = series[-1] if series else None
                grade = by_id.get(label(last["id"])) if series and last["status"] == "ok" else None
                status = last["status"] if series else "missing"
                output.append(
                    dict(
                        case=c,
                        variant=v,
                        repeat=n,
                        group=case["group"],
                        status=status,
                        attempts=[r["id"] for r in series],
                        verdict=grade,
                    )
                )
                for dest in (counts, subset):
                    dest["planned"] += 1
                    dest[status] += 1
                    dest["attempts"] += len(series)
                    dest["retries"] += max(0, len(series) - 1)
                    if series and series[0]["status"] != "ok":
                        dest["initial_nonresult"] += 1
                    if grade:
                        for f in ("correct", "false_positive", "false_negative", "blocked"):
                            dest[f] += int(grade[f])
                        dest["supported"] += int(grade["supported"] is True)
                        dest["support_unknown"] += int(grade["supported"] is None)
        require(counts["planned"] == total, "comparison denominator")
        charges = [r["cost"] for r in rows if label(r["variant"]) == v]
        values = [x for x in charges if x is not None]
        summary[v] = dict(
            counts=dict(counts),
            groups={k: dict(o) for k, o in group.items()},
            measured_cost=sum(values) if values else None,
            cost_unknown=len(charges) - len(values),
        )
    paired = {}
    baseline = next(iter(variants))
    index = {(r["case"], r["repeat"], r["variant"]): r["verdict"] for r in output}
    for other in list(variants)[1:]:
        pairs = Counter()
        for c in cases:
            for n in range(1, plan["repeats"] + 1):
                a, b = index[c, n, baseline], index[c, n, other]
                state = (
                    "incomparable"
                    if not (a and b)
                    else "gain"
                    if b["correct"] and not a["correct"]
                    else "loss"
                    if a["correct"] and not b["correct"]
                    else "unchanged"
                )
                pairs[state] += 1
        paired[other] = dict(pairs)
    return dict(
        scope="recomputed counts only",
        unit=plan["cost_unit"],
        baseline=baseline,
        summary=summary,
        paired=paired,
        cells=output,
        planned=len(output),
        attempts=len(rows),
        unresolved=sum(x["status"] != "ok" for x in output),
    )


def run(lock, seal, records, checker, timeout):
    root = lock.parent.resolve()
    get = lambda p: local(root, p).read_bytes()
    raw = get(lock.name)
    require(sha(raw) == seal, "wrong lock")
    manifest = parse(raw.decode())
    require(raw == freeze(local(root, manifest["plan"])), "locked plan or file changed")
    plan = parse(get(manifest["plan"]).decode())
    cases, variants, files = inputs(plan, get)
    require(
        checker.resolve() == local(root, plan["checker"]).resolve() and not checker.is_symlink(),
        "explicitly supply the approved checker",
    )
    require(records.parent.resolve() == root, "keep observations next to lock")
    raw_rows = get(records.name)
    rows = read_rows(raw_rows)
    validate(plan, cases, variants, files, rows, seal)
    # Evaluation and post-hoc grading both run an explicitly selected local program.
    request = dict(cases=cases, variants=variants, records=rows)
    proc = subprocess.run(
        [sys.executable, "-IB", str(checker.resolve())],
        input=encode(request),
        cwd=root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        env={k: os.environ[k] for k in ("PATH", "SystemRoot", "LANG") if k in os.environ},
    )
    require(proc.returncode == 0, "evaluator failed, inspect it separately")
    require(
        raw == freeze(local(root, manifest["plan"])) and raw_rows == get(records.name),
        "evaluator or observations changed during grading",
    )
    grades = parse(proc.stdout.decode())
    report = evaluate(plan, cases, variants, files, rows, grades, seal)
    return dict(format=VERSION, lock=seal, records=sha(raw_rows), grades=grades, report=report)


def evidence(book, e):
    """Replay coverage from archived bytes. Never execute an archived evaluator."""

    def blob(h):
        return book.attachments[h].read_bytes()

    receipt = parse(blob(e["files"][0]["sha256"]).decode())
    obj(receipt, "format lock records grades report", "trial evidence")
    require(receipt["format"] == VERSION, "wrong trial report")
    goal = book.goals[e["goal"]]
    require(goal["plan"], "no active comparison plan; reconcile the latest instructions first")
    require(goal["target"] == e["target"], "stale or wrong candidate for the current plan")
    fixed = {f["sha256"] for f in book.events[goal["plan"]].get("files", [])}
    given = {f["sha256"] for f in e["files"]}
    target = {f["sha256"] for f in book.events[e["target"]]["files"]}
    require(
        receipt["lock"] in fixed and receipt["records"] in given, "plan or raw records not bound"
    )
    require(
        receipt["records"] not in book.used_proofs.get((e["goal"], "run"), set()),
        "do not reuse a previous attempt as a new run",
    )
    lock = parse(blob(receipt["lock"]).decode())
    obj(lock, "version plan sha256 files", "comparison lock")
    require(
        lock["version"] == VERSION
        and lock["sha256"] in fixed
        and set(lock["files"].values()) <= fixed,
        "include all locked inputs with the plan",
    )
    get = lambda path: blob(lock["files"][path])
    plan = parse(blob(lock["sha256"]).decode())
    cases, variants, files = inputs(plan, get)
    require(
        files == lock["files"] and all(files[a["path"]] in target for a in variants.values()),
        "comparison subjects not on candidate",
    )
    rows = read_rows(blob(receipt["records"]))
    if book.flow.standard:
        require(
            len(variants) >= 2 and len({files[x["path"]] for x in variants.values()}) >= 2,
            "compare distinct subjects with a baseline",
        )
        attempt_keys = {(receipt["lock"], label(r["id"])) for r in rows}
        require(
            not attempt_keys.intersection(book.flow.replayed),
            "an earlier attempt cannot be counted as a new run",
        )
        book.flow.replayed.update(attempt_keys)
        require(receipt["records"] not in book.flow.team.debits, "trial already charged")
        book.flow.team.debits[receipt["records"]] = e["id"]
        unit = label(plan["cost_unit"])
        known = [q["cost"] for q in rows if q["cost"] is not None]
        book.flow.team.trial_usage[e["id"]] = {
            unit: (sum(known) if known else None, len(rows) - len(known))
        }
        book.flow.trials[e["id"]] = dict(
            cases=files[plan["cases"]],
            field=plan.get("input_field"),
            sample=plan.get("sample_field", plan.get("input_field")),
            subjects=[files[v["path"]] for v in variants.values()],
            choices={key: files[v["path"]] for key, v in variants.items()},
            goal=e["goal"],
        )
    report = evaluate(plan, cases, variants, files, rows, receipt["grades"], receipt["lock"])
    require(
        encode(receipt["report"]) == encode(report)
        and (not report["unresolved"] or e["result"] != "pass"),
        "counts or raw observations differ, or planned case unresolved",
    )


def regrade(previous, prior_pin, original, lock, seal, records, checker, timeout):
    """Reuse the original responses. The caller must separately approve and isolate the grader."""
    raw = local(previous.parent.resolve(), previous.name).read_bytes()
    require(sha(raw) == prior_pin, "wrong original receipt")
    first = parse(raw.decode())
    require(
        first["format"] == VERSION and first["records"] == checksum(records), "keep original rows"
    )
    old_pin = first["lock"]
    old_raw = local(original.parent.resolve(), original.name).read_bytes()
    require(sha(old_raw) == old_pin and seal != old_pin, "retain both lock editions")
    new_raw = local(lock.parent.resolve(), lock.name).read_bytes()
    require(sha(new_raw) == seal, "wrong corrected lock")

    def resolve(path, b):
        meta = parse(b.decode())
        get = lambda n: local(path.parent.resolve(), n).read_bytes()
        require(freeze(local(path.parent.resolve(), meta["plan"])) == b, "changed grading inputs")
        plan = parse(get(meta["plan"]).decode())
        cases, variants, files = inputs(plan, get)
        return plan, cases, variants, files

    a, ac, av, af = resolve(original, old_raw)
    b, bc, bv, bf = resolve(lock, new_raw)
    require(
        [
            a.get(k)
            for k in ("cases", "variants", "repeats", "input_field", "sample_field", "cost_unit")
        ]
        == [
            b.get(k)
            for k in ("cases", "variants", "repeats", "input_field", "sample_field", "cost_unit")
        ]
        and all(af[k] == bf[k] for k in [a["cases"]] + [v["path"] for v in av.values()]),
        "regrading cannot change the cases or subjects",
    )
    raw_rows = local(records.parent.resolve(), records.name).read_bytes()
    require(
        sha(raw_rows) == first["records"]
        and not checker.is_symlink()
        and checker.resolve() == local(lock.parent.resolve(), b["checker"]).resolve(),
        "changed rows or unapproved grading code",
    )
    rows = read_rows(raw_rows)
    before = evaluate(a, ac, av, af, rows, first["grades"], old_pin)
    require(encode(before) == encode(first["report"]), "invalid prior scores")
    req = encode(dict(cases=bc, variants=bv, records=rows))
    res = subprocess.run(
        [sys.executable, "-IB", str(checker.resolve())],
        input=req,
        cwd=lock.parent.resolve(),
        capture_output=True,
        timeout=timeout,
        env={k: os.getenv(k) for k in ("PATH", "SystemRoot", "LANG") if os.getenv(k)},
    )
    require(
        res.returncode == 0
        and checksum(records) == first["records"]
        and checksum(previous) == prior_pin
        and checksum(original) == old_pin
        and checksum(lock) == seal,
        "reassessment changed a source",
    )
    resolve(original, old_raw)
    resolve(lock, new_raw)
    grades = parse(res.stdout.decode())
    after = evaluate(b, bc, bv, bf, rows, grades, old_pin)
    return dict(
        format="posthoc/1",
        prior=prior_pin,
        original=old_pin,
        corrected=seal,
        records=first["records"],
        additional_attempts=0,
        grades=grades,
        before=before,
        after=after,
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="op", required=True)
    a = commands.add_parser("freeze")
    a.add_argument("plan", type=Path)
    a.add_argument("lock", type=Path)
    for name in ("evaluate", "regrade"):
        b = commands.add_parser(name)
        b.add_argument("lock", type=Path)
        b.add_argument("records", type=Path)
        b.add_argument("--seal", required=True)
        b.add_argument("--checker", type=Path, required=True)
        b.add_argument("--timeout", type=int, default=60)
        if name == "regrade":
            b.add_argument("--prior-result", required=True, type=Path)
            b.add_argument("--prior-seal", required=True)
            b.add_argument("--original-lock", required=True, type=Path)
    os.umask(0o077)
    par = cli.parse_args()
    try:
        if par.op == "freeze":
            require(
                par.plan.parent.resolve() == par.lock.parent.resolve(), "place lock next to plan"
            )
            blob = freeze(par.plan)
            with par.lock.open("xb") as f:
                f.write(blob)
            print(json.dumps({"seal": sha(blob)}))
        else:
            require(0 < par.timeout, "positive timeout required")
            if par.op == "regrade":
                out = regrade(
                    par.prior_result,
                    par.prior_seal,
                    par.original_lock,
                    par.lock,
                    par.seal,
                    par.records,
                    par.checker,
                    par.timeout,
                )
                print(encode(out).decode(), end="")
                return int(out["after"]["unresolved"] > 0)
            out = run(par.lock, par.seal, par.records, par.checker, par.timeout)
            print(encode(out).decode(), end="")
            return int(out["report"]["unresolved"] > 0)
        return 0
    except (
        ValueError,
        KeyError,
        TypeError,
        OverflowError,
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as ex:
        print("comparison refused:", ex, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
