"""Project briefing checks. D4 IDs refer to docs/dev/acceptance.md."""

import copy
import json
import re
import unittest
from pathlib import Path

from agentboard import briefing
from agentboard.history import claim, fold

DOCS = Path(__file__).parents[1] / "docs/dev"
NOW = "2026-12-31T08:40:00Z"


def blocks(name):
    text = (DOCS / name).read_text(encoding="utf-8")
    return [json.loads(b) for b in re.findall(r"```json\n(.*?)```", text, re.S)]


def stored(records):
    """Add the store's defaults that the documents leave out."""
    return [dict(dict(worktree="main", imported=False), **r) for r in records]


def tree(**files):
    return {path: dict(hash=code, mode=33188, text="secret") for path, code in files.items()}


def record(seq, kind, at="2026-12-31T09:00:00Z", source="reported", **body):
    body = dict(v=2, type=kind, source=source, **body)
    if source == "reported":
        body.setdefault("agent", "worker")
    return stored([dict(seq=seq, id=f"n{seq}", received_at=at, observed={}, body=body)])[0]


def by_id(entries):
    return {entry["id"]: entry for entry in entries}


class ContractExampleTest(unittest.TestCase):
    def test_matches_response(self):
        records, expected = blocks("contract.md")
        records, runs = stored(records), expected["runs"]
        state = fold(records, runs)
        visit = dict(
            at="2026-12-30T18:00:00Z", through_seq=7, trees={"main": {"train.py": "t0"}}
        )
        trees = {"main": tree(**{"train.py": "t1"}), "fft": tree(**{"kernels/fft.cu": "k1"})}
        evidence = {"0f1e2d3c4b5a": dict(baseline={}), "a1b2c3d4e5f6": dict(baseline={})}
        tokens = {"stabilize": claim(8160, "reported", ["event:e10"])}
        actual = dict(
            coordinator=briefing.coordinator(records),
            workstreams=briefing.workstreams(state, expected["items"]),
            milestones=briefing.milestones(state),
            threads=briefing.threads(state, tokens),
            experiments=briefing.experiments(state, expected["generated_at"]),
            changes=briefing.changes(records, visit, trees, evidence, runs),
            events=briefing.events(records, runs, state, {r["id"] for r in records}),
        )
        for field, value in actual.items():
            with self.subTest(field):
                self.assertEqual(json.loads(json.dumps(value)), expected[field])


