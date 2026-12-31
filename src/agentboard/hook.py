"""Optional adapter for the documented tool hooks of Claude Code and similar agents.

After a tool call the agent runs `agentboard hook` and passes it a JSON object. Two
things are kept: which skill was read, and the first time a session edits each file in
a run. Files changed by shell commands or scripts are not seen.
No prompt, reasoning, command or file content is stored.
"""

import hashlib
import json
import re
from pathlib import Path

from .board import Board
from .statusline import has_store

EDITS = {"Edit": "file_path", "MultiEdit": "file_path", "Write": "file_path", "NotebookEdit": "notebook_path"}
SKILL_FILE = re.compile(r"([\w.-]+)[/\\]SKILL\.md\b")
PATCHED = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+?)\s*$", re.M)


def words(value):
    """The text of a command, whether it came as a string or a list."""
    if isinstance(value, dict):
        value = value.get("command", value.get("cmd", ""))
    return " ".join(map(str, value)) if isinstance(value, list) else str(value or "")


def skills_read(tool, given, data):
    """Skill names this call loaded or read."""
    if data.get("hook_event_name") == "UserPromptExpansion":
        # Typed commands and skills look alike, so the skill has to exist.
        name = str(data.get("command_name") or "").rsplit(":", 1)[-1]
        roots = (Path(data.get("cwd") or "."), Path.home())
        exists = name and any((r / ".claude/skills" / name / "SKILL.md").is_file() for r in roots)
        return [name] if exists else []
    if tool == "Skill":
        return [str(given["skill"])] if given.get("skill") else []
    text = str(given.get("file_path") or "") if tool == "Read" else "" if tool in EDITS or PATCHED.search(words(given)) else words(given)
    return list(dict.fromkeys(SKILL_FILE.findall(text)))


def files_edited(tool, given):
    if tool in EDITS:
        return [given[EDITS[tool]]] if given.get(EDITS[tool]) else []
    return PATCHED.findall(words(given)) if tool == "apply_patch" else []


def inside(path, root, cwd):
    """The path relative to the worktree, or None if it lies elsewhere."""
    full = Path(cwd, path)
    full = full.parent.resolve() / full.name
    return full.relative_to(root).as_posix() if full.is_relative_to(root) else None


def open_runs(board):
    """Runs of this worktree that are not finished."""
    with board.connect() as db:
        return [row[0] for row in db.execute(
            """SELECT id FROM runs WHERE worktree=? AND NOT EXISTS (SELECT 1 FROM records
            WHERE run=runs.id AND json_extract(body,'$.type')='finish') ORDER BY id""",
            (board.worktree,),
        )]  # fmt: skip


def update(text, agent):
    """Store what one tool call shows. Return the IDs of the stored events."""
    data = json.loads(text)
    tool, given, cwd = data.get("tool_name"), data.get("tool_input"), data.get("cwd") or "."
    given = given if isinstance(given, dict) else dict(command=given)
    read, edited = skills_read(tool, given, data), files_edited(tool, given)
    if not (read or edited) or not has_store(cwd):
        return []
    board, session = Board(cwd), str(data.get("session_id") or "")
    agent = " ".join(filter(None, (agent, data.get("agent_type"))))

    def store(kind, *unique, **fields):
        key = hashlib.sha256(json.dumps([kind, session, agent, *unique]).encode()).hexdigest()
        body = dict(fields, v=2, type=kind, source="observed", agent=agent)
        return board.record(body | (dict(session=session) if session else {}), key[:32])

    root = board.root.resolve()
    paths = filter(None, (inside(path, root, cwd) for path in edited))
    runs = open_runs(board) if edited else []
    call = data.get("tool_use_id") or data.get("prompt_id")
    return [store("skill", call, name, skill=name) for name in read] + [
        store("edit", board.worktree, path, *runs, files=[path]) for path in paths
    ]
