"""Run a test command for the user and measure the result.

Only `agentboard test` starts a command, never the dashboard. The outcome is the
exit code. Counts and coverage come from files the test tool wrote itself.
"""

import json
import subprocess
import sys
import time
import xml.etree.ElementTree as ElementTree
from pathlib import Path

from .analysis import added_lines, is_code, is_test_file
from .history import code_digest
from .repository import snapshot

LIMIT = 50


def junit(path):
    """Counts and failed test names from a JUnit XML report."""
    counts, failures = dict(passed=0, failed=0, skipped=0), []
    for case in ElementTree.parse(path).getroot().iter("testcase"):
        kinds = {child.tag for child in case}
        kind = "failed" if kinds & {"failure", "error"} else "skipped" if "skipped" in kinds else "passed"
        counts[kind] += 1
        if kind == "failed":
            failures.append("::".join(filter(None, (case.get("classname"), case.get("name")))))
    return counts, failures[:LIMIT]


def coverage(path):
    """Percent covered and the missed lines per file, from coverage.py JSON or Cobertura XML."""
    text = Path(path).read_text("utf-8")
    if text.lstrip().startswith("{"):
        data = json.loads(text)
        missed = {name: set(file["missing_lines"]) for name, file in data["files"].items()}
        return round(data["totals"]["percent_covered"], 1), missed
    root, missed = ElementTree.fromstring(text), {}
    for item in root.iter("class"):
        lines = {int(n.get("number")) for n in item.iter("line") if n.get("hits") == "0"}
        missed.setdefault(item.get("filename"), set()).update(lines)
    return round(float(root.get("line-rate")) * 100, 1), missed


def untested(before, after, missed):
    """Changed lines the tests never reached. Test files themselves are left out."""
    result = {}
    for path, lines in missed.items():
        entry, old = after.get(path), before.get(path)
        if is_test_file(path) or not entry or "text" not in entry or entry == old:
            continue
        if old and "text" not in old:
            continue
        if hit := sorted(added_lines(old and old["text"], entry["text"]) & lines):
            result[path] = hit[:LIMIT]
    return result


def not_in_coverage(before, after, missed):
    """Changed code the report does not mention, so what the tests reach there is unknown."""
    return [
        path for path, entry in after.items()
        if is_code(path) and path not in missed and entry != before.get(path)
    ]  # fmt: skip


def fresh(path, started):
    """A report from an earlier run would describe other code."""
    file = Path(path)
    if not file.is_file() or file.stat().st_mtime < started - 2:
        raise ValueError(f"{path} was not written by this test run")
    return file


def run(board, command, run=None, thread=None, agent=None, behaviors=(), junit_file=None, coverage_file=None):
    """Run the command, store what was measured and return its exit code."""
    if not command:
        raise ValueError("Give the test command after --")
    if run and any(r["id"] == run for r in board.runs()) is False:
        raise ValueError("Unknown run")
    root = board.root_of(board.worktree)
    tree = snapshot(root)
    began, clock = time.time(), time.monotonic()
    code = subprocess.run(command).returncode
    # Files the tests wrote are not a later change, but an edit during the run is.
    after = snapshot(root)
    if all(after.get(path) == entry for path, entry in tree.items()):
        tree = after
    body = dict(
        v=2, type="test", source="observed", command=" ".join(command)[:400], exit_code=code,
        seconds=round(time.monotonic() - clock, 1), code=code_digest(tree),
        outcome="passed" if code == 0 else "failed", behaviors=list(behaviors),
    )  # fmt: skip
    problems = []
    if junit_file:
        try:
            body["counts"], body["failures"] = junit(fresh(junit_file, began))
        except (ValueError, OSError, ElementTree.ParseError) as error:
            problems.append(f"No test counts: {error}")
    if coverage_file:
        try:
            body["coverage"], missed = coverage(fresh(coverage_file, began))
            before = board.baseline(run)
            body["untested"] = untested(before, tree, missed)
            body["not_in_coverage"] = not_in_coverage(before, tree, missed)
        except (ValueError, OSError, KeyError, TypeError, AttributeError, ElementTree.ParseError) as error:
            problems.append(f"No coverage: {error}")
    counts = body.get("counts")
    body["summary"] = (
        ", ".join(f"{n} {name}" for name, n in counts.items() if n) or "No tests ran"
        if counts
        else f"Tests {body['outcome']}"
    )
    body |= {k: v for k, v in dict(run=run, thread=thread, agent=agent).items() if v}
    board.record(body)
    for problem in problems:
        print("Warning:", problem, file=sys.stderr)
    return code
