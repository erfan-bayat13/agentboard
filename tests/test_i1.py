"""The command line, run as a real process."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path

from agentboard.demo import overnight
from agentboard.history import FIELDS, HUMAN, MACHINE

# One valid event of every type an agent can report.
EVENTS = {
    "workstream": {"workstream": "w", "title": "W"},
    "milestone": {"milestone": "m", "workstream": "w", "title": "M", "state": "blocked",
                  "blocked_by": [{"ref": "thread:t", "reason": "Not ready"}]},
    "thread": {"thread": "t", "title": "T", "workstreams": ["w"], "question": "Which one?"},
    "experiment": {"experiment": "e", "state": "running", "thread": "t",
                   "expected_end": "2026-12-31T07:00:00Z"},
    "briefing": {"summary": "Blocked"},
    "progress": {"summary": "Started", "thread": "t"},
    "decision": {"summary": "Use SGD", "files": ["a.py", "b.py"]},
    "assessment": {"summary": "Unclear", "verdict": "unclear", "requirements": ["requirement:R@1"]},
    "usage": {"tokens": 0, "phase": "design"},
    "meter": {"session": "s", "cost_usd": 0.5,
              "limits": [{"name": "5 hours", "used_percent": 40, "resets_at": "2099-01-01T00:00:00Z"}]},
    "skill": {"skill": "debugging"},
    "test": {"outcome": "passed", "tests": ["t"], "behaviors": ["B"]},
    "requirement_proposal": {"requirement": "R", "kind": "constraint", "text": "Keep SGD"},
}  # fmt: skip


class CliTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "project"

    def init(self):
        subprocess.run(["git", "init", "-q", self.root], check=True)

    def process(self, *args, stdin=""):
        return subprocess.run(
            [sys.executable, "-m", "agentboard", "-C", self.root, *args],
            input=stdin, capture_output=True, text=True, timeout=60,
        )  # fmt: skip

    def cli(self, *args, stdin=""):
        result = self.process(*args, stdin=stdin)
        self.assertEqual((result.returncode, result.stderr), (0, ""), args)
        return result.stdout.strip()

    def refused(self, *args, stdin=""):
        result = self.process(*args, stdin=stdin)
        self.assertEqual((result.returncode, result.stdout), (1, ""), args)
        self.assertEqual(len(result.stderr.splitlines()), 1, result.stderr)
        return result.stderr

    def test_second_reporter_continues_a_thread(self):  # D4-19
        overnight(self.root, 31)
        run = self.cli("start", "Check the long run", "--thread", "stabilize-training")
        self.cli("event", "thread", "--agent", "worker-z", "--run", run,
                 "--thread", "stabilize-training", "--state", "active")  # fmt: skip
        last = self.cli("event", "progress", "--agent", "worker-z", "--run", run,
                        "--thread", "stabilize-training", "--summary", "checking loss")  # fmt: skip
        page = json.loads(self.cli("project"))
        [thread] = [t for t in page["threads"] if t["id"] == "stabilize-training"]
        self.assertEqual(
            (thread["state"], thread["title"], thread["contributors"]),
            ("active", "Stabilize training", ["worker-a", "worker-z"]),
        )
        self.assertEqual(thread["last_update"]["event"], "event:" + last)
        runs = [r for r in page["runs"] if r["thread"] == thread["id"]]
        self.assertEqual({r["id"]: bool(r["finished"]) for r in runs},
                         {run: False, "a1b2c3d4e5f6": True})  # fmt: skip
        self.assertIn("ov-26", page["events"])

    def test_every_agent_event_type(self):
        self.init()
        self.assertEqual(EVENTS.keys(), FIELDS.keys() - HUMAN - MACHINE)
        for kind, fields in EVENTS.items():
            args = ("event", kind, "--agent", "bot", "--id", kind, "--json")
            self.assertEqual(self.cli(*args, json.dumps(fields)), kind)
            self.assertEqual(self.cli(*args, "-", stdin=json.dumps(fields)), kind)  # a retry
        page = json.loads(self.cli("project"))
        self.assertEqual(page["as_of"]["seq"], len(EVENTS))
        self.assertEqual((page["tokens"]["total"]["value"], page["threads"][0]["waiting_on"]),
                         (0, "you"))  # fmt: skip
        self.assertIsNone(page["requirements"][0]["accepted"])  # proposing never accepts
        self.assertIn("already used", self.refused(
            "event", "usage", "--agent", "bot", "--id", "usage", "--json", '{"tokens": 5}'))  # fmt: skip

    def test_refused_input_stores_nothing(self):
        self.init()
        for kind in HUMAN:
            self.assertIn("dashboard", self.refused("event", kind, "--agent", "bot"))
        progress = ("event", "progress", "--agent", "bot")
        for args in (
            ("event", "nonsense", "--agent", "bot"),
            progress,  # no summary
            (*progress, "--json", "{"),
            (*progress, "--json", "[]"),
            (*progress, "--json", '{"summary": "x", "source": "human"}'),
            (*progress, "--json", '{"summary": "x"}', "--summary", "y"),
            (*progress, "--summary", "x", "--run", "missing"),
            (*progress, "--summary", "x", "--id", "a/b"),
            ("start", "Task", "--thread", "not valid"),
        ):
            self.refused(*args)
        for command in ("accept", "review", "watch"):
            self.assertEqual(self.process(command).returncode, 2)
        page = json.loads(self.cli("project"))
        self.assertEqual((page["as_of"]["seq"], page["runs"]), (0, []))

    def test_run_commands_print_the_same(self):
        self.init()
        run = self.cli("start", "Fix", "--scope", "src", "--skill", "debugging")
        self.assertRegex(run, r"^[0-9a-f]{12}$")
        report = ("report", run, "usage", "Diagnosis", "--agent", "bot", "--id", "one")
        for _ in range(2):
            self.assertEqual(self.cli(*report, "--tokens", "7"), "one")
        self.assertEqual(self.cli("finish", run), "")
        data = json.loads(self.cli("show"))
        self.assertEqual((data["run"], data["scope"], data["tokens"]), (run, ["src"], 7))
        self.refused("finish", run)

    def test_store_warnings_go_to_standard_error(self):
        self.init()
        old = self.root / ".git/worktrees/gpu/agentboard.sqlite"
        old.parent.mkdir(parents=True)
        old.write_text("not a database, but long enough to be read as a broken one")
        result = self.process("project")
        self.assertEqual(result.returncode, 0)
        self.assertRegex(result.stderr, r"^Warning: .*gpu")
        self.assertEqual(len(json.loads(result.stdout)["warnings"]), 1)

    def test_demo_cases(self):
        for args, name, seq in (
            ((), "training-lab", 56),
            (("--case", "sgd"), r"training-lab-.+", 8),
            (("--case", "overnight"), "training-lab", 44),
            (("--case", "solo"), "my-tool", 0),
        ):
            with self.subTest(args=args), subprocess.Popen(
                [sys.executable, "-m", "agentboard", "demo", "--port", "0", *args],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                env=os.environ | {"TMPDIR": str(self.root.parent)},
            ) as demo:  # fmt: skip
                try:
                    url = re.fullmatch(r"Open (http://127\.0\.0\.1:\d+)\n", demo.stdout.readline())[1]
                    with urllib.request.urlopen(url + "/project", timeout=20) as response:
                        page = json.load(response)
                finally:
                    demo.terminate()
                self.assertRegex(page["project"]["name"], f"^{name}$")
                self.assertEqual((page["as_of"]["seq"], page["demo"]), (seq, True))


if __name__ == "__main__":
    unittest.main()
