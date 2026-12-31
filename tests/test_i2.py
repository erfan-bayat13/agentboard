"""`/project` against docs/dev/scenarios.md, and the routes on a real loopback server."""

import http.client
import json
import sqlite3
import subprocess
import tempfile
import threading
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from unittest import mock
from urllib.parse import urlencode

from agentboard import server as web
from agentboard.board import Board
from agentboard.demo import demo, load, overnight, solo
from agentboard.history import hashes
from agentboard.overview import project, references

NOW = "2026-12-31T08:40:00Z"
UNKNOWN = dict(value=None, basis="unknown", sources=[])
CHANGED = [
    ("kernels/attention.cu", "added"),
    ("tests/test_train.py", "added"),
    ("train.py", "modified"),
]


def git(path, *args):
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")
    subprocess.run(
        ["git", "-C", path, *identity, "-c", "commit.gpgsign=false", *args],
        check=True, capture_output=True,
    )  # fmt: skip


def one(entries, key):
    [entry] = [e for e in entries if e["id"] == key]
    return entry


def files(response):
    return [(f["path"], f["status"]) for f in response["changes"]["files"]]


def needs(response):
    return [e["id"] for e in response["items"] + response["targets"] if e["needs_you"]]


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()

    def empty(self, name="empty"):
        git(self.tmp, "init", "-q", name)
        return Board(self.tmp / name)

    def write(self, board, code, case="overnight"):
        file = load(case)["files"][code]
        (board.root / file["path"]).write_text(file["text"], "utf-8", newline="\n")

    def serve(self, board):
        server = web.make_server(board, 0)
        patch = mock.patch.object(server.RequestHandlerClass, "log_message")
        patch.start()
        self.addCleanup(patch.stop)
        thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        thread.start()

        def stop():
            server.shutdown()
            thread.join()
            server.server_close()

        self.addCleanup(stop)
        return Client(server)


class Client:
    def __init__(self, server):
        self.address = server.server_address
        self.host = "%s:%s" % self.address
        self.token = self.get("/project")["csrf"]

    def send(self, method, path, body=None, **headers):
        connection = http.client.HTTPConnection(*self.address, timeout=20)
        try:
            connection.request(method, path, body, headers)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def get(self, path):
        status, content = self.send("GET", path)
        assert status == 200, (status, content)
        return json.loads(content)

    def post(self, path, body, **changed):
        body = body if isinstance(body, (str, bytes)) else json.dumps(body)
        headers = {"Origin": "http://" + self.host, "X-Board": self.token} | changed
        status, content = self.send("POST", path, body, **headers)
        return status, json.loads(content)

    def seen(self, page):
        return self.post("/visit", page["as_of"])


