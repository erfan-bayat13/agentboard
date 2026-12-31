"""The board and the other pages, run in Node on the contract example and edge cases."""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from html import unescape
from pathlib import Path
from urllib.parse import quote

from agentboard.demo import showcase
from agentboard.overview import project as build

ROOT = Path(__file__).resolve().parent.parent
DASHBOARD = ROOT / "src/agentboard/dashboard"
NODE = shutil.which("node")
UNKNOWN = {"value": None, "basis": "unknown", "sources": []}
UNREVIEWED = {"state": "pending", "freshness": "none", "note": None}


def example():
    contract = (ROOT / "docs/dev/contract.md").read_text()
    text = contract.split("### Project response")[1].split("```json")[1]
    return json.loads(text.split("```")[0])


def target(worktree, **fields):
    return dict(
        id="loop", worktree=worktree, path="train.py", status="ok", needs_you=True,
        selector={"kind": "function", "name": "train"}, review=UNREVIEWED, basis="observed",
        **fields,
    )  # fmt: skip


def module(name, links):
    """A dashboard module as a data URL, with its imports replaced by theirs."""
    source = (DASHBOARD / name).read_text()
    for path, url in links.items():
        source = source.replace(f"'{path}'", f'"{url}"')
    return "data:text/javascript," + quote(source)


SHARED = module("shared.js", {})
TIMELINE = module("overview/timeline.js", {"/shared.js": SHARED})
LINKS = {"/shared.js": SHARED, "/overview/timeline.js": TIMELINE}
OVERVIEW = module("overview/overview.js", LINKS)
CHARTS = module("pages/charts.js", LINKS)
FINDINGS = module("pages/findings.js", LINKS)
LINKS |= {
    "/overview/overview.js": OVERVIEW, "/pages/charts.js": CHARTS, "/pages/findings.js": FINDINGS,
}  # fmt: skip
LINKS["/pages/watch.js"] = module("pages/watch.js", LINKS)
LINKS["/pages/impact.js"] = module("pages/impact.js", LINKS)
PAGES = ("decisions", "code", "tests", "skills", "usage")
MODULES = [OVERVIEW, *(module(f"pages/{name}.js", LINKS) for name in PAGES)]


def draw(project, run=None):
    """The HTML of every page. `run` is the answer of actions.run and code, or None if they fail."""
    script = f"""const pages = await Promise.all({json.dumps(MODULES)}.map(url => import(url)));
const project = {json.dumps(project)}, run = {json.dumps(run)}, answer = async () => run ?? Promise.reject(Error('No answer'));
let html = '';
for (const {{render}} of pages) {{
  const parts = {{}}, part = name => parts[name] ??= {{isConnected: true, innerHTML: '', clientWidth: 1200, querySelector: () => null}};
  const root = {{innerHTML: '', querySelector: part, addEventListener() {{}}}};
  await render(root, project, {{run: answer, code: answer}});
  html += root.innerHTML + Object.values(parts).map(part => part.innerHTML).join('');
}}
console.log(JSON.stringify(html));"""
    result = subprocess.run(
        [NODE, "--input-type=module"], input=script, capture_output=True, text=True
    )
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


def words(html):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def decisions(html):
    return re.findall(r'class="primary" data-open="(.*?)"', html)


