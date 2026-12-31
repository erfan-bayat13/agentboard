"""Accepted intent, and the reports that need comparing with it.

Everything here is pure. The rules are in docs/dev/contract.md.
"""

import hashlib
import json
from itertools import count

from .history import Conflict, answers, claim, moment, review_status, shown_at, thread_of
from .privacy import UNREADABLE, left_out


def requirements(records):
    """Accepted version, history and open proposals, in the order first proposed.

    Only a human decision creates a version. A stored acceptance whose base no
    longer matches is ignored, so its proposal stays open.
    """
    found, proposed = {}, {}
    for record in records:
        body = record["body"]
        if body["type"] == "requirement_proposal":
            requirement = found.setdefault(
                body["requirement"],
                dict(id=body["requirement"], kind=None, accepted=None, history=[], proposals=[]),
            )  # fmt: skip
            proposal = dict(
                id=record["id"],
                kind=body["kind"],
                text=body["text"],
                base_version=body.get("base_version"),
                agent=body.get("agent"),
                at=shown_at(record),
                basis=body["source"],
                sources=["event:" + record["id"]],
            )
            requirement["proposals"].append(proposal)
            proposed[record["id"]] = requirement, proposal
        elif body["type"] == "requirement_decision" and body["source"] == "human":
            requirement, proposal = proposed.get(body["proposal"], (None, None))
            if not proposal or proposal not in requirement["proposals"]:
                continue
            if body["state"] == "accepted":
                if proposal["base_version"] != current(requirement):
                    continue
                version = dict(
                    version=(current(requirement) or 0) + 1,
                    text=proposal["text"],
                    sources=proposal["sources"] + ["event:" + record["id"]],
                )
                requirement["history"].append(version)
                requirement["kind"] = proposal["kind"]
                requirement["accepted"] = dict(version, at=shown_at(record), basis="human")
            requirement["proposals"].remove(proposal)
    result = [r for r in found.values() if r["accepted"] or r["proposals"]]
    for requirement in result:
        for proposal in requirement["proposals"]:
            proposal["outdated"] = proposal["base_version"] != current(requirement)
        requirement["kind"] = requirement["kind"] or requirement["proposals"][0]["kind"]
    return result


def current(requirement):
    return requirement["accepted"] and requirement["accepted"]["version"]


def check_decision(records, proposal, state):
    """Refuse a decision that `requirements` would ignore."""
    if state not in ("accepted", "rejected"):
        raise ValueError("Accept or reject the proposal")
    for requirement in requirements(records):
        for entry in requirement["proposals"]:
            if entry["id"] == proposal:
                if state == "accepted" and entry["outdated"]:
                    raise Conflict(f"{requirement['id']} changed since this was proposed")
                return
    raise ValueError("Unknown or already decided proposal")


def accepted_versions(records):
    return {r["id"]: r["accepted"]["version"] for r in requirements(records) if r["accepted"]}


def standing(record, trees, accepted, reviews):
    """The evidence of one report in these files and what the user said about it, and
    whether all of its files can be compared."""
    files = cited_files(record, trees)
    version = item_version(record["id"], files, record["body"].get("requirements") or [], accepted)
    review = review_status(version, reviews, item=record["id"])
    measured = all(measurable(record, path, trees) for path in record["body"].get("files") or [])
    if not measured and review["freshness"] != "none":
        review["freshness"] = "unknown"
    given = answers(version, reviews, item=record["id"])
    return dict(files=files, version=version, review=review, answers=given), measured


def items(records, runs, state, evidence, trees):
    """Assessments, decisions and open questions, newest event first."""
    accepted = accepted_versions(records)
    reviews = [r for r in records if r["body"]["type"] == "review"]
    by_id = {r["id"]: r for r in records}
    run_threads = {run["id"]: run["thread"] for run in runs}
    reports = [r for r in records if r["body"]["type"] in ("assessment", "decision")]
    reports += open_questions(records)
    result = []
    for record in sorted(reports, key=lambda r: r["seq"], reverse=True):
        body = record["body"]
        kind = "question" if body["type"] == "thread" else body["type"]
        thread = thread_of(body, run_threads, state["experiment"])
        cited = body.get("requirements") or []
        shown, measured = standing(record, trees, accepted, reviews)
        review = shown["review"]
        # Reports from before verdicts existed count as unclear.
        if kind == "question":
            asks = state["thread"][body["thread"]]["waiting_on"] == "you"
        else:
            asks = kind == "assessment" and body.get("verdict") != "consistent"
        result.append(
            dict(
                id=record["id"],
                kind=kind,
                thread=thread,
                run=run_of(record, thread, runs, evidence, by_id),
                about=body.get("about") or [],
                # Losing sight of a file is not a change, so it reopens nothing.
                needs_you=(measured and review["freshness"] in ("stale", "unknown"))
                or (asks and review["state"] == "pending"),
                summary=body["question"] if kind == "question" else body["summary"],
                verdict=body.get("verdict"),
                requirements=cited,
                requirement_current=citations_current(cited, accepted),
                **shown,
                basis="reported",
                sources=["event:" + record["id"]],
            )
        )
    return result


