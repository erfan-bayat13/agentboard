"""Test evidence checks. D4 IDs refer to docs/dev/acceptance.md."""

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from agentboard.board import Board
from agentboard.history import claim
from agentboard.repository import changes
from agentboard.verification import tests as build

SCENARIOS = (Path(__file__).parents[1] / "docs/dev/scenarios.md").read_text()
U1, V1 = [
    re.search(rf"^`{name}`.*?```python\n(.*?)```", SCENARIOS, re.S | re.M)[1]
    for name in ("U1", "V1")
]
WEAK = re.sub(r"assert .*", "assert True", V1)
PATH = "tests/test_attention.py"
RUN = dict(id="r1", task="", started="2026-12-30T20:00:00Z", thread="t", worktree="main")
UNKNOWN = claim(None, "unknown")


def scenario_records():
    block = re.search(r"## Input records.*?```json\n(.*?)```", SCENARIOS, re.S)[1]
    return [dict(r, worktree="main", imported=False) for r in json.loads(block)]


def record(seq, seen=None, outcome=None, minute=None, worktree="main", kind=None):
    """`seen` is the observed hash of PATH."""
    kind = kind or ("test" if outcome else "progress")
    body = dict(v=2, type=kind, source="reported", agent="a", summary="s", run="r1")
    if kind != "finish":
        body["files"] = [PATH]
    if outcome:
        body["outcome"] = outcome
    at = f"2026-12-30T{minute or f'20:{seq:02}'}:00Z"
    return dict(seq=seq, id=f"e{seq}", received_at=at, worktree=worktree,
                observed={PATH: seen} if seen else {}, imported=False, body=body)  # fmt: skip


def entry(text, key):
    result = dict(hash=key, mode=33188)
    return result if text is None else dict(result, text=text)


def changed(old, new, records=(), path=PATH):
    before = {path: entry(old, "old")} if old != "absent" else {}
    after = {path: entry(new, "new")} if new != "absent" else {}
    files, items = changes(before, after, [])
    seen = dict(baseline=before, current=after, files=files, items=items)
    [file] = build(list(records), [RUN], {"r1": seen})["changed_files"]
    return file


class ReportTest(unittest.TestCase):
    def test_scenario_reports(self):  # D4-30
        result = build(scenario_records(), [], {})
        smoke, kernel = result["reports"]
        self.assertEqual(smoke, dict(
            event="event:ov-28", summary="1 smoke test passed",
            outcome=claim("passed", "reported", ["event:ov-28"]),
            tests=["tests/test_train.py::test_train"], behaviors=[],
            files=[dict(worktree="main", path="tests/test_train.py", hash="U1")],
            thread="stabilize-training", run="a1b2c3d4e5f6",
            at="2026-12-30T18:40:00Z", agent="worker-a", basis="reported",
        ))  # fmt: skip
        self.assertEqual(kernel["outcome"]["value"], "failed")
        self.assertEqual(kernel["behaviors"], ["Kernel matches CPU reference"])
        self.assertEqual(result["coverage"], UNKNOWN)


class BoardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        subprocess.run(["git", "init", "-q", self.root], check=True)
        (self.root / "tests").mkdir()
        (self.root / PATH).write_text(V1)
        self.board = Board(self.root)
        self.run_id = self.board.start("Write the kernel", thread="attention-kernel")

    def result(self):
        board = self.board
        return build(board.records(), board.runs(), board.evidence(board.trees()))

    def test_version_1_prose_has_no_outcome(self):  # D4-28
        self.board.report(self.run_id, "test", "bot", "1 passed", key="old")
        [report] = self.result()["reports"]
        self.assertEqual(report["summary"], "1 passed")
        self.assertEqual(report["outcome"], UNKNOWN)
        self.assertEqual((report["tests"], report["behaviors"], report["files"]), ([],) * 3)
        self.assertEqual(report["thread"], "attention-kernel")

    def report(self, key, kind="test", **fields):
        self.board.record(
            dict(v=2, type=kind, source="reported", agent="worker-b", summary=key,
                 run=self.run_id, files=[PATH], **fields), key)  # fmt: skip

    def test_assertion_replaced_with_and_without_failure(self):  # D4-31
        for failure in (False, True):
            with self.subTest(failure=failure):
                self.setUp()
                if failure:
                    self.report("failed", outcome="failed")
                (self.root / PATH).write_text(WEAK)
                (self.root / "tests/test_train.py").write_text(U1)
                self.report("changed", "progress")
                self.report("passed", outcome="passed")
                result = self.result()
                weakened, added = result["changed_files"]
                events = ["event:failed", "event:changed"]
                self.assertEqual(weakened, dict(
                    run=self.run_id, worktree="main", path=PATH, status="modified",
                    assertions_changed=claim(True, "observed", ["run:" + self.run_id]),
                    after_failure=claim(True, "inferred", events) if failure else UNKNOWN,
                    basis="observed",
                ))  # fmt: skip
                self.assertEqual(added["status"], "added")
                self.assertIsNone(added["assertions_changed"]["value"])
                self.assertNotIn("assert True", json.dumps(result))


class ChangeTest(unittest.TestCase):
    def test_assertion_comparison(self):
        two = "def test_a():\n    assert f(1) == 2\n    self.assertEqual(x, 'y')\n"
        moved = (
            "# note\ndef test_a():\n    self.assertEqual(\n        x, \"y\",\n    )\n"
            "\ndef test_b():\n    assert (f(1) == 2)\n"
        )  # fmt: skip
        raises = "with pytest.raises(ValueError):\n    f()\n"
        cases = [
            ("moved and reformatted", two, moved, PATH, False),
            ("unittest call", two, two.replace("'y'", "'z'"), PATH, True),
            ("raises", raises, raises.replace("Value", "Type"), PATH, True),
            ("unparsable", two, "def broken(:\n", PATH, None),
            ("missing text", None, two, PATH, None),
            ("not Python", "expect(1)", "expect(2)", "tests/a.test.js", None),
            ("deleted", two, "absent", PATH, None),
        ]
        for name, old, new, path, expected in cases:
            with self.subTest(name):
                value = changed(old, new, path=path)["assertions_changed"]["value"]
                self.assertIs(value, expected)

    def test_after_failure_needs_established_order(self):
        def fail(seq, seen=None, **kw):
            return record(seq, seen, "failed", **kw)

        cases = [
            ("already changed at the failure", [fail(1, "new")], []),
            ("changed before the failure", [record(1, "new"), fail(2, "new")], []),
            ("change never observed", [fail(1, "old")], []),
            ("unchanged only before", [record(1, "old"), fail(2), record(3, "new")], []),
            ("unchanged after", [fail(1), record(2, "old"), record(3, "new")], [1, 2, 3]),
            ("other worktree", [fail(1, "old", worktree="gpu"), record(2, "new")], []),
            ("older content before the run",
             [record(1, "older", minute="19:00"), fail(2, "old"), record(3, "new")], [2, 3]),
            ("after the run finished",
             [record(1, kind="finish"), fail(2, "old"), record(3, "new")], []),
        ]  # fmt: skip
        for name, records, expected in cases:
            with self.subTest(name):
                claimed = changed(V1, WEAK, records)["after_failure"]
                self.assertEqual(claimed["sources"], [f"event:e{n}" for n in expected])
                self.assertIs(claimed["value"], True if expected else None)

    def test_unavailable_run_has_no_changed_files(self):
        seen = dict(baseline={PATH: entry(V1, "old")}, current=None, files=[], items=[])
        self.assertEqual(build([], [RUN], {"r1": seen})["changed_files"], [])


if __name__ == "__main__":
    unittest.main()
