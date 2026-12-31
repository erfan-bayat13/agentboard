"""Local data controls (T09), tokens since the last visit and Unicode paths (T13).

Every secret here is invented and every repository is temporary.
"""

import contextlib
import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

from agentboard import cli, clean, privacy
from agentboard.board import Board, encode
from agentboard.demo import overnight
from agentboard.history import code_digest
from agentboard.overview import project
from agentboard.proof import tested
from agentboard.repository import scope_id
from agentboard.server import Api

SECRET = "TOKEN=invented-hunter2-for-tests"
OLD = "2020-01-01T00:00:00+00:00"


def plain(text):
    return hashlib.sha256(text.encode()).hexdigest()


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "repo"
        subprocess.run(["git", "init", "-q", self.root], check=True)
        self.board = Board(self.root)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8")

    def commit(self):
        for args in (["add", "-A", "-f"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid",
                     "-c", "commit.gpgsign=false", "commit", "-qm", "x"]):  # fmt: skip
            subprocess.run(["git", "-C", self.root, *args], check=True)

    def on_disk(self):
        return b"".join(p.read_bytes() for p in self.board.git_dir.glob("agentboard.sqlite*"))

    def sql(self, *statement):
        with self.board.connect() as db:
            return db.execute(*statement).fetchall()

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", ["agentboard", "-C", str(self.root), *args]):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    code = cli.run()
                except SystemExit as stop:
                    code = stop.code
        return code or 0, out.getvalue(), err.getvalue()

    def file(self, run, path):
        return next((f for f in self.board.read(run)["files"] if f["path"] == path), None)



