"""How far the evidence for each task goes, from the request to the user's review.

The request itself is `given`. Every later step is `proven`, `weak`, `broken` or `missing`. Only something AgentBoard measured
or the user decided counts as proven, which the page calls "Measured" or "Decided by you". It never means that the code is
right. An agent's word alone is weak. No model is used.
"""

from .analysis import is_code
from .history import answers, code_digest, moment, review_status, shown_at
from .intent import cite

SETTLED = ("accepted", "dismissed")
ORDER = ("broken", "weak", "missing", "proven")


def count(n, one):
    return f"{n} {one}" if n == 1 else f"{n} {one}s"


def step(key, state, summary, detail=None, basis="unknown", ref=None, sources=()):
    return dict(key=key, state=state, summary=summary, detail=detail or None, basis=basis,
                ref=ref, sources=list(sources))  # fmt: skip


def standing(item):
    """The user's current answer to an item: a review state, `stale`, `unclear` or None."""
    review = item["review"]
    if review["freshness"] == "none" or review["state"] == "pending":
        return None
    return {"current": review["state"], "stale": "stale"}.get(review["freshness"], "unclear")


def owner_of(record, runs):
    """The run a record belongs to. Without a run, the latest one of its thread by then."""
    body, at = record["body"], moment(shown_at(record))
    if body.get("run"):
        return body["run"]
    past = [r for r in runs if r["thread"] and r["thread"] == body.get("thread") and moment(r["started"]) <= at]
    return max(past, key=lambda run: moment(run["started"]))["id"] if past else None


def asked(run, requirements, cited):
    """The request, with the text of each requirement version that was cited."""
    notes = []
    for ref in dict.fromkeys(ref for item in cited for ref in item["requirements"]):
        said, now, problem = cite(ref, requirements)
        name = ref.removeprefix("requirement:")
        notes.append(problem or f"You agreed: {said['text']} ({name})")
        if said and now["version"] != said["version"]:
            notes.append(f"Changed since: {now['text']} (@{now['version']})")
    if not run:
        return step("asked", "missing", "No task recorded", "Compared with the last commit")
    return step("asked", "given", run["task"], ". ".join(notes), "reported", "run:" + run["id"])  # fmt: skip


def against(check, requirements):
    """What a report was compared with. Only accepted versions count as agreed."""
    if not check["requirements"]:
        return "the request"
    clear = all(cite(ref, requirements)[0] for ref in check["requirements"])
    return "what you agreed" if clear else "an unclear requirement"


def judged(choice, checks, requirements):
    """One decision with the assessment about it, as (state, detail, basis)."""
    check = checks[0] if checks else choice
    mine, verdict = standing(check), check.get("verdict")
    if mine == "revision requested":
        return "broken", "You asked for a change", "human"
    if mine in SETTLED:
        return "proven", f"You {mine} it", "human"
    if mine == "stale":
        return "weak", "Changed since your review", "observed"
    if mine == "unclear":
        return "weak", "You reviewed it, but which version is unknown", "human"
    moved = check["requirement_current"] is False or any(f["evidence"] == "changed" for f in check["files"])
    if verdict and moved:
        return "weak", "Judged before the latest change", "reported"
    basis = against(check, requirements)
    if verdict == "conflict":
        return "broken", f"Conflicts with {basis}", "reported"
    if verdict == "unclear":
        return "weak", f"May not match {basis}", "reported"
    if verdict == "consistent":
        return "weak", f"Matches {basis}, says the reviewer", "reported"
    agreed = any(entry["accepted"] for entry in requirements)
    return "weak", "Not compared with what you agreed" if agreed else "Only the agent's word", "reported"


def chose(choices, requirements):
    if not choices:
        return step("chose", "missing", "No decision reported")
    found = [(*judged(choice, checks, requirements), choice, checks) for choice, checks in choices]
    state, detail, basis, choice, checks = min(found, key=lambda entry: ORDER.index(entry[0]))
    if len(found) > 1:
        detail += f". {count(len(found) - 1, 'more decision')}"
    shown = checks[0] if checks else choice
    sources = dict.fromkeys(choice["sources"] + shown["sources"])
    return step("chose", state, choice["summary"], detail, basis, "item:" + shown["id"], sources)


