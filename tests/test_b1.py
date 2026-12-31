"""Storage checks. D4 IDs refer to docs/dev/acceptance.md."""

import concurrent.futures
import hashlib
import json
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path

from agentboard.board import Board, encode
from agentboard.history import fold, review_status, validate


def event(kind, agent="worker", **fields):
    return dict(v=2, type=kind, source="reported", agent=agent, **fields)


def old_store(path, runs, events):
    """Write a database with the first prototype's tables."""
    db = sqlite3.connect(path)
    db.execute(
        "CREATE TABLE runs(id TEXT PRIMARY KEY, task TEXT, started TEXT, scope TEXT, skills TEXT, baseline TEXT)"
    )
    db.execute("CREATE TABLE events(id TEXT PRIMARY KEY, run TEXT, time TEXT, body TEXT)")
    db.executemany("INSERT INTO runs VALUES(?,?,?,?,?,?)", runs)
    db.executemany("INSERT INTO events VALUES(?,?,?,?)", events)
    db.commit()
    db.close()


T = "2026-12-30T12:00:0{}+00:00"
OLD_RUN = ("oldrun", "Check", T.format(0), "[]", "[]", "{}")


def old_event(key, second, **body):
    return (key, "oldrun", T.format(second), encode(dict(v=1, **body)))


OLD1 = old_event("old1", 2, type="assessment", source="reported", agent="lead",
                 summary="Conflict", file="a.py", tokens=None)  # fmt: skip
OLD_EVENTS = [
    OLD1,
    old_event("fin", 3, type="finish", source="observed",
              snapshot={"a.py": dict(hash="h", mode=33188, text="x = 1\n")}),
    old_event("rev", 4, type="review", source="review", item="old1",
              state="accepted", summary="ok"),
]  # fmt: skip


class StorageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "main"
        self.git(None, "init", "-q", self.root)
        (self.root / "train.py").write_text("T1\n")
        self.git(self.root, "add", ".")
        self.git(
            self.root, "-c", "user.name=t", "-c", "user.email=t@example.com",
            "-c", "commit.gpgsign=false", "commit", "-qm", "base",
        )  # fmt: skip

    def git(self, cwd, *args):
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)

    def linked(self, name="gpu"):
        path = self.root.parent / name
        self.git(self.root, "worktree", "add", "-q", "--detach", path)
        return path

    def admin(self, name="gpu"):
        return self.root / ".git/worktrees" / name / "agentboard.sqlite"

    def test_concurrent_connections_keep_both_reports(self):  # D4-17
        run = Board(self.root).start("Check")

        def report(key):
            Board(self.root).report(run, "progress", key, key, key=key)

        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            list(pool.map(report, ["one", "two"]))
        self.assertEqual({r["id"] for r in Board(self.root).records()}, {"one", "two"})

    def test_retry_and_conflicting_reuse(self):  # D4-18
        board = Board(self.root)
        body = event("usage", tokens=14400, files=["train.py"])
        board.record(body, "u1")
        (self.root / "train.py").write_text("changed\n")
        board.record(body, "u1")
        with self.assertRaises(ValueError):
            board.record(dict(body, tokens=14401), "u1")
        board.record(event("progress", summary="next"), "p1")
        self.assertEqual([(r["seq"], r["id"]) for r in board.records()], [(1, "u1"), (2, "p1")])

    def test_late_report_wins_but_is_flagged(self):  # D4-20
        board = Board(self.root)
        done = event("thread", "worker-c", thread="shard-gen", title="Shards", state="done",
                     occurred_at="2026-12-31T08:30:00Z")  # fmt: skip
        active = event("thread", "worker-z", thread="shard-gen", state="active",
                       occurred_at="2026-12-31T08:20:00Z")  # fmt: skip
        board.record(done, at="2026-12-31T08:41:00Z")
        board.record(active, at="2026-12-31T08:42:00Z")
        thread = fold(board.records())["thread"]["shard-gen"]
        self.assertEqual((thread["state"], thread["out_of_order"]), ("active", True))
        self.assertEqual(thread["title"], "Shards")
        self.assertEqual(thread["contributors"], ["worker-c", "worker-z"])
        self.assertEqual(len(thread["sources"]), 2)

    def test_worktrees_share_history_but_not_files(self):  # D4-21
        gpu_root = self.linked()
        main, gpu = Board(self.root), Board(gpu_root)
        self.assertEqual((main.worktree, gpu.worktree), ("main", "gpu"))
        a, b = main.start("Main"), gpu.start("GPU")
        (self.root / "train.py").write_text("T2\n")
        (gpu_root / "train.py").write_text("T3\n")
        self.assertEqual({r["id"] for r in main.runs()}, {a, b})
        self.assertIn("+T2", main.read(a)["files"][0]["diff"])
        self.assertIn("+T3", main.read(b)["files"][0]["diff"])
        self.assertEqual((main.read()["run"], gpu.read()["run"]), (a, b))
        main.record(event("progress", summary="x", run=b, files=["train.py"]), "obs")
        self.assertEqual(
            main.records()[0]["observed"]["train.py"], hashlib.sha256(b"T3\n").hexdigest()
        )
        main.finish(b)
        open_run = gpu.start("Unfinished")
        (gpu_root / "train.py").write_text("T1\n")
        self.git(self.root, "worktree", "remove", gpu_root)
        main = Board(self.root)
        self.assertIn("+T3", main.read(b)["files"][0]["diff"])
        gone = main.read(open_run)
        self.assertTrue(gone["unavailable"])
        self.assertEqual(gone["files"], [])
        with self.assertRaises(ValueError):
            main.finish(open_run)
        self.assertIn("+T2", main.read(a)["files"][0]["diff"])

    def test_evidence_covers_each_worktree(self):
        gpu_root = self.linked()
        main, gpu = Board(self.root), Board(gpu_root)
        a, b = main.start("Main", ["other"]), gpu.start("GPU")
        (self.root / "train.py").write_text("T2\n")
        trees = main.trees()
        self.assertEqual(set(trees), {"main", "gpu"})
        evidence = main.evidence(trees)
        self.assertEqual([f["path"] for f in evidence[a]["files"]], ["train.py"])
        self.assertEqual(len(evidence[a]["items"]), 1)
        self.assertEqual(evidence[b]["files"], [])
        main.finish(b)
        self.git(self.root, "worktree", "remove", gpu_root)
        self.assertIsNotNone(main.evidence(main.trees())[b]["current"])
        self.assertEqual(gpu.read(a)["project"], "main")

    def test_moved_worktree_keeps_its_name(self):
        gpu_root = self.linked()
        run = Board(gpu_root).start("GPU")
        (gpu_root / "train.py").write_text("T3\n")
        self.git(self.root, "worktree", "move", gpu_root, gpu_root.with_name("moved"))
        self.assertIn("+T3", Board(self.root).read(run)["files"][0]["diff"])

    def test_old_worktree_history_is_copied_once(self):  # D4-33
        self.linked()
        old_store(self.admin(), [OLD_RUN], OLD_EVENTS)
        before = self.admin().read_bytes()
        for _ in range(2):
            board = Board(self.root)
            self.assertEqual(board.warnings(), [])
            self.assertEqual([r["id"] for r in board.runs()], ["oldrun"])
            records = board.records()
            self.assertEqual([r["id"] for r in records], ["old1", "fin", "rev"])
            self.assertTrue(all(r["imported"] and r["worktree"] == "gpu" for r in records))
            self.assertEqual(records[0]["received_at"], T.format(2))
            data = board.read("oldrun")
            self.assertEqual(data["files"][0]["path"], "a.py")
            self.assertEqual(data["items"][0]["review"]["state"], "accepted")
        self.assertEqual(self.admin().read_bytes(), before)

    def test_conflicting_history_is_not_partly_copied(self):  # D4-34
        self.linked()
        other = ("old1", "mainrun", T.format(1),
                 encode(dict(v=1, type="progress", source="reported", agent="x", summary="Mine")))  # fmt: skip
        old_store(self.root / ".git/agentboard.sqlite", [("mainrun", *OLD_RUN[1:])], [other])
        first = old_event("early", 1, type="progress", source="reported", agent="w", summary="x")
        old_store(self.admin(), [OLD_RUN], [first, *OLD_EVENTS])
        before = self.admin().read_bytes()
        for _ in range(2):
            board = Board(self.root)
            self.assertEqual(len(board.warnings()), 1)
            self.assertIn("gpu", board.warnings()[0])
            self.assertEqual([r["id"] for r in board.records()], ["old1"])
            self.assertEqual(board.records()[0]["body"]["summary"], "Mine")
            self.assertEqual([r["id"] for r in board.runs()], ["mainrun"])
        board.start("Still usable")
        self.assertEqual(self.admin().read_bytes(), before)

    def test_unreadable_old_store_does_not_block(self):
        self.linked()
        self.admin().write_text("not a database, but long enough to look at" * 20)
        self.assertIn("gpu", Board(self.root).warnings()[0])

    def test_existing_main_store_is_upgraded_in_order(self):
        old_store(self.root / ".git/agentboard.sqlite", [OLD_RUN], OLD_EVENTS)
        board = Board(self.root)
        self.assertEqual([(r["seq"], r["id"]) for r in board.records()],
                         [(1, "old1"), (2, "fin"), (3, "rev")])  # fmt: skip
        self.assertEqual(board.records()[0]["body"]["files"], ["a.py"])
        self.assertNotIn("snapshot", board.records()[1]["body"])
        self.assertEqual(board.runs()[0]["worktree"], "main")
        board.append("oldrun", json.loads(OLD1[3]), "old1")
        self.assertEqual(len(board.records()), 3)

    def test_visit_only_moves_forward(self):
        board = Board(self.root)
        self.assertIsNone(board.last_visit())
        for n in "ab":
            board.record(event("progress", summary=n))
        board.save_visit(2, {"main": {"train.py": "h"}})
        board.save_visit(1, {"main": {}})
        visit = Board(self.root).last_visit()
        self.assertEqual((visit["through_seq"], visit["trees"]), (2, {"main": {"train.py": "h"}}))
        for bad in (3, -1, True, "1"):
            with self.assertRaises(ValueError):
                board.save_visit(bad, {})

    def test_observed_files(self):
        (self.root / ".gitignore").write_text("ignored\n")
        (self.root / "ignored").write_text("x")
        (self.root.parent / "outside").write_text("x")
        board = Board(self.root)
        board.record(event("progress", summary="x",
                           files=["train.py", "gone.py", "ignored", "../outside", "../none"]))  # fmt: skip
        self.assertEqual(board.records()[0]["observed"],
                         {"train.py": hashlib.sha256(b"T1\n").hexdigest(), "gone.py": None})  # fmt: skip

    def test_lists_merge_and_blockers_clear(self):
        board = Board(self.root)
        block = {"ref": "thread:t", "reason": "broken"}
        for body in (
            event("thread", thread="t", workstreams=["a"], question="Which?"),
            event("thread", thread="t", workstreams=["b"]),
            event("thread", thread="t", workstreams=[]),
            event("milestone", milestone="m", state="blocked", blocked_by=[block]),
        ):
            board.record(body)
        state = fold(board.records())
        self.assertEqual(state["thread"]["t"]["workstreams"], ["a", "b"])
        self.assertEqual(state["thread"]["t"]["waiting_on"], "you")
        self.assertEqual(state["milestone"]["m"]["blocked_by"], [block])
        board.record(event("thread", thread="t", question=None, remove={"workstreams": ["a"]}))
        board.record(event("milestone", milestone="m", state="active"))
        state = fold(board.records())
        self.assertEqual(state["thread"]["t"]["workstreams"], ["b"])
        self.assertIsNone(state["thread"]["t"]["waiting_on"])
        self.assertEqual(state["milestone"]["m"]["blocked_by"], [])

    def test_experiment_takes_the_thread_of_its_run(self):
        board = Board(self.root)
        run = board.start("Train", thread="t")
        board.record(event("thread", thread="t"))
        board.record(event("experiment", experiment="e", launched_from="run:" + run))
        board.record(event("experiment", "watcher", experiment="e", state="failed"))
        state = fold(board.records(), board.runs())
        self.assertEqual(state["experiment"]["e"]["thread"], "t")
        self.assertEqual(state["thread"]["t"]["contributors"], ["watcher", "worker"])

    def test_run_page_reads_project_events(self):
        board = Board(self.root)
        run = board.start("Check", skills=["cuda"])
        board.record(event("skill", run=run, skill="cuda", files=["train.py"]))
        board.record(dict(v=2, type="review", source="human", run=run, target="t",
                          version="1", state="accepted"))  # fmt: skip
        data = board.read(run)
        self.assertEqual(data["items"], [])
        self.assertEqual(data["events"][0]["file"], "train.py")

    def test_finished_runs_are_compared_once(self):
        board = Board(self.root)
        run = board.start("Check")
        self.assertIsNot(*(board.evidence(board.trees())[run] for _ in range(2)))
        board.finish(run)
        self.assertIs(*(board.evidence(board.trees())[run] for _ in range(2)))

    def test_invalid_events_are_rejected(self):
        bad = [
            event("requirement_decision", proposal="p", state="accepted"),
            event("review", item="i", state="accepted"),
            event("thread", thread="../x"),
            event("thread", thread="t", state="finished"),
            event("usage", tokens=True),
            event("progress", summary="x", colour="red"),
            event("progress", summary="x", occurred_at="2026-12-31T08:00:00"),
            event("progress", summary="x", files="train.py"),
            event("progress", agent=" ", summary="x"),
            event("milestone", milestone="m", blocked_by=["thread:t"]),
            event("milestone", milestone="m", blocked_by={}),
            event("milestone", milestone="m", blocked_by=5),
            event("milestone", milestone="m", remove=[]),
            dict(event("progress", summary="x"), source="human"),
        ]
        for body in bad:
            with self.subTest(body), self.assertRaises(ValueError):
                validate(body)

    def test_review_freshness(self):
        def review(**body):
            return [dict(body=dict(type="review", state="accepted", **body))]

        cases = [
            (review_status("v1", []), "none"),
            (review_status("v1", review(item="a", version="v1"), item="a"), "current"),
            (review_status("v2", review(item="a", version="v1"), item="a"), "stale"),
            (review_status("v1", review(item="a"), item="a"), "unknown"),
            (review_status("v1", review(item="scope/x"), item="scope/x"), "current"),
            (review_status("v1", review(target="t", version="v1"), target="t"), "current"),
            (review_status("v1", review(target="t", version="v1"), target="t", worktree="gpu"), "none"),
        ]  # fmt: skip
        self.assertEqual([c[0]["freshness"] for c in cases], [c[1] for c in cases])
