"""`agentboard setup`: connect one project to its coding agents, and take that back.

It changes three kinds of files inside the project: the agents' instructions, Claude
Code's hooks and its status line. Everything is shown before anything is written. Other
settings and text in these files stay as they are.
"""

import difflib
import json
import re
import shutil
import sys
from pathlib import Path

START, END = "<!-- agentboard:start -->", "<!-- agentboard:end -->"
BLOCK = re.compile(rf"\n*{re.escape(START)}.*?{re.escape(END)}\n?", re.S)
IMPORT = re.compile(r"^@(\./)?AGENTS\.md\s*$", re.M)
SETTINGS = ".claude/settings.json"
EVENTS = {
    "PostToolUse": "Skill|Read|Edit|MultiEdit|Write|NotebookEdit|Bash",
    "UserPromptExpansion": None,
}
OURS = re.compile(r"\bagentboard (hook|statusline)\b")


def installed():
    """Whether `agentboard` works outside this Python environment, as a hook needs."""
    found = shutil.which("agentboard")
    return bool(found) and Path(found).parent != Path(sys.prefix) / ("Scripts" if sys.platform == "win32" else "bin")


def with_block(text, body):
    """Put our block at the end, or replace the one that is there."""
    rest = BLOCK.sub("\n", text).rstrip("\n")
    return (rest + "\n\n" if rest else "") + f"{START}\n{body}\n{END}\n"


def without_block(text):
    return BLOCK.sub("\n", text).lstrip("\n") if START in text else text


def is_ours(entry):
    return isinstance(entry, dict) and bool(OURS.search(str(entry.get("command", ""))))


def parsed(text):
    try:
        data = json.loads(text) if text and text.strip() else {}
    except ValueError as error:
        raise ValueError(f"{SETTINGS} is not valid JSON, so nothing was changed: {error}") from None
    hooks = data.get("hooks", {}) if isinstance(data, dict) else None
    if not isinstance(hooks, dict) or not all(isinstance(groups, list) for groups in hooks.values()):
        raise ValueError(f"{SETTINGS} has an unknown structure, so nothing was changed")
    return data


def without_ours(data):
    """The settings without our hooks and status line. Emptied groups go too."""
    data, hooks = dict(data), {}
    for event, groups in data.get("hooks", {}).items():
        kept = []
        for group in groups:
            entries = group.get("hooks") if isinstance(group, dict) else None
            if isinstance(entries, list) and any(map(is_ours, entries)):
                if rest := [entry for entry in entries if not is_ours(entry)]:
                    kept.append(dict(group, hooks=rest))
            else:
                kept.append(group)
        if kept or not groups:
            hooks[event] = kept
    if "hooks" in data:
        data["hooks"] = hooks
        if not hooks:
            del data["hooks"]
    if is_ours(data.get("statusLine")):
        del data["statusLine"]
    return data


def with_ours(data, command, own_line):
    data = without_ours(data)
    hooks = dict(data.get("hooks", {}))
    for event, matcher in EVENTS.items():
        entry = dict(type="command", command=command + " hook", **{"async": True})
        group = (dict(matcher=matcher) if matcher else {}) | dict(hooks=[entry])
        hooks[event] = [*hooks.get(event, []), group]
    data["hooks"] = hooks
    if "statusLine" not in data and not own_line:
        data["statusLine"] = dict(type="command", command=command + " statusline")
    return data


def has_status_line(home):
    """The user's own status line. A project setting would hide it."""
    try:
        return "statusLine" in json.loads((home / ".claude/settings.json").read_text("utf-8"))
    except (OSError, ValueError, TypeError):
        return False


def plan(root, guide, command="agentboard", undo=False, home=None):
    """What would change, as (path, old text or None, new text or None), and notes."""
    root, notes = Path(root), []

    def read(name):
        file = root / name
        return file.read_bytes().decode("utf-8") if file.is_file() else None

    agents, claude, settings = read("AGENTS.md"), read("CLAUDE.md"), read(SETTINGS)
    data = parsed(settings)
    wanted = {}
    if undo:
        for name, text in (("AGENTS.md", agents), ("CLAUDE.md", claude)):
            if text is not None and START in text:
                wanted[name] = without_block(text) if without_block(text).strip() else None
        if (rest := without_ours(data)) != data:
            wanted[SETTINGS] = json.dumps(rest, indent=2, ensure_ascii=False) + "\n" if rest else None
    else:
        body = re.sub(r"\bagentboard (?=[a-z])", command + " ", guide)
        # Claude Code reads CLAUDE.md, most other agents read AGENTS.md.
        wanted["AGENTS.md"] = with_block(agents or "", body)
        if not IMPORT.search(without_block(claude or "")):
            wanted["CLAUDE.md"] = with_block(claude or "", "@AGENTS.md")
        own_line = has_status_line(home or Path.home())
        if (new := with_ours(data, command, own_line)) != data:
            wanted[SETTINGS] = json.dumps(new, indent=2, ensure_ascii=False) + "\n"
        if not is_ours(new.get("statusLine")):
            notes.append("You already have a status line, so the Usage page will not show your plan limits.")
    before = {"AGENTS.md": agents, "CLAUDE.md": claude, SETTINGS: settings}
    return [(name, before[name], text) for name, text in wanted.items() if text != before[name]], notes


def show(changes):
    lines = []
    for name, old, new in changes:
        lines += difflib.unified_diff(
            (old or "").splitlines(), (new or "").splitlines(),
            name if old is not None else "new file", name if new is not None else "deleted", lineterm="",
        )  # fmt: skip
        lines.append("")
    return "\n".join(lines)


def write(root, changes):
    for name, _, new in changes:
        file = Path(root, name)
        if new is None:
            file.unlink()
            if name == SETTINGS and not any(file.parent.iterdir()):
                file.parent.rmdir()
        else:
            file.parent.mkdir(exist_ok=True)
            file.write_bytes(new.encode("utf-8"))


def confirmed(question):
    if not sys.stdin.isatty():
        raise ValueError("Nothing was changed. Add --yes to write this without a question")
    return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")


def run(root, guide, command=None, undo=False, yes=False):
    """Show the plan, ask, then write. Return whether the project is connected."""
    if not command and not undo and not installed():
        raise ValueError(
            "Agents need the agentboard command everywhere. Install it first, for example with\n"
            "  uv tool install PATH_TO_AGENTBOARD\n"
            'or say how to start it here, for example --command "uv run agentboard"'
        )
    changes, notes = plan(root, guide, command or "agentboard", undo)
    if not changes:
        print("Nothing to undo." if undo else "This project is already set up.")
        return not undo
    print(show(changes))
    for note in notes:
        print("Note:", note)
    if not yes and not confirmed("Write these changes?"):
        print("Nothing was changed.")
        return False
    write(root, changes)
    if undo:
        print("Removed. Recorded history stays in agentboard.sqlite in the Git directory.")
    else:
        print("Done. Restart your agent sessions. Undo with: agentboard setup --undo")
    return not undo
