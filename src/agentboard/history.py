"""Project events: validation, and the state computed from them.

Everything here is pure. Storage lives in board.py. The rules are in
docs/dev/contract.md.
"""

import hashlib
import json
import re
from datetime import datetime

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
COMMON = {"v", "type", "source", "agent", "role", "summary", "occurred_at"}
COMMON |= {"run", "thread", "files"}
FIELDS = {
    "workstream": {"workstream", "title"},
    "milestone": {
        "milestone", "workstream", "title", "state", "blocked_by", "remove",
    },
    "thread": {
        "title", "state", "workstreams", "next_action", "question", "waiting_on",
        "remove",
    },
    "experiment": {
        "experiment", "title", "state", "launched_from", "started_at", "ended_at",
        "expected_end", "result", "code_version",
    },
    "briefing": set(),
    "progress": {"requirements"},
    "decision": {"requirements", "reason", "alternatives"},
    "assessment": {"requirements", "verdict", "about"},
    "usage": {
        "tokens", "phase", "model", "input", "output", "cache_read", "cache_write",
        "cost_usd",
    },
    "meter": {"session", "model", "cost_usd", "context_percent", "limits"},
    "skill": {"skill", "session"},
    "edit": {"session"},
    "test": {"outcome", "tests", "behaviors"},
    "requirement_proposal": {"requirement", "kind", "text", "base_version"},
    "requirement_decision": {"proposal", "state"},
    "watch": {"target", "path", "selector", "active", "selected_version"},
    "review": {"item", "target", "worktree", "version", "state"},
}  # fmt: skip
# Written only by `agentboard test`, which measures them itself.
MEASURED = {
    "command", "exit_code", "seconds", "code", "counts", "failures", "coverage", "untested",
    "not_in_coverage",
}  # fmt: skip
MACHINE = {"edit"}  # written only by `agentboard hook`
HUMAN = {"requirement_decision", "watch", "review"}
ENTITIES = ("workstream", "milestone", "thread", "experiment")
REVIEW_STATES = ("pending", "accepted", "revision requested", "dismissed")
CHOICES = {
    ("milestone", "state"): ("planned", "active", "blocked", "done"),
    ("thread", "state"): ("active", "waiting", "blocked", "review", "done"),
    ("experiment", "state"): (
        "queued", "running", "succeeded", "failed", "cancelled", "unknown",
    ),
    ("assessment", "verdict"): ("conflict", "consistent", "unclear"),
    ("test", "outcome"): ("passed", "failed"),
    ("requirement_decision", "state"): ("accepted", "rejected"),
    ("requirement_proposal", "kind"): ("constraint", "preference", "acceptance"),
    ("review", "state"): REVIEW_STATES,
}  # fmt: skip
REQUIRED = {
    "assessment": ("verdict", "summary"),
    "briefing": ("summary",),
    "decision": ("summary",),
    "progress": ("summary",),
    "usage": ("tokens",),
    "skill": ("skill",),
    "edit": ("files",),
    "requirement_proposal": ("requirement", "kind", "text"),
    "requirement_decision": ("proposal", "state"),
    "watch": ("target", "path", "selector"),
    "review": ("state",),
}
NAMES = {"workstream", "milestone", "thread", "experiment", "requirement", "target"}
TIMES = {"occurred_at", "started_at", "ended_at", "expected_end"}
LISTS = {"files", "workstreams", "requirements", "about", "tests", "behaviors"}
LISTS |= {"alternatives", "failures", "not_in_coverage"}
COUNTS = {"tokens", "base_version", "input", "output", "cache_read", "cache_write"}
AMOUNTS = {"cost_usd", "context_percent", "seconds", "coverage"}


class Conflict(ValueError):
    """The evidence or requirement changed since the page was shown (HTTP 409)."""


def claim(value, basis, sources=()):
    """A value that can be unknown on its own. Unknown always means None."""
    if value is None:
        basis, sources = "unknown", ()
    return dict(value=value, basis=basis, sources=list(sources))


def hashes(trees):
    """Drop file contents from live trees, for visits and digests."""
    return {
        name: {path: entry["hash"] for path, entry in tree.items()}
        for name, tree in trees.items()
    }


def moment(text):
    """Parse an ISO 8601 time. Times without a zone are ambiguous, so reject them."""
    value = datetime.fromisoformat(text)
    if value.tzinfo is None:
        raise ValueError(f"Time needs a zone: {text}")
    return value


def shown_at(record):
    """The reporter's time, unless it is missing or later than its receipt."""
    claimed = record["body"].get("occurred_at")
    received = record["received_at"]
    return claimed if claimed and moment(claimed) <= moment(received) else received