class SecretTest(Case):
    def test_names(self):
        for name in (".env", "a/.env.local", "x.PEM", "tls.key", "a.p12", "a.pfx", "id_rsa", "id_ed25519", ".netrc",
                     ".npmrc", ".pypirc", "credentials.json", "credentials-dev.json", "secrets.yaml", "deploy/secrets.toml"):  # fmt: skip
            self.assertTrue(privacy.secret(name), name)
        for name in (".env.example", ".env.sample", "secrets.example.yaml", "id_rsa.pub", "environment.py", "keys.py",
                     "secret_santa.py", ".envoy.yaml", "monkey"):  # fmt: skip
            self.assertFalse(privacy.secret(name), name)

    def test_never_stored_but_a_change_is_visible(self):
        self.write(".env", SECRET)
        self.write(".env.example", "TOKEN=")
        run = self.board.start("Rotate", ["src"])
        self.board.record(dict(v=2, type="decision", source="reported", agent="a", run=run, files=[".env"], summary="Rotated"))
        self.write(".env", SECRET + "-new")
        self.write(".env.example", "TOKEN=\nURL=\n")
        self.board.finish(run)
        file = self.file(run, ".env")
        self.assertEqual((file["status"], file["diff"], file["added"]), ("modified", None, None))
        self.assertIn("looks like a secret", file["note"])
        self.assertIn("+URL=", self.file(run, ".env.example")["diff"])
        everywhere = self.on_disk() + json.dumps([project(self.board), self.board.read(run)]).encode()
        for text in (SECRET, plain(SECRET), plain(SECRET + "-new")):
            self.assertNotIn(text.encode(), everywhere)

    def test_last_commit_diff_and_code(self):
        self.write(".env", SECRET)
        self.commit()
        self.assertEqual(self.board.uncommitted(self.board.trees())["files"], [])
        self.write(".env", SECRET + "2")
        api = Api(self.board)
        found = api.diff("main", ".env")
        self.assertEqual(found["diff"], None)
        self.assertIn("secret", found["note"])
        with self.assertRaisesRegex(ValueError, "looks like a secret"):
            api.post("/watch", dict(target="t", path=".env", selector=dict(kind="file")))
        self.board.record(dict(v=2, type="watch", source="human", target="t", path=".env", selector=dict(kind="lines", start=1, end=1)))
        found = api.code("t", "main")
        self.assertEqual((found["status"], found["text"]), ("unavailable", None))
        self.assertNotIn("hunter2", json.dumps(found))

    def as_before(self, run):
        """Store the run as an earlier version did: secrets with text and a plain hash."""
        entry = lambda text, mode: dict(hash=plain(text), mode=mode, text=text)  # noqa: E731
        mode = os.stat(self.root / ".env").st_mode
        tree = json.loads(self.sql("SELECT baseline FROM runs WHERE id=?", (run,))[0][0])
        tree[".env"] = entry(SECRET, mode)
        self.sql("UPDATE runs SET baseline=? WHERE id=?", (encode(tree), run))
        rows = self.sql("SELECT seq, body FROM records WHERE run=? AND json_extract(body,'$.type')='finish'", (run,))
        for row in rows:
            body = json.loads(row["body"])
            body["snapshot"][".env"] = entry(SECRET + "2", mode)
            self.sql("UPDATE records SET body=? WHERE seq=?", (encode(body), row["seq"]))
        self.sql("UPDATE runs SET cleaned=NULL")

    def test_old_snapshots_reviews_and_tests_still_fit(self):
        self.write(".env", SECRET)
        run = self.board.start("Old", ["src"])
        self.write(".env", SECRET + "2")
        opened = self.board.start("Old, open")
        self.board.finish(run)
        self.as_before(run)
        self.sql("UPDATE runs SET baseline=(SELECT json_set(baseline, '$.\".env\"', json(?)) FROM runs r WHERE r.id=?) WHERE id=?",
                 (encode(dict(hash=plain(SECRET + "2"), mode=os.stat(self.root / ".env").st_mode, text=SECRET + "2")), opened, opened))  # fmt: skip
        before = json.loads(self.sql("SELECT baseline FROM runs WHERE id=?", (run,))[0][0])
        after = json.loads(self.sql("SELECT json_extract(body,'$.snapshot') FROM records WHERE run=?", (run,))[0][0])
        item = scope_id(".env", before[".env"], after[".env"])
        self.board.append(run, dict(v=1, type="review", source="review", item=item, state="accepted", summary="Fine"))
        self.board.record(dict(v=2, type="test", source="observed", command="t", exit_code=0, seconds=1,
                               code=code_digest(after), outcome="passed", behaviors=[], summary="Tests passed"))  # fmt: skip
        self.sql("UPDATE records SET observed=? WHERE run=?", (encode({".env": plain(SECRET + "2")}), run))
        self.board.save_visit(0, {"main": {".env": plain(SECRET + "2")}})

        def look():
            board = Board(self.root)
            page = project(board)
            [scope] = [i for i in page["items"] if i["kind"] == "scope"]
            return dict(
                item=scope["id"], review=scope["review"], needs=scope["needs_you"],
                run=[i["review"]["state"] for i in board.read(run)["items"]],
                diff=self.file(run, ".env")["diff"], opened=board.read(opened)["files"],
                current=page["tests"]["measured"][0]["code_current"],
                changed=[f["path"] for f in page["changes"]["files"]],
                proof=[[s["state"] for s in p["steps"]] for p in page["proof"]],
            )  # fmt: skip

        first = look()
        self.assertEqual(first["review"]["state"], "accepted")
        self.assertEqual((first["run"], first["diff"], first["opened"], first["current"], first["changed"]),
                         (["accepted"], None, [], True, []))  # fmt: skip
        self.assertNotIn(SECRET, json.dumps(project(self.board)))
        self.assertIn(SECRET.encode(), self.on_disk())
        code, out, _ = self.cli("clean", "--secrets")
        self.assertIn(".env  in 2 runs", out)
        self.assertIn(SECRET.encode(), self.on_disk())
        code, out, _ = self.cli("clean", "--secrets", "--yes")
        self.assertEqual(code, 0, out)
        for text in (SECRET, plain(SECRET), plain(SECRET + "2"), item):
            self.assertNotIn(text.encode(), self.on_disk())
        self.assertEqual(look(), first)

    def test_history_copied_from_an_old_worktree(self):
        self.commit_first()
        subprocess.run(["git", "-C", self.root, "worktree", "add", "-q", "../side"], check=True, capture_output=True)
        store = self.root / ".git/worktrees/side/agentboard.sqlite"
        tree = lambda text: {".env": dict(hash=plain(text), mode=33188, text=text), "a.py": dict(hash=plain("a"), mode=33188, text="a")}  # noqa: E731
        with contextlib.closing(sqlite3.connect(store)) as db, db:
            db.execute("CREATE TABLE runs(id TEXT PRIMARY KEY, task TEXT, started TEXT, scope TEXT, skills TEXT, baseline TEXT)")
            db.execute("CREATE TABLE events(id TEXT PRIMARY KEY, run TEXT, time TEXT, body TEXT)")
            db.execute("INSERT INTO runs VALUES('r','Old',?,'[]','[]',?)", (OLD, encode(tree(SECRET))))
            db.execute("INSERT INTO events VALUES('f','r',?,?)", (OLD, encode(dict(v=1, type="finish", source="observed", snapshot=tree(SECRET + "2")))))
        board = Board(self.root)
        self.assertEqual(board.warnings(), [])
        self.assertNotIn(SECRET.encode(), self.on_disk())
        self.assertIsNone(board.read("r")["files"][0]["diff"])
        self.assertEqual(self.cli("clean", "--yes")[0], 0)
        os.utime(store, (1, 1))  # looks changed, so it is compared again
        self.assertEqual(Board(self.root).warnings(), [])
        self.assertEqual(json.loads(self.sql("SELECT baseline FROM runs")[0][0])["a.py"].get("text"), None)

    def commit_first(self):
        self.write("a.py", "a")
        self.commit()


