"""Checks without a model: code rules, measured tests, skill and usage adapters."""

import contextlib
import functools
import io
import json
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
from urllib.parse import urlencode

from agentboard import analysis, demo, hook, proof, statusline, testrun
from agentboard.board import Board
from agentboard.history import Conflict
from agentboard.overview import project
from agentboard.server import Api, make_server


def tree(**files):
    return {name.replace("__", "/") + ".py": dict(text=text) for name, text in files.items()}


def rules(before, after):
    return [found["rule"] for found in analysis.check(before, after)]


class RuleTest(unittest.TestCase):
    def test_swallowed_error(self):
        loud = "def f():\n    try:\n        g()\n    except ValueError as e:\n        raise X from e\n"
        silent = "def f():\n    try:\n        g()\n    except Exception:\n        pass\n"
        self.assertIn("swallowed-error", rules(tree(a=loud), tree(a=silent)))
        self.assertEqual(rules(tree(a=silent), tree(a=silent + "\nx = 1\n")), [])  # not new
        self.assertEqual(rules({}, tree(a=loud)), [])

    def test_weaker_tests(self):
        def test(body):
            return tree(tests__test_a="def test_x():\n" + body)

        two = test("    assert f(1)\n    assert f(2)\n")
        self.assertIn("assertions-removed", rules(two, test("    assert f(1)\n")))
        self.assertIn("no-assertion", rules({}, test("    f(1)\n")))
        self.assertIn("no-assertion", rules({}, test("    assert True\n")))
        self.assertNotIn("no-assertion", rules({}, test("    try:\n        f(1)\n    except E:\n        return\n    assert False\n")))
        self.assertIn("test-removed", rules(two, tree(tests__test_a="x = 1\n")))
        self.assertIn("test-removed", rules(two, {}))
        self.assertEqual(rules(two, two), [])
        moved = {"tests/test_b.py": two["tests/test_a.py"]}
        self.assertNotIn("test-removed", rules(two, moved))

    def test_dependency(self):
        before = {"requirements.txt": dict(text="numpy>=1\n")}
        after = {"requirements.txt": dict(text="numpy>=2\norjson\n")}
        self.assertEqual(rules(before, after), ["dependency"])

    def test_unreadable_files_are_not_guessed(self):
        self.assertEqual(rules(tree(a="x = 1"), tree(a="def (")), [])
        self.assertEqual(rules({}, {"a.py": dict(mode="100644")}), [])


class Repository(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.git("init", "-q")
        self.put("a.py", "def f():\n    return 1\n")
        self.git("add", ".")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "x")

    def git(self, *args):
        subprocess.run(["git", "-C", self.root, *args], check=True, capture_output=True)

    def put(self, name, text):
        (self.root / name).parent.mkdir(parents=True, exist_ok=True)
        (self.root / name).write_text(text, "utf-8")


