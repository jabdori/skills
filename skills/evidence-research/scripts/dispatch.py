"""Check or issue one explicitly authorized local Orca worker start. No implicit retry or background work."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from study import load, expected, fresh, private_file, encode, ident, compare_scope
from research import local, label, obj, require, sha, parse
from coord import instant, identity, artifacts


def read_host(exe, run, task):
    def get(what, *args):
        result = subprocess.run(
            [exe, "orchestration", what, "--environment", "local", "--json", *args],
            capture_output=True,
            timeout=30,
        )
        require(result.returncode == 0, "host observation failed")
        data = parse(result.stdout.decode())
        require(data.get("ok") is True, "host observation unavailable")
        return data["result"]

    from orca_probe import continuation, check_scope, binding

    binding(get("run-current"), run)
    page = get("task-list", "--run", run, "--full")

    check_scope(page, run)
    require(continuation(page) is None, "incomplete tasks")
    require(
        isinstance(page["tasks"], list)
        and page.get("page", {}).get("total", len(page["tasks"])) == len(page["tasks"]),
        "missing tasks before dispatch",
    )
    seen = set()
    for r in page["tasks"]:
        check_scope(r, run)
        ident = label(r.get("id"))
        require(ident not in seen, "duplicate task ID")
        seen.add(ident)
        name = r.get("title", r.get("task_title"))
        require(label(name) and name == r.get("task_title", name), "unknown task record")
        require(name != task, "matching request already on host; reconcile instead")
    binding(get("run-current"), run)


def validate(book, attempt, spec, consent, cwd):
    flow = book.flow
    require(flow.team and attempt in flow.team.attempts, "unknown attempt")
    require(flow.standard, "upgrade the agreement before dispatch")
    a = flow.team.attempts[attempt]
    require(a["retry"] is None, "automatic issuance supports only the initial attempt")
    require(not flow.team.runtime_blocks(a["goal"]), "resolve current host or budget gaps first")
    t = flow.team.tasks[a["task"]]
    g = a["goal"]
    require(not t.get("stale") and not a.get("stale"), "superseded assignment")
    require(
        a["state"] == "reserved" and a["host"] == "orca" and t["current"] == attempt,
        "not a new local Orca reservation",
    )
    require(not flow.stopped(book, g) and not flow.dependencies(book, g), "paused or unavailable")
    require(t["target"] is None or t["target"] == book.goals[g]["target"], "stale target")
    require(
        sha(spec) in artifacts(book.events[a["task"]]) and spec.decode().strip(),
        "different task spec",
    )
    obj(
        consent, "attempt run agent model effort expires spec owner directory head", "worker permit"
    )
    require(
        identity(consent["owner"]) == identity(flow.contracts[g]["approval"]),
        "check named approver",
    )
    require(
        consent["run"] == a["run"]
        and consent["attempt"] == attempt
        and consent["head"] == book.heads[-1]
        and consent["spec"] == sha(spec)
        and consent["directory"] == sha(os.fsencode(cwd.resolve())),
        "wrong scope, location or edition",
    )
    require(instant(consent["expires"]) > datetime.now(timezone.utc), "worker permit expired")
    require(label(consent["agent"]) and not consent["agent"].startswith("-"), "invalid agent")
    if consent["model"] is not None:
        require(
            consent["model"] == a["model"] and not a["model"].startswith("-"),
            "wrong assigned model",
        )
    if consent["effort"] is not None:
        require(
            consent["model"] is not None
            and label(consent["effort"])
            and not consent["effort"].startswith("-"),
            "bad effort",
        )
    return a


def invoke(args):
    root = args.study.resolve()
    require(not args.study.is_symlink(), "use actual study directory")
    book = load(root)
    expected(book, args.expect)
    compare_scope(book, args.observed)
    key = ident(args.attempt)
    permit = local(args.permit.parent.resolve(), args.permit.name).read_bytes()
    spec = local(args.spec.parent.resolve(), args.spec.name).read_bytes()
    c = parse(permit.decode())
    a = validate(book, key, spec, c, Path.cwd())
    title = "research-" + key + "-" + sha(spec)[:12]
    require(not a["run"].startswith("-"), "invalid run ID")
    read_host(args.cli, a["run"], title)
    if not args.send:
        return dict(preflight=True, submitted=False, request=title)
    require(
        args.receipt
        and not os.path.lexists(args.receipt)
        and args.receipt.parent.is_dir()
        and root not in args.receipt.resolve().parents,
        "specify a new private receipt path outside the book",
    )
    cmd = [
        args.cli,
        "orchestration",
        "worker-start",
        "--environment",
        "local",
        "--run",
        a["run"],
        "--agent",
        c["agent"],
        "--worktree",
        "current",
        "--task-title",
        title,
        "--json",
    ]
    if c["model"] is not None:
        cmd.extend(["--model", c["model"]])
        if c["effort"] is not None:
            cmd.extend(["--effort", c["effort"]])
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".issue-") as folder:
        tmp = Path(folder)
        private_file(tmp / "permit.json", permit)
        private_file(tmp / "spec.txt", spec)
        events = [
            dict(
                id="submit." + key,
                kind="submit",
                goal=a["goal"],
                by=book.flow.team.lead,
                refs=[key],
                text="Reserved one local launch. Confirm the host receipt before further action.",
                files=[
                    dict(path="permit.json", part="local permit"),
                    dict(path="spec.txt", part="task"),
                ],
                data=dict(agent=c["agent"], spec=sha(spec), attempt=key),
            )
        ]
        private_file(tmp / "event.json", encode(events))
        book = load(root)
        expected(book, args.expect)
        validate(book, key, spec, c, Path.cwd())
        fresh(root, book, tmp / "event.json", args.observed)
        head = book.heads[-1]
        try:
            read_host(args.cli, a["run"], title)
            latest = load(root)
            expected(latest, head)
            compare_scope(latest, args.observed)
            require(
                instant(c["expires"]) > datetime.now(timezone.utc)
                and local(args.permit.parent.resolve(), args.permit.name).read_bytes() == permit
                and local(args.spec.parent.resolve(), args.spec.name).read_bytes() == spec,
                "approval or task changed, reconcile reservation",
            )
        except (
            ValueError,
            TypeError,
            KeyError,
            RuntimeError,
            AttributeError,
            OSError,
            subprocess.SubprocessError,
        ):
            # This process has not crossed the worker-start boundary. A timeout below it stays unknown.
            latest = load(root)
            expected(latest, head)
            private_file(
                tmp / "preflight.json", encode(dict(attempt=key, head=head, invoked=False))
            )
            task = a["task"]
            abort = dict(
                id="not-sent." + key,
                kind="cancel",
                goal=a["goal"],
                by=latest.flow.team.lead,
                refs=[task, key, "submit." + key],
                text="Stopped before worker-start was called. Reconcile the host before new work.",
                files=[dict(path="preflight.json", part="dispatch boundary")],
                data=dict(task=task, unissued=key, submission="submit." + key),
            )
            private_file(tmp / "abort.json", encode([abort]))
            fresh(root, latest, tmp / "abort.json", abort_before_call=True)
            raise
        # No retry: timeout or lost stdout may follow an effective dispatch.
        result = subprocess.run(
            cmd + ["--spec-file", str(tmp / "spec.txt")], capture_output=True, timeout=120
        )
        private_file(args.receipt, result.stdout)
        raw = parse(result.stdout.decode())
        require(result.returncode == 0 and raw.get("ok") is True, "host did not confirm the start")
        from orca_probe import binding

        row = raw.get("result")
        binding(row, a["run"])
        require(
            isinstance(row, dict)
            and row.get("runId") == a["run"]
            and label(row.get("dispatchId"))
            and label(row.get("taskId"))
            and row.get("state") in ("ready", "running", "starting", "dispatched"),
            "check the actual host assignment before proceeding",
        )
        return dict(
            submitted=True,
            head=head,
            receipt=sha(result.stdout),
            request=title,
            next="Read the private host receipt and record the dispatch; never retry from silence.",
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("study", type=Path)
    p.add_argument("attempt")
    p.add_argument("--cli", required=True)
    p.add_argument("--expect", required=True)
    p.add_argument("--observed", type=Path, required=True)
    p.add_argument("--permit", type=Path, required=True)
    p.add_argument("--spec", type=Path, required=True)
    p.add_argument("--receipt", type=Path)
    p.add_argument("--send", action="store_true")
    args = p.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(invoke(args)))
        return 0
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        RuntimeError,
        AttributeError,
        subprocess.SubprocessError,
    ) as exc:
        print(
            "Dispatch not confirmed. Check the book and host before further action.",
            type(exc).__name__,
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
