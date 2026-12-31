"""`agentboard setup`: what it adds, what it leaves alone, and undo."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agentboard import connect

GUIDE = "Use `agentboard test` and `agentboard hook`."


class SetupTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.home = Path(folder.name, "project"), Path(folder.name, "home")
        self.root.mkdir()
        (self.home / ".claude").mkdir(parents=True)

    def put(self, name, text):
        (self.root / name).parent.mkdir(exist_ok=True)
        (self.root / name).write_bytes(text.encode())

    def files(self):
        return {str(p.relative_to(self.root)): p.read_bytes().decode() for p in self.root.rglob("*") if p.is_file()}

    def apply(self, **options):
        changes, notes = connect.plan(self.root, GUIDE, home=self.home, **options)
        connect.write(self.root, changes)
        return changes, notes

    def test_new_project_and_back(self):
        self.apply()
        files = self.files()
        self.assertEqual(set(files), {"AGENTS.md", "CLAUDE.md", ".claude/settings.json"})
        self.assertIn("@AGENTS.md", files["CLAUDE.md"])
        settings = json.loads(files[".claude/settings.json"])
        self.assertEqual(set(settings["hooks"]), {"PostToolUse", "UserPromptExpansion"})
        self.assertEqual(settings["statusLine"]["command"], "agentboard statusline")
        self.assertEqual(self.apply()[0], [])  # a second time changes nothing
        self.apply(undo=True)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_existing_content_survives(self):
        hooks = {"PostToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "mine"}]}], "Stop": []}
        before = {
            "AGENTS.md": "# Rules\n\nBe kind.\n",
            "CLAUDE.md": "@AGENTS.md\n",
            ".claude/settings.json": json.dumps({"model": "é", "hooks": hooks, "statusLine": {"command": "own"}}, indent=2, ensure_ascii=False) + "\n",
        }
        for name, text in before.items():
            self.put(name, text)
        _, notes = self.apply()
        after = self.files()
        self.assertTrue(after["AGENTS.md"].startswith(before["AGENTS.md"]))
        self.assertEqual(after["CLAUDE.md"], before["CLAUDE.md"])
        settings = json.loads(after[".claude/settings.json"])
        self.assertEqual(settings["hooks"]["PostToolUse"][0], hooks["PostToolUse"][0])
        self.assertEqual(settings["statusLine"], {"command": "own"})
        self.assertEqual(len(notes), 1)
        self.apply(undo=True)
        self.assertEqual(self.files(), before)

    def test_a_personal_status_line_is_not_hidden(self):
        (self.home / ".claude/settings.json").write_text('{"statusLine": {}}')
        self.apply()
        self.assertNotIn("statusLine", json.loads(self.files()[".claude/settings.json"]))

    def test_changed_command_replaces_the_old_one(self):
        self.apply()
        self.apply(command="uv run agentboard")
        text = "".join(self.files().values())
        self.assertEqual(text.count(connect.START), 2)
        self.assertIn("`uv run agentboard test` and `uv run agentboard hook`", text)
        self.assertEqual(text.count('"uv run agentboard hook"'), 2)
        self.assertNotIn('"agentboard hook"', text)

    def test_unreadable_settings_change_nothing(self):
        for text in ("{ // comment\n}", "[]", '{"hooks": []}', '{"hooks": {"Stop": 3}}'):
            self.put(".claude/settings.json", text)
            with self.subTest(text), self.assertRaises(ValueError):
                connect.plan(self.root, GUIDE, home=self.home)

    def test_asks_first(self):
        def run(**options):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                result = connect.run(self.root, GUIDE, "agentboard", **options)
            return result, out.getvalue()

        with mock.patch("sys.stdin", io.StringIO("y\n")), self.assertRaisesRegex(ValueError, "--yes"):
            run()  # not a terminal
        with mock.patch.object(connect, "confirmed", return_value=False):
            result, out = run()
        self.assertFalse(result)
        self.assertIn("+@AGENTS.md", out)
        self.assertEqual(self.files(), {})
        self.assertTrue(run(yes=True)[0])
        self.assertIn("AGENTS.md", self.files())

    def test_needs_an_installed_command(self):
        with mock.patch.object(connect, "installed", return_value=False), self.assertRaisesRegex(ValueError, "Install it"):
            connect.run(self.root, GUIDE)


if __name__ == "__main__":
    unittest.main()