class IgnoreTest(Case):
    def test_patterns(self):
        def hits(pattern, path):
            return privacy.left_out({".agentboardignore": dict(text=pattern)}, path)

        for pattern, path in (("a.md", "a.md"), ("a.md", "x/a.md"), ("*.csv", "x/y.csv"), ("data/", "x/data/a"),
                              ("data", "data/a/b"), ("/data", "data/a"), ("docs/x", "docs/x/y"), ("a/**/b", "a/b"),
                              ("a/**/b", "a/c/d/b"), ("a/**", "a/b/c"), ("**/t", "x/t"), ("a?c", "abc"), ("# x\n\nb", "b")):  # fmt: skip
            self.assertTrue(hits(pattern, path), (pattern, path))
        for pattern, path in (("a.md", "ba.md"), ("*.csv", "a.csvx"), ("data/", "data"), ("/data", "x/data"),
                              ("docs/x", "y/docs/x"), ("a?c", "a/c"), ("*", ".agentboardignore"), ("a.c", "abc")):  # fmt: skip
            self.assertFalse(hits(pattern, path), (pattern, path))

    def test_unsupported_patterns_store_nothing(self):
        for line in ("!keep", "[ab].txt", "a\\b", "/"):
            self.write(".agentboardignore", "ok\n" + line)
            with self.assertRaisesRegex(ValueError, "line 2"):
                self.board.start("x")
        self.assertEqual(self.board.runs(), [])

    def test_left_out_and_counted(self):
        self.write("private/a.txt", SECRET)
        self.write("private/b.txt", SECRET)
        self.write(".agentboardignore", "private/\n")
        _, run, note = self.cli("start", "Work")
        self.assertIn("2 files are left out", note)
        self.write("private/a.txt", "changed")
        self.write("a.py", "x = 1\n")
        page = project(self.board)
        self.assertEqual(page["code"]["left_out"], [dict(worktree="main", files=2)])
        self.assertEqual([f["path"] for f in page["code"]["files"]], ["a.py"])
        self.cli("finish", run.strip())
        (self.root / "private/b.txt").unlink()
        self.assertEqual(self.board.read(run.strip())["left_out"], 2)
        self.assertNotIn(b"hunter2", self.on_disk())

    def test_pattern_added_during_a_run(self):
        self.write("data/a.csv", "1")
        self.write("data/test_a.py", "def test_a():\n    assert 1\n")
        self.write("keep.py", "x = 1\n")
        run = self.board.start("Work", ["keep.py"])
        self.board.record(dict(v=2, type="decision", source="reported", agent="a", run=run, files=["data/a.csv"], summary="d"))
        self.board.record(dict(v=2, type="skill", source="reported", agent="a", run=run, files=["data/a.csv"], skill="s"))
        self.board.record(dict(v=2, type="watch", source="human", target="t", path="data/a.csv", selector=dict(kind="file")))
        api = Api(self.board)
        api.post("/visit", api.project()["as_of"])
        self.write(".agentboardignore", "data/\n")
        for finished in (False, True):
            if finished:
                self.board.finish(run)
            page, data = project(self.board), self.board.read(run)
            self.assertEqual([f["path"] for f in data["files"]], [".agentboardignore"])
            self.assertEqual([f["path"] for f in page["changes"]["files"]], [".agentboardignore"])
            self.assertEqual([f["path"] for f in page["code"]["files"]], [".agentboardignore"])
            self.assertEqual([i["kind"] for i in page["items"]], ["decision", "scope"])
            self.assertEqual(page["items"][0]["files"][0]["evidence"], "unknown")
            self.assertEqual(page["targets"][0]["status"], "unavailable")
            self.assertEqual(page["skills"][0]["uses"][0]["timing"]["value"], None)
            self.assertEqual(data["left_out"], 2)
        self.assertIn("Left out", api.code("t", "main")["hidden"])

    def test_pattern_added_after_a_run_and_removed_during_one(self):
        self.write("test_a.py", "def test_a():\n    assert 1\n")
        done = self.board.start("Before")
        self.write("test_a.py", "def test_a():\n    assert 2\n")
        self.board.finish(done)
        self.write(".agentboardignore", "test_a.py\n")
        page = project(self.board)
        self.assertEqual([i["label"] for i in page["items"]], [])
        self.assertEqual(page["tests"]["changes"], [])
        self.assertIn("+    assert 2", self.file(done, "test_a.py")["diff"])  # already stored
        run = self.board.start("During")
        (self.root / ".agentboardignore").unlink()
        self.assertEqual([f["path"] for f in self.board.read(run)["files"]], [".agentboardignore"])
        self.assertEqual(project(self.board)["code"]["left_out"], [dict(worktree="main", files=1)])

    def test_last_commit(self):
        self.write("a.txt", "1")
        self.write("b.txt", "1")
        self.commit()
        (self.root / "a.txt").unlink()
        self.write("b.txt", "2")
        self.write(".agentboardignore", "?.txt")
        self.assertEqual([f["path"] for f in self.board.uncommitted(self.board.trees())["files"]], [".agentboardignore"])