def open_questions(records):
    """The events that asked the open questions. Repeating a question keeps its event."""
    asked = {}
    for record in records:
        body = record["body"]
        if body["type"] != "thread":
            continue
        if body.get("state") == "done":
            asked.pop(body["thread"], None)
        if "question" not in body:
            continue
        if not body["question"]:
            asked.pop(body["thread"], None)
        elif (
            body["thread"] not in asked
            or asked[body["thread"]]["body"]["question"] != body["question"]
        ):
            asked[body["thread"]] = record
    return list(asked.values())


def measurable(record, path, trees):
    """False if the worktree is gone, or the file is unreadable, left out or unknown to Git."""
    tree = trees.get(record["worktree"])
    if tree is None or tree.get(path, {}).get("hash") == UNREADABLE or left_out(tree, path):
        return False
    return path in tree or path in record["observed"]


def cited_files(record, trees):
    """Cited files with their live hash, compared with the hash at report time."""
    name, observed = record["worktree"], record["observed"]
    tree, files = trees.get(name), []
    for path in dict.fromkeys(record["body"].get("files") or []):
        live = (tree or {}).get(path, {}).get("hash")
        if live == UNREADABLE:
            live, status = None, "unknown"
        elif tree is None or path not in observed or left_out(tree, path):
            status = "unknown"
        elif live is None:
            status = "missing"
        else:
            status = "unchanged" if live == observed[path] else "changed"
        files.append(dict(path=path, worktree=name, hash=live, evidence=status))
    return files


def citation(ref):
    """Split `requirement:REQ-01@1`. The version is None if it cannot be read."""
    name, _, version = ref.removeprefix("requirement:").partition("@")
    return name, int(version) if version.isdecimal() and len(version) < 10 else None


def cite(ref, requirements):
    """The accepted version a report names, as (version, current, problem).

    Without exactly that version there is only a problem in words. The current text
    never stands in for it.
    """
    label = ref.removeprefix("requirement:")
    name, version = citation(ref)
    entry = next((r for r in requirements if r["id"] == name), None)
    if not entry:
        return None, None, f"Cited {label}, which is not an open or accepted requirement"
    if not label.partition("@")[2]:
        return None, None, f"Cited {name} without a version"
    if not entry["accepted"]:
        return None, None, f"Cited {label}, but {name} was never accepted"
    said = next((old for old in entry["history"] if old["version"] == version), None)
    if not said:
        return None, None, f"Cited {label}, a version that was never accepted"
    return said, entry["accepted"], None


def next_requirement(records):
    """The first free REQ number. A number already proposed, rejected or cited is not
    free, so an old citation cannot come to mean a new requirement."""
    used = set()
    for body in (record["body"] for record in records):
        names = [body["requirement"]] if body["type"] == "requirement_proposal" else []
        names += [citation(ref)[0] for ref in body.get("requirements") or []]
        for prefix, _, number in (name.partition("-") for name in names):
            if prefix.upper() == "REQ" and number.isdecimal() and len(number) < 10:
                used.add(int(number))
    return f"REQ-{next(n for n in count(1) if n not in used):02}"


def citations_current(cited, accepted):
    """False if any cited version was superseded, None if that cannot be told."""
    states = []
    for name, version in map(citation, cited):
        known = version and version <= accepted.get(name, 0)
        states.append(version == accepted[name] if known else None)
    if False in states:
        return False
    return None if None in states or not states else True


def item_version(key, files, cited, accepted):
    entries = sorted([f["worktree"], f["path"], f["hash"]] for f in files)
    versions = {name: accepted.get(name) for name, _ in map(citation, cited)}
    text = json.dumps([key, entries, versions], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def run_of(record, thread, runs, evidence, by_id):
    """The run whose diff shows this work: named, judged, or the latest that fits."""
    body, source = record["body"], "event:" + record["id"]
    if body.get("run"):
        return claim(body["run"], "reported", [source])
    for ref in body.get("about") or []:
        judged = by_id.get(ref.removeprefix("event:"), {}).get("body", {})
        if judged.get("type") == "decision" and judged.get("run"):
            return claim(judged["run"], "inferred", [ref])
    cited = set(body.get("files") or [])
    for run in runs if thread else ():
        if (
            (run["thread"], run["worktree"]) == (thread, record["worktree"])
            and moment(run["started"]) <= moment(record["received_at"])
            and any(f["path"] in cited for f in evidence.get(run["id"], {}).get("files", ()))
        ):
            return claim(run["id"], "inferred", [source])
    return claim(None, "unknown")
