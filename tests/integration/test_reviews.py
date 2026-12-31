"""Saving reviews from pages that may be out of date, through a real loopback server.

T02 is a review of evidence that changed, T03 a review that another tab already gave.
Both apply to the Board and to the Runs page.
"""

import json
import threading
import unittest

from agentboard.board import Board
from agentboard.history import Conflict
from agentboard.server import Api
from tests.integration.test_return import Lab, Server


def one(entries, key):
    [entry] = [entry for entry in entries if entry["id"] == key]
    return entry


def seen(entry):
    """What a page sends along: the latest review it showed, or None."""
    return entry["answers"][0]["id"] if entry["answers"] else None


class ReviewTest(Lab):
    def setUp(self):
        super().setUp()
        self.commit(**{"a.py": "x = 1\n", "b.cfg": "b = 1\n"})
        self.run_id = self.ab("start", "Tune", "--scope", "a.py")
        self.put("a.py", "x = 2\n")
        self.report = self.event(
            "assessment", "--run", self.run_id, "--file", "a.py", verdict="conflict", summary="s"
        )
        self.server = Server(self, self.repo)
        self.token = self.server.project()["csrf"]

    def put(self, name, text):
        (self.repo / name).write_text(text)

    def on_board(self, key):
        return one(self.server.project()["items"], key)

    def on_runs(self, key, run=None):
        return one(self.server.send("GET", "/data?" + (run or self.run_id))[1]["items"], key)

    def scope_id(self, run=None):
        items = self.server.send("GET", "/data?" + (run or self.run_id))[1]["items"]
        [key] = [item["id"] for item in items if item["id"].startswith("scope/")]
        return key

    def save(self, entry, state="accepted", run=None, note="mine", **changed):
        """Post what a page would post that was drawn with this entry."""
        body = dict(item=entry["id"], version=entry["version"], seen=seen(entry), state=state, note=note)
        if run:
            body["run"] = run
        return self.server.send("POST", "/review", body | changed, self.token)

    def reviews(self):
        return [r["body"] for r in Board(self.repo).records() if r["body"]["type"] == "review"]

    def test_stale_save_is_refused_on_both_pages(self):
        pages = {"board": (self.on_board, None), "runs": (self.on_runs, self.run_id)}
        for number, (name, (read, run)) in enumerate(pages.items()):
            with self.subTest(page=name):
                before = len(self.reviews())
                old = read(self.report)
                self.put("a.py", f"x = {number + 10}\n")
                status, answer = self.save(old, run=run)
                self.assertEqual((status, len(self.reviews())), (409, before))
                self.assertIn("changed", answer["error"])
                fresh = read(self.report)
                self.assertNotEqual(fresh["version"], old["version"])
                self.assertEqual(self.save(fresh, run=run)[0], 200)
                self.assertEqual(self.reviews()[-1]["version"], fresh["version"])

    def test_two_servers_cannot_save_at_the_same_moment(self):
        def race(call):
            """Hold both servers just before they save, then let them go together."""
            gate, results = threading.Barrier(2, timeout=30), []

            def go(number):
                api = Api(Board(self.repo))
                append = api.board.append

                def held(*args, **options):
                    gate.wait()
                    return append(*args, **options)

                api.board.append = held
                try:
                    results.append(call(api, number)["id"])
                except Conflict:
                    results.append(None)

            threads = [threading.Thread(target=go, args=(n,)) for n in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual((len(results), results.count(None)), (2, 1), results)

        for run in (None, self.run_id):
            entry = self.on_runs(self.report, run) if run else self.on_board(self.report)
            body = dict(item=entry["id"], version=entry["version"], seen=seen(entry), note="")
            body |= dict(run=run) if run else {}
            states = ("accepted", "dismissed")
            race(lambda api, n: api.review(dict(body, state=states[n])))
        new = dict(requirement="REQ-01", kind="constraint", base_version=None, new=True)
        race(lambda api, n: api.intent(dict(new, text=f"Rule {n}")))

    def test_unchanged_evidence_is_saved_and_both_pages_agree(self):
        old = self.on_runs(self.report)
        self.assertEqual(old["version"], self.on_board(self.report)["version"])
        self.assertEqual((old["review"]["freshness"], old["answers"]), ("none", []))
        self.put("unrelated.txt", "x\n")
        self.assertEqual(self.save(old, run=self.run_id)[0], 200)
        shown, board = self.on_runs(self.report), self.on_board(self.report)
        self.assertEqual(shown["review"], dict(state="accepted", freshness="current", note="mine"))
        self.assertEqual((shown["review"], shown["answers"]), (board["review"], board["answers"]))
        self.assertFalse(board["needs_you"])
        self.put("a.py", "x = 3\n")
        for read in (self.on_runs, self.on_board):
            self.assertEqual(read(self.report)["review"]["freshness"], "stale")

    def test_review_without_a_version_is_refused(self):
        item = self.on_runs(self.report)
        body = dict(run=self.run_id, item=self.report, state="accepted", note="")
        for bad in (body, body | dict(version=None), body | dict(version=item["version"], seen=5)):
            self.assertEqual(self.server.send("POST", "/review", bad, self.token)[0], 400, bad)
        self.assertEqual(self.reviews(), [])

    def test_finished_run_keeps_its_evidence(self):
        self.ab("finish", self.run_id)
        shown = self.on_runs(self.report)
        self.assertEqual(shown["version"], self.on_board(self.report)["version"])
        self.put("a.py", "x = 3\n")
        self.assertEqual(self.on_runs(self.report)["version"], shown["version"])
        self.assertEqual(self.save(shown, run=self.run_id)[0], 200)
        self.assertEqual(self.on_runs(self.report)["review"]["freshness"], "current")
        # The Board compares with the files as they are now, so it still asks.
        board = self.on_board(self.report)
        self.assertEqual((board["review"]["freshness"], board["needs_you"]), ("stale", True))

    def test_vanished_warning_is_a_conflict(self):
        self.put("b.cfg", "b = 2\n")
        item = self.on_runs(self.scope_id())
        self.put("b.cfg", "b = 3\n")
        for run in (self.run_id, None):
            self.assertEqual(self.save(item, run=run)[0], 409)
        self.assertEqual(self.save(dict(item, id="nope"), run=self.run_id)[0], 400)
        self.assertEqual(self.reviews(), [])

    def test_two_tabs(self):
        for first, second in ((None, None), (self.run_id, self.run_id), (None, self.run_id)):
            with self.subTest(first=first, second=second):
                tab = self.on_runs(self.report)
                before = len(self.reviews())
                self.assertEqual(self.save(tab, "accepted", first)[0], 200)
                status, answer = self.save(tab, "dismissed", second)
                self.assertEqual((status, len(self.reviews())), (409, before + 1))
                self.assertIn("“accepted”", answer["error"])
                again = self.on_runs(self.report)
                self.assertEqual(again["answers"][0]["state"], "accepted")
                self.assertEqual(self.save(again, "dismissed", second)[0], 200)
                history = self.on_board(self.report)["answers"]
                self.assertEqual([a["state"] for a in history[:2]], ["dismissed", "accepted"])
        # A page that names no earlier review is treated as one that saw none.
        body = dict(item=self.report, version=tab["version"], state="accepted")
        self.assertEqual(self.server.send("POST", "/review", body, self.token)[0], 409)

    def test_two_tabs_on_critical_code(self):
        watch = dict(target="t", path="a.py", selector={"kind": "file"})
        self.assertEqual(self.server.send("POST", "/watch", watch, self.token)[0], 200)
        self.put("a.py", "x = 3\n")
        [target] = self.server.project()["targets"]

        def save(entry, state):
            body = dict(target="t", worktree="main", version=entry["version"], seen=seen(entry), state=state)
            return self.server.send("POST", "/review", body, self.token)[0]

        self.assertEqual([save(target, "accepted"), save(target, "dismissed")], [200, 409])
        [target] = self.server.project()["targets"]
        self.assertEqual([a["state"] for a in target["answers"]], ["accepted"])
        self.assertEqual(save(target, "dismissed"), 200)
        self.put("a.py", "x = 4\n")
        self.assertEqual(save(target, "accepted"), 409)

    def test_two_tabs_on_a_whole_task(self):
        run = self.ab("start", "Small change")
        self.put("b.cfg", "b = 2\n")

        def whole():
            tasks = self.server.project()["proof"]
            [task] = [task for task in tasks if task["run"] == run]
            return dict(task["acceptance"], id=task["acceptance"]["item"])

        tab = whole()
        self.assertEqual(self.save(tab)[0], 200)
        self.assertEqual(self.save(tab, "pending")[0], 409)
        self.assertEqual(whole()["review"]["state"], "accepted")
        self.assertEqual(self.save(whole(), "pending")[0], 200)

    def test_shared_scope_warning(self):
        self.put("b.cfg", "b = 2\n")
        self.ab("finish", self.run_id)
        self.put("b.cfg", "b = 1\n")
        self.put("a.py", "x = 1\n")
        other = self.ab("start", "Tune again", "--scope", "a.py")
        self.put("b.cfg", "b = 2\n")
        key = self.scope_id()
        self.assertEqual(self.scope_id(other), key)
        tabs = self.on_runs(key), self.on_runs(key, other), self.on_board(key)
        self.assertEqual(len({tab["version"] for tab in tabs}), 1)

        self.assertEqual(self.save(tabs[0], run=self.run_id)[0], 200)
        self.assertEqual(self.save(tabs[1], "dismissed", other)[0], 409)
        self.assertEqual(self.save(tabs[2], "dismissed")[0], 409)
        shown = self.on_runs(key), self.on_runs(key, other), self.on_board(key)
        for entry in shown:
            self.assertEqual(entry["review"], dict(state="accepted", freshness="current", note="mine"))
            self.assertEqual([a["run"] for a in entry["answers"]], [self.run_id])
        self.assertFalse(shown[2]["needs_you"])
        self.assertEqual(self.save(shown[1], "revision requested", other)[0], 200)
        histories = [e["answers"] for e in (self.on_runs(key), self.on_board(key))]
        self.assertEqual(histories[0], histories[1])
        self.assertEqual([a["run"] for a in histories[0]], [other, self.run_id])

    def test_old_reviews_stay_readable(self):
        old = dict(v=1, type="review", source="review", item=self.report, state="accepted", summary="old")
        Board(self.repo).append(self.run_id, old)
        for entry in (self.on_runs(self.report), self.on_board(self.report)):
            self.assertEqual(entry["review"], dict(state="accepted", freshness="unknown", note="old"))
            self.assertEqual([a["freshness"] for a in entry["answers"]], ["unknown"])

    def test_command_line_shows_the_same_answers(self):
        self.save(self.on_board(self.report))
        shown = json.loads(self.ab("show", self.run_id))
        self.assertEqual(one(shown["items"], self.report), self.on_runs(self.report))


if __name__ == "__main__":
    unittest.main()