class CleanTest(Case):
    def old_run(self):
        self.write("train.py", "def train():\n    return 'original-text'\n")
        self.write("test_train.py", "def test_train():\n    assert 1\n")
        run = self.board.start("Old work", ["test_train.py"], at=OLD)
        self.write("train.py", "def train():\n    return 'changed-text'\n")
        self.write("test_train.py", "def test_train():\n    assert 2\n")
        self.board.finish(run, at=OLD)
        [item] = [i["id"] for i in self.board.read(run)["items"]]
        self.board.review(run, item, "accepted", "Fine")
        return run

    def test_preview_changes_nothing(self):
        run = self.old_run()
        before = self.on_disk()
        code, out, _ = self.cli("clean")
        self.assertEqual((code, self.on_disk()), (0, before))
        for part in ("1 run (0 open)", run, "Old work", "Lost for good", "Nothing was changed"):
            self.assertIn(part, out)

    def test_removes_text_only_and_keeps_reviews(self):
        run = self.old_run()
        recent = self.board.start("Recent")
        self.write("train.py", "recent = 'recent-text'\n")
        self.board.finish(recent)
        opened = self.board.start("Open", at=OLD)
        server = Board(self.root)  # an open page in another process keeps results in memory
        before = project(server)
        self.assertIsNotNone(self.file(run, "train.py")["diff"])
        self.assertEqual(self.cli("clean", "--yes")[0], 0)
        self.assertNotIn(b"original-text", self.on_disk())
        after = project(server)
        self.assertEqual([r["text_removed"] is not None for r in after["runs"] if r["id"] in (run,)], [True])
        self.assertEqual([r["id"] for r in after["runs"] if r["text_removed"]], [run])
        file = self.file(run, "train.py")
        self.assertEqual((file["status"], file["diff"], file["functions"]), ("modified", None, None))
        self.assertRegex(file["note"], r"^Source text removed on \d{4}-\d\d-\d\d\.$")
        self.assertIn("recent-text", self.file(recent, "train.py")["diff"])
        self.assertEqual(self.board.read(opened)["files"], [])

        def kept(page):
            return [(i["id"], i["version"], i["review"], i["needs_you"]) for i in page["items"] if i["kind"] == "scope"]

        self.assertEqual(kept(after), kept(before))
        self.assertEqual(self.board.read(run)["items"][0]["review"]["state"], "accepted")
        step = next(p for p in after["proof"] if p["run"] == run)["steps"][2]
        self.assertEqual(step["detail"], "Line counts unknown")
        rows = [tuple(r) for r in self.sql("SELECT seq, id FROM records")]
        self.assertEqual(self.cli("clean", "--yes")[0], 0)  # again, with nothing left to do
        self.assertEqual([tuple(r) for r in self.sql("SELECT seq, id FROM records")], rows)

    def test_a_task_accepted_as_a_whole_stays_accepted(self):
        self.write("a.py", "a = 1\n")
        run = self.board.start("Whole", at=OLD)
        self.write("a.py", "a = 2\n")
        self.board.finish(run, at=OLD)
        api = Api(self.board)
        whole = api.project()["proof"][0]["acceptance"]
        api.post("/review", dict(item=whole["item"], version=whole["version"], state="accepted"))
        self.cli("clean", "--yes")
        after = Api(Board(self.root)).project()["proof"][0]["acceptance"]
        self.assertEqual((after["version"], after["review"]["freshness"]), (whole["version"], "current"))

    def test_cleaning_does_not_make_tests_look_proven(self):
        run = self.old_run()
        self.cli("clean", "--yes")
        evidence = self.board.evidence(self.board.trees())[run]
        body = dict(source="observed", outcome="passed", command="t", code=code_digest(evidence["current"]))
        step = tested([dict(id="x", body=body)], evidence, [])
        self.assertEqual(step["state"], "weak")
        self.assertIn("Source text removed, so test changes are unknown", step["detail"])

    def test_write_ahead_log_and_second_process(self):
        run = self.old_run()
        self.sql("PRAGMA journal_mode=WAL")
        other = sqlite3.connect(self.board.db, timeout=0)
        self.addCleanup(other.close)
        other.execute("BEGIN")
        other.execute("SELECT count(*) FROM runs").fetchone()  # a reader in the middle of its work
        real = Board.connect

        @contextlib.contextmanager
        def impatient(board):
            with real(board) as db:
                db.execute("PRAGMA busy_timeout=50")
                yield db

        with mock.patch.object(Board, "connect", impatient):
            code, out, _ = self.cli("clean", "--yes")
        self.assertEqual(code, 1)
        self.assertIn("Close other AgentBoard windows", out)
        other.rollback()
        self.assertEqual(self.cli("clean", "--yes")[0], 0)
        self.assertNotIn(b"original-text", self.on_disk())
        self.assertIsNone(self.file(run, "train.py")["diff"])

    def test_a_failure_removes_nothing(self):
        run = self.old_run()
        with mock.patch.object(clean, "encode", side_effect=[encode({}), RuntimeError]):
            with self.assertRaises(RuntimeError), contextlib.redirect_stdout(io.StringIO()):
                clean.run(self.board, 30, yes=True)
        self.assertIsNotNone(self.file(run, "train.py")["diff"])
        self.assertIsNone(self.board.read(run)["text_removed"])