class OvernightTest(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.records = stored(blocks("scenarios.md")[0])
        self.runs = [
            dict(id="0f1e2d3c4b5a", task="Write the attention kernel",
                 started="2026-12-30T20:00:00Z", thread="attention-kernel", worktree="main"),
            dict(id="a1b2c3d4e5f6", task="Fix training instability while keeping SGD",
                 started="2026-12-30T17:50:00Z", thread="stabilize-training", worktree="main"),
        ]  # fmt: skip
        self.items = [
            dict(id="ov-38", kind="question", thread="attention-kernel",
                 needs_you=True, sources=["event:ov-38"]),
            dict(id="ov-42", kind="assessment", thread="stabilize-training",
                 needs_you=True, sources=["event:ov-42"]),
            dict(id="ov-26", kind="decision", thread="stabilize-training",
                 needs_you=False, sources=["event:ov-26"]),
        ]  # fmt: skip
        self.visit = dict(
            at="2026-12-30T18:10:00Z", through_seq=25,
            trees={"main": {"train.py": "T1", "tests/test_attention.py": "V1"}},
        )  # fmt: skip
        self.trees = {"main": tree(**{
            "train.py": "T2", "tests/test_attention.py": "V1",
            "tests/test_train.py": "U1", "kernels/attention.cu": "K1",
        })}  # fmt: skip

    def fold(self, *extra):
        return fold(self.records + list(extra), self.runs)

    def read(self, now):
        state = self.fold()
        return dict(
            coordinator=briefing.coordinator(self.records),
            workstreams=briefing.workstreams(state, self.items),
            milestones=briefing.milestones(state),
            threads=briefing.threads(state, {}),
            experiments=briefing.experiments(state, now),
            changes=briefing.changes(self.records, self.visit, self.trees),
            events=briefing.events(self.records, self.runs, state, set()),
        )

    def test_workstreams(self):
        streams = briefing.workstreams(self.fold(), self.items)
        self.assertEqual(
            [(s["id"], s["done"], s["total"], s["next_milestone"], s["state"]["value"],
              s["state"]["sources"]) for s in streams],
            [
                ("benchmarking", 1, 3, "bench-throughput", "blocked", ["event:ov-37"]),
                ("cuda-kernel", 1, 3, "kernel-match", "waiting_on_you", ["event:ov-38"]),
                ("training", 2, 4, "train-12h", "needs_decision", ["event:ov-42"]),
                ("data-generation", 3, 4, "shard-manifest", "active", ["event:ov-22"]),
            ],
        )  # fmt: skip
        self.assertEqual(streams[0]["threads"], ["attention-kernel"])
        self.assertEqual(streams[1]["threads"], ["attention-kernel"])

    def test_threads(self):
        """D4-03"""
        threads = briefing.threads(self.fold(), {})
        self.assertEqual(
            {t["id"]: (t["state"], t["contributors"], *t["last_update"].values())
             for t in threads},
            {
                "shard-gen": ("active", ["worker-c"], "event:ov-40",
                              "2026-12-30T23:30:00Z", "worker-c"),
                "attention-kernel": ("waiting", ["worker-b"], "event:ov-38",
                                     "2026-12-30T21:40:30Z", "worker-b"),
                "stabilize-training": ("review", ["lead", "watcher", "worker-a"],
                                       "event:ov-42", "2026-12-31T07:05:00Z", "lead"),
            },
        )  # fmt: skip
        self.assertEqual(threads[0]["tokens"], claim(None, "unknown"))

    def test_experiment_outlives_its_run(self):
        """D4-03"""
        (done,) = briefing.experiments(self.fold(), NOW)
        self.assertEqual(
            (done["state"], done["started_at"], done["ended_at"], done["overdue"]),
            ("succeeded", "2026-12-30T18:45:00Z", "2026-12-31T06:45:00Z", False),
        )
        self.assertEqual(done["code_version"], claim(None, "unknown"))
        running = fold(self.records[:40], self.runs)
        for now, overdue in (("2026-12-31T07:00:00Z", False), (NOW, True)):
            self.assertIs(briefing.experiments(running, now)[0]["overdue"], overdue)
        named = self.fold(record(45, "experiment", experiment="exp-07", code_version="abc"))
        self.assertEqual(
            briefing.experiments(named, NOW)[0]["code_version"],
            claim("abc", "reported", ["event:n45"]),
        )

    def test_changes_refresh_and_seen(self):
        """D4-12"""
        inputs = copy.deepcopy((self.records, self.runs, self.items, self.visit, self.trees))
        first = self.read(NOW)
        self.assertEqual(first, self.read("2026-12-31T08:41:00Z"))
        self.assertEqual(
            inputs, (self.records, self.runs, self.items, self.visit, self.trees)
        )
        self.assertNotIn("secret", json.dumps(first))
        self.assertEqual(
            first["changes"],
            dict(
                since=self.visit["at"],
                events=[f"event:ov-{n}" for n in range(26, 45) if n not in (27, 33, 36, 43)],
                files=[
                    dict(worktree="main", path=path, status=status, basis="observed")
                    for path, status in (
                        ("kernels/attention.cu", "added"),
                        ("tests/test_train.py", "added"),
                        ("train.py", "modified"),
                    )
                ],
            ),
        )
        hashed = {p: e["hash"] for p, e in self.trees["main"].items()}
        seen = dict(at="2026-12-31T08:50:00Z", through_seq=44, trees={"main": hashed})
        after = briefing.changes(self.records, seen, self.trees)
        self.assertEqual((after["events"], after["files"]), ([], []))
        # D4-13: work that arrives after the displayed page stays new.
        late = record(45, "progress", thread="attention-kernel", summary="rerun")
        trees = {"main": self.trees["main"] | tree(**{"train.py": "T3"})}
        after = briefing.changes(self.records + [late], seen, trees)
        self.assertEqual(after["events"], ["event:n45"])
        self.assertEqual([f["path"] for f in after["files"]], ["train.py"])

    def test_user_actions_and_imports_are_not_changes(self):
        extra = [
            record(45, "requirement_proposal", "2026-12-31T08:00:00Z", "human", text="x"),
            record(46, "review", "2026-12-31T08:00:00Z", "review", item="ov-42"),
            dict(record(47, "progress", summary="old"), imported=True),
        ]
        visit = dict(self.visit, through_seq=44)
        self.assertEqual(briefing.changes(extra, visit, self.trees)["events"], [])

    def test_stale_reports(self):
        """D4-20"""
        done = record(45, "thread", "2026-12-31T08:41:00Z", agent="worker-c",
                      thread="shard-gen", state="done", occurred_at="2026-12-31T08:30:00Z")
        late = record(46, "thread", "2026-12-31T08:42:00Z", agent="worker-z",
                      thread="shard-gen", state="active", occurred_at="2026-12-31T08:20:00Z")  # fmt: skip
        state = self.fold(done, late)
        thread = by_id(briefing.threads(state, {}))["shard-gen"]
        self.assertEqual(
            (thread["state"], thread["out_of_order"], thread["last_update"]["agent"]),
            ("active", True, "worker-z"),
        )
        described = briefing.events(self.records + [done, late], self.runs, state, set())
        self.assertEqual(described["n45"]["at"], "2026-12-31T08:30:00Z")
        self.assertEqual(described["n46"]["at"], "2026-12-31T08:20:00Z")

    def test_events_of_done_threads_only_when_wanted(self):
        closing = record(45, "thread", thread="shard-gen", state="done")
        records = self.records + [closing]
        shown = briefing.events(records, self.runs, fold(records, self.runs), {"ov-06"})
        self.assertNotIn("ov-40", shown)
        self.assertEqual(shown["ov-06"]["subject"], "event:ov-05")
        self.assertIn("ov-05", shown)
        self.assertEqual(shown["ov-39"]["thread"], "attention-kernel")
        self.assertEqual(shown["ov-41"]["thread"], "stabilize-training")


class SmallProjectTest(unittest.TestCase):
    def test_solo_project(self):
        """D4-15: Git changes only, no reports and no coordinator."""
        state = fold([], [])
        visit = dict(at="2026-12-30T18:10:00Z", through_seq=0,
                     trees={"main": {"parser.py": "P1", "setup.cfg": "S0", "notes.md": "N"}})  # fmt: skip
        trees = {"main": tree(**{"parser.py": "P2", "setup.cfg": "S1", "notes.md": "N"})}
        changed = briefing.changes([], visit, trees)
        self.assertEqual(changed["events"], [])
        self.assertEqual([f["path"] for f in changed["files"]], ["parser.py", "setup.cfg"])
        self.assertIsNone(briefing.coordinator([]))
        self.assertEqual(briefing.events([], [], state, set()), {})
        for entries in (
            briefing.workstreams(state, []), briefing.milestones(state),
            briefing.threads(state, {}), briefing.experiments(state, NOW),
        ):  # fmt: skip
            self.assertEqual(entries, [])
        self.assertEqual(
            briefing.changes([], None, trees), dict(since=None, events=[], files=[])
        )

    def test_unavailable_worktrees_are_unknown(self):
        """D4-21: no "deleted" files for a removed worktree, none "added" for a new one."""
        visit = dict(at=NOW, through_seq=0, trees={"main": {"a": "1", "b": "1"}, "gpu": {"a": "1"}})
        changed = briefing.changes([], visit, {"main": tree(a="1"), "new": tree(a="1")})
        self.assertEqual(
            changed["files"],
            [
                dict(worktree="gpu", path=None, status=None, basis="unknown"),
                dict(worktree="main", path="b", status="deleted", basis="observed"),
                dict(worktree="new", path=None, status=None, basis="unknown"),
            ],
        )

    def test_quiet_workstream_states(self):
        records = [
            record(1, "workstream", workstream="empty", title="Empty"),
            record(2, "workstream", workstream="full", title="Full"),
            record(3, "milestone", milestone="m1", workstream="full", state="done"),
            record(4, "milestone", milestone="m2", workstream="full", state="planned"),
        ]
        empty, full = briefing.workstreams(fold(records), [])
        self.assertEqual(empty["state"], claim(None, "unknown"))
        self.assertEqual((full["state"]["value"], full["next_milestone"]), ("planned", "m2"))
        records.append(record(5, "milestone", milestone="m2", state="done"))
        full = briefing.workstreams(fold(records), [])[1]
        self.assertEqual((full["state"]["value"], full["next_milestone"]), ("done", None))


if __name__ == "__main__":
    unittest.main()