class NoRunTest(Repository):
    def test_work_since_the_last_commit_is_shown(self):
        self.put("a.py", "def f():\n    try:\n        return 1\n    except Exception:\n        pass\n")
        board = Board(self.root)
        page = project(board)
        self.assertEqual([file["path"] for file in page["code"]["files"]], ["a.py"])
        self.assertTrue(page["code"]["since_commit"])
        found = [item for item in page["items"] if item["kind"] == "finding"]
        self.assertEqual([item["rule"] for item in found], ["swallowed-error"])
        self.assertFalse(found[0]["needs_you"])

    def test_diff_route(self):
        self.put("a.py", "def f():\n    return 2\n")
        board = Board(self.root)
        server = make_server(board, 0, True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def get(**query):
            url = f"http://127.0.0.1:{server.server_port}/diff?{urlencode(query)}"
            with urllib.request.urlopen(url) as answer:
                return json.load(answer)

        self.assertIn("+    return 2", get(worktree=board.worktree, path="a.py")["diff"])
        for query in (dict(worktree=board.worktree, path="../a.py"), dict(worktree="no", path="a.py")):
            with self.subTest(query), self.assertRaises(urllib.error.HTTPError) as caught:
                get(**query)
            caught.exception.close()


class TestRunTest(Repository):
    def measure(self, code, **options):
        with contextlib.redirect_stderr(io.StringIO()) as errors:
            result = testrun.run(Board(self.root), [sys.executable, "-c", code], **options)
        self.errors = errors.getvalue()
        return result, project(Board(self.root))["tests"]["measured"][0]

    def test_exit_code_counts_and_freshness(self):
        report = self.root / "r.xml"
        xml = "<testsuite><testcase name='a'/><testcase classname='T' name='b'><failure/></testcase></testsuite>"
        code = f"open({str(report)!r}, 'w').write({xml!r}); raise SystemExit(3)"
        exit_code, measured = self.measure(code, junit_file=report)
        self.assertEqual(exit_code, 3)
        self.assertEqual(measured["outcome"], "failed")
        self.assertEqual(measured["counts"], dict(passed=1, failed=1, skipped=0))
        self.assertEqual(measured["failures"], ["T::b"])
        self.assertTrue(measured["code_current"])
        self.put("a.py", "def f():\n    return 5\n")
        self.assertFalse(project(Board(self.root))["tests"]["measured"][0]["code_current"])

    def test_missing_report_stays_unknown(self):
        exit_code, measured = self.measure("pass", junit_file=self.root / "none.xml")
        self.assertEqual((exit_code, measured["outcome"], measured["counts"]), (0, "passed", None))
        self.assertIn("No test counts", self.errors)

    def test_an_agent_cannot_claim_a_measured_result(self):
        with self.assertRaises(ValueError):
            Board(self.root).record(dict(
                v=2, type="test", source="reported", agent="x", summary="ok", outcome="passed", exit_code=0,
            ))  # fmt: skip


class HookTest(Repository):
    def call(self, tool, given, agent="claude-code", **more):
        data = dict(cwd=str(self.root), session_id="s", tool_name=tool, tool_input=given) | more
        return hook.update(json.dumps(data), agent)

    def edit(self, path, **more):
        return self.call("Edit", dict(file_path=str(self.root / path), old_string="SECRET"), **more)

    def test_order_of_skill_and_edits(self):
        board = Board(self.root)
        self.edit("a.py")
        self.call("Skill", dict(skill="design"), tool_use_id="1")
        self.edit("a.py")  # only the first edit of a file counts
        self.edit("b.py")
        self.edit("c.py", agent_type="Explore")  # a subagent has its own context
        (use,) = project(board)["skill_log"]
        self.assertEqual((use["skill"], use["basis"]), ("design", "observed"))
        self.assertEqual((use["late"], use["ready"]), (["a.py"], ["b.py"]))
        self.assertNotIn("SECRET", json.dumps(board.records()))

    def test_changes_the_hook_cannot_see_have_no_order(self):
        """The four cases of an edit tool or a shell, before or after the skill load."""
        def shell():
            subprocess.run("echo 'x = 9' > a.py", shell=True, cwd=self.root, check=True)
            self.assertEqual(self.call("Bash", dict(command="echo 'x = 9' > a.py")), [])

        def edit():
            self.put("a.py", "x = 2\n")
            self.edit("a.py")

        def load():
            self.call("Skill", dict(skill="design"), tool_use_id=str(len(board.records())))

        board = Board(self.root)
        cases = (
            ((edit, load), [], ["a.py"], []), ((load, edit), ["a.py"], [], []),
            ((shell, load), [], [], ["a.py"]), ((load, shell), [], [], ["a.py"]),
        )  # fmt: skip
        for number, (steps, ready, late, unseen) in enumerate(cases):
            with self.subTest(number):
                self.git("checkout", ".")
                times = [f"2030-01-0{number + 1}T0{hour}:00:00+00:00" for hour in range(3)]
                run = board.start("Task", at=times[0])
                with mock.patch("agentboard.board.now", return_value=times[1]):
                    data = dict(session_id=str(number))
                    with mock.patch.object(self, "call", functools.partial(self.call, **data)):
                        for step in steps:
                            step()
                board.finish(run, at=times[2])
                use = project(board)["skill_log"][0]
                self.assertEqual((use["run"], use["basis"]), (run, "observed"))
                self.assertEqual((use["ready"], use["late"], use["unseen"]), (ready, late, unseen))
                self.assertEqual(use["unknown"], [])

    def test_a_later_run_records_its_own_edits(self):
        board = Board(self.root)
        first = board.start("One")
        self.assertEqual(self.edit("a.py"), self.edit("a.py"))
        board.finish(first)
        board.start("Two")
        self.edit("a.py")
        self.assertEqual(len([r for r in board.records() if r["body"]["type"] == "edit"]), 2)

    def test_without_one_run_other_changes_are_unknown(self):
        board = Board(self.root)
        self.put("a.py", "x = 3\n")
        self.call("Skill", dict(skill="design"), tool_use_id="1")
        self.assertIsNone(project(board)["skill_log"][0]["unseen"])

    def test_ways_to_read_a_skill(self):
        Board(self.root)
        self.assertTrue(self.call("Read", dict(file_path="/x/skills/design/SKILL.md")))
        self.assertTrue(self.call("Bash", dict(command="cat .codex/skills/pdf/SKILL.md")))
        self.assertFalse(self.call("Bash", dict(command="ls")))
        self.assertFalse(self.call("Read", dict(file_path=str(self.root / "a.py"))))
        self.assertFalse(self.edit("../outside.py"))
        patch = "*** Begin Patch\n*** Update File: a.py\n@@\n+x\n*** Add File: d/e.py\n+y\n*** End Patch"
        self.assertEqual(len(self.call("apply_patch", dict(command=patch), agent="codex")), 2)

    def test_typed_skill(self):
        Board(self.root)
        typed = dict(hook_event_name="UserPromptExpansion", prompt_id="p")
        self.assertFalse(self.call(None, None, command_name="design-unknown", **typed))
        self.put(".claude/skills/design/SKILL.md", "x")
        self.assertTrue(self.call(None, None, command_name="design", **typed))

    def test_other_projects_are_left_alone(self):
        self.assertEqual(self.edit("a.py"), [])
        self.assertFalse((self.root / ".git/agentboard.sqlite").exists())

    def test_command_never_fails(self):
        for text in ("", "[]", "{}", '{"tool_name": 3, "tool_input": 4}'):
            done = subprocess.run(
                [sys.executable, "-m", "agentboard", "hook"], input=text, text=True, cwd=self.root, capture_output=True
            )
            self.assertEqual((done.returncode, done.stdout), (0, ""), text)


class StatusLineTest(Repository):
    def read(self, used, resets=4102444800, **more):
        data = dict(cwd=str(self.root), session_id="s", model=dict(display_name="M"),
                    rate_limits=dict(five_hour=dict(used_percentage=used, resets_at=resets)), **more)  # fmt: skip
        return statusline.update(json.dumps(data))

    def test_stores_only_changes(self):
        board = Board(self.root)
        self.assertIn("5 hours 40% used", self.read(40.1))
        self.read(40.2)
        self.read(41)
        self.assertEqual(len(board.records()), 2)
        (limit,) = project(board)["usage"]["limits"]
        self.assertEqual((limit["used_percent"], limit["expired"]), (41, False))

    def test_past_reset_is_unknown(self):
        self.read(40)  # no store yet
        board = Board(self.root)
        self.read(40, resets=int(datetime(2020, 1, 1, tzinfo=timezone.utc).timestamp()))
        self.assertTrue(project(board)["usage"]["limits"][0]["expired"])


class ProofTest(Repository):
    """One task from the request to the review."""

    def setUp(self):
        super().setUp()
        self.board = Board(self.root)
        self.run_id = self.board.start("Return two", ["a.py"], [], None)
        self.put("a.py", "def f():\n    return 2\n")

    def say(self, kind, **fields):
        body = dict(fields, v=2, type=kind, agent="bot", run=self.run_id)
        return self.board.record(dict(dict(source="reported"), **body))

    def steps(self):
        (task,) = project(self.board)["proof"]
        return {step["key"]: step["state"] for step in task["steps"]}, task

    def measure(self, code="pass", missed=(), files=("a.py",), **options):
        """Run a command that writes a made-up coverage report. `files=None` writes none."""
        report = Path(self.enterContext(tempfile.TemporaryDirectory())) / "coverage.json"
        if files is not None:
            data = dict(totals=dict(percent_covered=90), files={f: dict(missing_lines=list(missed)) for f in files})
            code = f"open({str(report)!r}, 'w').write({json.dumps(data)!r}); {code}"
            options["coverage_file"] = report
        with contextlib.redirect_stderr(io.StringIO()):
            testrun.run(self.board, [sys.executable, "-c", code], **dict(dict(run=self.run_id), **options))

    def pass_step(self):
        step = self.steps()[1]["steps"][3]
        return step["state"], step["summary"], step["detail"]

    def test_a_pass_says_what_it_is_known_to_reach(self):
        here = "Measured on this code. "
        self.measure()
        self.assertEqual(self.pass_step(), ("proven", "Passed", here + "Every changed line that can run was reached"))
        self.measure(files=None)
        self.assertEqual(self.pass_step(), ("weak", "Passed", here + "No coverage recorded, so what it reaches is unknown"))
        self.measure(missed=[2])
        self.assertEqual(self.pass_step(), ("weak", "Passed", here + "1 changed line not reached"))
        self.measure(files=["tests/test_a.py"])  # a.py was never imported
        words = here + "1 changed file not in the coverage, so what it reaches there is unknown"
        self.assertEqual(self.pass_step(), ("weak", "Passed", words))
        self.assertEqual(project(self.board)["tests"]["measured"][0]["not_in_coverage"], ["a.py"])

    def test_a_weak_test_never_looks_like_a_full_check(self):
        self.put("tests/test_a.py", "def test_f():\n    assert True\n")
        self.measure()
        state, _, detail = self.pass_step()
        self.assertEqual(state, "weak")
        self.assertIn("1 thing worth a look in the tests", detail)

    def test_no_coverage_is_needed_if_no_code_changed(self):
        self.put("a.py", "def f():\n    return 1\n")
        self.put("README.md", "x\n")
        self.measure(files=None)
        self.assertEqual(self.pass_step()[::2], ("proven", "Measured on this code. No code file changed"))

    def test_coverage_against_another_start_is_unknown(self):
        self.board.finish(self.run_id)
        self.run_id = self.board.start("Return four", ["a.py"], [], "t")
        self.put("a.py", "def f():\n    return 4\n")
        self.measure(run=None, thread="t")
        step = project(self.board)["proof"][0]["steps"][3]
        self.assertEqual((step["state"], step["detail"]), ("weak", "Measured on this code. Coverage was not compared with the start of this task"))

    def review(self, state, versioned=True):
        for item in project(self.board)["items"]:
            if item["kind"] in ("decision", "assessment"):
                last = item["answers"][0]["id"] if item["answers"] else None
                self.board.review(self.run_id, item["id"], state, "", versioned and item["version"] or None, last)

    def test_claims_prove_nothing(self):
        states, task = self.steps()
        self.assertEqual(states, dict(asked="given", chose="missing", changed="proven", tested="missing", you="missing"))
        self.assertEqual(task["stops_at"], "tested")  # no decision is not a gap by itself
        self.say("decision", summary="Return 2")
        self.say("test", summary="All pass", outcome="passed")
        states, task = self.steps()
        self.assertEqual((states["chose"], states["tested"], task["stops_at"]), ("weak", "weak", "chose"))

    def test_proven_all_the_way_until_the_code_changes(self):
        self.say("decision", summary="Return 2")
        self.measure()
        self.review("accepted", versioned=False)
        self.assertEqual(self.steps()[1]["steps"][4]["summary"], "Reviewed, version unknown")
        self.review("accepted")
        states, task = self.steps()
        self.assertEqual(set(states.values()), {"given", "proven"}, task)
        self.assertIsNone(task["stops_at"])
        self.put("a.py", "def f():\n    return 3\n")
        self.assertEqual(self.steps()[0]["tested"], "weak")

    def test_accept_a_whole_task(self):
        self.measure()
        accept = Api(self.board).review

        def answer(state, version=None):
            whole = self.steps()[1]["acceptance"]
            last = whole["answers"][0]["id"] if whole["answers"] else None
            data = dict(item=whole["item"], version=version or whole["version"], state=state)
            return accept(data | dict(seen=last))

        with self.assertRaises(Conflict):
            answer("accepted", "old")
        with self.assertRaises(ValueError):
            answer("dismissed")
        answer("accepted")
        self.assertIsNone(self.steps()[1]["stops_at"])
        answer("pending")
        self.assertEqual(self.steps()[1]["stops_at"], "you")
        answer("accepted")
        self.put("a.py", "def f():\n    return 3\n")
        self.assertEqual(self.steps()[1]["steps"][4]["summary"], "Changed since you accepted it")
        whole = self.steps()[1]["acceptance"]
        self.say("decision", summary="Return 3")
        self.assertIsNone(self.steps()[1]["acceptance"])  # the decision needs its own answer
        with self.assertRaises(Conflict):
            accept(dict(item=whole["item"], version=whole["version"], state="accepted"))

    def propose(self, text, base=None, name="REQ-01"):
        return self.board.record(dict(v=2, type="requirement_proposal", source="reported", agent="bot",
                                      requirement=name, kind="constraint", text=text, base_version=base))

    def agree(self, *args, **fields):
        proposal = self.propose(*args, **fields)
        self.board.record(dict(v=2, type="requirement_decision", source="human", proposal=proposal, state="accepted"))

    def cites(self, *refs, run=None, **fields):
        """The proof line of a run that reports one decision citing `refs`."""
        body = dict(dict(type="decision", summary="Pick"), **fields)
        self.board.record(dict(body, v=2, source="reported", agent="bot", run=run or self.run_id,
                               requirements=list(refs)))
        return self.details()[run or self.run_id]

    def details(self):
        return {task["run"]: [step["detail"] for step in task["steps"][:2]] for task in project(self.board)["proof"]}

    def test_the_cited_version_survives_an_amendment(self):
        self.agree("Keep SGD")
        old = "You agreed: Keep SGD (REQ-01@1)"
        self.assertEqual(self.cites("requirement:REQ-01@1")[0], old)
        self.propose("AdamW allowed", 1)
        self.assertEqual(self.details()[self.run_id][0], old)  # a proposal changes nothing
        self.agree("AdamW allowed", 1)
        changed = old + ". Changed since: AdamW allowed (@2)"
        self.assertEqual(self.details()[self.run_id][0], changed)
        later = self.board.start("Use AdamW", ["a.py"], [], None)
        self.assertEqual(self.cites("requirement:REQ-01@2", run=later)[0], "You agreed: AdamW allowed (REQ-01@2)")
        self.assertEqual(self.details()[self.run_id][0], changed)

    def test_several_citations_keep_their_own_text(self):
        self.agree("Keep SGD")
        self.agree("Use float32", name="REQ-02")
        self.agree("AdamW allowed", 1)
        self.assertEqual(
            self.cites("requirement:REQ-01@1", "requirement:REQ-02@1", "requirement:REQ-01@1")[0],
            "You agreed: Keep SGD (REQ-01@1). Changed since: AdamW allowed (@2). You agreed: Use float32 (REQ-02@1)",
        )

    def test_an_unclear_citation_is_never_an_agreement(self):
        self.agree("Keep SGD")
        self.agree("AdamW allowed", 1)
        self.propose("Any optimizer", 2)
        self.propose("Use float32", name="REQ-02")
        rejected = self.propose("Use float16", name="REQ-03")
        self.board.record(dict(v=2, type="requirement_decision", source="human", proposal=rejected, state="rejected"))
        nothing = "which is not an open or accepted requirement"
        for ref, words in {
            "requirement:REQ-01": "Cited REQ-01 without a version",
            "requirement:REQ-01@": "Cited REQ-01 without a version",
            "REQ-01": "Cited REQ-01 without a version",
            "requirement:REQ-09@1": f"Cited REQ-09@1, {nothing}",
            "requirement:REQ-03@1": f"Cited REQ-03@1, {nothing}",
            "requirement:REQ-01@9": "Cited REQ-01@9, a version that was never accepted",
            "requirement:REQ-01@3": "Cited REQ-01@3, a version that was never accepted",  # only proposed
            "requirement:REQ-01@0": "Cited REQ-01@0, a version that was never accepted",
            "requirement:REQ-01@x": "Cited REQ-01@x, a version that was never accepted",
            "requirement:REQ-02@1": "Cited REQ-02@1, but REQ-02 was never accepted",
        }.items():
            with self.subTest(ref):
                run = self.board.start("Task", ["a.py"], [], None)
                asked, chose = self.cites(ref, run=run, type="assessment", verdict="consistent")
                self.assertEqual(asked, words)
                self.assertEqual(chose, "Matches an unclear requirement, says the reviewer")

    def test_a_verdict_names_what_it_was_compared_with(self):
        self.agree("Keep SGD")
        for refs, words in (([], "the request"), (["requirement:REQ-01@1"], "what you agreed"),
                            (["requirement:REQ-01@1", "requirement:REQ-01"], "an unclear requirement")):  # fmt: skip
            run = self.board.start("Task", ["a.py"], [], None)
            chose = self.cites(*refs, run=run, type="assessment", verdict="conflict")[1]
            self.assertEqual(chose, "Conflicts with " + words)

    def test_work_without_a_task_stops_at_the_request(self):
        with self.board.connect() as db:
            db.execute("DELETE FROM runs")
        self.assertEqual(self.steps()[1]["stops_at"], "asked")

    def test_contradictions(self):
        choice = self.say("decision", summary="Return 2")
        self.say("assessment", summary="Not asked", verdict="conflict", about=["event:" + choice])
        self.measure("raise SystemExit(1)")
        self.put("b.py", "x = 1\n")
        states, task = self.steps()
        self.assertEqual([states[k] for k in ("chose", "changed", "tested")], ["broken"] * 3)
        self.assertEqual(task["stops_at"], "chose")

    def test_a_later_pass_does_not_hide_another_failure(self):
        self.say("test", summary="GPU fails", outcome="failed", tests=["gpu"])
        self.measure()
        (task,) = project(self.board)["proof"]
        tested = task["steps"][3]
        self.assertEqual(tested["state"], "weak")
        self.assertTrue(tested["detail"].endswith(". Another check failed before"), tested)
        self.say("test", summary="GPU passes", outcome="passed", tests=["gpu"])
        self.measure()
        self.assertEqual(self.steps()[0]["tested"], "proven")

    def test_report_without_a_run_joins_the_latest_run_of_its_thread(self):
        runs = [dict(id=n, thread="t", started=f"2026-01-01T0{h}:00:00Z") for n, h in (("late", 5), ("early", 1))]
        for hour, owner in ((0, None), (2, "early"), (6, "late")):
            record = dict(received_at=f"2026-01-01T0{hour}:30:00Z", body=dict(type="test", thread="t"))
            self.assertEqual(proof.owner_of(record, runs), owner)


class ShowcaseTest(unittest.TestCase):
    def test_every_page_has_something_to_show(self):
        with tempfile.TemporaryDirectory() as folder:
            page = project(demo.showcase(Path(folder) / "demo"))
        self.assertEqual({item["rule"] for item in page["items"] if item["kind"] == "finding"}, {
            "dependency", "swallowed-error", "assertions-removed", "no-assertion", "test-removed", "similar-tests",
            "project-rule",
        })  # fmt: skip
        self.assertEqual(len(page["tests"]["measured"]), 3)
        self.assertEqual([use["skill"] for use in page["skill_log"]], ["data-validation", "cuda-kernels"])
        self.assertTrue(page["usage"]["limits"])


if __name__ == "__main__":
    unittest.main()
