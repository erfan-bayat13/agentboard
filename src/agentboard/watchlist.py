"""Critical code the user selected, scope warnings and reporting gaps.

Everything here is pure. The rules are in docs/dev/contract.md.
"""

import ast
import hashlib
import json
import re

from . import analysis, cfamily
from .history import answers, claim, review_status
from .privacy import NOT_STORED, left_out, secret


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def split_lines(text):
    """Split where Python's parser does, so its line numbers fit. str.splitlines
    would also split at form feeds."""
    lines = re.split(r"\r\n|\r|\n", text)
    return lines if lines[-1] else lines[:-1]


def result(status, text=None, start=None, end=None, version=None, places=None):
    """`places` counts the matches of a line block that could not be followed."""
    return dict(status=status, text=text, start=start, end=end, version=version, places=places)


def select(entry, selector, path=None):
    """Find the selected text in one tree entry.

    `unavailable` means the selection cannot be judged: no readable text, Python
    that does not parse, C, C++ or CUDA whose structure is not clear, a function in
    another language, an ambiguous selection or a malformed selector. `missing` means it is known to be gone. Pass `path` so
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
        if path and cfamily.handles(path):
            return select_definition(text, selector.get("name"))
        if path and not path.endswith((".py", ".pyi")):
            return result("unavailable")
        return select_function(text, selector.get("name"))
    if kind == "lines":
        return select_lines(text, *map(selector.get, ("start", "end", "hash")))
    return result("unavailable")


def definitions(text):
    """Every function by its qualified name, or None if the text does not parse.
    Of several definitions with one name, take the last. Python does the same."""
    found = {}

    def visit(node, prefix):
        for child in ast.iter_child_nodes(node):
            name = prefix
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = prefix + child.name
                if not isinstance(child, ast.ClassDef):
                    found[name] = child
                name += "."
            visit(child, name)

    try:
        visit(ast.parse(text.removeprefix("\ufeff")), "")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    return found


def select_function(text, wanted):
    known = definitions(text)
    if known is None:
        return result("unavailable")
    if wanted not in known:
        return result("missing")
    return cut(split_lines(text), known[wanted])


def select_definition(text, wanted):
    """A function or kernel in C, C++ or CUDA. Overloads are never mixed up."""
    known = cfamily.find(text, wanted)
    if known is None or len(known) > 1:
        return result("unavailable", places=len(known) if known else None)
    if not known:
        return result("missing")
    return excerpt("ok", split_lines(text), known[0].start, known[0].end)


def cut(lines, found):
    """The lines of a function, with its decorators."""
    start = found.lineno
    if found.decorator_list:
        start = found.decorator_list[0].lineno
        while not lines[start - 1].lstrip().startswith("@"):  # "@(" on its own line
            start -= 1
    return excerpt("ok", lines, start, found.end_lineno)


def functions(text, path):
    """The functions a user can choose from, in file order. None if the structure of the
    file cannot be read."""
    if cfamily.handles(path):
        found = cfamily.choices(text)
        lines = split_lines(text)
        return found and [
            dict(name=name, start=d.start, end=d.end, kind=d.kind,
                 hash=excerpt("ok", lines, d.start, d.end)["version"])
            for name, d in found[0]
        ]  # fmt: skip
    known = definitions(text) if path.endswith((".py", ".pyi")) else None
    if known is None:
        return None
    lines = split_lines(text)
    found = [(name, cut(lines, node)) for name, node in known.items()]
    return [
        dict(name=name, start=part["start"], end=part["end"], kind="function", hash=part["version"])
        for name, part in sorted(found, key=lambda pair: pair[1]["start"])
    ]


def repeated(text, path):
    """Definitions nobody can choose, because their name and parameters occur twice."""
    found = cfamily.choices(text) if cfamily.handles(path) else None
    return found[1] if found else []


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
    matches = find_block(lines, size, wanted)
    if len(matches) > 1:
        return result("unavailable", places=len(matches))
    if matches:
        return excerpt("moved", lines, matches[0], matches[0] + size - 1)
    return here


def find_block(lines, size, wanted):
    """The first line of every block of this size with this hash."""
    return [
        first
        for first in range(1, len(lines) - size + 2)
        if digest("\n".join(lines[first - 1 : first - 1 + size])) == wanted
    ]


def selections(records):
    """The latest selection of each target, whether or not it is still watched.

    Watching the same selection again after stopping is an undo, so the original
    record stands, with its worktree.
    """
    found = {}
    for record in records:
        body = record["body"]
        if body["type"] == "watch" and body.get("source") == "human":
            before = found.get(body["target"])
            if body.get("active") is not False and not (before and before["body"] == body):
                found[body["target"]] = record
    return found


def watched(records):
    """The latest selection of each target, without the ones switched off."""
    latest, chosen = {}, selections(records)
    for record in records:
        body = record["body"]
        if body["type"] == "watch" and body.get("source") == "human":
            on = body.get("active") is not False
            latest[body["target"]] = chosen[body["target"]] if on else record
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
        if found["version"] != approved.get("version") and not found["places"]:
            found = None
    if left_out(trees[worktree], path):
        found = result("unavailable")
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
                    answers=answers(version, records, target=target, worktree=worktree),
                    needs_you=needs_you, basis="observed",
                    sources=["event:" + record["id"]],
                    start=found["start"], end=found["end"], places=found["places"],
                )
            )  # fmt: skip
    return entries


def shared_version(key):
    """The version of an item that several runs can share. Its ID fixes the content."""
    return digest(json.dumps([key, [], []]))


def merged_item(records, key, kind, summary, basis, hits, content=None):
    """Build one item from every run with this ID, given newest first as (run, file).

    The newest run supplies the run and thread. Files have one entry per worktree.
    """
    files = {}
    for run, file in hits:
        if file:
            files.setdefault(run["worktree"], file)
    files = [files[name] for name in sorted(files)]
    version = digest(json.dumps(content)) if content else shared_version(key)
    review = review_status(version, records, item=key)
    unsettled = review["state"] == "pending" or review["freshness"] in ("stale", "unknown")
    newest = hits[0][0]
    return dict(
        id=key, kind=kind, thread=newest.get("thread"),
        run=claim(newest["id"], "observed"), about=[],
        needs_you=kind == "scope" and unsettled,
        summary=summary, verdict=None, requirements=[], requirement_current=None,
        files=files, version=version, review=review,
        answers=answers(version, records, item=key), basis=basis, sources=[],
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


def comparisons(runs, evidence, trees, commit=None):
    """What each run started from and the files as they are now, newest run first.

    A finished run is compared with the live files too, so a problem that was
    fixed since is no longer listed. A removed worktree keeps its last state.
    """
    found = [dict(evidence[run["id"]], id=run["id"], thread=run["thread"]) for run in runs]
    if commit:
        found.append(dict(commit, id=None, thread=None))
    pairs = [(proof, trees.get(proof["worktree"], proof["current"])) for proof in found]
    # Files left out by now cannot be compared with the live ones.
    return [
        (dict(proof, files=[f for f in proof["files"] if not left_out(after, f["path"])]), after)
        for proof, after in pairs if after is not None
    ]  # fmt: skip


def finding_items(records, compared):
    """Deterministic findings. The user decides whether they matter, so none is
    listed under "Needs you" by itself."""
    hits, facts = {}, {}

    def add(finding, run, files):
        name = finding["name"] or finding["detail"]
        key = "finding/" + digest(json.dumps([finding["rule"], finding["path"], name]))
        hits.setdefault(key, []).extend((run, file) for file in files)
        facts.setdefault(key, finding)

    def seen(proof, after, path):
        entry = after.get(path)
        return dict(path=path, worktree=proof["worktree"], hash=entry and entry["hash"],
                    evidence="unchanged" if entry else "missing")  # fmt: skip

    for proof, after in compared:
        paths = [file["path"] for file in proof["files"]]
        for finding in analysis.check(proof["baseline"], after, paths):
            add(finding, proof, [seen(proof, after, finding["path"])])
    places = {}
    for proof, after in compared:
        for file in proof["files"] if proof["id"] and not proof["finished"] else ():
            places.setdefault(file["path"], {}).setdefault(proof["worktree"], (proof, after))
    for path, found in places.items():
        if len(found) > 1:
            names = ", ".join(sorted(found))
            detail = f"{path} is being changed in {len(found)} worktrees: {names}"
            finding = dict(rule="overlap", path=path, name=None, line=None, detail=detail)
            for proof, after in found.values():
                add(finding, proof, [seen(proof, after, path)])
    return [
        dict(
            merged_item(
                records, key, "finding", facts[key]["detail"], "observed", found,
                [key, facts[key]["detail"]],
            ),
            rule=facts[key]["rule"], label=analysis.RULES[facts[key]["rule"]],
            line=facts[key]["line"], about_tests=facts[key]["rule"] in analysis.TEST_RULES,
        )
        for key, found in hits.items()
    ]  # fmt: skip


def changed_files(compared):
    """Files changed by the work, each from the latest run that touched it, without
    their text."""
    result = {}
    for proof, _ in compared:
        for file in proof["files"]:
            key = proof["worktree"], file["path"]
            kept = {k: file[k] for k in ("path", "status", "added", "removed", "functions", "kernels", "tags", "note")}
            result.setdefault(key, dict(kept, worktree=proof["worktree"], run=proof["id"]))
    return list(result.values())


def gap_items(records, runs, evidence, seen=()):
    """Expected skills that no report in the run mentions. This relies on stored
    reports only, so it also holds for a run whose worktree was removed."""
    reported = {
        (r["body"].get("run"), r["body"]["skill"])
        for r in records
        if r["body"]["type"] == "skill"
    } | {(use["run"], use["skill"]) for use in seen}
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
        diff=change and change["diff"], note=change and change["note"],
        hidden=NOT_STORED if secret(body["path"])
        else "Left out by .agentboardignore." if left_out(trees.get(worktree), body["path"]) else None,
    )  # fmt: skip
