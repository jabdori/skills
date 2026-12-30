"""Read a single locally bound Orca run or a supplied, access-controlled page transcript.
The output contains only IDs, status and process observations. It never dispatches work.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from research import require, label, obj, local, parse


def payload(raw):
    require(isinstance(raw, dict) and raw.get("ok", True) is True, "failed Orca observation")
    value = raw.get("result", raw)
    require(type(value) is dict, "unknown result")
    return value


def check_scope(row, run):
    for attr in ("run", "run_id", "runId"):
        if attr in row:
            require(row[attr] == run, "wrong run in observation")
    if row.get("scope") is not None:
        scope = row["scope"]
        require(isinstance(scope, dict) and scope.get("source") != "all", "expected one run")
        for key in ("run", "run_id", "runId"):
            if key in scope:
                require(scope[key] == run, "wrong run scope")


def binding(row, run):
    require(isinstance(row, dict) and row.get("runId") == run, "not bound to the requested run")
    check_scope(row, run)


def continuation(row):
    meta = row.get("page", {})
    require(isinstance(meta, dict), "invalid paging")
    markers = [v["nextCursor"] for v in (row, meta) if "nextCursor" in v]
    value = markers[0] if markers else None
    require(all(k == value for k in markers), "inconsistent page cursors")
    for fragment in (row, meta):
        require(not fragment.get("truncated"), "truncated response")
        if "hasMore" in fragment:
            require(fragment["hasMore"] is (value is not None), "inconsistent continuation")
    if value is not None:
        label(value)
    return value


def gather(cli, run):
    def command(which, *options):
        result = subprocess.run(
            [cli, "orchestration", which, "--environment", "local", "--json", *options],
            capture_output=True,
            timeout=30,
        )
        require(result.returncode == 0, "Orca refused " + which + "; check the host, no fallback")
        return payload(parse(result.stdout.decode()))

    binding(command("run-current"), run)
    tasks = command("task-list", "--run", run)
    pages, seen = [], set()
    cursor = None
    while True:
        args = ["--run", run, "--limit", "100"]
        if cursor:
            args += ["--cursor", cursor]
        part = command("worker-list", *args)
        pages.append(dict(cursor=cursor, body=part))
        cursor = continuation(part)
        if cursor is None:
            break
        require(label(cursor) not in seen, "repeated cursor")
        seen.add(cursor)
    binding(command("run-current"), run)
    return dict(run=run, tasks=tasks, pages=pages, observed=datetime.now(timezone.utc).isoformat())


def normalize(transcript, host, generation):
    obj(transcript, "run tasks pages observed", "transcript")
    run = label(transcript["run"])
    tasks = payload(transcript["tasks"])
    check_scope(tasks, run)
    require(continuation(tasks) is None, "incomplete task inventory")
    task_ids = {}
    for t in tasks["tasks"]:
        check_scope(t, run)
        require(
            t.get("runId", run) == run and label(t["id"]) not in task_ids,
            "wrong run or duplicate task",
        )
        task_ids[t["id"]] = label(t["status"])
    require(tasks.get("page", {}).get("total", len(task_ids)) == len(task_ids), "missing tasks")
    pages = transcript["pages"]
    totals = set()
    require(
        isinstance(pages, list) and pages and generation > 0, "empty page set or missing generation"
    )
    rows = []
    seen, seen_pages = set(), set()
    expected = None
    for i, page in enumerate(pages):
        require(
            page["cursor"] == expected and page["cursor"] not in seen_pages, "cursor gap or cycle"
        )
        seen_pages.add(page["cursor"])
        body = payload(page["body"])
        check_scope(body, run)
        if "total" in body.get("page", {}):
            totals.add(body["page"]["total"])
        for worker in body["workers"]:
            check_scope(worker, run)
            remote = label(worker["dispatchId"])
            tid = label(worker["taskId"])
            require(
                remote not in seen and worker.get("runId", run) == run and tid in task_ids,
                "duplicate dispatch or unknown task",
            )
            seen.add(remote)
            state = worker.get("state", worker.get("workerState"))
            require(worker.get("workerState", state) == state, "conflicting worker states")
            live = worker.get("liveness") or (worker.get("projection") or {}).get("liveness")
            res = worker.get("resource") or {}
            resource = worker.get("terminalState") or res.get("state") or res.get("releaseState")
            if isinstance(live, dict):
                live = live.get("verdict", live.get("state"))
            resource = (
                "exited"
                if live == "exited"
                else "active"
                if live == "live"
                else "released"
                if resource == "released"
                else "unknown"
            )
            status = {
                "succeeded": "reported",
                "failed": "failed",
                "stopped": "stopped",
                "ready": "running",
                "running": "running",
            }.get(state, "unknown")
            rows.append(dict(remote=remote, state=status, resource=resource, task=tid))
        expected = continuation(body)
        require((expected is None) == (i == len(pages) - 1), "incomplete or extra worker page")
        if expected is not None:
            label(expected)
    require(not totals or totals == {len(rows)}, "changed or incomplete host inventory")
    return dict(
        host=label(host),
        run=run,
        generation=generation,
        observed=transcript["observed"],
        complete=True,
        rows=rows,
        tasks=task_ids,
        pages=len(pages),
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--host", required=True)
    cli.add_argument("--generation", type=int, required=True)
    src = cli.add_mutually_exclusive_group(required=True)
    src.add_argument("--pages", type=Path)
    src.add_argument("--run")
    cli.add_argument("--cli")
    cli.add_argument(
        "--save-pages", type=Path, help="preserve the read-only response in a new private file"
    )
    a = cli.parse_args()
    try:
        if a.pages:
            transcript = parse(
                local(a.pages.parent.resolve(), a.pages.name).read_text(encoding="utf8")
            )
        else:
            path = a.cli or os.environ.get("ORCA_CLI_COMMAND")
            require(path, "choose the version-matched Orca executable explicitly")
            transcript = gather(path, label(a.run))
        result = normalize(transcript, a.host, a.generation)
        if a.save_pages:
            from experiment import encode

            os.umask(0o077)
            with a.save_pages.open("xb") as out:
                out.write(encode(transcript))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (
        AttributeError,
        TypeError,
        ValueError,
        KeyError,
        RuntimeError,
        OSError,
        subprocess.SubprocessError,
    ) as e:
        print("No complete snapshot:", str(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
