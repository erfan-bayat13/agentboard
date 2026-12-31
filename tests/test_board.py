import concurrent.futures
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agentboard.board import Board
from agentboard.demo import demo


class RunTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        subprocess.run(["git", "init", "-q", self.root], check=True)
        self.board = Board(self.root)

    def test_baseline_and_frozen_evidence(self):
        file = self.root / "train.py"
        file.write_text("def train(): return 1")
        subprocess.run(["git", "add", "train.py"], cwd=self.root, check=True)
        file.write_text("def train(): return 2")
        (self.root / ".gitignore").write_text("private\n")
        run = self.board.start("Modify training", ["train.py"])
        self.assertEqual(self.board.read()["files"], [])
        (self.root / "private").write_text("secret")
        file.write_text("def train(): return 3")
        self.board.finish(run)
        file.unlink()
        data = self.board.read(run)
        self.assertEqual(len(data["files"]), 1)
        change = data["files"][0]
        self.assertIn("-def train(): return 2", change["diff"])
        self.assertIn("+def train(): return 3", change["diff"])
        self.assertEqual(change["functions"], ["train"])
        self.assertIsNone(data["tokens"])
        with self.assertRaises(ValueError):
            self.board.report(run, "usage", "worker", "test", tokens=1)

    def test_concurrent_retries_and_unknowns(self):
        run = self.board.start("Check", skills=["debug"])
        self.assertEqual(self.board.read()["items"][0]["source"], "coverage")

        def report(_):
            self.board.report(run, "usage", "bot", "review", tokens=17, key="one")

        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            list(pool.map(report, range(8)))
        self.board.report(run, "skill", "bot", "debug")
        self.assertEqual(self.board.read()["tokens"], 17)
        self.assertEqual(self.board.read()["items"], [])
        for kwargs in ({"tokens": 2, "key": "one"}, {"tokens": -2}, {"tokens": None}):
            with self.assertRaises(ValueError):
                self.board.report(run, "usage", "bot", "review", **kwargs)

    def test_scope_review_expires_on_change(self):
        run = self.board.start("Only src", ["src"])
        path = self.root / "src2"
        path.write_text("v1")
        self.board.review(run, self.board.read()["items"][0]["id"], "accepted", "ok")
        path.write_text("v2")
        self.assertEqual(self.board.read()["items"][0]["review"]["state"], "pending")

    def test_demo(self):
        board = demo(self.root)
        data = board.read()
        self.assertEqual(data["tokens"], 14560)
        item = next(i for i in data["items"] if i.get("type") == "assessment")
        self.assertEqual(item["source"], "reported")
        self.assertIn(
            "AdamW", next(f for f in data["files"] if f["path"] == item["file"])["diff"]
        )
        board.review(data["run"], item["id"], "revision requested", "Keep SGD")
        self.assertEqual(Board(self.root).read()["events"][-1]["summary"], "Keep SGD")

    def test_cli_two_reporters(self):
        def cli(*args):
            return subprocess.check_output(
                [
                    sys.executable,
                    "-m",
                    "agentboard",
                    "-C",
                    self.root,
                    *args,
                ],
                text=True,
            ).strip()

        run = cli("start", "Fix issue")
        cli("report", run, "progress", "Investigating", "--agent", "worker")
        cli("report", run, "assessment", "Check scope", "--agent", "coordinator")
        cli("finish", run)
        self.assertEqual(
            [e.get("agent") for e in json.loads(cli("show", run))["events"]],
            ["worker", "coordinator", None],
        )
