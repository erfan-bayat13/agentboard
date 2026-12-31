"""The full `GET /project` response, composed from one reading of the store and files.

The rules are in docs/dev/contract.md. The response names files and hashes but
never holds their contents or diffs.
"""

from types import SimpleNamespace

from . import board as storage
from . import briefing, intent, proof, rules, telemetry, verification, watchlist
from .history import REVIEW_STATES, fold, hashes, tree_digest


def read(board):
    """Collect everything one response needs.

    Records come before files. A record that arrives in between is missing from
    both `as_of` and the page, so marking the page as seen cannot hide it. Runs
    come after records and before evidence, so every link can be resolved.
    """
    visit = board.last_visit()
    records = board.records()
    runs = board.runs()
    trees = board.trees()
    evidence = board.evidence(trees)
    state = fold(records, runs)
    here = any(run["worktree"] == board.worktree for run in runs)
    commit = None if here else board.uncommitted(trees)
    compared = watchlist.comparisons(runs, evidence, trees, commit)
    log = telemetry.skill_log(records, runs, state, evidence)
    home = board.worktree if board.worktree in trees else "main"
    checked = rules.check(records, runs, evidence, trees.get(home), home, log)
    return SimpleNamespace(
        visit=visit, records=records, runs=runs, trees=trees, evidence=evidence,
        state=state, compared=compared, commit=commit, rules=checked,
        items=items(records, runs, state, evidence, trees)
        + watchlist.finding_items(records, compared)
        + rules.items(records, runs, evidence, checked),
    )  # fmt: skip


def items(records, runs, state, evidence, trees):
    """Reports and questions, newest event first. Then scope warnings and reporting
    gaps, newest run first, because no event says when those arose."""
    return (
        intent.items(records, runs, state, evidence, trees)
        + watchlist.scope_items(records, runs, evidence)
        + watchlist.gap_items(
            records, runs, evidence, telemetry.skill_log(records, runs, state, evidence)
        )
    )


def proofs(view):
    requirements = intent.requirements(view.records)
    return proof.tasks(
        view.records, view.runs, view.evidence, view.commit, view.items, requirements
    )


def project(board, now=None):
    return compose(board, read(board), now)


def compose(board, view, now=None):
    """Build the response. `now` is an ISO 8601 time, by default the current one."""
    now = now or storage.now()
    records, runs, state = view.records, view.runs, view.state
    trees, evidence, visit = view.trees, view.evidence, view.visit
    response = dict(
        v=1,
        project=dict(name=board.main_root.name),
        generated_at=now,
        as_of=dict(
            seq=records[-1]["seq"] if records else 0, tree=tree_digest(hashes(trees))
        ),
        visit=visit
        and dict(
            at=visit["at"],
            through_seq=visit["through_seq"],
            tree=tree_digest(visit["trees"]),
        ),
        coordinator=briefing.coordinator(records),
        workstreams=briefing.workstreams(state, view.items),
        milestones=briefing.milestones(state),
        threads=briefing.threads(state, telemetry.thread_tokens(records, runs, state)),
        experiments=briefing.experiments(state, now),
        runs=[
            dict(
                id=run["id"], task=run["task"], started=run["started"],
                finished=evidence[run["id"]]["finished"],
                thread=run["thread"], worktree=run["worktree"], text_removed=run["cleaned"],
            )
            for run in runs
        ],
        requirements=intent.requirements(records),
        next_requirement=intent.next_requirement(records),
        rules=view.rules,
        proof=proofs(view),
        items=view.items,
        changes=briefing.changes(records, visit, trees, evidence, runs),
        targets=watchlist.targets(records, trees, evidence),
        skills=telemetry.skills(records, runs, state, evidence),
        skill_log=telemetry.skill_log(records, runs, state, evidence),
        available_skills=telemetry.available_skills(trees, board.worktree),
        tests=dict(
            verification.tests(records, runs, evidence),
            measured=verification.measured(records, runs, trees),
            suite=verification.suite(trees, board.worktree),
            changes=verification.test_changes(view.compared),
        ),
        code=dict(files=watchlist.changed_files(view.compared), since_commit=bool(view.commit),
                  left_out=left_out(trees, evidence)),
        tokens=telemetry.tokens(records, runs, state),
        usage=dict(
            telemetry.spending(records, runs, state, now),
            since_visit=telemetry.since_visit(records, runs, state, visit),
        ),
        events={},
        warnings=board.warnings(),
        states=REVIEW_STATES,
    )  # fmt: skip
    # Resolving a reference can add an event that refers to another one.
    wanted = set()
    while new := set(references(response)) - wanted:
        wanted |= new
        response["events"] = briefing.events(records, runs, state, wanted)
    return response


def left_out(trees, evidence):
    """Existing files the user's ignore file hides, per worktree. An open run also
    hides those its start snapshot left out."""
    result = []
    for name, tree in trees.items():
        extra = [e["unhidden"] for e in evidence.values() if e["worktree"] == name and not e["finished"]]
        if total := tree.left_out + max(extra, default=0):
            result.append(dict(worktree=name, files=total))
    return result


def references(value):
    """The ID in every `event:` reference, wherever it appears."""
    if isinstance(value, str):
        if value.startswith("event:"):
            yield value.removeprefix("event:")
    elif isinstance(value, (dict, list, tuple)):
        for child in value.values() if isinstance(value, dict) else value:
            yield from references(child)