def changed(proof, scope, findings):
    ref = "run:" + proof["id"] if proof["id"] else "code"
    if proof["current"] is None:
        return step("changed", "missing", "Could not be compared", ref=ref)
    if not (files := proof["files"]):
        return step("changed", "missing", "No file changed", basis="observed", ref=ref)
    outside = [item for item in scope if standing(item) not in SETTLED]
    known = any(f["added"] is not None for f in files)
    notes = ["Line counts unknown"] if not known else [f"+{sum(f['added'] or 0 for f in files)} −{sum(f['removed'] or 0 for f in files)}"]
    if outside:
        notes = [f"{len(outside)} outside the agreed scope"]
        ref = "item:" + outside[0]["id"]
    elif findings:
        notes.append(f"{count(len(findings), 'thing')} worth a look")
    summary = files[0]["path"].split("/")[-1] if len(files) == 1 else count(len(files), "file")
    return step("changed", "broken" if outside else "proven", summary, ", ".join(notes), "observed", ref)


def check_of(body):
    """Which check a test result is about, so a later result replaces an earlier one."""
    return body.get("command") or (*(body.get("tests") or ()), None, *(body.get("behaviors") or ()))


def reach(body, proof):
    """What a measured pass is known to reach, as (known to be complete, words)."""
    if not any(is_code(file["path"]) and file["status"] != "deleted" for file in proof["files"]):
        return True, "No code file changed"
    if body.get("coverage") is None:
        return False, "No coverage recorded, so what it reaches is unknown"
    # Without this run's ID the changed lines were counted from the last commit.
    if body.get("run") != proof["id"]:
        return False, "Coverage was not compared with the start of this task"
    if missed := [len(lines) for lines in (body.get("untested") or {}).values()]:
        least = "At least " if max(missed) >= 50 else ""  # testrun.LIMIT
        return False, f"{least}{count(sum(missed), 'changed line')} not reached"
    if (absent := body.get("not_in_coverage")) is None:
        return False, "Which changed files the coverage includes is unknown"
    if absent:
        return False, f"{count(len(absent), 'changed file')} not in the coverage, so what it reaches there is unknown"
    return True, "Every changed line that can run was reached"


def tested(tests, proof, findings):
    """The newest result decides. An older failure of another check is never hidden.

    A pass counts as measured all the way only if it is also known what it reached.
    """
    if not tests:
        return step("tested", "missing", "No test reported")
    last, body = tests[-1], tests[-1]["body"]
    measured, sources = body["source"] == "observed", ["event:" + last["id"]]

    def result(state, detail):
        summary = body.get("summary") or f"Tests {body.get('outcome') or 'without an outcome'}"
        if measured and body["outcome"] == "passed" and not body.get("counts"):
            summary = "Passed"
        return step("tested", state, summary, detail, body["source"], "tests", sources)

    if body.get("outcome") == "failed":
        return result("broken", "Failed, measured" if measured else "Failed, says the agent")
    if body.get("outcome") != "passed":
        return result("weak", "The outcome was not reported")
    results = {check_of(record["body"]): record for record in tests}
    failed = [r for r in results.values() if r["body"].get("outcome") == "failed"]
    first, notes, whole = "Claimed, not measured", [], False
    if measured:
        same = proof["current"] is not None and code_digest(proof["current"]) == body["code"]
        first = "Measured on this code" if same else "Measured, but files changed since"
        whole, words = reach(body, proof)
        if (counts := body.get("counts")) and not counts["passed"]:
            whole, words = False, "No test ran"
        whole = whole and same
        notes.append(words)
    if failed:
        notes.append("Another check failed before")
        sources.append("event:" + failed[-1]["id"])
    if findings:
        notes.append(f"{count(len(findings), 'thing')} worth a look in the tests")
    if proof.get("cleaned") and any("test" in file["tags"] for file in proof["files"]):
        notes.append("Source text removed, so test changes are unknown")
        whole = False
    done = whole and not failed and not findings
    return result("proven" if done else "weak", ". ".join([first, *notes]))