class ScenarioTest(Case):
    def test_overnight_values(self):
        page = project(overnight(self.tmp / "training-lab"), NOW)
        contract = (Path(__file__).parents[1] / "docs/dev/contract.md").read_text()
        example = contract.split("### Project response")[1].split("```json")[1]
        names = list(json.loads(example.split("```")[0]))
        self.assertEqual(list(page), [*names, "warnings", "states"])
        self.assertEqual(page["project"], {"name": "training-lab"})
        self.assertEqual((page["generated_at"], page["as_of"]["seq"]), (NOW, 44))
        self.assertEqual(page["visit"]["through_seq"], 25)
        self.assertEqual(
            [(w["id"], w["done"], w["total"], w["state"]["value"], w["state"]["sources"][:1],
              w["next_milestone"]) for w in page["workstreams"]],
            [("benchmarking", 1, 3, "blocked", ["event:ov-37"], "bench-throughput"),
             ("cuda-kernel", 1, 3, "waiting_on_you", ["event:ov-38"], "kernel-match"),
             ("training", 2, 4, "needs_decision", ["event:ov-42"], "train-12h"),
             ("data-generation", 3, 4, "active", ["event:ov-22"], "shard-manifest")],
        )  # fmt: skip
        self.assertEqual(
            one(page["milestones"], "bench-throughput")["blocked_by"],
            [{"ref": "milestone:kernel-match", "reason": "Batch 64 mismatches the CPU reference"}],
        )
        self.assertEqual(
            {t["id"]: (t["state"], t["last_update"]["event"], t["last_update"]["agent"],
                       t["contributors"], t["tokens"]["value"]) for t in page["threads"]},
            {"stabilize-training": ("review", "event:ov-42", "lead",
                                    ["lead", "watcher", "worker-a"], 12440),
             "attention-kernel": ("waiting", "event:ov-38", "worker-b", ["worker-b"], 21300),
             "shard-gen": ("active", "event:ov-40", "worker-c", ["worker-c"], None)},
        )  # fmt: skip
        [run] = page["experiments"]
        self.assertEqual(
            (run["state"], run["started_at"], run["ended_at"], run["overdue"], run["code_version"]),
            ("succeeded", "2026-12-30T18:45:00Z", "2026-12-31T06:45:00Z", False, UNKNOWN),
        )
        self.assertEqual(page["events"]["ov-41"]["received_at"], "2026-12-31T06:50:00Z")
        [requirement] = page["requirements"]
        self.assertEqual(
            requirement["accepted"],
            {"version": 1, "text": "Keep SGD", "at": "2026-12-29T16:10:00Z", "basis": "human",
             "sources": ["event:ov-05", "event:ov-06"]},
        )  # fmt: skip
        self.assertEqual([i["id"] for i in page["items"]], ["ov-42", "ov-38", "ov-26"])
        self.assertEqual(needs(page), ["ov-42", "ov-38", "train-loop"])
        conflict = one(page["items"], "ov-42")
        self.assertEqual(conflict["requirements"], ["requirement:REQ-01@1"])
        self.assertEqual(conflict["files"][0]["evidence"], "unchanged")
        self.assertEqual(
            (conflict["run"]["value"], conflict["run"]["basis"], conflict["about"]),
            ("a1b2c3d4e5f6", "inferred", ["event:ov-26"]),
        )
        self.assertEqual(
            [(r["id"], r["finished"], r["worktree"]) for r in page["runs"]],
            [("0f1e2d3c4b5a", "2026-12-30T21:45:00Z", "main"),
             ("a1b2c3d4e5f6", "2026-12-30T19:02:00Z", "main")],
        )  # fmt: skip
        self.assertEqual(
            [(r["outcome"]["value"], r["behaviors"]) for r in page["tests"]["reports"]],
            [("passed", []), ("failed", ["Kernel matches CPU reference"])],
        )
        self.assertEqual(page["tests"]["coverage"], UNKNOWN)
        [skill] = page["skills"]
        self.assertEqual(
            (skill["skill"], skill["reports"], skill["loads"], skill["uses"][0]["timing"]),
            ("cuda-kernels", 1, UNKNOWN,
             dict(value="after", basis="inferred", sources=["event:ov-32", "event:ov-34"])),
        )  # fmt: skip
        self.assertEqual(
            (page["coordinator"]["agent"], page["coordinator"]["at"]),
            ("lead", "2026-12-31T07:08:00Z"),
        )
        tokens = page["tokens"]
        self.assertEqual(tokens["total"]["value"], 35860)
        for group, expected in {
            "by_agent": {"worker-a": 12440, "worker-b": 21300, "lead": 2120},
            "by_thread": {"stabilize-training": 12440, "attention-kernel": 21300, None: 2120},
            "by_phase": {"diagnosis": 4280, "design": 6900, "implementation": 22560,
                         "review": 2120},
        }.items():  # fmt: skip
            self.assertEqual({e["key"]: e["value"] for e in tokens[group]}, expected)
        left_out = {27, 33, 36, 43}
        self.assertEqual(
            page["changes"]["events"],
            [f"event:ov-{n}" for n in range(26, 45) if n not in left_out],
        )
        self.assertEqual(files(page), CHANGED)
        self.assertLessEqual(set(references(page)), page["events"].keys())

    def test_no_file_contents(self):
        board = overnight(self.tmp / "training-lab")
        self.write(board, "T3")
        board.start("Edit", ["tests"])
        (board.root / "notes.md").write_text("private words\n")
        content = json.dumps(project(board))
        for text in ("private words", "optimizer.step", "blockIdx", "callable(train)", "@@"):
            self.assertNotIn(text, content)

    def test_solo_and_reopened_scope(self):
        board = solo(self.tmp / "my-tool")
        client = self.serve(board)
        page = client.get("/project")
        self.assertEqual(page["runs"][0]["task"], "Speed up the parser")
        for name in ("workstreams", "milestones", "threads", "experiments", "requirements",
                     "targets", "skills"):  # fmt: skip
            self.assertEqual(page[name], [])
        self.assertEqual((page["coordinator"], page["tokens"]["total"]), (None, UNKNOWN))
        self.assertEqual(page["changes"]["events"], [])
        both = [("parser.py", "modified"), ("setup.cfg", "modified")]
        self.assertEqual(files(page), both)
        [item] = page["items"]
        self.assertEqual(item["summary"], "setup.cfg is outside the declared scope")
        run = client.get("/data?" + page["runs"][0]["id"])
        self.assertEqual(
            [(f["path"], f["added"], f["removed"]) for f in run["files"]],
            [("parser.py", 1, 6), ("setup.cfg", 1, 0)],
        )
        self.assertEqual(client.seen(page), (200, {}))
        page = client.get("/project")
        self.assertEqual((files(page), needs(page)), ([], [item["id"]]))

        body = dict(item=item["id"], version=item["version"], state="accepted", note="fine")
        self.assertEqual(client.post("/review", body)[0], 200)
        [old] = client.get("/data")["items"]  # the run page shows the same review
        self.assertEqual((old["review"]["state"], old["review"]["note"]), ("accepted", "fine"))
        self.write(board, "S2", "solo")
        [new] = client.get("/project")["items"]
        self.assertNotEqual(new["id"], item["id"])
        self.assertTrue(new["needs_you"])
        self.assertEqual(client.post("/review", body)[0], 409)  # its evidence is gone
        self.write(board, "S1", "solo")
        [back] = client.get("/project")["items"]
        self.assertEqual((back["id"], back["review"]["state"]), (item["id"], "accepted"))

    def test_empty_repository_then_first_run(self):
        board = self.empty()
        client = self.serve(board)
        page = client.get("/project")
        self.assertEqual(page.keys(), {*project(board), "csrf", "demo"})
        self.assertEqual((page["as_of"]["seq"], page["visit"], page["events"]), (0, None, {}))
        self.assertEqual(page["changes"], {"since": None, "events": [], "files": []})
        self.assertIn("error", client.get("/data"))
        board.start("Check")
        page = client.get("/project")
        self.assertEqual((page["runs"][0]["task"], page["visit"]), ("Check", None))
        self.assertEqual(client.seen(page)[0], 200)
        self.assertEqual(client.get("/project")["visit"]["through_seq"], 0)

    def test_refresh_then_seen(self):
        board = overnight(self.tmp / "training-lab")
        first, second = project(board, NOW), project(board, "2026-12-31T08:41:00Z")
        self.assertNotEqual(first.pop("generated_at"), second.pop("generated_at"))
        self.assertEqual(first, second)
        client = self.serve(board)
        self.assertEqual(client.seen(first), (200, {}))
        page = client.get("/project")
        self.assertEqual((page["changes"]["events"], files(page)), ([], []))
        self.assertEqual(needs(page), needs(first))
        self.assertEqual(page["workstreams"][0]["state"]["value"], "blocked")

    def test_seen_covers_only_what_was_shown(self):
        board = overnight(self.tmp / "training-lab")
        client = self.serve(board)
        shown = client.get("/project")
        rerun = dict(v=2, type="progress", source="reported", agent="worker-b",
                     thread="attention-kernel", summary="rerun")  # fmt: skip
        board.record(rerun, "rerun")
        self.write(board, "T3")
        client.get("/project")  # another tab
        self.assertEqual(client.seen(shown)[0], 200)
        page = client.get("/project")
        self.assertEqual(page["visit"]["through_seq"], 44)
        self.assertEqual(page["changes"]["events"], ["event:rerun"])
        self.assertEqual(files(page), [("train.py", "modified")])
        restarted = self.serve(Board(board.root))
        self.assertEqual(restarted.seen(shown)[0], 409)
        self.assertEqual(board.last_visit()["through_seq"], 44)

    def test_record_arriving_while_reading_stays_new(self):
        board = overnight(self.tmp / "training-lab")
        read_trees = board.trees

        def late():
            board.record(dict(v=2, type="briefing", source="reported", agent="lead",
                              summary="late"), "late")  # fmt: skip
            return read_trees()

        with mock.patch.object(board, "trees", late):
            page = project(board, NOW)
        self.assertEqual(page["as_of"]["seq"], 44)
        self.assertNotIn("late", page["events"])
        board.save_visit(page["as_of"]["seq"], hashes(read_trees()))
        self.assertEqual(project(board, NOW)["changes"]["events"], ["event:late"])

    def test_reopening_a_reviewed_change(self):
        board = overnight(self.tmp / "training-lab")
        client = self.serve(board)
        page = client.get("/project")
        versions = one(page["items"], "ov-42")["version"], page["targets"][0]["version"]
        subjects = {"item": "ov-42"}, {"target": "train-loop", "worktree": "main"}

        def accept(subject, version):
            body = dict(subject, version=version, state="accepted", note="checked")
            return client.post("/review", body)[0]

        def status():
            page = client.get("/project")
            item, [target] = one(page["items"], "ov-42"), page["targets"]
            for entry in (item, target):
                self.assertEqual(entry["review"]["state"], "accepted")
                self.assertEqual(entry["review"]["note"], "checked")
                self.assertEqual(entry["needs_you"], entry["review"]["freshness"] == "stale")
            self.assertEqual(page["requirements"][0]["accepted"]["version"], 1)
            return (item["files"][0]["evidence"], item["review"]["freshness"],
                    target["review"]["freshness"])  # fmt: skip

        # T3 is written while the page shows T2: nothing is stored (D4-09).
        self.write(board, "T3")
        for subject, version in zip(subjects, versions):
            self.assertEqual(accept(subject, version), 409)
        self.assertEqual(len(board.records()), 44)
        self.write(board, "T2")
        for subject, version in zip(subjects, versions):
            self.assertEqual(accept(subject, version), 200)
        for code, expected in {
            "T2": ("unchanged", "current", "current"),
            "T3": ("changed", "stale", "stale"),
            "T4": ("changed", "stale", "current"),
        }.items():
            self.write(board, code)
            self.assertEqual(status(), expected, code)
        self.write(board, "T2")
        self.assertEqual(status(), ("unchanged", "current", "current"))
        review = board.records()[44]["body"]
        self.assertEqual((review["v"], review["source"], review["run"]), (2, "human", None))

    def test_first_edit_of_critical_code(self):
        board = overnight(self.tmp / "training-lab", 25)
        client = self.serve(board)
        self.assertEqual(needs(client.get("/project")), [])
        self.write(board, "T2")
        page = client.get("/project")
        self.assertEqual(needs(page), ["train-loop"])
        client.seen(page)
        self.assertEqual(needs(client.get("/project")), ["train-loop"])
        body = dict(target="train-loop", worktree="main", state="accepted", note="",
                    version=page["targets"][0]["version"])  # fmt: skip
        self.assertEqual(client.post("/review", body)[0], 200)
        self.assertEqual(needs(client.get("/project")), [])


