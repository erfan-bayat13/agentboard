"""The user's project rules. Reports, sessions and test commands here are made up."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

from agentboard import demo, hook, testrun
from agentboard.board import Board
from agentboard.overview import project
from agentboard.rules import FILE, matches, parse
from agentboard.server import Api
from tests.test_c1 import Repository

SKILL = '[[rules]]\ntext = "Guide first"\nwhen = "src/**/*.cu"\nskill = "cuda-review"\n'
TESTS = '[[rules]]\ntext = "Test it"\nwhen = "src/**"\ntests = "tests/**"\n'


class PatternTest(unittest.TestCase):
    def test_patterns(self):
        for pattern, yes, no in (
            ("src/**/*.cu", ("src/a.cu", "src/x/y/a.cu"), ("a.cu", "src/a.py", "src/A.CU", "lib/src/a.cu")),
            ("src/**", ("src/a", "src/x/.b"), ("src", "srcs/a")),
            ("*.py", ("a.py",), ("x/a.py", "a.pyc")),
            ("**/*.py", ("a.py", "x/y/a.py"), ("a.js",)),
            ("**", ("a", "x/a"), ()),
            ("a/**/b/**/c", ("a/b/c", "a/x/b/y/z/c"), ("a/c", "a/b")),
            ("x[1].p?", ("x[1].py",), ("x1.py", "x[1].p")),
        ):
            for path in yes:
                self.assertTrue(matches(path, pattern), (path, pattern))
            for path in no:
                self.assertFalse(matches(path, pattern), (path, pattern))
        matches("a" * 200 + "/b" * 200, "*a" * 100 + "/**/b" * 100 + "/c")  # ends quickly

    def test_problems_are_one_sentence(self):
        for text, words in {
            "[[rules]": "not valid TOML",
            "x = 1": "“x” is not known",
            "rules = 3": "starts with [[rules]]",
            '[[rules]]\ntext = "a"\nwhen = "b"': "rule 1 needs either skill or tests",
            SKILL + 'tests = "t"': "rule 1 needs either",
            TESTS + "[[rules]]\ntext = 3": "rule 2 needs text",
            SKILL + 'model = "x"': "unknown field “model”",
            SKILL.replace('"src/', '"/src/'): "Start at the repository root",
            SKILL * 51: "at most 50",
        }.items():
            rules, problem = parse(dict(text=text))
            self.assertEqual(rules, [])
            self.assertIn(words, problem)
        self.assertEqual(parse(None), ([], None))
        self.assertEqual(parse(dict(text="")), ([], None))
        self.assertIn("cannot be read", parse(dict(hash="x"))[1])


class RunRules(Repository):
    def setUp(self):
        super().setUp()
        self.put(FILE, SKILL + TESTS)
        self.board = Board(self.root)

    def start(self, **options):
        return self.board.start("Task", [], [], options.get("thread"))

    def call(self, tool, given, **more):
        data = dict(cwd=str(self.root), session_id="s", tool_name=tool, tool_input=given, tool_use_id="1", **more)
        hook.update(json.dumps(data), "claude-code")

    def edit(self, path, text="x\n", **more):
        self.call("Edit", dict(file_path=str(self.root / path)), **more)
        self.put(path, text)

    def load(self, name="cuda-review", **more):
        self.call("Skill", dict(skill=name), **more)

    def result(self, index=0):
        page = project(self.board)
        (found,) = page["rules"]["rules"][index]["runs"]
        return found, page


class SkillRuleTest(RunRules):
    def test_followed_as_seen_by_the_hook(self):
        self.start()
        self.load("team:cuda-review")
        self.edit("src/a.cu")
        found, _ = self.result()
        self.assertEqual((found["result"], found["basis"], found["ref"]), ("followed", "observed", "skills"))
        self.assertEqual(len(found["sources"]), 2)

    def test_possible_mismatch_is_also_a_finding(self):
        run = self.start()
        self.edit("src/a.cu")
        self.load()
        self.edit("src/b.cu")
        found, page = self.result()
        self.assertEqual((found["result"], found["basis"]), ("mismatch", "observed"))
        self.assertIn("src/a.cu", found["detail"])
        item = next(i for i in page["items"] if "item:" + i["id"] == found["ref"])
        self.assertEqual((item["rule"], item["needs_you"], item["run"]["value"]), ("project-rule", False, run))
        Api(self.board).review(dict(item=item["id"], version=item["version"], state="dismissed", seen=None))
        item = next(i for i in self.result()[1]["items"] if i["id"] == item["id"])
        self.assertEqual((item["review"]["state"], item["review"]["freshness"]), ("dismissed", "current"))

    def test_missing_reports_are_never_a_mismatch(self):
        self.start()
        self.edit("src/a.cu")  # the hook works, but saw no load
        self.assertEqual(self.result()[0]["result"], "unknown")
        self.put("src/b.cu", "x\n")  # and nothing saw this edit
        self.load("another")
        found, page = self.result()
        self.assertEqual((found["result"], found["basis"]), ("unknown", "unknown"))
        self.assertFalse([i for i in page["items"] if i.get("rule") == "project-rule"])

    def test_another_agent_does_not_vouch_for_this_one(self):
        self.start()
        self.load()
        self.edit("src/a.cu")
        self.edit("src/a.cu", agent_type="Explore")
        self.assertEqual(self.result()[0]["result"], "unknown")

    def test_reports_are_inferred(self):
        for late, wanted in ((False, "followed"), (True, "mismatch")):
            run = self.start()
            path = f"src/{late}.cu"

            def say(kind, at, **fields):
                self.board.record(dict(fields, v=2, type=kind, source="reported", agent="a", run=run, files=[path]), None, at)

            if late:
                self.put(path, "x\n")
                say("progress", "2030-01-01T10:00:00Z", summary="s")
            say("skill", "2030-01-01T12:00:00Z", skill="cuda-review", occurred_at="2030-01-01T11:00:00Z")
            self.put(path, "x\n")
            self.board.finish(run)
            found = project(self.board)["rules"]["rules"][0]["runs"][0]
            self.assertEqual((found["run"], found["result"], found["basis"]), (run, wanted, "inferred"))

    def test_rules_that_do_not_apply_are_not_shown(self):
        self.start()
        self.put("docs/a.md", "x\n")
        self.assertEqual([rule["runs"] for rule in project(self.board)["rules"]["rules"]], [[], []])


class TestsRuleTest(RunRules):
    def measure(self, run, code="pass", **options):
        testrun.run(self.board, [sys.executable, "-c", code], run=run, **options)

    def test_changed_measured_and_unknown(self):
        run = self.start()
        self.put("src/a.py", "x = 1\n")
        found, _ = self.result(1)
        self.assertEqual((found["result"], found["detail"]), ("unknown", "No matching file changed, and no test run was measured"))
        self.board.record(dict(v=2, type="test", source="reported", agent="a", run=run, outcome="passed", summary="ok"))
        self.assertIn("only claimed", self.result(1)[0]["detail"])
        self.measure(run)
        found, _ = self.result(1)
        self.assertEqual((found["result"], found["ref"]), ("followed", "tests"))
        self.assertIn("Which test files it ran is not recorded", found["detail"])
        self.put("src/a.py", "x = 2\n")
        found, _ = self.result(1)
        self.assertEqual(found["result"], "unknown")
        self.assertIn("before the last change", found["detail"])
        self.put("tests/test_a.py", "def test_a():\n    assert f()\n")
        self.assertEqual(self.result(1)[0]["result"], "followed")

    def test_contradictions(self):
        self.put("tests/test_a.py", "def test_a():\n    assert f()\n")
        run = self.start()
        self.put("src/a.py", "x = 1\n")
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / "r.xml"
            self.measure(run, f"open({str(report)!r}, 'w').write('<testsuite/>')", junit_file=report)
        self.assertIn("ran no test", self.result(1)[0]["detail"])
        self.assertEqual(self.result(1)[0]["result"], "mismatch")
        (self.root / "tests/test_a.py").unlink()
        found, page = self.result(1)
        self.assertEqual(found["result"], "mismatch")
        self.assertIn("deleted tests/test_a.py", found["detail"])
        self.assertTrue(next(i for i in page["items"] if i.get("rule") == "project-rule")["about_tests"])


class FileTest(RunRules):
    def test_an_invalid_file_never_breaks_the_page(self):
        self.start()
        self.put("src/a.py", "x = 1\n")
        self.put(FILE, "[[rules]\n")
        rules = project(self.board)["rules"]
        self.assertTrue(rules["problem"].startswith(".agentboard.toml is not used, because it is not valid TOML"))
        self.assertEqual(rules["rules"], [])
        (self.root / FILE).write_bytes(b"\xff\xfe\0")
        self.assertIn("cannot be read", project(self.board)["rules"]["problem"])

    def test_a_run_that_changed_the_rules_is_named(self):
        self.assertEqual(project(self.board)["rules"]["changed_by"], [])
        run = self.start()
        self.put(FILE, SKILL)
        self.assertEqual(project(self.board)["rules"]["changed_by"], [run])
        (self.root / FILE).unlink()
        rules = project(self.board)["rules"]
        self.assertEqual((rules["changed_by"], rules["problem"], rules["rules"]), ([run], None, []))


class DemoTest(unittest.TestCase):
    def test_all_three_results(self):
        with tempfile.TemporaryDirectory() as folder:
            page = project(demo.showcase(Path(folder) / "demo"))
        self.assertEqual(
            {entry["result"] for rule in page["rules"]["rules"] for entry in rule["runs"]},
            {"followed", "mismatch", "unknown"},
        )
        self.assertEqual(page["rules"]["changed_by"], [])
