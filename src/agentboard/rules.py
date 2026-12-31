"""The user's own project rules, compared with what is known about each run.

Rules come from `.agentboard.toml`. Pure, no model involved. A result is `followed`,
`mismatch` (the evidence contradicts the rule) or `unknown`. A missing report is never a
mismatch. The rules are in docs/dev/contract.md.
"""

import json
import tomllib
from fnmatch import fnmatchcase

from .history import code_digest
from .proof import count, owner_of
from .telemetry import run_during
from .watchlist import digest, merged_item

FILE = ".agentboard.toml"
KINDS = ("skill", "tests")
MOST = 50
ORDER = ("mismatch", "unknown", "followed")


def matches(path, pattern):
    """`*` and `?` stay inside one name, `**` stands for any number of folders."""
    parts = (pattern + "/*" if pattern.endswith("**") else pattern).split("/")

    def skip(places):  # `**` can also stand for no folder
        for at in list(places):
            while at < len(parts) and parts[at] == "**":
                at += 1
                places.add(at)
        return places

    places = skip({0})
    for name in path.split("/"):
        places = skip({
            at if parts[at] == "**" else at + 1 for at in places if at < len(parts)
            and (parts[at] == "**" or fnmatchcase(name, parts[at].replace("[", "[[]")))
        })  # fmt: skip
    return len(parts) in places


def parse(entry):
    """The rules in the file, and why it cannot be used. One mistake disables all of them."""
    if entry is None:
        return [], None
    if "text" not in entry:
        return [], "it cannot be read as text"
    try:
        data = tomllib.loads(entry["text"])
    except (ValueError, RecursionError) as error:
        return [], f"it is not valid TOML. {str(error)[:200]}"
    found = data.get("rules", [])
    if extra := data.keys() - {"rules"}:
        return [], f"“{sorted(extra)[0][:80]}” is not known. Only [[rules]] can be used"
    if not isinstance(found, list) or not all(isinstance(rule, dict) for rule in found):
        return [], "each rule starts with [[rules]]"
    if len(found) > MOST:
        return [], f"it has {len(found)} rules. Use at most {MOST}"
    for number, rule in enumerate(found, 1):
        if extra := rule.keys() - {"text", "when", *KINDS}:
            return [], f"rule {number} has the unknown field “{sorted(extra)[0][:80]}”"
        for name in ("text", "when", *(rule.keys() & set(KINDS))):
            if not isinstance(rule.get(name), str) or not rule[name].strip():
                return [], f"rule {number} needs {name} as text"
        if len(rule.keys() & set(KINDS)) != 1:
            return [], f"rule {number} needs either skill or tests"
        if any(rule.get(name, "").startswith(("/", "./")) for name in ("when", "tests")):
            return [], f"rule {number} has a path that starts with / or ./. Start at the repository root, as in src/**"
    return found, None


def names(paths):
    return paths[0] if len(paths) == 1 else f"{paths[0]} and {count(len(paths) - 1, 'more file')}"


def skill_order(path, edits, uses):
    """What is known about one file, as (result, basis, sources).

    A hook sees one session and agent at a time, so each that edited the file is judged on
    its own. Reports of the run only help where the hook does not contradict them.
    """
    seen, sources = [], []
    for edit, group in edits:
        mine = [use for use, own in uses if own == group]
        kind = next((k for k in ("ready", "late") if any(path in use[k] for use in mine)), None)
        seen.append(kind)
        if kind:
            sources += [use["event"] for use in mine if path in use[kind]] + ["event:" + edit["id"]]
    if "late" in seen:
        return "mismatch", "observed", sources
    if seen and None not in seen:
        return "followed", "observed", sources
    said = [use for use, group in uses if group is None]
    for kind, result in (("ready", "followed"), ("late", "mismatch")):
        if hits := [use["event"] for use in said if path in use[kind]]:
            # Some edits were seen in time, so a later report does not contradict them.
            return ("unknown" if kind == "late" and "ready" in seen else result), "inferred", hits
    return "unknown", "unknown", []


def needs_skill(rule, run, paths, facts):
    skill, found = rule["skill"], {name: [] for name in ORDER}
    uses = [
        (use, group) for use, group in facts["uses"]
        if skill in (use["skill"], use["skill"].rsplit(":", 1)[-1])
        and (group is not None or use["run"] == run["id"])
    ]  # fmt: skip
    for path in paths:
        result, basis, sources = skill_order(path, facts["edits"].get((run["id"], path), ()), uses)
        found[result].append((path, basis, sources))
    result = next(name for name in ORDER if found[name])
    shown = found[result]
    listed = names([path for path, *_ in shown])
    known = any(use["run"] == run["id"] for use, _ in uses)
    bases = {basis for _, basis, _ in shown}
    # A hook misses changes made by shell commands, so an observed order covers seen edits only.
    before = f"the first seen edit of {listed}" if bases == {"observed"} else f"{listed} changed"
    words = {
        "followed": f"{skill} was loaded before {before}",
        "mismatch": f"{skill} was loaded after {listed} had already changed",
        "unknown": f"It is unknown whether {skill} was loaded before {listed} changed" if known
        else f"No load of {skill} is known, and it may not have been recorded",
    }[result]  # fmt: skip
    basis = "unknown" if result == "unknown" else "inferred" if "inferred" in bases else "observed"
    return result, words, basis, "skills" if known or result == "followed" else None, [s for *_, more in shown for s in more]