class WorktreeTest(Case):
    def repository(self):
        board = self.empty("main-tree")
        self.write(board, "T1")
        git(board.root, "add", ".")
        git(board.root, "commit", "-qm", "T1")
        git(board.root, "worktree", "add", "-q", self.tmp / "gpu")
        return board, self.tmp / "gpu"

    def test_linked_worktree(self):
        board, path = self.repository()
        gpu = Board(path)
        main_run, gpu_run = board.start("Main"), gpu.start("GPU")
        self.write(board, "T2")
        self.write(gpu, "T3")
        client = self.serve(board)
        page = client.get("/project")
        self.assertEqual({r["id"]: r["worktree"] for r in page["runs"]},
                         {main_run: "main", gpu_run: "gpu"})  # fmt: skip
        client.seen(page)
        board.finish(gpu_run)
        live = gpu.start("GPU again")
        self.write(gpu, "T1")
        git(board.root, "worktree", "remove", path)
        self.assertIn("lr=0.0005", client.get("/data?" + gpu_run)["files"][0]["diff"])
        self.assertIsNotNone(client.get("/data?" + live)["unavailable"])
        self.assertIn("lr=0.001)", client.get("/data?" + main_run)["files"][0]["diff"])
        self.assertEqual(client.get("/project")["changes"]["files"],
                         [dict(worktree="gpu", path=None, status=None, basis="unknown")])  # fmt: skip

    def old_store(self, board, *before):
        """A store as the first prototype wrote it, inside the linked worktree."""
        path = board.git_dir / "worktrees/gpu/agentboard.sqlite"
        base = dict(v=1, source="reported", agent="bot", file=None, tokens=None)
        tree = json.dumps({"train.py": {"hash": "x", "mode": 33188, "text": "x\n"}})
        rows = [
            *before,
            ("old1", dict(base, type="assessment", summary="Check")),
            ("old2", dict(v=1, type="finish", source="observed", snapshot=json.loads(tree))),
            ("old3", dict(v=1, type="review", source="review", item="old1", state="accepted",
                          summary="ok")),
        ]  # fmt: skip
        db = sqlite3.connect(path)
        with db:
            db.execute("CREATE TABLE runs(id TEXT PRIMARY KEY, task, started, scope, skills, baseline)")
            db.execute("CREATE TABLE events(id TEXT PRIMARY KEY, run, time, body)")
            db.execute("INSERT INTO runs VALUES('r1','Check','2026-01-01T00:00:00+00:00','[]','[]','{}')")
            db.executemany(
                "INSERT INTO events VALUES(?,'r1','2026-01-01T01:00:00+00:00',?)",
                [(key, json.dumps(body, sort_keys=True)) for key, body in rows],
            )
        db.close()
        return path

    def test_copied_history(self):
        board, _ = self.repository()
        board.save_visit(0, hashes(board.trees()))
        old = self.old_store(board)
        before = old.read_bytes()
        for _ in range(2):
            page = project(Board(board.root), NOW)
            [run] = page["runs"]
            self.assertEqual((run["id"], run["worktree"], run["finished"]),
                             ("r1", "gpu", "2026-01-01T01:00:00+00:00"))  # fmt: skip
            self.assertEqual(one(page["items"], "old1")["review"]["state"], "accepted")
            self.assertEqual((page["changes"]["events"], page["warnings"]), ([], []))
        self.assertEqual(old.read_bytes(), before)

    def test_conflicting_history_is_a_warning(self):
        board, _ = self.repository()
        own = dict(v=2, type="progress", source="reported", agent="a", summary="Mine")
        board.record(own, "old1")
        extra = dict(v=1, type="progress", source="reported", agent="b", summary="First",
                     file=None, tokens=None)  # fmt: skip
        self.old_store(board, ("extra", extra))
        client = self.serve(Board(board.root))
        page = client.get("/project")
        self.assertEqual(len(page["warnings"]), 1)
        self.assertIn("gpu", page["warnings"][0])
        self.assertEqual((page["runs"], page["as_of"]["seq"]), ([], 1))
        self.assertEqual(client.seen(page)[0], 200)