def validate(body):
    kind = body.get("type")
    if kind not in FIELDS:
        raise ValueError("Unknown event type")
    if body.get("v") != 2:
        raise ValueError("Project events use version 2")
    source = body.get("source")
    fields = FIELDS[kind] | (MEASURED if (kind, source) == ("test", "observed") else set())
    if extra := body.keys() - COMMON - fields:
        raise ValueError(f"Unknown field for {kind}: {', '.join(sorted(extra))}")
    allowed = {"human"} if kind in HUMAN else {"reported"}
    if kind in ("test", "skill"):
        allowed = {"observed", "reported"}
    if kind in MACHINE:
        allowed = {"observed"}
    if kind == "requirement_proposal":
        allowed = {"human", "reported"}
    if source not in allowed:
        raise ValueError(f"{kind} cannot have source {source}")
    if source == "reported" and not text(body.get("agent")):
        raise ValueError("Agent required")
    for field in REQUIRED.get(kind, ()) + ((kind,) if kind in ENTITIES else ()):
        if body.get(field) in (None, ""):
            raise ValueError(f"{kind} requires {field}")
    for field, value in body.items():
        if value is None:
            continue
        if field in NAMES and not (text(value) and ID.fullmatch(value)):
            raise ValueError(f"Invalid {field} ID")
        if field in TIMES:
            if not text(value):
                raise ValueError(f"Invalid {field}")
            moment(value)
        if field in LISTS and not (isinstance(value, list) and all(map(text, value))):
            raise ValueError(f"{field} must be a list of text")
        if (kind, field) in CHOICES and value not in CHOICES[kind, field]:
            raise ValueError(f"Invalid {kind} {field}")
        if field in COUNTS and not count(value):
            raise ValueError(f"{field} must be a nonnegative integer")
        if field in AMOUNTS and not amount(value):
            raise ValueError(f"{field} must be a nonnegative number")
        if field == "limits" and not (isinstance(value, list) and all(map(is_limit, value))):
            raise ValueError("limits must be a list with name and used_percent")
        if field in (
            "agent", "role", "summary", "run", "title", "next_action", "question",
            "waiting_on", "launched_from", "result", "code_version", "phase",
            "model", "session", "reason", "skill", "text", "proposal", "path", "version", "selected_version", "item",
        ) and not isinstance(value, str):  # fmt: skip
            raise ValueError(f"{field} must be text")
    blockers = body.get("blocked_by")
    if blockers is not None and not (
        isinstance(blockers, list) and all(map(text_blocker, blockers))
    ):
        raise ValueError("blocked_by must be a list of entries with a ref")
    remove = {} if body.get("remove") is None else body["remove"]
    if not isinstance(remove, dict) or not all(
        field in FIELDS[kind] & {"workstreams", "blocked_by"}
        and isinstance(values, list)
        and all(map(text, values))
        for field, values in remove.items()
    ):
        raise ValueError("Invalid remove")
    if kind == "review" and bool(body.get("item")) == bool(body.get("target")):
        raise ValueError("Review one item or one target")
    if kind == "watch" and not isinstance(body["selector"], dict):
        raise ValueError("Invalid selector")


def text(value):
    return isinstance(value, str) and bool(value.strip())


def count(value):
    return type(value) is int and 0 <= value <= 2**53 - 1


def amount(value):
    return type(value) in (int, float) and 0 <= value < 1e12


def is_limit(value):
    """One usage window, such as `{"name": "5 hours", "used_percent": 40}`."""
    if not isinstance(value, dict) or value.keys() - {"name", "used_percent", "resets_at"}:
        return False
    if value.get("resets_at") is not None:
        if not text(value["resets_at"]):
            return False
        moment(value["resets_at"])
    return text(value.get("name")) and amount(value.get("used_percent"))


def text_blocker(value):
    return isinstance(value, dict) and text(value.get("ref"))


def modern(body, run):
    """Present a version 1 body with version 2 field names."""
    body = dict(body, run=run)
    if body["v"] == 1:
        file = body.pop("file", None)
        body["files"] = [file] if file else []
        if body["type"] == "skill":
            body["skill"] = body["summary"]
    return body


def tree_digest(trees):
    """Identify the file state of all covered worktrees."""
    return hashlib.sha256(json.dumps(trees, sort_keys=True).encode()).hexdigest()


def code_digest(tree):
    """Identify the files of one worktree, to tell whether they changed since."""
    return tree_digest({path: entry["hash"] for path, entry in tree.items()})


