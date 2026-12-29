#!/usr/bin/env python3
"""Compare or explicitly update local Codex installations from the repository copy."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

NAME = "evidence-research"
SOURCE = Path(__file__).resolve().parents[1] / "skills" / NAME
INTERFACE = "agents/openai.yaml"


def need(ok, why):
    if not ok:
        raise ValueError(why)


def read_tree(root):
    if not root.exists():
        return {}
    need(root.is_dir() and not root.is_symlink(), "use a real skill directory")
    result = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        need(not p.is_symlink(), "refuse links inside " + NAME)
        if "__pycache__" in rel.parts or p.name == ".DS_Store":
            continue
        if p.is_dir():
            continue
        need(p.is_file(), "expected ordinary files")
        result[rel.as_posix()] = p.read_bytes()
    return result


def candidate(original, mode):
    result = dict(original)
    if mode == "project":
        ui = result[INTERFACE].decode()
        need("policy:" not in ui and " · 프로젝트용" not in ui,
             "check the common invocation policy before generating the project label")
        ui, n = re.subn(r'^(  display_name: ".*)"$', r'\1 · 프로젝트용"', ui, flags=re.M)
        need(n == 1, "expected a single display label")
        result[INTERFACE] = (ui.rstrip() + "\n\npolicy:\n  allow_implicit_invocation: false\n").encode()
    return result


def digests(mapping):
    return {k: hashlib.sha256(v).hexdigest() for k,v in mapping.items()}


def inputs(options):
    source = read_tree(SOURCE)
    need(source.get("SKILL.md") and source.get(INTERFACE), "incomplete source")
    allowed = re.compile(r"(?:SKILL\.md|agents/openai\.yaml|(?:references|assets)/[a-z_-]+\.md|(?:scripts|evals)/[a-z_]+\.py)")
    need(all(allowed.fullmatch(k) for k in source), "review unexpected source files")
    jobs, receipt, seen = [], {}, {SOURCE}
    for mode in ("user", "project"):
        for path in getattr(options, mode):
            need(path.name == NAME and not path.is_symlink(), "specify a real directory ending in " + NAME)
            dest = path.resolve()
            need(dest.name == NAME and all(dest != t and t not in dest.parents and dest not in t.parents
                                           for t in seen), "source or destinations overlap")
            seen.add(dest)
            existing, new = read_tree(dest), candidate(source, mode)
            need(not (existing.keys() - new.keys()), "unknown installed files, review manually")
            if existing:
                need(b"\nname: evidence-research\n" in existing.get("SKILL.md", b""),
                     "not a recognized installation")
            jobs.append((dest, existing, new))
            receipt[str(dest)] = [mode, digests(existing), digests(new)]
    need(jobs, "provide --user and/or --project")
    seal = hashlib.sha256(json.dumps(receipt, sort_keys=True).encode()).hexdigest()
    return jobs, seal


def write_file(path, old, new):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".skill-", delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_bytes(new)
        need(not path.is_symlink(), "target is a link")
        if old is None:
            os.link(tmp, path)
        else:
            need(path.read_bytes() == old, "installed file changed during update")
            os.chmod(tmp, path.stat().st_mode & 0o777)
            os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def sync(options):
    jobs, seal = inputs(options)
    changes = [(root, k, old.get(k), new[k]) for root, old, new in jobs
               for k in sorted(new, key=lambda f: (f == "SKILL.md", f)) if old.get(k) != new[k]]
    if options.apply is None:
        print(json.dumps(dict(seal=seal, pending=[str(r/k) for r,k,_,_ in changes]), ensure_ascii=False, indent=2))
        return int(bool(changes))
    need(options.apply == seal, "source or destination changed, inspect the current comparison")
    done = []
    try:
        for root, k, old, new in changes:
            path = root / k
            need(path.resolve() == path, "link encountered during update")
            write_file(path, old, new)
            done.append((path, old, new))
        for root, _, new in jobs:
            need(read_tree(root) == new, "installed files differ")
    except Exception:
        for path, old, new in reversed(done):
            if path.resolve() == path and path.is_file() and path.read_bytes() == new:
                if old is None:
                    path.unlink()
                else:
                    write_file(path, new, old)
        raise
    print(json.dumps(dict(updated=len(done), installations=len(jobs))))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--user", type=Path, action="append", default=[], help="standard destination")
    ap.add_argument("--project", type=Path, action="append", default=[], help="explicit invocation only")
    ap.add_argument("--apply", help="write only the exact comparison identified by this seal")
    os.umask(0o077)
    try:
        return sync(ap.parse_args())
    except (ValueError, OSError) as exc:
        print("Cannot update skills:", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