class RouteTest(Case):
    def test_guards_on_every_write(self):
        board = overnight(self.tmp / "training-lab")
        client = self.serve(board)
        self.assertEqual(client.address[0], "127.0.0.1")
        page = client.get("/project")
        item = one(page["items"], "ov-42")
        valid = {
            "/review": dict(item="ov-42", version=item["version"], state="accepted", note=""),
            "/intent": dict(requirement="REQ-02", kind="preference", text="Log loss",
                            base_version=None),
            "/watch": dict(target="file", path="train.py", selector={"kind": "file"}),
            "/visit": page["as_of"],
        }  # fmt: skip
        for route, body in valid.items():
            before = len(board.records()), board.last_visit()
            for bad in ({"Host": "evil.example"}, {"Origin": "http://evil.example"},
                        {"X-Board": "wrong"}):  # fmt: skip
                with self.subTest(route=route, bad=bad):
                    status, answer = client.post(route, body, **bad)
                    self.assertEqual((status, list(answer)), (403, ["error"]))
            for bad in ("", "[1]", "{", "[" * 9000, json.dumps(body) + " " * 20000):
                with self.subTest(route=route, bad=bad[:9]):
                    status, answer = client.post(route, bad)
                    self.assertEqual((status, list(answer)), (400, ["error"]))
            self.assertEqual((len(board.records()), board.last_visit()), before)
            self.assertEqual(client.post(route, body)[0], 200)
            self.assertNotEqual((len(board.records()), board.last_visit()), before)
        for route in ("/project", "/data", "/code?target=train-loop&worktree=main", "/"):
            self.assertEqual(client.send("GET", route, Host="evil.example")[0], 403)

    def test_static_files(self):
        client = self.serve(self.empty())
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.object(web, "HERE", Path(folder)):
                self.assertEqual(client.send("GET", "/run.js")[0], 404)  # listed, not there
        for route, name in web.ASSETS.items():
            if (web.HERE / name).is_file():
                self.assertEqual(
                    client.send("GET", route), (200, (web.HERE / name).read_bytes())
                )
        self.assertEqual(client.send("GET", "/run?abc"), client.send("GET", "/run"))
        for route in ("/README.md", "/server.py", "/../server.py", "/%2e%2e/server.py",
                      "/overview/", "/index.html/"):  # fmt: skip
            self.assertEqual(client.send("GET", route)[0], 404)

    def test_review_from_the_run_page(self):
        board = demo(self.tmp / "sgd")
        client = self.serve(board)
        run = client.get("/data")
        item = next(i for i in run["items"] if i.get("type") == "assessment")
        body = dict(run=run["run"], item=item["id"], state="revision requested", note="Keep SGD")
        # Q1-3: without a version nobody could tell what was reviewed, so it is refused.
        self.assertEqual(client.post("/review", body)[0], 400)
        body["version"] = item["version"]
        self.assertEqual(client.post("/review", body)[0], 200)
        self.assertEqual(client.post("/review", dict(body, item="nope"))[0], 400)
        self.assertEqual(client.post("/review", dict(body, run=[1]))[0], 400)
        review = one(client.get("/project")["items"], item["id"])["review"]
        self.assertEqual((review["state"], review["freshness"]), ("revision requested", "current"))
        self.assertEqual(len([e for e in client.get("/data")["events"] if e["type"] == "review"]), 1)

    def test_review_survives_restart(self):
        board = overnight(self.tmp / "training-lab")
        client = self.serve(board)
        before = hashes(board.trees())
        version = one(client.get("/project")["items"], "ov-42")["version"]
        body = dict(item="ov-42", version=version, state="revision requested", note="Keep SGD")
        for bad in (dict(body, item="nope"), dict(body, version=None), dict(body, state="great"),
                    dict(body, note=5), dict(body, target="train-loop", worktree="main"),
                    dict(target="nope", worktree="main", version=version, state="accepted"),
                    dict(target="train-loop", worktree="../x", version=version, state="accepted"),
                    ):  # fmt: skip
            self.assertEqual(client.post("/review", bad)[0], 400, bad)
        self.assertEqual(client.post("/review", body)[0], 200)
        page = self.serve(Board(board.root)).get("/project")
        self.assertEqual(
            one(page["items"], "ov-42")["review"],
            {"state": "revision requested", "freshness": "current", "note": "Keep SGD"},
        )
        self.assertEqual(page["requirements"][0]["accepted"]["version"], 1)
        self.assertEqual((len(board.records()), hashes(board.trees())), (45, before))

    def test_intent(self):
        client = self.serve(overnight(self.tmp / "training-lab"))

        def propose(text, base):
            return client.post("/intent", dict(requirement="REQ-01", kind="constraint",
                                               text=text, base_version=base))  # fmt: skip

        (_, first), (_, second) = propose("Allow AdamW", 1), propose("Require momentum", 1)
        page = client.get("/project")
        self.assertEqual(page["requirements"][0]["accepted"]["version"], 1)
        self.assertEqual(client.post("/intent", dict(proposal=first["id"], state="accepted"))[0], 200)
        status, answer = client.post("/intent", dict(proposal=second["id"], state="accepted"))
        self.assertEqual((status, list(answer)), (409, ["error"]))
        self.assertEqual(propose("Too late", 1)[0], 409)
        self.assertEqual(propose(" ", 2)[0], 400)
        self.assertEqual(client.post("/intent", dict(proposal="nope", state="accepted"))[0], 400)
        page = client.get("/project")
        [requirement] = page["requirements"]
        self.assertEqual([h["text"] for h in requirement["history"]], ["Keep SGD", "Allow AdamW"])
        self.assertEqual([p["id"] for p in requirement["proposals"]], [second["id"]])
        item = one(page["items"], "ov-42")
        self.assertEqual(
            (item["requirements"], item["requirement_current"]), (["requirement:REQ-01@1"], False)
        )
        self.assertLessEqual(set(references(page)), page["events"].keys())

    def test_create_a_requirement(self):
        board = self.empty()
        client = self.serve(board)

        def create(text="Keep SGD", name=None, **fields):
            name = name or client.get("/project")["next_requirement"]
            body = dict(requirement=name, new=True, kind="constraint", text=text, base_version=None)
            return client.post("/intent", dict(body, **fields))

        for text in ("", " \n\t ", "x" * 1601):
            self.assertEqual(create(text)[0], 400)
        for fields in (dict(kind="wish"), dict(name="a b"), dict(name="<b>"), dict(text=None)):
            self.assertEqual(create(**fields)[0], 400)
        self.assertEqual(board.records(), [])
        status, first = create("<b>Keep</b> SGD & é")
        self.assertEqual(status, 200)
        [entry] = client.get("/project")["requirements"]
        self.assertEqual((entry["id"], entry["accepted"]), ("REQ-01", None))  # writing never accepts
        self.assertEqual(entry["proposals"][0]["text"], "<b>Keep</b> SGD & é")
        self.assertEqual(create("From another tab", "REQ-01")[0], 409)
        self.assertEqual(len(board.records()), 1)
        client.post("/intent", dict(proposal=first["id"], state="rejected"))
        self.assertEqual(client.get("/project")["requirements"], [])
        self.assertEqual(create("Reuse a rejected number", "REQ-01")[0], 409)
        board.record(dict(v=2, type="decision", source="reported", agent="bot", summary="Guess",
                          requirements=["requirement:REQ-02@1"]))  # fmt: skip
        self.assertEqual(client.get("/project")["next_requirement"], "REQ-03")
        self.assertEqual(create("x" * 1600)[0], 200)

    def test_two_tabs_create_one_requirement(self):
        board = self.empty()
        client = self.serve(board)
        client.get("/project")
        statuses = []

        def create(text):
            body = dict(requirement="REQ-01", new=True, kind="constraint", text=text, base_version=None)
            statuses.append(client.post("/intent", body)[0])

        tabs = [threading.Thread(target=create, args=(text,)) for text in ("One", "Two")]
        for tab in tabs:
            tab.start()
        for tab in tabs:
            tab.join()
        self.assertEqual((sorted(statuses), len(board.records())), ([200, 409], 1))

    def test_watch_and_code(self):
        board = overnight(self.tmp / "training-lab")
        (board.root / "data/shards").mkdir(parents=True)
        (board.root / "data/shards/a").write_text("ignored")
        client = self.serve(board)

        def watch(path="train.py", target="mine", **selector):
            return client.post("/watch", dict(target=target, path=path, selector=selector))[0]

        self.assertEqual(watch(kind="lines", start=5, end=6), 200)
        body = board.records()[-1]["body"]
        self.assertEqual(body["selector"]["hash"], body["selected_version"])
        code = client.get("/code?" + urlencode(dict(target="mine", worktree="main")))
        self.assertEqual((code["status"], code["version"]), ("ok", body["selected_version"]))
        self.assertTrue(code["text"].startswith("    optimizer = torch.optim.AdamW"))
        self.assertEqual(watch(**body["selector"]), 200)
        self.assertEqual(watch(**body["selector"] | {"start": 1, "end": 2}), 409)
        stored = len(board.records())
        for path in ("../secret", "/etc/hosts", "data/shards/a", ".git/config", "nope.py"):
            self.assertEqual(watch(path, kind="file"), 400, path)
        for selector in ({}, {"kind": []}, {"kind": "function"}, {"kind": "function", "name": "x"},
                         {"kind": "lines", "start": 0, "end": 2},
                         {"kind": "lines", "start": 1, "end": 999}):  # fmt: skip
            self.assertEqual(watch(**selector), 400, selector)
        self.assertEqual(watch(target="../x", kind="file"), 400)
        self.assertEqual(len(board.records()), stored)
        self.assertEqual(client.post("/watch", dict(target="mine", active=False))[0], 200)
        self.assertEqual([t["id"] for t in client.get("/project")["targets"]], ["train-loop"])
        for query in ("target=mine&worktree=main", "target=train-loop&worktree=x", ""):
            self.assertEqual(client.send("GET", "/code?" + query)[0], 400)

    def test_unexpected_failure_is_answered(self):
        client = self.serve(self.empty())
        broken = mock.patch.object(web.overview, "read", side_effect=RuntimeError("secret"))
        with broken, redirect_stderr(StringIO()) as log:
            status, content = client.send("GET", "/project")
        self.assertEqual((status, list(json.loads(content))), (500, ["error"]))
        self.assertNotIn(b"secret", content)
        self.assertIn("secret", log.getvalue())

    def test_kept_trees_are_bounded(self):
        board = self.empty()
        client = self.serve(board)
        first = client.get("/project")
        with mock.patch.object(web, "KEPT_TREES", 2):
            for text in "ab":
                (board.root / "file").write_text(text)
                page = client.get("/project")
        self.assertEqual(client.seen(first)[0], 409)
        self.assertEqual(client.seen(page)[0], 200)


if __name__ == "__main__":
    unittest.main()
