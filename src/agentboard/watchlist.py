"""Critical code the user selected, scope warnings and reporting gaps.

Everything here is pure. The rules are in docs/dev/contract.md.
"""

import ast
import hashlib
import json
import re

from .history import claim, review_status


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def split_lines(text):
    """Split where Python's parser does, so its line numbers fit. str.splitlines
    would also split at form feeds."""
    lines = re.split(r"\r\n|\r|\n", text)
    return lines if lines[-1] else lines[:-1]


def result(status, text=None, start=None, end=None, version=None):
    return dict(status=status, text=text, start=start, end=end, version=version)


def select(entry, selector, path=None):
    """Find the selected text in one tree entry.

    `unavailable` means the selection cannot be judged: no readable text, Python
    that does not parse, a function in another language, an ambiguous line block or
    a malformed selector. `missing` means it is known to be gone. Pass `path` so
    another language is recognised even if its text happens to parse as Python.
    """
    if entry is None:
        return result("missing")
    kind, text = selector.get("kind"), entry.get("text")
    if kind == "file":
        if text is None:
            return result("unavailable", version=entry["hash"])
        return result("ok", text, 1, len(split_lines(text)), entry["hash"])
    if text is None:
        return result("unavailable")
    if kind == "function":
        if path and not path.endswith((".py", ".pyi")):
            return result("unavailable")
        return select_function(text, selector.get("name"))
    if kind == "lines":
        return select_lines(text, *map(selector.get, ("start", "end", "hash")))
    return result("unavailable")


def select_function(text, wanted):
    """Of several definitions with one name, take the last. Python does the same."""
    found = None

    def visit(node, prefix):
        nonlocal found
        for child in ast.iter_child_nodes(node):
            name = prefix
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = prefix + child.name
                if name == wanted and not isinstance(child, ast.ClassDef):
                    found = child
                name += "."
            visit(child, name)

    try:
        visit(ast.parse(text.removeprefix("\ufeff")), "")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return result("unavailable")
    if not found:
        return result("missing")
    lines, start = split_lines(text), found.lineno
    if found.decorator_list:
        start = found.decorator_list[0].lineno
        while not lines[start - 1].lstrip().startswith("@"):  # "@(" on its own line
            start -= 1
    return excerpt("ok", lines, start, found.end_lineno)


def excerpt(status, lines, start, end):
    text = "\n".join(lines[start - 1 : end])
    return result(status, text, start, end, digest(text))


def select_lines(text, start, end, wanted):
    """Without a hash, return the lines as they are, for making a new selection."""
    if type(start) is not int or type(end) is not int or not 1 <= start <= end:
        return result("unavailable")
    lines = split_lines(text)
    here = excerpt("ok", lines, start, end) if end <= len(lines) else result("missing")
    if not wanted or here["version"] == wanted:
        return here
    size = end - start + 1
    matches = [
        first
        for first in range(1, len(lines) - size + 2)
        if digest("\n".join(lines[first - 1 : first - 1 + size])) == wanted
    ]
    if len(matches) > 1:
        return result("unavailable")
    if matches:
        return excerpt("moved", lines, matches[0], matches[0] + size - 1)
    return here


def watched(records):
    """The latest selection of each target, without the ones switched off."""
    latest = {}
    for record in records:
        body = record["body"]
        if body["type"] == "watch" and body.get("source") == "human":
            latest[body["target"]] = record
    return {k: r for k, r in latest.items() if r["body"].get("active") is not False}


def locate(records, trees, worktree, target, body):
    """Find a target in one worktree.

    Text that was approved there is followed when it moves. Missing or unreadable
    code gets a version too, so the user can review it and hear about the next change.
    """
    if worktree not in trees:
        return result("unavailable")
    path, selector = body["path"], body["selector"]
    entry = trees[worktree].get(path)
    approved = own_reviews(records, target).get(worktree) or {}
    found = None
    if selector.get("kind") == "lines" and approved.get("state") == "accepted":
        anchor = dict(selector, hash=approved.get("version"))
        found = select(entry, anchor, path)
        if found["version"] != approved.get("version"):
            found = None
    found = found or select(entry, selector, path)
    if not found["version"]:
        reason = found["status"]
        found["version"] = reason + (":" + entry["hash"] if entry else "")
    return found


def own_reviews(records, target):
    """The latest review of a target in each worktree, most recent last."""
    latest = {}
    for record in records:
        body = record["body"]
        if body["type"] == "review" and body.get("target") == target:
            name = body.get("worktree") or "main"
            latest.pop(name, None)
            latest[name] = body
    return latest


def latest_review(version, records, target, worktree):
    """The review that applies here, as shown and as stored.

    The worktree's own latest review comes first. If it does not cover this version,
    an acceptance of the same text in another worktree does. A revision request made
    elsewhere does not, because the text still has to be revised here.
    """
    latest = own_reviews(records, target)
    stored = latest.get(worktree)
    if version and (not stored or stored.get("version") != version):
        same = [name for name, body in latest.items() if body.get("version") == version]
        if same and latest[same[-1]]["state"] == "accepted":
            worktree, stored = same[-1], latest[same[-1]]
    return review_status(version, records, target=target, worktree=worktree), stored