def needs_tests(rule, run, proof, facts):
    touched = [file for file in proof["files"] if matches(file["path"], rule["tests"])]
    kept = [file["path"] for file in touched if file["status"] != "deleted"]
    if kept:
        return "followed", f"{names(kept)} changed too", "observed", None, []
    tests = facts["tests"].get(run["id"], [])
    measured = [r for r in tests if r["body"]["source"] == "observed"]
    final = [r for r in measured if r["body"]["code"] == code_digest(proof["current"])]
    ran = [r for r in final if (counts := r["body"].get("counts")) is None or counts["passed"] + counts["failed"]]
    if ran:
        body = ran[-1]["body"]
        words = f"A test command was measured on the final files and {body['outcome']}. Which test files it ran is not recorded"
        return "followed", words, "observed", "tests", ["event:" + ran[-1]["id"]]
    if touched:
        return "mismatch", f"The only matching change deleted {names([f['path'] for f in touched])}", "observed", None, []
    if final:
        return "mismatch", "No matching file changed, and the measured command ran no test", "observed", "tests", ["event:" + final[-1]["id"]]
    words = "tests were measured before the last change" if measured else "a test run was only claimed" if tests else "no test run was measured"
    return "unknown", f"No matching file changed, and {words}", "unknown", "tests" if tests else None, []


def gather(records, runs, evidence, log):
    """Edits, skill uses and tests, by the run they belong to."""
    by_id, edits, tests = {"event:" + r["id"]: r for r in records}, {}, {}

    def group(record):
        """The session and agent a hook saw, or None for a report."""
        body = record["body"]
        return (record["worktree"], body.get("session"), body.get("agent")) if body["source"] == "observed" else None

    for record in records:
        body = record["body"]
        if body["type"] == "edit" and (run := run_during(record, runs, evidence)):
            for path in body["files"]:
                edits.setdefault((run["id"], path), []).append((record, group(record)))
        elif body["type"] == "test":
            tests.setdefault(owner_of(record, runs), []).append(record)
    return dict(edits=edits, tests=tests, uses=[(use, group(by_id[use["event"]])) for use in log])


def check(records, runs, evidence, tree, worktree, log):
    """The rules as they are now, each with the runs that changed a matching file, newest first."""
    found, problem = parse((tree or {}).get(FILE))
    facts = gather(records, runs, evidence, log) if found else None
    result = []
    for rule in found:
        runs_seen = []
        for run in runs:
            proof = evidence[run["id"]]
            if proof["current"] is None:
                state = ("unknown", "The changes of this run are unknown", "unknown", None, [])
                paths = []
            elif not (paths := [f["path"] for f in proof["files"] if matches(f["path"], rule["when"])]):
                continue
            elif "skill" in rule:
                state = needs_skill(rule, run, paths, facts)
            else:
                state = needs_tests(rule, run, proof, facts)
            name, detail, basis, page, sources = state
            ref = page or "run:" + run["id"]
            if name == "mismatch":
                ref = "item:finding/" + digest(json.dumps([FILE, rule, run["id"]], sort_keys=True))
            runs_seen.append(dict(run=run["id"], result=name, detail=detail, basis=basis, files=paths,
                                  ref=ref, sources=list(dict.fromkeys(sources))))  # fmt: skip
        result.append(dict({k: rule.get(k) for k in ("text", "when", *KINDS)}, runs=runs_seen))
    changed = [run["id"] for run in runs if any(f["path"] == FILE for f in evidence[run["id"]]["files"])]
    return dict(file=FILE, worktree=worktree, problem=problem and f"{FILE} is not used, because {problem}",
                changed_by=changed, rules=result)  # fmt: skip


def items(records, runs, evidence, checked):
    """Possible mismatches, next to the other findings. Like those, none needs the user by itself."""
    by_id, result = {run["id"]: run for run in runs}, []
    for rule in checked["rules"]:
        for entry in rule["runs"]:
            if entry["result"] != "mismatch":
                continue
            run, path = by_id[entry["run"]], entry["files"][0]
            now = evidence[run["id"]]["current"].get(path)
            file = dict(path=path, worktree=run["worktree"], hash=now and now["hash"],
                        evidence="unchanged" if now else "missing")  # fmt: skip
            key = entry["ref"].removeprefix("item:")
            detail = f"{rule['text'].strip().rstrip('.')}. {entry['detail']}"
            item = merged_item(records, key, "finding", detail, entry["basis"], [(run, file)], [key, entry["detail"]])
            result.append(dict(item, rule="project-rule", label="May not follow your rule",
                               line=None, about_tests=rule["tests"] is not None))  # fmt: skip
    return result
