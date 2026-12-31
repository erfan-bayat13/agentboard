"""Test evidence: what agents reported and which test files changed.

Pure. A pass is never read as proof of a requirement, and a change after a
failure says nothing about why it was made.
"""

import ast
from collections import Counter

from .history import claim, moment, shown_at, thread_of


def tests(records, runs, evidence):
    run_threads = {run["id"]: run.get("thread") for run in runs}
    return dict(
        reports=[report(r, run_threads) for r in records if r["body"]["type"] == "test"],
        changed_files=[
            changed_file(file, run, records, evidence[run["id"]])
            for run in runs
            if evidence.get(run["id"], {}).get("current") is not None
            for file in evidence[run["id"]]["files"]
            if "test" in file["tags"]
        ],
        coverage=claim(None, "unknown"),
    )


def report(record, run_threads):
    body, event = record["body"], "event:" + record["id"]
    return dict(
        event=event,
        summary=body.get("summary"),
        outcome=claim(body.get("outcome"), "reported", [event]),
        tests=body.get("tests") or [],
        behaviors=body.get("behaviors") or [],
        files=[
            dict(worktree=record["worktree"], path=p, hash=record["observed"].get(p))
            for p in body.get("files") or []
        ],
        thread=thread_of(body, run_threads, {}),
        run=body.get("run"),
        at=shown_at(record),
        agent=body.get("agent"),
        basis="reported",
    )


def changed_file(file, run, records, seen):
    path = file["path"]
    old, new = seen["baseline"].get(path), seen["current"].get(path)
    events = failure_before_change(path, old and old["hash"], run, records)
    return dict(
        run=run["id"],
        worktree=run["worktree"],
        path=path,
        status=file["status"],
        assertions_changed=claim(
            assertions_changed(path, old, new), "observed", ["run:" + run["id"]]
        ),
        after_failure=claim(True if events else None, "inferred", events),
        basis="observed",
    )


def assertions_changed(path, old, new):
    """Compare assertions, ignoring position and formatting. None means unknown."""
    # A new file may have been edited since it was written, and a deleted one may
    # have been renamed. The baseline shows neither.
    if not old or not new or not path.endswith(".py"):
        return None
    before, after = assertions(old.get("text")), assertions(new.get("text"))
    return None if before is None or after is None else before != after


def assertions(text):
    if text is None:
        return None
    try:
        return Counter(ast.dump(n) for n in ast.walk(ast.parse(text)) if is_assertion(n))
    except (SyntaxError, ValueError, RecursionError):
        return None


def is_assertion(node):
    if not isinstance(node, ast.Call):
        return isinstance(node, ast.Assert)
    name = getattr(node.func, "attr", None) or getattr(node.func, "id", "")
    return name.startswith("assert") or name in ("raises", "warns")


def failure_before_change(path, baseline, run, records):
    """Events showing a reported failure, the unchanged file, then its change.

    The file must be seen unchanged at or after the failure. An older sighting
    would leave room for a change before the failure.
    """
    here = [r for r in records if r["worktree"] == run["worktree"]]
    sightings = [r for r in here if path in r["observed"]]
    end = next(
        (
            r["seq"]
            for r in records
            if r["body"]["type"] == "finish" and r["body"].get("run") == run["id"]
        ),
        float("inf"),
    )
    change = next(
        (
            r
            for r in sightings
            if r["observed"][path] != baseline
            and r["seq"] < end
            and moment(r["received_at"]) >= moment(run["started"])
        ),
        None,
    )
    if not change:
        return []
    for failure in reversed(here):
        body = failure["body"]
        if (
            failure["seq"] < change["seq"]
            and body["type"] == "test"
            and body.get("outcome") == "failed"
            and path in (body.get("files") or [])
        ):
            for seen in sightings:
                if (
                    failure["seq"] <= seen["seq"] < change["seq"]
                    and seen["observed"][path] == baseline
                ):
                    chain = dict.fromkeys([failure["id"], seen["id"], change["id"]])
                    return ["event:" + key for key in chain]
    return []
