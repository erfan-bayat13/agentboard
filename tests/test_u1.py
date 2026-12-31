"""Static checks of the dashboard assets, and shared.js run in Node on the contract example."""

import json
import re
import shutil
import subprocess
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DASHBOARD = ROOT / "src/agentboard/dashboard"
SCRIPTS = sorted(DASHBOARD.rglob("*.js"))
NODE = shutil.which("node")
ROUTES = {"/": "index.html", "/run": "run.html"}


class Page(HTMLParser):
    def __init__(self, name):
        super().__init__()
        self.tags = []
        self.feed((DASHBOARD / name).read_text())

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class Assets(unittest.TestCase):
    def test_pages_use_only_existing_local_assets(self):
        for name in ROUTES.values():
            for tag, attrs in Page(name).tags:
                with self.subTest(page=name, tag=tag, attrs=attrs):
                    self.assertNotIn("style", attrs)
                    self.assertFalse([a for a in attrs if a.startswith("on")])
                    self.assertNotEqual(tag, "style")
                    if tag == "script":
                        self.assertIn("src", attrs)
                    link = attrs.get("src") or attrs.get("href")
                    if link:
                        self.assertRegex(link, r"^/(?!/)")
                        page = link.split("#")[0]
                        path = ROUTES.get(page, page[1:])
                        self.assertTrue((DASHBOARD / path).is_file(), path)

    def test_ids_used_by_the_shell_exist(self):
        for page, script in (("index.html", "board.js"), ("run.html", "run.js")):
            ids = {attrs["id"] for _, attrs in Page(page).tags if "id" in attrs}
            used = re.findall(r"\$\('#([\w-]+)'\)", (DASHBOARD / script).read_text())
            self.assertTrue(used)
            self.assertLessEqual(set(used), ids)

    def test_scripts_and_styles_follow_the_content_policy(self):
        for path in [*SCRIPTS, *DASHBOARD.rglob("*.css")]:
            source = path.read_text()
            with self.subTest(path=path.name):
                self.assertNotRegex(source, r"https?://|@import|url\((?!/)")
                self.assertNotRegex(source, r"\sstyle=|\son\w+=[\"']|\beval\(|new Function")
                self.assertNotIn("on track", source.lower())
                for name in re.findall(r"(?:from|import) '/([\w/.-]+)'", source):
                    self.assertTrue((DASHBOARD / name).is_file(), name)

    @unittest.skipUnless(NODE, "Node is not installed")
    def test_scripts_parse(self):
        for path in SCRIPTS:
            kind = "commonjs" if path.name == "run.js" else "module"
            result = subprocess.run(
                [NODE, "--input-type=" + kind, "--check"],
                input=path.read_text(),
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, f"{path.name}: {result.stderr}")

    @unittest.skipUnless(NODE, "Node is not installed")
    def test_shared_helpers(self):
        contract = (ROOT / "docs/dev/contract.md").read_text()
        example = contract.split("### Project response")[1].split("```json")[1]
        project = json.loads(example.split("```")[0])
        checks = """
const {events} = project, line = id => text(events[id], project);
const old = when('2020-01-02T03:04:05Z'), now = new Date();
console.log(JSON.stringify({
  escape: escape(`<b title="x">&'s</b>`), none: escape(null),
  basis: ['observed', 'reported', 'inferred', 'human', null, 'constructor'].map(basis),
  lines: ['e04', 'e12', 'e15', 'e16'].map(line),
  bare: text({type: 'progress'}, project), missing: text(undefined, project),
  old, today: when(now.toISOString(), true), unknown: when(null)}));
"""
        source = (DASHBOARD / "shared.js").read_text()
        source += f"\nconst project = {json.dumps(project)};\n{checks}"
        result = subprocess.run(
            [NODE, "--input-type=module"], input=source, capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        got = json.loads(result.stdout)
        self.assertEqual(
            got["escape"], "&lt;b title=&quot;x&quot;&gt;&amp;&#39;s&lt;/b&gt;"
        )
        self.assertEqual(got["none"], "")
        self.assertEqual(
            got["basis"],
            ["observed", "reported", "inferred", "your decision", "unknown", "unknown"],
        )
        self.assertEqual(
            got["lines"],
            [
                "Keep SGD: accepted",
                "Run finished: Fix training instability while keeping SGD",
                "GPU latency measured: blocked",
                "Loss 0.31",
            ],
        )
        self.assertEqual(got["bare"], "Progress recorded without a summary")
        self.assertEqual(got["missing"], "Unknown event")
        self.assertIn("2020", got["old"])
        self.assertIn('tabindex="0"', got["old"])
        self.assertRegex(got["today"], r"^\d\d:\d\d$")
        self.assertEqual(got["unknown"], "Unknown")


if __name__ == "__main__":
    unittest.main()