def fold(records, runs=()):
    """Compute the current entities. Records must be in sequence order."""
    state = {kind: {} for kind in ENTITIES}
    run_threads = {run["id"]: run.get("thread") for run in runs}
    for record in records:
        body = record["body"]
        if body["type"] in ENTITIES:
            patch(state[body["type"]], record)
    for experiment in state["experiment"].values():
        origin = (experiment["launched_from"] or "").removeprefix("run:")
        experiment["thread"] = experiment["thread"] or run_threads.get(origin)
    for thread in state["thread"].values():
        thread["contributors"], thread["last_update"] = set(), None
        if thread["question"] and not thread["waiting_on"]:
            thread["waiting_on"] = "you"
    for record in records:
        body = record["body"]
        name = thread_of(body, run_threads, state["experiment"])
        thread = state["thread"].get(name)
        if thread and body.get("source") == "reported":
            thread["contributors"].add(body["agent"])
            thread["last_update"] = dict(
                event="event:" + record["id"], at=shown_at(record), agent=body["agent"]
            )
    for thread in state["thread"].values():
        thread["contributors"] = sorted(thread["contributors"])
    return state


def thread_of(body, run_threads, experiments):
    experiment = experiments.get(body.get("experiment"), {})
    return (
        body.get("thread") or run_threads.get(body.get("run")) or experiment.get("thread")
    )


def patch(entities, record):
    """Apply one report. Omitted fields stay, null clears, lists merge."""
    body = record["body"]
    kind = body["type"]
    fields = FIELDS[kind] - {"remove", kind}
    if kind == "experiment":
        fields = fields | {"thread"}
    entity = entities.setdefault(
        body[kind],
        dict(
            {f: [] if f in ("workstreams", "blocked_by") else None for f in fields},
            id=body[kind], sources=[], set_by={}, set_at={}, late=set(),
        ),
    )  # fmt: skip
    event, at = "event:" + record["id"], shown_at(record)
    if body.get("state") not in (None, "blocked") and "blocked_by" in fields:
        entity["blocked_by"] = []
    if kind == "thread" and body.get("state") == "done":
        entity["question"] = entity["waiting_on"] = None
    for field in fields & body.keys():
        value = body[field]
        if field == "question" and value and value == entity[field]:
            continue  # Repeating a question does not ask a new one.
        if field == "workstreams":
            value = list(dict.fromkeys(entity[field] + (value or []))) if value is not None else []
        elif field == "blocked_by":
            merged = {b["ref"]: b for b in entity[field] + value} if value is not None else {}
            value = list(merged.values())
        elif field in entity["set_at"]:
            late = moment(at) < moment(entity["set_at"][field])
            (entity["late"].add if late else entity["late"].discard)(field)
        entity[field] = value
        entity["set_by"][field], entity["set_at"][field] = event, at
    for field, gone in (body.get("remove") or {}).items():
        entity[field] = [
            v for v in entity[field] if (v if isinstance(v, str) else v["ref"]) not in gone
        ]
    entity["sources"].append(event)
    entity["updated_at"] = at
    entity["out_of_order"] = bool(entity["late"])


def review_status(version, records, item=None, target=None, worktree="main"):
    """The latest review and whether it still describes the current evidence."""
    latest = None
    for record in records:
        body = record["body"]
        if body["type"] == "review" and (
            body.get("item") == item
            if item
            else body.get("target") == target
            and (body.get("worktree") or "main") == worktree
        ):
            latest = body
    if not latest:
        return dict(state="pending", freshness="none", note=None)
    return dict(
        state=latest["state"], freshness=freshness(version, latest), note=latest.get("summary")
    )


def freshness(version, review):
    """Whether one review describes this version. A scope ID already fixes the content."""
    if (review.get("item") or "").startswith("scope/"):
        return "current"
    if not review.get("version"):
        return "unknown"
    return "current" if review["version"] == version else "stale"


def answers(version, records, item=None, target=None, worktree="main"):
    """Every review of one item or target, newest first.

    A review of a target in another worktree is listed if it was about this version,
    because an acceptance there counts here too.
    """
    found = []
    for record in records:
        body = record["body"]
        if body["type"] != "review" or body.get("item") != item or body.get("target") != target:
            continue
        place = (body.get("worktree") or "main") if target else None
        if target and place != worktree and body.get("version") != version:
            continue
        found.append(
            dict(
                id=record["id"], state=body["state"], freshness=freshness(version, body),
                note=body.get("summary"), at=record["received_at"], run=body.get("run"),
                worktree=place,
            )
        )  # fmt: skip
    return found[::-1]


def check_seen(found, seen):
    """Refuse a review from a page that did not show the latest answer."""
    if found and found[0]["id"] != seen:
        state = found[0]["state"]
        raise Conflict(f"Another answer was saved since this page was loaded: “{state}”")
