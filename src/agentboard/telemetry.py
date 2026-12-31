"""Token totals and skill timing, computed from reports.

Nothing here observes token use or skill access. Missing reports stay unknown.
See docs/dev/contract.md, "Skills, tests and tokens".
"""

from .history import claim, moment, shown_at, thread_of
from .privacy import left_out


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


def since_visit(records, runs, state, visit):
    """Tokens reported since the last visit. Unknown without a visit or a report."""
    new = [r for r in records if visit and r["seq"] > visit["through_seq"] and not r["imported"]]
    return add_up(list(usage(new, runs, state)))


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
        entry["sources"].append("event:" + record["id"])
        if body.get("source") == "observed":  # seen by a hook, see skill_log
            entry["loads"] = claim((entry["loads"]["value"] or 0) + 1, "observed")
            continue
        entry["reports"] += 1
        # A report that cites no file is still a use. Its path is unknown.
        for path in dict.fromkeys(body.get("files") or [None]):
            entry["uses"].append(
                dict(
                    thread=thread_of(body, run_threads, state["experiment"]),
                    path=path,
                    timing=timing(record, path, records, evidence.get(body.get("run"))),
                )
            )
    for entry in result.values():
        if not entry["reports"]:
            entry["basis"] = "observed"
        if entry["loads"]["value"]:
            entry["loads"]["sources"] = entry["sources"]
    return list(result.values())


def run_during(record, runs, evidence):
    """The only run open in this worktree at that moment, else None."""
    at = moment(record["received_at"])
    found = [
        run for run in runs
        if run["worktree"] == record["worktree"] and moment(run["started"]) <= at
        and (not (end := evidence[run["id"]]["finished"]) or at <= moment(end))
    ]  # fmt: skip
    return found[0] if len(found) == 1 else None


def skill_log(records, runs, state, evidence):
    """Every skill use with the files first edited after and before it, newest first.

    A hook that saw the use also saw edits made with edit tools in that session, so
    the order of those is observed. `unseen` lists files that changed in the run without
    a seen edit, for example through a shell command. When they changed is unknown, so
    they are never placed before or after. For a reported use the order is inferred by
    `timing`.
    """
    by_id, result = {run["id"]: run for run in runs}, []
    edits = [r for r in records if r["body"]["type"] == "edit"]
    for record in reversed(records):
        body = record["body"]
        if body["type"] != "skill":
            continue
        seen = body["source"] == "observed"
        run = by_id.get(body.get("run")) or (run_during(record, runs, evidence) if seen else None)
        entry = dict(
            event="event:" + record["id"], skill=body["skill"], agent=body.get("agent"),
            at=shown_at(record), basis=body["source"], run=run and run["id"],
            thread=body.get("thread") or (run and run["thread"]),
            ready=[], late=[], unknown=[], edits=[], unseen=None,
        )  # fmt: skip
        if seen:
            for edit in edits:
                same = all(edit["body"].get(k) == body.get(k) for k in ("session", "agent"))
                path = edit["body"]["files"][0]
                if path in entry["ready"] + entry["late"]:
                    continue  # edited again in a later run
                if same and body.get("session") and edit["worktree"] == record["worktree"]:
                    entry["ready" if edit["seq"] > record["seq"] else "late"].append(path)
                    entry["edits"].append(dict(path=path, at=shown_at(edit)))
            if run and evidence[run["id"]]["current"] is not None:
                entry["unseen"] = unseen(run, evidence[run["id"]], edits)
        else:
            for path in dict.fromkeys(body.get("files") or []):
                order = timing(record, path, records, evidence.get(body.get("run")))["value"]
                entry[{"before": "ready", "after": "late"}.get(order, "unknown")].append(path)
        result.append(entry)
    return result


def unseen(run, proof, edits):
    """Files this run changed without an edit the hook saw while the run was open."""
    start, end = moment(run["started"]), proof["finished"] and moment(proof["finished"])
    seen = {
        edit["body"]["files"][0]
        for edit in edits
        if edit["worktree"] == run["worktree"]
        and start <= moment(edit["received_at"]) and (not end or moment(edit["received_at"]) <= end)
    }  # fmt: skip
    return [file["path"] for file in proof["files"] if file["path"] not in seen]


def available_skills(trees, home):
    """Skills kept in the repository itself. Skills installed elsewhere are not seen."""
    tree = trees.get(home) or trees.get("main") or {}
    return sorted({p.split("/")[-2] for p in tree if p.endswith("/SKILL.md")})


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
    current = run.get("current")
    if current is not None and not left_out(current, path) and digest(current) != start:
        return claim("before", "inferred", [skill])
    return unknown


KINDS = ("input", "output", "cache_read", "cache_write")


def spending(records, runs, state, now):
    """Token kinds, models, cost and remaining allowance, as far as reported.

    A meter reading holds the running total of one session, so only the latest one
    per session counts. An agent with meter readings is not also charged for the
    cost in its usage reports.
    """
    run_threads = {run["id"]: run.get("thread") for run in runs}
    kinds, models, reports, costs, sessions, limits = {}, {}, [], [], {}, {}
    for record in records:
        body, event = record["body"], "event:" + record["id"]
        if body["type"] == "usage" and body.get("tokens") is not None:
            for kind in KINDS:
                if body.get(kind) is not None:
                    kinds[kind] = kinds.get(kind, 0) + body[kind]
            model = body.get("model")
            models[model] = models.get(model, 0) + body["tokens"]
            if body.get("cost_usd") is not None:
                costs.append((body["agent"], event, body["cost_usd"]))
            reports.append(
                dict(
                    at=shown_at(record), agent=body.get("agent"), model=model,
                    thread=thread_of(body, run_threads, state["experiment"]),
                    phase=body.get("phase"), tokens=body["tokens"],
                )
            )  # fmt: skip
        elif body["type"] == "meter":
            at, agent = shown_at(record), body["agent"]
            session = sessions.setdefault((agent, body.get("session")), dict(
                agent=agent, session=body.get("session"), model=None, cost_usd=None,
                context_percent=None,
            ))  # fmt: skip
            given = {k: body[k] for k in ("model", "cost_usd", "context_percent") if body.get(k) is not None}
            session.update(given, at=at, event=event)
            for limit in body.get("limits") or []:
                resets = limit.get("resets_at")
                limits[agent, limit["name"]] = dict(
                    agent=agent, name=limit["name"], used_percent=limit["used_percent"],
                    resets_at=resets, at=at,
                    # After a reset the old reading says nothing about the new window.
                    expired=bool(resets) and moment(resets) <= moment(now),
                )  # fmt: skip
    metered = {agent for (agent, _), s in sessions.items() if s["cost_usd"] is not None}
    parts = [(event, cost) for agent, event, cost in costs if agent not in metered]
    parts += [(s["event"], s["cost_usd"]) for s in sessions.values() if s["cost_usd"] is not None]
    return dict(
        cost_usd=claim(round(sum(c for _, c in parts), 4) if parts else None, "reported",
                       [event for event, _ in parts]),
        kinds=[dict(key=k, value=kinds[k]) for k in KINDS if k in kinds],
        by_model=[dict(key=key, value=value) for key, value in models.items()],
        reports=reports, sessions=list(sessions.values()), limits=list(limits.values()),
    )  # fmt: skip
