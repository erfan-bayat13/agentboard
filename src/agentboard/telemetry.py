"""Token totals and skill timing, computed from reports.

Nothing here observes token use or skill access. Missing reports stay unknown.
See docs/dev/contract.md, "Skills, tests and tokens".
"""

from .history import claim, moment, thread_of


def usage(records, runs, state):
    """Each token report as (event, agent, thread, phase, amount)."""
    run_threads = {run["id"]: run.get("thread") for run in runs}
    for record in records:
        body = record["body"]
        if body["type"] == "usage" and body.get("tokens") is not None:
            yield (
                "event:" + record["id"],
                body.get("agent") or None,
                thread_of(body, run_threads, state["experiment"]) or None,
                body.get("phase") or None,
                body["tokens"],
            )


def add_up(reports):
    """Sum reports into a claim. No reports means unknown, not zero."""
    value = sum(r[-1] for r in reports) if reports else None
    return claim(value, "reported", [r[0] for r in reports])


def tokens(records, runs, state):
    reports = list(usage(records, runs, state))

    def group(column):
        sums = {}
        for report in reports:
            sums[report[column]] = sums.get(report[column], 0) + report[-1]
        return [dict(key=key, value=value) for key, value in sums.items()]

    return dict(
        total=add_up(reports), by_agent=group(1), by_thread=group(2), by_phase=group(3)
    )


def thread_tokens(records, runs, state):
    reports = list(usage(records, runs, state))
    return {name: add_up([r for r in reports if r[2] == name]) for name in state["thread"]}


def skills(records, runs, state, evidence):
    """Reported skill uses, one entry per cited file, in order of first report."""
    run_threads = {run["id"]: run.get("thread") for run in runs}
    result = {}
    for record in records:
        body = record["body"]
        if body["type"] != "skill":
            continue
        entry = result.setdefault(
            body["skill"],
            dict(
                skill=body["skill"], reports=0, loads=claim(None, "unknown"), uses=[],
                basis="reported", sources=[],
            ),
        )  # fmt: skip
        entry["reports"] += 1
        entry["sources"].append("event:" + record["id"])
        # A report that cites no file is still a use. Its path is unknown.
        for path in dict.fromkeys(body.get("files") or [None]):
            entry["uses"].append(
                dict(
                    thread=thread_of(body, run_threads, state["experiment"]),
                    path=path,
                    timing=timing(record, path, records, evidence.get(body.get("run"))),
                )
            )
    return list(result.values())


def timing(record, path, records, run):
    """Place a skill report before or after the first observed change of a file."""
    unknown = claim(None, "unknown")
    if not run or run.get("baseline") is None or path is None:
        return unknown

    def place(r):
        return r["body"].get("run"), r.get("worktree") or "main"

    def digest(tree):
        return (tree.get(path) or {}).get("hash")

    start = digest(run["baseline"])
    # The first record that shows the change. A later restore does not undo it.
    change = next(
        (
            r for r in records
            if place(r) == place(record) and r["observed"].get(path, start) != start
        ),
        None,
    )  # fmt: skip
    skill = "event:" + record["id"]
    if change and change["seq"] < record["seq"]:
        used = record["body"].get("occurred_at")
        # A time later than the receipt is a wrong clock and proves nothing.
        if used and (
            moment(change["received_at"]) < moment(used) <= moment(record["received_at"])
        ):
            return claim("after", "inferred", ["event:" + change["id"], skill])
        return unknown
    if path not in record["observed"] or record["observed"][path] != start:
        return unknown
    if change:
        return claim("before", "inferred", [skill, "event:" + change["id"]])
    if run.get("current") is not None and digest(run["current"]) != start:
        return claim("before", "inferred", [skill])
    return unknown
