"""The overview panel, run in Node on the contract example and edge cases."""

import json
import re
import shutil
import subprocess
import unittest
from html import unescape
from pathlib import Path
from urllib.parse import quote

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


def draw(project, run=None):
    """The panel's HTML. `run` is the answer of actions.run, or None if it fails."""
    shared = quote((DASHBOARD / "shared.js").read_text())
    panel = (DASHBOARD / "overview/overview.js").read_text()
    panel = panel.replace("'/shared.js'", f'"data:text/javascript,{shared}"')
    script = f"""{panel}
const box = {{isConnected: true, innerHTML: ''}}, root = {{innerHTML: '', querySelector: () => box}};
const run = {json.dumps(run)};
await render(root, {json.dumps(project)}, {{run: async () => run ?? Promise.reject(Error('No answer'))}});
console.log(JSON.stringify(root.innerHTML + box.innerHTML));"""
    result = subprocess.run(
        [NODE, "--input-type=module"], input=script, capture_output=True, text=True
    )
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


def words(html):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def section(html, title):
    return re.search(rf"<h2>{title}.*?(?=<h2>|$)", html, re.S)[0]


@unittest.skipUnless(NODE, "Node is not installed")
class Overview(unittest.TestCase):
    def test_contract_example(self):
        html = draw(example())
        streams = words(section(html, "Workstreams"))
        self.assertRegex(streams, r"Benchmarking Blocked inferred .*1 of 2 milestones done")
        self.assertIn("Waits on Write the FFT kernel : Kernel is wrong for odd sizes", streams)
        self.assertRegex(streams, r"Training Waiting on you inferred .*No milestones reported")
        needs = section(html, "Needs you")
        self.assertIn("Needs you (2)", needs)
        self.assertEqual(
            re.findall(r'data-open="(.*?)"', needs), ["thread:cuda-fft", "item:e17"]
        )
        self.assertIn("You accepted REQ-01: Keep SGD", words(needs))
        changes = words(section(html, "Since last visit"))
        self.assertIn("11 updates, 2 changed files", changes)
        self.assertIn("12-hour training run: Loss 0.31", changes)
        self.assertIn("6 earlier updates", changes)
        self.assertIn("code version unknown", words(section(html, "Briefings")))

    def test_attention_is_merged_without_repeats(self):
        project = example()
        decision = next(item for item in project["items"] if item["id"] == "e09")
        decision.update(needs_you=True, review=dict(UNREVIEWED, state="accepted", freshness="stale"))
        project["targets"] = [target("main"), target("fft"), target("old") | {"needs_you": False}]
        project["requirements"][0]["proposals"] = [
            dict(id="e30", kind="constraint", text="Allow AdamW", base_version=1, agent="lead",
                 at="2026-12-31T08:30:00Z", outdated=False, basis="reported", sources=[])
        ]  # fmt: skip
        needs = section(draw(project), "Needs you")
        self.assertEqual(
            re.findall(r'data-open="(.*?)"', needs),
            ["thread:cuda-fft", "item:e17", "target:loop", "requirement:REQ-01"],
        )
        self.assertIn("changed since your review (accepted)", needs)
        self.assertIn("Worktrees: main, fft", needs)

    def test_overdue_experiment_and_lost_worktree_without_a_coordinator(self):
        project = example()
        project["coordinator"] = None
        project["experiments"][0].update(state="running", ended_at=None, result=None, overdue=True)
        project["changes"]["files"] = [
            dict(worktree="fft", path=None, status=None, basis="unknown")
        ]
        html = draw(project)
        self.assertIn("Overdue", section(html, "Briefings"))
        self.assertNotIn("Coordinator", html)
        self.assertIn("0 changed files, 1 worktree not compared", html)
        self.assertIn("Worktree fft could not be compared", html)

    def test_solo_and_first_visit(self):
        project = example()
        for name in ("workstreams", "milestones", "threads", "experiments", "items", "requirements"):
            project[name] = []
        project.update(coordinator=None, visit=None, events={})
        project["changes"] = dict(since=None, events=[], files=[])
        project["runs"] = [
            dict(id="r1", task="Speed up", started=None, finished=None, thread=None, worktree="main")
        ]
        file = dict(path="a.py", status="modified", added=1, removed=6, tags=["outside scope"], functions=None)
        text = words(draw(project, dict(files=[file], finished=None, unavailable=None)))
        self.assertTrue(text.startswith("Current work Speed up started Unknown"), text)
        self.assertIn("a.py modified · +1 −6 · outside scope", text)
        self.assertIn("Nothing needs your decision. No agent has reported anything.", text)
        self.assertIn("First visit.", text)
        for hidden in ("Workstreams", "Briefings"):
            self.assertNotIn(hidden, text)
        self.assertIn("Changed files unknown. No answer", words(draw(project)))
        project["runs"] = []
        self.assertTrue(words(draw(project)).startswith("Needs you (0)"))

    def test_project_text_is_escaped(self):
        def poison(value, key=None):
            if isinstance(value, dict):
                return {k: poison(v, k) for k, v in value.items()}
            if isinstance(value, list):
                return [poison(v) for v in value]
            text = ("title", "summary", "reason", "question", "next_action", "result", "agent",
                    "path", "text", "status", "name", "task", "worktree")  # fmt: skip
            return value + "<img src=x>\"'" if key in text and value else value

        project = example()
        project["targets"] = [target("main"), target("fft")]
        project["threads"][1]["next_action"] = "Next"
        project = poison(project)
        file = poison(dict(path="a", status="b", added=1, removed=0, tags=[], functions=["<img>"]))
        solo = dict(project, workstreams=[], milestones=[])
        for html in (draw(project), draw(solo, dict(files=[file], finished=None, unavailable=None))):
            self.assertNotIn("<img", html)
            self.assertIn("&lt;img src=x&gt;&quot;&#39;", html)


if __name__ == "__main__":
    unittest.main()
