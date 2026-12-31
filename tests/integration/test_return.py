"""End to end: real CLI processes and a real loopback server, as after a night away.

These use the HTTP API only, never the page markup. D4 IDs refer to
docs/dev/acceptance.md, Q1 IDs to the findings in docs/dev/verification.md.
"""

import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

AGENTBOARD = (sys.executable, "-m", "agentboard")


class Server:
    """`agentboard serve` in its own process."""

    def __init__(self, test, repo, port=0):
        self.process = subprocess.Popen(
            [*AGENTBOARD, "-C", repo, "serve", "--port", str(port)],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )  # fmt: skip
        test.addCleanup(self.stop)
        self.host = self.process.stdout.readline().strip().removeprefix("Open http://")
        self.port = int(self.host.rsplit(":", 1)[1])

    def stop(self):
        self.process.terminate()
        self.process.wait(10)
        self.process.stdout.close()

    def send(self, method, path, body=None, token=""):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        headers = {"Origin": "http://" + self.host, "X-Board": token}
        connection.request(method, path, body and json.dumps(body), headers)
        response = connection.getresponse()
        result = response.status, json.loads(response.read())
        connection.close()
        return result

    def project(self):
        status, data = self.send("GET", "/project")
        if status != 200:
            raise AssertionError(f"/project answered {status}: {data}")
        return data


class Lab(unittest.TestCase):
    """A temporary repository with the real command line."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.repo = self.tmp / "lab"
        self.git("init", "-q", self.repo)

    def git(self, *args, repo=None):
        identity = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")
        where = ("-C", repo) if repo else ()
        subprocess.run(
            ["git", *where, *identity, "-c", "commit.gpgsign=false", *args],
            check=True, capture_output=True,
        )  # fmt: skip

    def ab(self, *args, repo=None):
        return subprocess.run(
            [*AGENTBOARD, "-C", repo or self.repo, *args],
            check=True, capture_output=True, text=True,
        ).stdout.strip()  # fmt: skip

    def event(self, kind, *args, **fields):
        return self.ab("event", kind, "--agent", "w", *args, "--json", json.dumps(fields))

    def commit(self, **files):
        for name, text in files.items():
            (self.repo / name).write_text(text)
        self.git("add", ".", repo=self.repo)
        self.git("commit", "-qm", "start", repo=self.repo)


class ReturnTest(Lab):
    def test_night_away(self):  # D4-06, 09, 12, 13 and 19 through real processes
        self.commit(**{"train.py": "rate = 1\n"})
        self.event("workstream", workstream="training", title="Training")
        self.event("thread", thread="t", title="Tune", state="active", workstreams=["training"])
        server = Server(self, self.repo)
        page = server.project()
        self.assertEqual(server.send("POST", "/visit", page["as_of"], page["csrf"])[0], 200)

        # Overnight, other processes report while the page stays open.
        (self.repo / "train.py").write_text("rate = 2\n")
        run = self.ab("start", "Tune the rate", "--thread", "t")
        judged = self.event(
            "assessment", "--run", run, "--file", "train.py",
            verdict="conflict", summary="Rate changed",
        )  # fmt: skip
        self.ab("finish", run)
        asked = self.event("thread", thread="t", state="waiting", question="Keep 2?")

        page = server.project()
        self.assertIn("event:" + judged, page["changes"]["events"])
        self.assertEqual([f["path"] for f in page["changes"]["files"]], ["train.py"])
        self.assertEqual({i["id"] for i in page["items"] if i["needs_you"]}, {judged, asked})

        # The server restarts. The old page's token is refused, the evidence moves on.
        server.stop()
        server = Server(self, self.repo, server.port)
        [item] = [i for i in page["items"] if i["id"] == judged]
        review = dict(item=judged, version=item["version"], state="accepted", note="ok")
        self.assertEqual(server.send("POST", "/review", review, page["csrf"])[0], 403)
        token = server.project()["csrf"]
        (self.repo / "train.py").write_text("rate = 3\n")
        self.assertEqual(server.send("POST", "/review", review, token)[0], 409)
        (self.repo / "train.py").write_text("rate = 2\n")
        self.assertEqual(server.send("POST", "/review", review, token)[0], 200)

        # A report the old page never showed stays new after it is marked as seen.
        late = self.event("progress", thread="t", summary="rerun")
        server.project()
        self.assertEqual(server.send("POST", "/visit", page["as_of"], token)[0], 200)
        page = server.project()
        self.assertEqual(page["changes"]["events"], ["event:" + late])
        self.assertEqual([i["id"] for i in page["items"] if i["needs_you"]], [asked])

    def test_unusual_names_without_a_commit(self):
        names = ["日本語 été.py", "a" * 200 + ".py", "a&<b>.txt", "-dash.txt", "two\nlines.txt"]
        for name in names:
            (self.repo / name).write_text("1\n")
        run = self.ab("start", "Übung 🚀 " + "long " * 400)
        for name in names:
            (self.repo / name).write_text("2\n")
            self.ab(
                "event", "decision", "--agent", "ü", "--run", run, "--file=" + name, "--summary=" + name
            )
        page = Server(self, self.repo).project()
        self.assertEqual({i["summary"] for i in page["items"]}, set(names))
        self.assertEqual({f["evidence"] for i in page["items"] for f in i["files"]}, {"unchanged"})

    @unittest.skipIf(not hasattr(os, "geteuid") or os.geteuid() == 0, "needs file permissions")
    def test_unreadable_file_does_not_hide_the_project(self):  # Q1-1
        server = Server(self, self.repo)
        secret = self.repo / "secret.key"
        secret.write_text("x")
        secret.chmod(0)
        server.project()

        # A cited file that becomes unreadable is unknown, not missing or changed.
        secret.unlink()
        self.commit(**{"a.py": "x = 1\n"})
        run = self.ab("start", "Tune")
        self.event("assessment", "--run", run, "--file", "a.py", verdict="conflict", summary="s")
        (self.repo / "a.py").chmod(0)
        [item] = [i for i in server.project()["items"] if i["kind"] == "assessment"]
        self.assertEqual([(f["hash"], f["evidence"]) for f in item["files"]], [(None, "unknown")])
        self.ab("finish", run)

    def test_directory_replaced_by_a_file(self):  # Q1-1
        (self.repo / "data").mkdir()
        self.commit(**{"data/a.txt": "x"})
        server = Server(self, self.repo)
        shutil.rmtree(self.repo / "data")
        (self.repo / "data").write_text("now a file")
        server.project()

    def test_worktree_serving_the_page_is_removed(self):  # Q1-2
        self.commit(**{"a.py": "x = 1\n"})
        linked = self.tmp / "gpu"
        self.git("worktree", "add", "-q", linked, repo=self.repo)
        server = Server(self, linked)
        server.project()
        self.git("worktree", "remove", linked, repo=self.repo)
        server.project()


if __name__ == "__main__":
    unittest.main()
