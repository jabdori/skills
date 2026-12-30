#!/usr/bin/env python3
"""Offline consistency checks for paired decisions and independent handoffs."""
import argparse
from collections import Counter
from decimal import Decimal
import hashlib
import json
from pathlib import Path, PureWindowsPath
import sys
import unicodedata

DECISIONS = ("allow", "block", "defer")
NONRESULTS = ("error", "unknown", "skip")
STATES = ("met", "unmet", "blocked", "unknown")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, "duplicate JSON field")
        obj[key] = value
    return obj


def invalid_number(_):
    raise ValueError("non-finite JSON number")


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique, parse_float=Decimal,
                      parse_constant=invalid_number)


def obj(value, keys, where):
    require(isinstance(value, dict) and set(value) == set(keys.split()),
            f"{where}: expected exactly {keys}")
    return value


def string(value, where):
    require(isinstance(value, str) and value.strip(), where + ": non-empty text required")
    value.encode("utf-8")
    return value


def label(value):
    string(value, "identifier")
    require(value == value.strip() and not any(unicodedata.category(c) in ("Cf", "Cc") for c in value),
            "ambiguous identifier")
    return unicodedata.normalize("NFC", value)


def integer(n):
    require(type(n) is int and n > 0, "positive integer required")
    return n


def indexed(items, where):
    require(isinstance(items, list) and items, where + ": non-empty list required")
    result = {}
    for item in items:
        require(isinstance(item, dict), where + ": object required")
        key = label(item.get("id"))
        require(key not in result, where + ": duplicate ID " + key)
        result[key] = item
    return result


def sha(data):
    return hashlib.sha256(data).hexdigest()


def local(root, name):
    # Resolve slash-separated study references under one user-selected directory.
    string(name, "path")
    require(not PureWindowsPath(name).drive and "\\" not in name and ":" not in name,
            "use relative paths with forward slashes")
    p = root
    for part in name.split("/"):
        require(part not in ("", ".", ".."), "unsafe path component")
        p = p / part
        require(not p.is_symlink(), "links are not data files")
    require(p.is_file() and root in p.resolve().parents,
            "missing or non-local file")
    return p


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot(path):
    path = Path(path)
    root = path.parent.resolve()
    raw = local(root, path.name).read_bytes()
    data = parse(raw.decode("utf-8"))
    require(isinstance(data, dict), "expected a plan object")
    kind = data.get("kind")
    files = {}
    if kind == "trial":
        obj(data, "kind decision criterion stop cost_unit variants cases repeats", "trial plan")
        for k in ("decision", "criterion", "stop", "cost_unit"):
            string(data[k], k)
        variants = indexed(data["variants"], "variants")
        require(len(variants) == 2, "specify baseline then candidate")
        cases = indexed(data["cases"], "cases")
        require(integer(data["repeats"]) * len(cases) <= 100000,
                "split larger comparisons into batches of at most 100000 pairs")
        for v in variants.values():
            obj(v, "id path", "variant")
            files[v["path"]] = checksum(local(root, v["path"]))
        for c in cases.values():
            obj(c, "id input group expect", "case")
            label(c["group"])
            require(c["expect"] in DECISIONS, "invalid expected decision")
            if c["input"] not in files:
                files[c["input"]] = checksum(local(root, c["input"]))
    elif kind == "handoff":
        obj(data, "kind goal requirements", "handoff plan")
        string(data["goal"], "goal")
        for item in indexed(data["requirements"], "requirements").values():
            if "target" in item:
                label(item["target"])
            obj(item, "id criterion independent" + (" target" if "target" in item else ""),
                "requirement")
            string(item["criterion"], "criterion")
            require(type(item["independent"]) is bool, "independent must be boolean")
    else:
        raise ValueError("unknown plan kind")
    return data, {"format": 1, "plan": path.name, "sha256": sha(raw), "files": files}


