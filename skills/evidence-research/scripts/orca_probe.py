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


def gather(cli, run):
    def command(which, *options):
        result = subprocess.run(
            [cli, "orchestration", which, "--environment", "local", "--json", *options],
            capture_output=True,
            timeout=30,
        )
        require(result.returncode == 0, "Orca refused " + which + "; check the host, no fallback")
        return payload(parse(result.stdout.decode()))

    require(command("run-current").get("runId") == run, "not bound to the requested run")
    tasks = command("task-list", "--run", run)
    pages, seen = [], set()
    cursor = None
    while True:
        args = ["--run", run, "--limit", "100"]
        if cursor:
            args += ["--cursor", cursor]
        part = command("worker-list", *args)
        pages.append(dict(cursor=cursor, body=part))
        cursor = part.get("nextCursor")
        if cursor is None:
            break
        require(label(cursor) not in seen, "repeated cursor")
        seen.add(cursor)
    require(command("run-current").get("runId") == run, "run changed during collection")
    return dict(run=run, tasks=tasks, pages=pages, observed=datetime.now(timezone.utc).isoformat())


def normalize(transcript, host, generation):
    obj(transcript, "run tasks pages observed", "transcript")
    run = label(transcript["run"])
    tasks = payload(transcript["tasks"])
    require(tasks.get("nextCursor") is None and not tasks.get("hasMore"), "incomplete task inventory")
    task_ids = {}
    for t in tasks["tasks"]:
        require(
            t.get("runId", run) == run and label(t["id"]) not in task_ids, "wrong run or duplicate task"
        )
        task_ids[t["id"]] = label(t["status"])
    pages = transcript["pages"]
    require(
        isinstance(pages, list) and pages and generation > 0, "empty page set or missing generation"
    )
    rows = []
    seen, seen_pages = set(), set()
    expected = None
    for i, page in enumerate(pages):
        require(page["cursor"] == expected and page["cursor"] not in seen_pages, "cursor gap or cycle")
        seen_pages.add(page["cursor"])
        body = payload(page["body"])
        scope = body.get("scope") or {}
        require(scope.get("source") != "all" and scope.get("runId", run) == run, "wrong run")
        require(not body.get("hasMore", False) or body.get("nextCursor"), "incomplete worker list")
        for worker in body["workers"]:
            remote = label(worker["dispatchId"])
            tid = label(worker["taskId"])
            require(
                remote not in seen and worker.get("runId", run) == run and tid in task_ids,
                "duplicate dispatch or unknown task",
            )
            seen.add(remote)
            state = worker.get("state")
            live = worker.get("liveness")
            resource = (worker.get("resource") or {}).get("state")
            if isinstance(live, dict):
                live = live.get("state")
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
        expected = body.get("nextCursor")
        require((expected is None) == (i == len(pages) - 1), "incomplete or extra worker page")
        if expected is not None:
            label(expected)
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
    a = cli.parse_args()
    try:
        if a.pages:
            transcript = parse(local(a.pages.parent.resolve(), a.pages.name).read_text(encoding="utf8"))
        else:
            path = a.cli or os.environ.get("ORCA_CLI_COMMAND")
            require(path, "choose the version-matched Orca executable explicitly")
            transcript = gather(path, label(a.run))
        print(json.dumps(normalize(transcript, a.host, a.generation), ensure_ascii=False, indent=2))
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