def has_seen(records, evidence, worktree, path):
    """Whether this file is known to have existed in a worktree."""
    return any(
        r["worktree"] == worktree and r["observed"].get(path) for r in records
    ) or any(e["worktree"] == worktree and path in e["baseline"] for e in evidence.values())


def targets(records, trees, evidence):
    """One entry where the code was selected, plus other worktrees that need the user.

    If the worktree it was selected in is gone, the target is followed in main.
    A branch that never had the file raises no alert. Resetting a review to `pending` withdraws it, so `selected_version` counts again.
    """
    entries = []
    for target, record in watched(records).items():
        body, home = record["body"], record["worktree"]
        if home not in trees and "main" in trees:
            home = "main"
        selected = body.get("selected_version")
        original = locate(records, trees, home, target, body)["version"]
        for worktree in [home, *sorted(trees.keys() - {home})]:
            found = locate(records, trees, worktree, target, body)
            version = found["version"]
            review, stored = latest_review(version, records, target, worktree)
            reviewed = stored and stored["state"] != "pending"
            baseline = stored.get("version") if reviewed else selected
            needs_you = version is None or version != baseline
            # Without a baseline, a copy of the original says nothing new.
            copy = not baseline and version and version == original
            absent = found["status"] == "missing" and not has_seen(
                records, evidence, worktree, body["path"]
            )
            if worktree != home and (not needs_you or copy or absent):
                continue
            entries.append(
                dict(
                    id=target, worktree=worktree, path=body["path"],
                    selector=body["selector"], status=found["status"],
                    version=version, selected_version=selected, review=review,
                    needs_you=needs_you, basis="observed",
                    sources=["event:" + record["id"]],
                )
            )  # fmt: skip
    return entries


def merged_item(records, key, kind, summary, basis, hits):
    """Build one item from every run with this ID, given newest first as (run, file).

    The newest run supplies the run and thread. Files have one entry per worktree.
    """
    files = {}
    for run, file in hits:
        if file:
            files.setdefault(run["worktree"], file)
    files = [files[name] for name in sorted(files)]
    content = [key, [[f["worktree"], f["path"], f["hash"]] for f in files], []]
    version = digest(json.dumps(content))
    review = review_status(version, records, item=key)
    unsettled = review["state"] == "pending" or review["freshness"] in ("stale", "unknown")
    newest = hits[0][0]
    return dict(
        id=key, kind=kind, thread=newest.get("thread"),
        run=claim(newest["id"], "observed"), about=[],
        needs_you=kind == "scope" and unsettled,
        summary=summary, verdict=None, requirements=[], requirement_current=None,
        files=files, version=version, review=review, basis=basis, sources=[],
    )  # fmt: skip


def scope_items(records, runs, evidence):
    """Changes outside a run's declared scope. A finished run holds frozen files, so
    whether they still match the working tree is unknown here."""
    hits, summaries = {}, {}
    for run in runs:
        proof = evidence[run["id"]]
        for warning in proof["items"]:
            path = warning["file"]
            digest_now = (proof["current"].get(path) or {}).get("hash")
            state = "unchanged" if digest_now else "missing"
            file = dict(
                path=path, worktree=run["worktree"], hash=digest_now,
                evidence="unknown" if proof["finished"] else state,
            )  # fmt: skip
            hits.setdefault(warning["id"], []).append((run, file))
            summaries[warning["id"]] = warning["summary"]
    return [
        merged_item(records, key, "scope", summaries[key], "observed", found)
        for key, found in hits.items()
    ]


def gap_items(records, runs, evidence):
    """Expected skills that no report in the run mentions. This relies on stored
    reports only, so it also holds for a run whose worktree was removed."""
    reported = {
        (r["body"].get("run"), r["body"]["skill"])
        for r in records
        if r["body"]["type"] == "skill"
    }
    hits = {}
    for run in runs:
        for skill in dict.fromkeys(evidence[run["id"]]["skills"]):
            if (run["id"], skill) not in reported:
                hits.setdefault(skill, []).append((run, None))
    return [
        merged_item(
            records, "skill/" + skill, "gap", f"No usage reported for {skill}",
            "unknown", found,
        )
        for skill, found in hits.items()
    ]  # fmt: skip


def code(records, trees, evidence, target, worktree):
    """The live selection, and separately the diff of its file from one run.

    `run_finished` tells the page that the diff is frozen and may be older than the
    text.
    """
    record = watched(records).get(target)
    if not record:
        raise ValueError("Unknown target")
    if worktree not in trees.keys() | {r["worktree"] for r in records}:
        raise ValueError("Unknown worktree")
    body = record["body"]
    run = change = None
    for key, proof in evidence.items():  # oldest first
        for file in proof["files"] if proof["worktree"] == worktree else ():
            if file["path"] == body["path"]:
                run, change = key, file
    return dict(
        target=target, worktree=worktree, path=body["path"], selector=body["selector"],
        **locate(records, trees, worktree, target, body),
        run=run, run_finished=run and evidence[run]["finished"],
        diff=change and change["diff"],
    )  # fmt: skip
