"""Audit input reuse across disclosed comparisons, without copying row content."""
import argparse
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
import sys
import unicodedata

sys.path.insert(0, str(Path(__file__).resolve().parent))
from research import require, obj, local, sha, label, parse, indexed
from experiment import encode

FORMAT = "overlap/1"


def normalized(v):
    if isinstance(v, dict):
        items = {unicodedata.normalize("NFC", k): normalized(x) for k, x in v.items()}
        require(len(items) == len(v), "duplicate normalized field")
        return items
    if isinstance(v, list):
        return [normalized(x) for x in v]
    if isinstance(v, str):
        return unicodedata.normalize("NFC", v)
    if isinstance(v, Decimal):
        require(v.is_finite(), "non-finite value")
    return v


def rows(raw):
    text = raw.decode("utf-8")
    values = (
        parse(text)
        if text.lstrip().startswith("[")
        else [parse(s) for s in text.split("\n") if s.strip()]
    )
    return indexed(values, "case inputs")


def fingerprint(row, path):
    v = row
    for key in label(path).split("."):
        require(isinstance(v, dict) and key in v, "missing field " + key)
        v = v[key]
    require(v is not None, "unknown input cannot count as a fresh case")
    return sha(encode(normalized(v)))


def run(history, sample):
    prior = defaultdict(list)
    first = {}
    for path, raw in history:
        for ident, r in rows(raw).items():
            prior[fingerprint(r, path)].append(dict(file=sha(raw), id=ident))
    require(prior, "provide a comparison corpus")
    path, raw = sample
    cells = []
    for ident, r in rows(raw).items():
        code = fingerprint(r, path)
        status = "repeat" if code in first else "seen" if code in prior else "different"
        cells.append(
            dict(
                id=ident,
                input=code,
                status=status,
                prior=prior.get(code, []),
                repeat=first.get(code),
            )
        )
        first.setdefault(code, ident)
    src = lambda a: dict(path=a[0], sha256=sha(a[1]))
    return dict(
        format=FORMAT,
        history=[src(x) for x in history],
        sample=src(sample),
        cells=cells,
        inputs=len(cells),
        unique=len(first),
        different=sum(s["status"] == "different" for s in cells),
        scope="relative to the selected fields and supplied corpora only; semantic independence is unverified",
    )


def evidence(book, e):
    files = {v["sha256"] for v in e["files"]}
    selected = []
    for f in e["files"][1:]:
        p = book.attachments[f["sha256"]]
        if p.stat().st_size > 0:
            with p.open("rb") as stream:
                char = stream.read(1)
                while char in (b" ", b"\t", b"\r", b"\n"):
                    char = stream.read(1)
                if char != b"{":
                    continue
            try:
                value = parse(p.read_text(encoding="utf-8"))
            except (ValueError, TypeError):
                continue
            if isinstance(value, dict) and value.get("format") == FORMAT:
                selected.append(value)
    require(len(selected) == 1, "attach one independent overlap comparison")
    saved = selected[0]

    def fetch(r):
        obj(r, "path sha256", "comparison reference")
        require(r["sha256"] in files, "preserve the comparison inputs")
        return r["path"], book.attachments[r["sha256"]].read_bytes()

    if book.flow.standard:
        scope = {e["goal"]}
        while True:
            affected = scope | {parent for g in scope for parent in book.flow.contracts[g]["after"]}
            if affected == scope:
                break
            scope = affected
        applicable = [t for t in book.flow.trials.values() if t["goal"] in scope]
        known = {t["cases"]: t["field"] for t in applicable}
        sample_path = saved["sample"]["path"]
        require(
            sample_path != "id"
            and all(t["sample"] is None or t["sample"] == sample_path for t in applicable),
            "compare the fixed input field, not an example name",
        )
        require(all(r["path"] != "id" for r in saved["history"]), "case IDs are not inputs")
        for key, items in book.flow.inputs.items():
            if key in scope:
                known.update(items)
        history = {r["sha256"]: r["path"] for r in saved["history"]}
        require(
            len(history) == len(saved["history"])
            and all(
                h in history and (field is None or history[h] == field)
                for h, field in known.items()
            ),
            "carry the prior inputs, selected fields and relevant experiment corpora forward",
        )
        require(saved["sample"]["sha256"] not in history, "a repeated corpus is not new")
        book.flow.inputs.setdefault(e["goal"], {}).update(history)
        book.flow.inputs[e["goal"]][saved["sample"]["sha256"]] = saved["sample"]["path"]
    audit = run([fetch(item) for item in saved["history"]], fetch(saved["sample"]))
    require(audit == saved, "input overlap differs from receipt")
    receipt = parse(book.attachments[e["files"][0]["sha256"]].read_bytes().decode())
    obs = parse(book.attachments[receipt["observation"]].read_bytes().decode())
    fresh = [v for v in obs["cases"] if v["kind"] == "fresh"]
    eligible = {v["id"]: v["input"] for v in audit["cells"] if v["status"] == "different"}
    if book.flow.standard:
        require(
            set(eligible) == {label(v["id"]) for v in fresh}, "do not omit unexamined new cases"
        )
    require(
        fresh
        and all(
            v.get("input_sha256") and v["input_sha256"] == eligible.get(label(v["id"]))
            for v in fresh
        ),
        "a claimed new input was changed, missing or already seen",
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--prior", action="append", nargs=2, metavar=("FILE", "INPUT_FIELD"), required=True
    )
    cli.add_argument("--sample", nargs=2, metavar=("FILE", "INPUT_FIELD"), required=True)
    args = cli.parse_args()

    def read(pair):
        f = Path(pair[0])
        return pair[1], local(f.parent.resolve(), f.name).read_bytes()

    try:
        print(encode(run([read(x) for x in args.prior], read(args.sample))).decode(), end="")
        return 0
    except (TypeError, KeyError, ValueError, OverflowError, OSError, RuntimeError) as exc:
        print("overlap check refused:", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