def acceptance(run, proof, waiting, records):
    """The user's answer to a task as a whole. It covers the files the run changed.

    It is only offered if no decision or scope warning has to be answered instead, so
    one click cannot settle a conflict by accident.
    """
    if not run or proof["current"] is None or waiting:
        return None
    current = proof["current"]
    changed = {f["path"]: current[f["path"]] if f["path"] in current else dict(hash="") for f in proof["files"]}
    item, version = "task/" + run["id"], code_digest(changed)
    return dict(item=item, version=version, review=review_status(version, records, item=item),
                answers=answers(version, records, item=item))  # fmt: skip


def reviewed(choices, scope, whole):
    items = [checks[0] if checks else choice for choice, checks in choices] + scope
    answers = [standing(item) for item in items]
    done = sum(answer in SETTLED for answer in answers)
    left = next((item for item in items if standing(item) not in SETTLED), None)
    ref = left and "item:" + left["id"]
    if not items:
        answer = whole and standing(whole)
        if answer == "accepted":
            return step("you", "proven", "Accepted", "You accepted this task", "human")
        if answer == "stale":
            return step("you", "weak", "Changed since you accepted it", None, "observed")
        return step("you", "missing", "Not reviewed", "No decision to review")
    if "revision requested" in answers:
        item = items[answers.index("revision requested")]
        return step("you", "broken", "You asked for a change", None, "human", "item:" + item["id"])
    if not left:
        return step("you", "proven", "Reviewed", count(done, "answer") + " from you", "human", "item:" + items[0]["id"])
    if "stale" in answers:
        return step("you", "weak", "Changed since your review", None, "observed", ref)
    if "unclear" in answers:
        return step("you", "weak", "Reviewed, version unknown", None, "human", ref)
    if done:
        return step("you", "weak", f"{done} of {len(items)} reviewed", None, "human", ref)
    return step("you", "missing", "Not reviewed", f"{count(len(items), 'thing')} to review", ref=ref)


def tasks(records, runs, evidence, commit, items, requirements):
    """One entry per run, newest first. Work without any run is one entry without a task."""
    by_event = {record["id"]: record for record in records}
    owners = {record["id"]: owner_of(record, runs) for record in records
              if record["body"]["type"] in ("decision", "assessment", "test")}  # fmt: skip
    choices, orphans = {}, []
    for item in items:
        if item["kind"] == "decision":
            choices[item["id"]] = (item, [])
    for item in items:
        if item["kind"] == "assessment":
            about = [ref.removeprefix("event:") for ref in item["about"]]
            hits = [name for name in about if name in choices]
            for name in hits:
                choices[name][1].append(item)
            if not hits:
                orphans.append((item, []))

    def belongs(item, run):
        return (item["run"]["value"] or (owners.get(item["id"]) if item["id"] in by_event else None)) == run

    def entry(run, proof):
        name = run and run["id"]
        mine = [pair for pair in [*choices.values(), *orphans] if belongs(pair[0], name)]
        paths = {warning["id"] for warning in proof["items"]}
        scope = [item for item in items if item["kind"] == "scope" and item["id"] in paths]
        open_ = [i for i in items if i["kind"] == "finding" and belongs(i, name) and standing(i) not in SETTLED]
        tests = [r for r in records if r["body"]["type"] == "test" and owners[r["id"]] == name
                 and (name or r["worktree"] == proof["worktree"])]  # fmt: skip
        whole = acceptance(run, proof, mine or scope, records)
        steps = [
            asked(run, requirements, [i for choice, checks in mine for i in (choice, *checks)]),
            chose(mine, requirements),
            changed(proof, scope, [i for i in open_ if not i["about_tests"]]),
            tested(tests, proof, [i for i in open_ if i["about_tests"]]),
            reviewed(mine, scope, whole),
        ]
    # Many tasks involve no decision worth reporting, so its absence alone is no gap.
        first = next(
            (s["key"] for s in steps if s["state"] not in ("given", "proven") and (s["key"], s["state"]) != ("chose", "missing")),
            None,
        )
        return dict(run=name, thread=run and run["thread"], worktree=proof["worktree"],
                    finished=proof["finished"], stops_at=first, acceptance=whole, steps=steps)  # fmt: skip

    result = [entry(run, dict(evidence[run["id"]], id=run["id"])) for run in runs]
    if commit and commit["files"]:
        result.append(entry(None, dict(commit, id=None, items=[], finished=None)))
    return result
