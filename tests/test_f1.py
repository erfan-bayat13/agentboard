"""Demo fixture checks against the tables and records in docs/dev/scenarios.md."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agentboard.demo import demo, load, overnight, solo
from agentboard.history import hashes

DOC = (Path(__file__).parents[1] / "docs/dev/scenarios.md").read_text("utf-8")
RECORDS = json.loads(re.search(r"```json\n(.*?)```", DOC, re.S)[1])
# State code to hash, from the two file tables.
HASHES = {
    re.search(r"`([A-Z]\d)`", line)[1]: re.search(r"`([0-9a-f]{64})`", line)[1]
    for line in DOC.splitlines()
    if re.search(r"`[0-9a-f]{64}` \|$", line)
}
IGNORE = hashlib.sha256(b"data/shards/\n").hexdigest()
START = {
    ".gitignore": IGNORE,
    "train.py": HASHES["T1"],
    "tests/test_attention.py": HASHES["V1"],
}
END = START | {
    "train.py": HASHES["T2"],
    "tests/test_train.py": HASHES["U1"],
    "kernels/attention.cu": HASHES["K1"],
}


def live(board):
    return hashes(board.trees())["main"]


class FixtureTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "project"
        # No Git identity, and signing that always fails.
        config = Path(tmp.name) / "gitconfig"
        config.write_text(
            "[user]\nuseConfigOnly = true\n[commit]\ngpgsign = true\n"
            "[gpg]\nprogram = false\n"
        )
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env |= dict(GIT_CONFIG_GLOBAL=str(config), GIT_CONFIG_SYSTEM=os.devnull)
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.path, *args], text=True)

    def test_file_states_match_documented_hashes(self):
        files = load("overnight")["files"] | load("solo")["files"]
        actual = {
            code: hashlib.sha256(file["text"].encode()).hexdigest()
            for code, file in files.items()
        }
        self.assertEqual(len(HASHES), 13)
        self.assertEqual(actual, actual | HASHES)

    def test_overnight_matches_documented_records(self):
        board = overnight(self.path)
        records = board.records()
        self.assertEqual([r["seq"] for r in records], list(range(1, 45)))
        for actual, expected in zip(records, RECORDS, strict=True):
            with self.subTest(expected["id"]):
                body = dict(expected["body"])
                if body["type"] == "watch":
                    text = "\n".join(load("overnight")["files"]["T1"]["text"].split("\n")[3:-1])
                    self.assertTrue(text.startswith("def train("))
                    body["selected_version"] = hashlib.sha256(text.encode()).hexdigest()
                self.assertEqual(actual["id"], expected["id"])
                self.assertEqual(actual["received_at"], expected["received_at"])
                self.assertEqual(actual["worktree"], "main")
                self.assertEqual(
                    actual["observed"],
                    {path: HASHES[code] for path, code in expected["observed"].items()},
                )
                self.assertEqual(actual["body"], actual["body"] | body)
        self.assertEqual(live(board), END)
        self.assertEqual(
            board.last_visit(),
            {"at": "2026-12-30T18:10:00Z", "through_seq": 25, "trees": {"main": START}},
        )
        self.assertEqual(self.git("rev-list", "--count", "HEAD").strip(), "1")

    def test_overnight_runs(self):
        board = overnight(self.path)
        kernel, training = board.runs()
        self.assertEqual(
            (training["id"], training["task"], training["started"], training["thread"]),
            ("a1b2c3d4e5f6", "Fix training instability while keeping SGD",
             "2026-12-30T17:50:00Z", "stabilize-training"),
        )  # fmt: skip
        self.assertEqual(
            (kernel["id"], kernel["task"], kernel["started"], kernel["thread"]),
            ("0f1e2d3c4b5a", "Write the attention kernel",
             "2026-12-30T20:00:00Z", "attention-kernel"),
        )  # fmt: skip
        evidence = board.evidence(board.trees())
        diffs = {
            run: ([(f["path"], f["added"], f["removed"]) for f in e["files"]],
                  e["finished"], e["skills"], e["items"])
            for run, e in evidence.items()
        }  # fmt: skip
        self.assertEqual(
            diffs,
            {
                "a1b2c3d4e5f6": (
                    [("tests/test_train.py", 5, 0), ("train.py", 1, 1)],
                    "2026-12-30T19:02:00Z", [], [],
                ),
                "0f1e2d3c4b5a": (
                    [("kernels/attention.cu", 15, 0)],
                    "2026-12-30T21:45:00Z", ["cuda-kernels"], [],
                ),
            },
        )  # fmt: skip

    def test_duplicate_usage_is_stored_once(self):
        board = overnight(self.path)
        body = next(r["body"] for r in RECORDS if r["id"] == "ov-36")
        before = board.records()
        self.assertEqual(board.record(body, "ov-36", "2026-12-30T21:38:00Z"), "ov-36")
        with self.assertRaises(ValueError):
            board.record(body | {"tokens": 14401}, "ov-36")
        self.assertEqual(board.records(), before)
        self.assertEqual(sum(r["body"].get("tokens", 0) for r in before), 35860)

    def test_partial_replay(self):
        first, second = "a1b2c3d4e5f6", "0f1e2d3c4b5a"
        cases = {
            0: ([], False, START),
            24: ([], False, START),
            25: ([first], True, START),
            26: ([first], True, START | {"train.py": HASHES["T2"]}),
            31: ([first], True, {k: v for k, v in END.items() if k != "kernels/attention.cu"}),
            32: ([second, first], True, END),
        }  # fmt: skip
        for through, (runs, visited, files) in cases.items():
            with self.subTest(through=through):
                self.path = self.path.with_name(f"through-{through}")
                board = overnight(self.path, through)
                self.assertEqual(len(board.records()), through)
                self.assertEqual([r["id"] for r in board.runs()], runs)
                self.assertEqual(bool(board.last_visit()), visited)
                self.assertEqual(live(board), files)
        with self.assertRaises(ValueError):
            overnight(self.path.with_name("invalid"), 45)

    def test_solo(self):
        board = solo(self.path)
        self.assertEqual(board.records(), [])
        [run] = board.runs()
        self.assertEqual(
            (run["id"], run["task"], run["started"], run["thread"]),
            ("c0d1e2f3a4b5", "Speed up the parser", "2026-12-30T17:55:00Z", None),
        )
        evidence = board.evidence(board.trees())[run["id"]]
        self.assertEqual(
            [(f["path"], f["added"], f["removed"]) for f in evidence["files"]],
            [("parser.py", 1, 6), ("setup.cfg", 1, 0)],
        )
        self.assertEqual(
            [i["summary"] for i in evidence["items"]],
            ["setup.cfg is outside the declared scope"],
        )
        self.assertEqual((evidence["finished"], evidence["skills"]), (None, []))
        notes = hashlib.sha256(b"Try splitlines.\n").hexdigest()
        self.assertEqual(
            board.last_visit(),
            {
                "at": "2026-12-30T18:10:00Z",
                "through_seq": 0,
                "trees": {
                    "main": {
                        "notes.md": notes,
                        "parser.py": HASHES["P1"],
                        "setup.cfg": HASHES["S0"],
                    }
                },
            },
        )
        self.assertEqual(self.git("diff", "HEAD", "--numstat", "parser.py"), "1\t4\tparser.py\n")

    def test_original_demo_is_unchanged(self):
        self.assertEqual(demo(self.path).read()["tokens"], 14560)


if __name__ == "__main__":
    unittest.main()