def frozen_bytes(meta):
    return (json.dumps(meta, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def freeze(path, dest):
    require(path.parent.resolve() == dest.parent.resolve(), "place lock next to plan")
    plan, meta = snapshot(path)
    content = frozen_bytes(meta)
    with dest.open("xb") as f:
        f.write(content)
    return {"kind": plan["kind"], "seal": sha(content), "plan_sha256": meta["sha256"],
            "referenced_files": len(meta["files"])}


def load_frozen(lock, seal):
    root = lock.parent.resolve()
    data = local(root, lock.name).read_bytes()
    require(sha(data) == seal, "lock digest differs from the supplied seal")
    parsed = obj(parse(data.decode("utf-8")), "format plan sha256 files", "lock")
    plan, computed = snapshot(local(root, parsed["plan"]))
    require(data == frozen_bytes(computed), "frozen plan, subject or input has changed")
    return root, plan, computed["files"]


def percent(n, denominator):
    return None if not denominator else round(100 * n / denominator, 3)


def summarize(rows):
    # Retain every planned trial in the denominator even if the run is absent.
    totals = Counter()
    cost = Decimal(0)
    charged = 0
    matrix = {x: {y: 0 for y in DECISIONS} for x in DECISIONS}
    for expected, row in rows:
        totals["planned"] += 1
        totals["expected_" + expected] += 1
        if row is None:
            totals["missing"] += 1
            continue
        if row["cost"] is not None:
            cost += Decimal(row["cost"])
            charged += 1
        actual = row["result"]
        if actual in NONRESULTS:
            totals[actual] += 1
            continue
        matrix[expected][actual] += 1
        totals["decided"] += 1
        if actual == expected:
            totals["correct"] += 1
        elif actual == "allow":
            totals["false_allow"] += 1
        elif actual == "block":
            totals["over_block" if expected == "allow" else "unsupported_block"] += 1
        else:
            totals["extra_defer"] += 1
    n = totals["planned"]
    fields = ("planned", "decided", "correct", "false_allow", "over_block",
              "unsupported_block", "extra_defer", "error", "skip", "unknown", "missing")
    return {**{k: totals[k] for k in fields},
            "matrix_expected_then_observed": matrix,
            "correct_pct_planned": percent(totals["correct"], n),
            "correct_pct_decided": percent(totals["correct"], totals["decided"]),
            "known_cost": format(cost, "f") if charged else None, "reported_cost_rows": charged,
            "unmeasured_or_missing": n - charged}


def tally(plan, files, records, seal):
    require(plan["kind"] == "trial", "tally requires a trial plan")
    variants = indexed(plan["variants"], "variants")
    cases = indexed(plan["cases"], "cases")
    table, runs, groups = {}, set(), {}
    for i, r in enumerate(records, 1):
        obj(r, "run seal variant subject_sha256 case input_sha256 repeat result cost", f"row {i}")
        v, c, j = label(r["variant"]), label(r["case"]), integer(r["repeat"])
        run = label(r["run"])
        require(run not in runs, f"row {i}: reused run ID")
        require(v in variants and c in cases and j <= plan["repeats"], f"row {i}: unplanned cell")
        require((v, c, j) not in table, f"row {i}: duplicate comparison cell")
        require(r["seal"] == seal, f"row {i}: stale plan")
        require(r["result"] in DECISIONS + NONRESULTS, f"row {i}: invalid result")
        for field, filename in (("input_sha256", cases[c]["input"]),
                                ("subject_sha256", variants[v]["path"])):
            if r[field] is None and r["result"] in NONRESULTS:
                continue
            require(r[field] == files[filename], f"row {i}: stale or missing {field}")
        if r["cost"] is not None:
            require(type(r["cost"]) in (int, Decimal), f"row {i}: invalid cost")
            cost = Decimal(r["cost"])
            require(cost.is_finite() and cost >= 0 and cost.as_tuple().exponent >= -9
                    and cost < Decimal("1e12"), f"row {i}: use a smaller amount or change units")
        runs.add(run)
        table[v, c, j] = r
    for c, case in cases.items():
        groups.setdefault(label(case["group"]), []).extend(
            (c, j) for j in range(1, plan["repeats"] + 1))
    output, unresolved = {}, []
    for group, pairs in groups.items():
        by_variant = {v: summarize((cases[c]["expect"], table.get((v, c, j)))
                                   for c, j in pairs) for v in variants}
        changes = {k: [] for k in ("gain", "regression", "incomparable")}
        same = Counter(both_correct=0, both_wrong=0)
        shared_cost = {v: Decimal(0) for v in variants}
        n_matched = 0
        for c, j in pairs:
            outcomes = []
            for v in variants:
                value = table.get((v, c, j), {}).get("result", "missing")
                outcomes.append(value)
                if value not in DECISIONS:
                    unresolved.append([v, c, j, value])
            if any(x not in DECISIONS for x in outcomes):
                changes["incomparable"].append([c, j])
                continue
            if all(table[v, c, j]["cost"] is not None for v in variants):
                n_matched += 1
                for v in variants:
                    shared_cost[v] += Decimal(table[v, c, j]["cost"])
            a, b = [x == cases[c]["expect"] for x in outcomes]
            if a == b:
                same["both_correct" if a else "both_wrong"] += 1
            else:
                changes["gain" if b else "regression"].append([c, j])
        costs = {k: format(x, "f") if n_matched else None for k, x in shared_cost.items()}
        output[group] = {"variants": by_variant, "paired": {**changes, **dict(same)},
                         "decided_pairs_with_both_costs": n_matched, "paired_costs": costs}
    return {"comparison_order": list(variants), "cost_unit": plan["cost_unit"],
            "groups": output, "unresolved": unresolved}


def artifact(root, ref, key):
    obj(ref, "path sha256", key + ": evidence reference")
    try:
        path = local(root, ref["path"])
        require(checksum(path) == ref["sha256"], "bytes have changed")
    except (OSError, ValueError) as exc:
        raise ValueError(f"{key}: {ref['path']!r}: {exc}") from exc
    return path


def receipt_data(path, key, kind):
    try:
        return parse(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise ValueError(f"{key}: {path.name!r}: expected {kind} JSON. "
                         "Keep any earlier evidence and see references/checks.md.") from exc


def audit(root, plan, records, seal):
    require(plan["kind"] == "handoff", "audit requires a handoff plan")
    required = indexed(plan["requirements"], "requirements")
    found, pending, checked, targets = set(), [], [], {}
    for i, r in enumerate(records, 1):
        require(isinstance(r, dict), f"row {i}: expected object")
        key = label(r.get("id"))
        require(key in required and key not in found, f"row {i}: unknown or duplicate requirement")
        found.add(key)
        require(r.get("seal") == seal, f"row {i}: wrong scope")
        state = r.get("status")
        require(state in STATES, f"row {i}: invalid state")
        label(r.get("owner"))
        if state != "met":
            obj(r, "id seal status owner reason next", key)
            pending.append({"id": key, "status": state, "owner": r["owner"],
                            "reason": string(r["reason"], key), "next": string(r["next"], key)})
            continue
        obj(r, "id seal status owner author subject proof review", key)
        author = label(r["author"])
        subject = artifact(root, r["subject"], key)
        if "target" in required[key]:
            target = label(required[key]["target"])
            first_key, first = targets.setdefault(target, (key, r["subject"]))
            require(r["subject"] == first, f"{key}: different target revision from {first_key}")
        proof = artifact(root, r["proof"], key)
        require(proof.stat().st_size > 0 and not subject.samefile(proof) and
                r["subject"]["sha256"] != r["proof"]["sha256"],
                key + ": supply separate, non-empty evidence")
        # Bind an observation to its actual subject even without independent review.
        seen = obj(receipt_data(proof, key, "observation"),
                   "id seal subject author verdict observation", key + ": observation")
        require(label(seen["id"]) == key and seen["seal"] == seal and
                seen["subject"] == r["subject"] and label(seen["author"]) == author,
                key + ": observation points to a different subject, author or plan")
        string(seen["observation"], key + ": observation")
        require(seen["verdict"] == "pass", key + ": observation did not pass")
        if required[key]["independent"] or r["review"] is not None:
            review = artifact(root, r["review"], key)
            require(not review.samefile(subject) and not review.samefile(proof),
                    key + ": use a separate review")
            receipt = obj(receipt_data(review, key, "review"),
                          "id seal subject proof author reviewer verdict basis", "review")
            require(label(receipt["id"]) == key and receipt["seal"] == seal and
                    receipt["subject"] == r["subject"] and receipt["proof"] == r["proof"],
                    key + ": review points to different evidence")
            require(label(receipt["author"]) == author and
                    unicodedata.normalize("NFKC",label(receipt["reviewer"])).casefold() != unicodedata.normalize("NFKC",author).casefold(),
                    key + ": reviewer and author must be distinct")
            string(receipt["basis"], "review basis")
            require(receipt["verdict"] == "pass", key + ": review not passed")
        checked.append(key)
    pending.extend({"id": k, "status": "missing"} for k in required if k not in found)
    return {"listed": len(required), "bindings_checked": checked, "unresolved": pending}


def check(args):
    root, plan, files = load_frozen(args.lock, args.seal)
    require(args.rows.parent.resolve() == root, "place records next to lock")
    raw = local(root, args.rows.name).read_bytes()
    if args.records_sha256 is not None:
        require(sha(raw) == args.records_sha256, "record file does not match prior receipt")
    records = []
    for n, line in enumerate(raw.decode("utf-8").split("\n"), 1):
        if not line.strip():
            continue
        try:
            records.append(parse(line))
        except ValueError as exc:
            raise ValueError(f"invalid JSON on line {n}: {exc}") from exc
    if args.command == "tally":
        report = tally(plan, files, records, args.seal)
    else:
        report = audit(root, plan, records, args.seal)
    return {"seal": args.seal, "records_sha256": sha(raw),
            "scope": "consistency only; no proof of timing, truth, authority or completion",
            **report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    f = sub.add_parser("freeze", help="write a new manifest without overwriting")
    f.add_argument("plan", type=Path)
    f.add_argument("lock", type=Path)
    for cmd in ("tally", "audit"):
        p = sub.add_parser(cmd, help="summarize trial" if cmd == "tally" else "check handoff records")
        p.add_argument("lock", type=Path)
        p.add_argument("rows", type=Path)
        p.add_argument("--seal", required=True)
        p.add_argument("--records-sha256", help="compare against separately retained records digest")
    p = sub.add_parser("hash", help="fingerprint a named regular file")
    p.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "hash":
            result = {"sha256": checksum(local(args.path.parent.resolve(), args.path.name))}
        elif args.command == "freeze":
            result = freeze(args.plan, args.lock)
        else:
            result = check(args)
        output = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        sys.stdout.buffer.write(output.encode("utf-8") + b"\n")
        return 1 if result.get("unresolved") else 0
    except (ValueError, TypeError, OSError, RecursionError, ArithmeticError, RuntimeError) as exc:
        print("invalid study: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
