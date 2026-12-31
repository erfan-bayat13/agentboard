"""The project briefing: progress, threads, experiments and what changed.

Pure functions from stored records to `GET /project` fields. The rules are in
docs/dev/contract.md.
"""

from .history import ENTITIES, claim, moment, shown_at, thread_of
from .privacy import left_out

MILESTONE = ("id", "workstream", "title", "state", "blocked_by", "updated_at")
THREAD = (
    "id", "title", "state", "workstreams", "contributors", "next_action", "question",
    "waiting_on", "last_update",
)  # fmt: skip
EXPERIMENT = (
    "id", "title", "state", "thread", "launched_from", "started_at", "ended_at",
    "expected_end", "result", "updated_at",
)  # fmt: skip


def reported(entity, fields):
    """Select contract fields, leaving out the bookkeeping of history.fold."""
    names = (*fields, "out_of_order", "sources")
    return dict({name: entity[name] for name in names}, basis="reported")


def coordinator(records):
    """The latest briefing, or None if nobody wrote one."""
    for record in reversed(records):
        body = record["body"]
        if body["type"] == "briefing":
            return dict(
                agent=body["agent"], summary=body["summary"], at=shown_at(record),
                basis="reported", sources=["event:" + record["id"]],
            )  # fmt: skip
    return None


def workstreams(state, items):
    result = []
    for stream in state["workstream"].values():
        name = stream["id"]
        steps = [m for m in state["milestone"].values() if m["workstream"] == name]
        threads = [t for t in state["thread"].values() if name in t["workstreams"]]
        following = (
            m["id"]
            for wanted in ("blocked", "active", "planned")
            for m in steps
            if m["state"] == wanted
        )
        result.append(
            dict(
                id=name,
                title=stream["title"],
                milestones=[m["id"] for m in steps],
                threads=[t["id"] for t in threads],
                done=sum(m["state"] == "done" for m in steps),
                total=len(steps),
                state=stream_state(steps, threads, items),
                next_milestone=next(following, None),
                basis="reported",
                sources=stream["sources"],
            )
        )
    return result


def stream_state(steps, threads, items):
    """The first state with evidence wins. Its sources are the deciding events."""

    def set_by(entities, *states):
        return [e["set_by"]["state"] for e in entities if e["state"] in states]

    names = {t["id"] for t in threads}
    finished = set_by(steps, "done")
    choices = {
        "blocked": set_by(steps + threads, "blocked"),
        "waiting_on_you": [
            t["set_by"]["question" if t["question"] else "waiting_on"]
            for t in threads
            if t["waiting_on"] == "you"
        ],
        # Waiting threads are handled above, so any remaining item counts.
        "needs_decision": [
            source
            for item in items
            if item["needs_you"] and item["thread"] in names
            for source in item["sources"] or ["item:" + item["id"]]
        ],
        "active": set_by(steps, "active")
        + set_by(threads, "active", "waiting", "review"),
        "done": finished if len(finished) == len(steps) else [],
        "planned": [source for m in steps for source in m["sources"]],
    }
    for value, sources in choices.items():
        if sources:
            return claim(value, "inferred", dict.fromkeys(sources))
    return claim(None, "unknown")


def milestones(state):
    return [reported(m, MILESTONE) for m in state["milestone"].values()]


def threads(state, thread_tokens):
    return [
        dict(
            reported(t, THREAD),
            tokens=thread_tokens.get(t["id"]) or claim(None, "unknown"),
        )
        for t in state["thread"].values()
    ]


def experiments(state, now):
    """`now` is the response's ISO 8601 `generated_at`."""
    return [
        dict(
            reported(e, EXPERIMENT),
            code_version=claim(
                e["code_version"], "reported", [e["set_by"].get("code_version")]
            ),
            overdue=e["state"] == "running"
            and bool(e["expected_end"])
            and moment(now) > moment(e["expected_end"]),
        )
        for e in state["experiment"].values()
    ]


def changes(records, visit, trees, evidence=None, runs=()):
    """What changed since the visit, without the user's own actions.

    A worktree the visit did not cover is compared with the start of its first
    run, which needs `evidence` and `runs` (newest first) from the board. If
    either side of a comparison is missing, the worktree gets one entry with
    basis "unknown" and no path or status.
    """
    if not visit:
        return dict(since=None, events=[], files=[])
    new = [
        r
        for r in records
        if r["seq"] > visit["through_seq"]
        and not r["imported"]
        and r["body"]["type"] not in ("usage", "meter", "edit")
        and (r["body"]["type"], r["body"]["source"]) != ("skill", "observed")
        and basis(r["body"]) != "human"
    ]
    files = []
    for name in sorted(visit["trees"].keys() | trees.keys() | {r["worktree"] for r in new}):
        before, after = visit["trees"].get(name), trees.get(name)
        if before is None:
            before = first_baseline(name, evidence or {}, runs)
        if before is None or after is None:
            files.append(dict(worktree=name, path=None, status=None, basis="unknown"))
            continue
        # A file left out since then was not deleted.
        before = {path: known for path, known in before.items() if not left_out(after, path)}
        after = {path: entry["hash"] for path, entry in after.items()}
        for path in sorted(before.keys() | after.keys()):
            if before.get(path) != after.get(path):
                status = (
                    "added" if path not in before
                    else "deleted" if path not in after
                    else "modified"
                )  # fmt: skip
                files.append(
                    dict(worktree=name, path=path, status=status, basis="observed")
                )
    return dict(
        since=visit["at"], events=["event:" + r["id"] for r in new], files=files
    )


def first_baseline(worktree, evidence, runs):
    first = next((r["id"] for r in reversed(runs) if r["worktree"] == worktree), None)
    if first not in evidence:
        return None
    return {path: e["hash"] for path, e in evidence[first]["baseline"].items()}


def basis(body):
    """Reviews from the old run page have source "review" and are human too."""
    return "human" if body["source"] in ("human", "review") else body["source"]


def events(records, runs, state, wanted):
    """Describe wanted events and those of open threads, keyed by event ID.

    `wanted` holds plain IDs, without the `event:` prefix. The proposal behind
    each wanted decision is added, because the decision refers to it.
    """
    run_threads = {run["id"]: run["thread"] for run in runs}
    open_threads = {t["id"] for t in state["thread"].values() if t["state"] != "done"}
    wanted = set(wanted) | {
        r["body"]["proposal"]
        for r in records
        if r["id"] in wanted and r["body"]["type"] == "requirement_decision"
    }
    result = {}
    for record in records:
        body = record["body"]
        thread = thread_of(body, run_threads, state["experiment"])
        if record["id"] in wanted or thread in open_threads:
            texts = map(body.get, ("summary", "question", "result", "text", "skill"))
            result[record["id"]] = dict(
                seq=record["seq"], type=body["type"], basis=basis(body),
                at=shown_at(record), received_at=record["received_at"],
                agent=body.get("agent"), role=body.get("role"),
                run=body.get("run"), thread=thread, subject=subject(body),
                state=body.get("state"), summary=next(filter(None, texts), None),
                tokens=body.get("tokens"), phase=body.get("phase"),
                reason=body.get("reason"), alternatives=body.get("alternatives") or [],
            )  # fmt: skip
    return result


def subject(body):
    kind = body["type"]
    if kind in ENTITIES:
        return f"{kind}:{body[kind]}"
    if kind == "finish":
        return "run:" + body["run"]
    if kind == "requirement_decision":
        return "event:" + body["proposal"]
    if kind in ("watch", "review"):
        name = "item" if body.get("item") else "target"
        return f"{name}:{body[name]}"
    return None