class SmallGapsTest(Case):
    def test_tokens_since_the_last_visit(self):
        page = project(overnight(self.root.parent / "training-lab"))
        self.assertEqual((page["tokens"]["total"]["value"], page["usage"]["since_visit"]["value"]), (35860, 31580))
        self.assertEqual(project(self.board)["usage"]["since_visit"], dict(value=None, basis="unknown", sources=[]))

    @unittest.skipUnless(sys.platform == "darwin", "other systems treat the two spellings as two files")
    def test_decomposed_path(self):
        name = "caf\u00e9.py"
        spelled = unicodedata.normalize("NFD", name)
        self.write(name, "x = 1\n")
        run = self.board.start("Work", [spelled])
        self.write(name, "x = 2\n")
        body = dict(v=2, type="decision", source="reported", agent="a", run=run, files=[spelled], summary="d")
        self.board.record(body, "one")
        page = project(self.board)
        self.assertEqual([i["kind"] for i in page["items"]], ["decision"])  # inside its scope
        self.assertEqual((page["items"][0]["files"][0]["path"], page["items"][0]["files"][0]["evidence"]), (name, "unchanged"))
        self.board.report(run, "decision", "a", "old form", spelled)
        self.assertEqual(self.board.records()[-1]["body"]["files"], [name])
        (self.root / name).unlink()
        self.board.record(body, "one")  # a retry after the file is gone
        self.write(".agentboardignore", spelled)
        self.write(name, "x = 3\n")
        self.assertNotIn(name, self.board.trees()["main"])


