"""Offline, explicitly scoped research backup and independent Git history recovery."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from study import load, expected, publish, encode, private_file, safe_folder, compare_scope
from research import checksum, local, sha, obj, parse, require

FORMAT = "research-backup/1"


def git(repo, *args):
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "LANG") if k in os.environ}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
        GIT_NO_LAZY_FETCH="1",
        GIT_NO_REPLACE_OBJECTS="1",
    )
    return (
        subprocess.check_output(
            [
                "git",
                "--no-optional-locks",
                "-c",
                "protocol.allow=never",
                "-c",
                "core.hooksPath=" + os.devnull,
                "-c",
                "core.fsmonitor=false",
                "-C",
                str(repo),
                *args,
            ],
            env=env,
            stderr=subprocess.PIPE,
            timeout=300,
        )
        .decode()
        .strip()
    )


def name(k):
    require(
        isinstance(k, str) and re.fullmatch("[A-Za-z0-9][A-Za-z0-9_-]*", k), "use a local archive label"
    )
    return k


def index(directory):
    catalog = {}
    for p in directory.rglob("*"):
        require(not p.is_symlink() and (p.is_dir() or p.is_file()), "special file in backup")
        if p.is_file() and p != directory / "manifest.json":
            catalog[p.relative_to(directory).as_posix()] = checksum(p)
    return catalog


def manifest(location, pin):
    location = safe_folder(location)
    raw = local(location, "manifest.json").read_bytes()
    require(sha(raw) == pin, "wrong external backup fingerprint")
    data = obj(parse(raw.decode()), "version head previous files products", "backup")
    require(
        data["version"] == FORMAT and index(location) == data["files"], "changed or missing backup file"
    )
    book = load(location / "study")
    expected(book, data["head"])
    if (location / "recovery").exists():
        compare_scope(book, location / "recovery" / "observed.json")
        anchor = parse(local(location / "recovery", "baseline.json").read_bytes().decode())
        require(
            anchor["start"] in book.heads[1:] and anchor["head"] == data["head"],
            "unknown starting edition",
        )
    require(
        len({name(k).casefold() for k in data["products"]}) == len(data["products"]),
        "duplicate product label ignoring case",
    )
    return data


def clean_snapshot(repo):
    # git status alone hides skip-worktree and assume-unchanged entries.
    for row in git(repo, "ls-files", "-v", "-z").split("\0"):
        if row:
            require(row[0].isupper() and row[0] != "S", "unobserved tracked files; preserve separately")
    require(
        not any(r.startswith("160000 ") for r in git(repo, "ls-files", "--stage", "-z").split("\0")),
        "include submodules as separate repositories",
    )
    return not git(repo, "status", "--porcelain=v1", "--untracked-files=all")


def archive(study, dest, head, repos, previous=None, pin=None, observed=None, start=None):
    require(
        len({name(k).casefold() for k in repos}) == len(repos), "duplicate product label ignoring case"
    )
    book = load(study)
    expected(book, head)
    require(bool(observed) == bool(start), "preserve starting head and observed scope together")
    if observed:
        compare_scope(book, observed)
        require(start in book.heads[1:], "start is not an ancestor of this record")
    require(
        not os.path.lexists(dest) and study.resolve() not in dest.resolve().parents,
        "use an empty new destination outside the study",
    )
    old = None
    if previous is not None:
        old = manifest(previous, pin)
        require(
            old["head"] in book.heads[1:] and set(old["products"]) <= set(repos),
            "unrelated study or missing product source",
        )
        require(previous.resolve() not in dest.resolve().parents, "separate backups")
    require(bool(previous) == bool(pin), "pair previous with its external seal")
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".vault-") as tmp:
        out = Path(tmp) / "backup"
        out.mkdir()
        publish(study, out / "study", head)
        if observed:
            folder = out / "recovery"
            folder.mkdir()
            private_file(
                folder / "observed.json", local(observed.parent.resolve(), observed.name).read_bytes()
            )
            private_file(folder / "baseline.json", encode(dict(start=start, head=head)))
            for mode in ("brief", "progress"):
                private_file(folder / (mode + ".md"), book.flow.brief(book, mode).encode())
        products = {}
        (out / "products").mkdir()
        for key, r in repos.items():
            name(key)
            r = safe_folder(r)
            require(r not in dest.resolve().parents, "archive outside the work tree")
            require(Path(git(r, "rev-parse", "--show-toplevel")).resolve() == r, "use repository root")
            require(git(r, "rev-parse", "--is-shallow-repository") == "false", "incomplete history")
            require(clean_snapshot(r), "clean committed tree required; pin local edits separately")
            tip = git(r, "rev-parse", "HEAD")
            tree = git(r, "rev-parse", "HEAD^{tree}")
            chain = list(old["products"].get(key, [])) if old else []
            for entry in chain:
                f = entry["name"]
                require(
                    name(key) == key and re.fullmatch(key + r"-\d+\.bundle", f), "invalid bundle path"
                )
                shutil.copyfile(local(previous.resolve() / "products", f), out / "products" / f)
            base = chain[-1]["commit"] if chain else None
            if tip != base:
                f = key + "-" + str(len(chain) + 1) + ".bundle"
                args = ["bundle", "create", str((out / "products" / f).resolve()), "HEAD"]
                if base:
                    require(
                        git(r, "merge-base", base, tip) == base,
                        "diverged repository: take a full backup",
                    )
                    args.append("^" + base)
                git(r, *args)
                chain.append(dict(commit=tip, tree=tree, name=f))
            require(git(r, "rev-parse", "HEAD") == tip and clean_snapshot(r), "source changed")
            products[key] = chain
        raw = encode(dict(version=FORMAT, head=head, files=index(out), products=products, previous=pin))
        private_file(out / "manifest.json", raw)
        manifest(out, sha(raw))
        require(not os.path.lexists(dest), "destination appeared")
        out.rename(dest)
    return dict(seal=sha(raw), head=head, products=products, previous=pin)


def restore(src, dest, pin):
    src = safe_folder(src)
    meta = manifest(src, pin)
    require(
        not os.path.lexists(dest) and src not in dest.resolve().parents, "restore into a new directory"
    )
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".restore-") as tmp:
        out = Path(tmp) / "restored"
        out.mkdir()
        book = publish(src / "study", out / "study", meta["head"])
        if (src / "recovery").exists():
            shutil.copytree(src / "recovery", out / "recovery", symlinks=True)
            compare_scope(book, out / "recovery" / "observed.json")
            require(index(src / "recovery") == index(out / "recovery"), "recovery materials changed")
        recovered = {}
        for k, chain in meta["products"].items():
            bare = out / (name(k) + ".git")
            require(isinstance(chain, list) and chain, "empty repository chain")
            bare.mkdir()
            fmt = "sha256" if len(chain[0]["commit"]) == 64 else "sha1"
            git(bare, "init", "--bare", "--object-format=" + fmt)
            for n, part in enumerate(chain, 1):
                obj(part, "name commit tree", "edition")
                require(part["name"] == k + "-" + str(n) + ".bundle", "bundle order")
                f = local(src / "products", part["name"])
                git(bare, "bundle", "verify", str(f))
                names = git(bare, "bundle", "unbundle", str(f)).splitlines()
                require(part["commit"] + " HEAD" in names, "bundle did not restore pinned commit")
                require(
                    git(bare, "rev-parse", part["commit"] + "^{tree}") == part["tree"], "tree mismatch"
                )
                git(bare, "update-ref", "refs/heads/restored", part["commit"])
            git(bare, "symbolic-ref", "HEAD", "refs/heads/restored")
            git(bare, "fsck", "--full", "--strict")
            recovered[k] = dict(
                commit=git(bare, "rev-parse", "HEAD"),
                tree=git(bare, "rev-parse", "HEAD^{tree}"),
                parts=len(chain),
            )
        manifest(src, pin)
        require(not os.path.lexists(dest), "destination appeared")
        out.rename(dest)
    return dict(
        seal=pin,
        head=meta["head"],
        products=recovered,
        unresolved=book.summary()["unresolved"],
        next=book.flow.worklist(book) if book.flow.team else [],
        scope="study and named committed HEAD histories only; no checkout or runtime acceptance",
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="op", required=True)
    b = modes.add_parser("backup")
    b.add_argument("study", type=Path)
    b.add_argument("destination", type=Path)
    b.add_argument("--expect", required=True)
    b.add_argument("--repo", action="append", default=[], metavar="LABEL=APPROVED_REPOSITORY")
    b.add_argument("--previous", type=Path)
    b.add_argument("--prior-seal")
    b.add_argument("--observed", type=Path)
    b.add_argument("--since")
    r = modes.add_parser("restore")
    r.add_argument("backup", type=Path)
    r.add_argument("destination", type=Path)
    r.add_argument("--seal", required=True)
    x = cli.parse_args()
    os.umask(0o077)
    try:
        if x.op == "restore":
            output = restore(x.backup, x.destination, x.seal)
        else:
            repos = {}
            for opt in x.repo:
                key, path = opt.split("=", 1)
                require(key not in repos and path, "duplicate or missing repository")
                repos[name(key)] = Path(path)
            output = archive(
                x.study, x.destination, x.expect, repos, x.previous, x.prior_seal, x.observed, x.since
            )
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0
    except (
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        RuntimeError,
        OSError,
        subprocess.SubprocessError,
    ) as e:
        print("backup refused:", e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