@unittest.skipUnless(NODE, "Node is not installed")
class Overview(unittest.TestCase):
    def test_contract_example(self):
        html = draw(example())
        text = words(html)
        self.assertIn("Benchmarking is blocked. Two decisions need you.", text)
        self.assertIn("11 updates", text)
        self.assertEqual(decisions(html), ["thread:cuda-fft", "item:e17"])
        # Both decisions are pinned to the moment they were reported.
        self.assertEqual(html.count('class="mark pin '), 2)
        self.assertIn("You agreed on (REQ-01) Keep SGD", text)
        self.assertIn('data-blocked="bench-gpu"', html)
        self.assertIn("Implementation 8,160", text)

    def test_what_you_agreed(self):
        project = example()
        [entry] = project["requirements"]
        accepted = dict(entry["accepted"], version=2, text="<i>AdamW</i> allowed")
        entry.update(accepted=accepted, history=[*entry["history"], accepted])
        html = draw(project)
        for part in ("1 earlier version", "Version 1, accepted", "Version 2, accepted", "Add a requirement",
                     "REQ-01@1 “Keep SGD” Changed since: “<i>AdamW</i> allowed” (@2)"):  # fmt: skip
            self.assertIn(part, words(html))
        self.assertNotIn("<i>AdamW", html)
        for item in project["items"]:
            item["requirements"] = item["requirements"] and ["requirement:REQ-01"]
        text = words(draw(project))
        self.assertIn("Cited REQ-01 without a version.", text)
        self.assertIn("Conflicts with an unclear requirement", text)
        self.assertNotIn("Conflicts with what you agreed", text.split("How far each task")[0])
        self.assertNotIn("You agreed on", text)
        project.update(requirements=[], items=[])
        self.assertIn("Write down what must stay true", words(draw(project)))

    def test_checks_name_their_basis(self):
        project = example()
        step = project["proof"][0]["steps"][4]
        step.update(state="proven", summary="Accepted", basis="human")
        text = words(draw(project))
        for part in ("How far each task is checked", "does not mean that the code is right", "Accepted No decision to review Decided by you"):
            self.assertIn(part, text)
        self.assertIn("+40 −0 Measured", text)
        self.assertNotRegex(text.lower(), r"\bpro(ven|of)\b")

    def test_project_rules(self):
        project = example()
        self.assertNotIn("Your project rules", words(draw(project)))
        run = dict(run="a1b2c3d4e5f6", detail="<i>x</i>", basis="observed", files=["a"], sources=[])
        project["rules"].update(changed_by=["0f1e2d3c4b5a"], rules=[dict(
            text="<i>Guide</i>", when="src/**", skill="cuda", tests=None, runs=[
                dict(run, result="mismatch", ref="item:finding/1"), dict(run, result="followed", ref="skills"),
                dict(run, result="unknown", basis="unknown", ref="run:a1b2c3d4e5f6"), dict(run, result="mismatch", ref="skills")])])
        html = draw(project)
        text = words(html)
        for part in ("Possible mismatch in Fix training", "Followed in", "Not enough evidence in", "1 earlier run, 1 with a possible mismatch",
                     ".agentboard.toml changed during Write the FFT kernel", "<i>x</i> (observed)."):  # fmt: skip
            self.assertIn(part, text)
        self.assertIn('data-open="item:finding/1"', html)
        self.assertNotIn("<i>Guide", html)
        project["rules"].update(problem="It is <b>broken</b>", rules=[], changed_by=[])
        self.assertIn("It is &lt;b&gt;broken&lt;/b&gt;.", draw(project))

    def test_code_joins_the_report_about_it(self):
        project = example()
        report = next(item for item in project["items"] if item["id"] == "e17")
        report["files"] = [dict(path="train.py", worktree="main", hash="h", evidence="unchanged")]
        project["targets"] = [target("main")]
        html = draw(project)
        self.assertEqual(decisions(html), ["thread:cuda-fft", "item:e17"])
        self.assertIn("This also changed train() in train.py , which you marked", words(html))
        # Other worktrees are not covered by that report. Old reviews and proposals need the user too.
        project["targets"].append(target("fft"))
        project["requirements"][0]["proposals"] = [
            dict(id="e30", kind="constraint", text="Allow AdamW", base_version=1, agent="lead",
                 at="2026-12-31T08:30:00Z", outdated=False, basis="reported", sources=[])
        ]  # fmt: skip
        report["review"] = dict(UNREVIEWED, state="accepted", freshness="stale")
        html = draw(project)
        self.assertEqual(
            decisions(html), ["thread:cuda-fft", "item:e17", "target:loop", "requirement:REQ-01"]
        )
        self.assertIn("Changed since you marked it “accepted”.", html)
        self.assertIn("Changed in main and fft.", html)

    def test_overdue_experiment_and_lost_worktree_without_a_coordinator(self):
        project = example()
        project["coordinator"] = None
        project["experiments"][0].update(state="running", ended_at=None, result=None, overdue=True)
        project["changes"]["files"] = [
            dict(worktree="fft", path=None, status=None, basis="unknown")
        ]
        html = draw(project)
        self.assertIn("overdue", html)
        self.assertIn("0 files changed", html)
        self.assertIn("Worktree fft could not be compared", html)

    def test_solo_and_first_visit(self):
        project = example()
        for name in ("workstreams", "milestones", "threads", "experiments", "items", "requirements", "targets", "skills"):
            project[name] = []
        project.update(coordinator=None, visit=None, events={})
        project["changes"] = dict(since=None, events=[], files=[])
        project["tests"].update(reports=[], changed_files=[])
        project["tokens"] = dict(total=UNKNOWN, by_agent=[], by_thread=[], by_phase=[])
        project["usage"].update(by_model=[], reports=[])
        project["skill_log"] = []
        project["code"]["files"] = [dict(path="a.py", status="modified", added=1, removed=6, tags=[],
                                         functions=None, worktree="main", run="r1")]  # fmt: skip
        project["runs"] = [
            dict(id="r1", task="Speed up", started="2026-12-31T08:00:00Z", finished=None, thread=None, worktree="main")
        ]
        file = dict(path="a.py", status="modified", added=1, removed=6, tags=[], functions=None)
        text = words(draw(project, dict(files=[file], finished=None, unavailable=None)))
        self.assertTrue(text.startswith("Speed up Nothing is blocked or waiting for you."), text)
        self.assertIn("This is your first visit.", text)
        self.assertIn("a.py +1 −6", text)
        # Data nobody reported is unknown, never a zero.
        for unknown in ("No agent has reported tokens.", "The cost is unknown.", "Not measured yet",
                        "No skill use is known yet."):  # fmt: skip
            self.assertIn(unknown, text)
        for hidden in ("0 tokens", "$0", "milestone"):
            self.assertNotIn(hidden, text)

    def test_zero_tokens_are_not_unknown(self):
        project = example()
        project["tokens"] = dict(total=dict(UNKNOWN, value=0, basis="reported"), by_thread=[],
                                 by_agent=[dict(key="bot", value=0)], by_phase=[dict(key=None, value=0)])  # fmt: skip
        text = words(draw(project))
        self.assertIn("0 tokens reported", text)
        self.assertIn("bot 0", text)

    def test_skill_order_says_no_more_than_was_seen(self):
        def page(**use):
            project = example()
            project["skill_log"][0].update(dict(basis="observed", ready=[], late=[], unseen=[]) | use)
            return words(draw(project))

        text = page(unseen=["a.py", "b.py", "c.py"])
        self.assertIn("3 files changed in ways the hook could not see, so the order is unknown: a.py , b.py , c.py", text)
        self.assertIn("Order unknown", text)
        for claim in ("Loaded before", "Loaded after", "Too late", "In time"):
            self.assertNotIn(claim, text)
        mixed = page(ready=["b.py"], unseen=["c.py"])
        self.assertIn("Loaded before the edits that were seen, the rest is unknown", mixed)
        self.assertIn("In time for the first seen edit of b.py", mixed)
        self.assertIn("Whether other files changed is unknown", page(unseen=None))
        # An agent's report is not a load the hook saw.
        reported = page(basis="reported", ready=["a.py"], unseen=None)
        self.assertIn("Reported before the file changed", reported)
        self.assertNotIn("Load seen", reported)

    def test_watched_code_and_its_state(self):
        project = example()
        same = {"needs_you": False, "places": None, "version": "v", "start": 1, "end": 2}
        lines = {"kind": "lines", "start": 1, "end": 2}
        states = (
            ({}, "Unchanged since you selected it."),
            (dict(needs_you=True), "Changed since you selected it."),
            (dict(needs_you=True, review=dict(UNREVIEWED, state="accepted", freshness="stale")), "Changed since your review."),
            (dict(status="moved", start=8, end=9), "Moved to lines 8–9. The text is the same."),
            (dict(status="unavailable", places=2, needs_you=True), "Ambiguous. The text you selected is now in 2 places"),
            (dict(status="missing", version="missing", needs_you=True), "Gone. The file no longer exists."),
            (dict(status="unavailable", needs_you=True), "Unknown. The code cannot be read"),
        )  # fmt: skip
        for fields, expected in states:
            with self.subTest(expected):
                project["targets"] = [target("main") | same | dict(selector=lines) | fields]
                html = draw(project)
                self.assertIn(expected, words(html))
                again = fields.get("places") or fields.get("status") in ("moved", "missing") or fields.get("needs_you") and "status" not in fields
                self.assertEqual("data-again=" in html, bool(again))
                self.assertIn('data-stop="loop"', html)

    def test_project_text_is_escaped(self):
        def poison(value, key=None):
            if isinstance(value, dict):
                return {k: poison(v, k) for k, v in value.items()}
            if isinstance(value, list):
                named = key in ("failures", "alternatives", "available_skills", "ready", "late", "unknown", "unseen")
                return [poison(v, "text" if named else None) for v in value]
            text = ("title", "summary", "reason", "question", "next_action", "result", "agent",
                    "path", "text", "status", "name", "task", "worktree", "skill", "model",
                    "command", "label")  # fmt: skip
            return value + "<img src=x>\"'" if key in text and value else value

        project = example()
        project["targets"] = [target("main"), target("fft")]
        project["threads"][1]["next_action"] = "Next"
        project = poison(project)
        file = poison(dict(path="a", status="b", added=1, removed=0, tags=[], functions=["<img>"]))
        solo = dict(project, workstreams=[], milestones=[], threads=[], visit=None)
        with tempfile.TemporaryDirectory() as folder:
            full = poison(json.loads(json.dumps(build(showcase(Path(folder) / "demo")))))
        for html in (draw(project), draw(full), draw(solo, dict(files=[file], finished=None, unavailable=None, diff="a\nb\n+<img>"))):
            self.assertNotIn("<img", html)
            self.assertIn("&lt;img src=x&gt;&quot;&#39;", html)


if __name__ == "__main__":
    unittest.main()