class FileViewerTest(unittest.TestCase):
    """The file viewer of the Code page keeps to the same exclusions."""

    def test_secrets_and_left_out_files_are_never_served(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            subprocess.check_call(["git", "init", "-q", str(root)])
            for name in (".env", "private.txt", "a.py"):
                (root / name).write_text("invented = 'hunter2'\n")
            (root / ".agentboardignore").write_text("private.txt\n")
            api = Api(Board(root))
            self.assertEqual(api.files()["paths"], [".agentboardignore", "a.py"])
            self.assertEqual(api.file("a.py")["lines"], ["invented = 'hunter2'"])
            for name, reason in ((".env", "looks like a secret"), ("private.txt", "Git can see")):
                with self.subTest(name), self.assertRaisesRegex(ValueError, reason):
                    api.file(name)
                with self.subTest(name), self.assertRaisesRegex(ValueError, reason):
                    api.watch(dict(target="t", path=name, selector=dict(kind="file")))


class GeneratedTest(unittest.TestCase):
    def test_caches_are_no_changes_unless_tracked(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            subprocess.check_call(["git", "init", "-q", str(root)])
            (root / "a.py").write_text("x = 1\n")
            (root / "__pycache__").mkdir()
            tracked, fresh = root / "__pycache__/kept.pyc", root / "__pycache__/a.pyc"
            tracked.write_bytes(b"1")
            subprocess.check_call(["git", "-C", str(root), "add", "-f", "a.py", "__pycache__/kept.pyc"])
            board = Board(root)
            run = board.start("Tune", ["a.py"])
            fresh.write_bytes(b"1")
            (root / ".DS_Store").write_bytes(b"1")
            (root / "a.py").write_text("x = 2\n")
            self.assertEqual([f["path"] for f in board.read(run)["files"]], ["a.py"])
            tracked.write_bytes(b"2")
            changed = [f["path"] for f in board.read(run)["files"]]
            self.assertEqual(changed, ["__pycache__/kept.pyc", "a.py"])


if __name__ == "__main__":
    unittest.main()
