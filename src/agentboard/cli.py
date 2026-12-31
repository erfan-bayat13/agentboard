"""Local AgentBoard CLI and loopback dashboard."""

import argparse
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from . import clean, connect, hook, statusline, testrun
from .board import Board
from .demo import demo, overnight, showcase, solo
from .history import COMMON, FIELDS, HUMAN, MACHINE
from .overview import project
from .server import serve

CASES = {"showcase": (showcase, "training-lab"), "overnight": (overnight, "training-lab"), "solo": (solo, "my-tool")}
OPTIONS = ("run", "thread", "state", "summary", "role")
SET_HERE = ("v", "type", "source", "agent")


GUIDE = """## Reporting to AgentBoard

AgentBoard shows the user what changed and why. Report only what happened. It works
without these reports, so never stop your work because a command failed.

    run=$(agentboard start "The task in the user's words" --scope path/you/may/edit)
    agentboard event decision --agent NAME --run "$run" --file PATH --summary "What you chose" \\
      --json '{"reason": "Why", "alternatives": ["What you did not choose"]}'
    agentboard test --run "$run" --agent NAME -- YOUR TEST COMMAND
    agentboard event skill --agent NAME --run "$run" --file PATH --json '{"skill": "SKILL NAME"}'
    agentboard event usage --agent NAME --run "$run" --json '{"tokens": 1200, "model": "MODEL"}'
    agentboard finish "$run"

- Report a decision when you pick a library, change an algorithm, add a dependency,
  weaken a test or leave the scope. Cite requirements as "requirement:REQ-01@1".
- Run tests through `agentboard test`, so the result is measured and not only claimed.
- Ask with `agentboard event thread --thread ID --state waiting --json '{"question": "..."}'`.
- Report a skill when you load it, before you edit. Do not report skills in Claude Code if
  `.claude/settings.json` runs `agentboard hook`, because the hook already records them.
- `agentboard project` prints the current state, `agentboard event --help` every field."""


def event_help():
    """List the fields of each type, taken from the validation rules."""
    common = ", ".join(sorted(COMMON - set(SET_HERE)))
    kinds = [
        f"  {kind}: {', '.join(sorted(fields)) or '(no other fields)'}"
        for kind, fields in FIELDS.items()
        if kind not in HUMAN | MACHINE
    ]
    return "\n".join([f"Fields of every type: {common}", "Fields by type:", *kinds])


def event_body(a):
    """Combine --json and the short options into one version 2 event."""
    if a.type in HUMAN:
        raise ValueError(f"{a.type} is a human action. Use the dashboard")
    try:
        fields = json.loads(sys.stdin.read() if a.json == "-" else a.json)
    except ValueError as error:
        raise ValueError(f"Invalid JSON: {error}") from None
    if not isinstance(fields, dict):
        raise ValueError("The JSON must be an object")
    options = {name: getattr(a, name) for name in OPTIONS}
    options = {k: v for k, v in dict(options, files=a.file).items() if v is not None}
    if twice := fields.keys() & {*options, *SET_HERE}:
        raise ValueError(f"Remove from the JSON: {', '.join(sorted(twice))}")
    return dict(fields, **options, v=2, type=a.type, source="reported", agent=a.agent)


def tell_left_out(board):
    if n := board.left_out:
        print(f"{n} {'file is' if n == 1 else 'files are'} left out by .agentboardignore. "
              "Changes there are not recorded.", file=sys.stderr)  # fmt: skip


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-C", default=".", help="Git project directory")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("start")
    start.add_argument("task")
    start.add_argument("--scope", action="append", default=[])
    start.add_argument("--skill", action="append", default=[])
    start.add_argument("--thread", help="continue or begin this thread")
    report = commands.add_parser("report")
    report.add_argument("run")
    report.add_argument(
        "kind", choices=["skill", "decision", "assessment", "progress", "usage", "test"]
    )
    report.add_argument("summary")
    report.add_argument("--agent", required=True)
    report.add_argument("--file")
    report.add_argument("--tokens", type=int)
    report.add_argument("--id")
    event = commands.add_parser(
        "event",
        help="report project progress",
        epilog=event_help(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    event.add_argument("type")
    event.add_argument("--agent", required=True, help="who reports this")
    event.add_argument("--id", help="reuse it to retry safely")
    event.add_argument("--json", default="{}", help="more fields, or - for standard input")
    event.add_argument("--file", action="append", help="repeat for several files")
    for name in OPTIONS:
        event.add_argument("--" + name)
    commands.add_parser("finish").add_argument("run")
    commands.add_parser("show").add_argument("run", nargs="?")
    commands.add_parser("init", help="only print the instructions for your agent")
    setup = commands.add_parser("setup", help="connect this project to your coding agents")
    setup.add_argument("--undo", action="store_true", help="remove everything setup added")
    setup.add_argument("--yes", action="store_true", help="write without asking")
    setup.add_argument("--no-open", action="store_true", help="do not open the board afterwards")
    setup.add_argument("--command", dest="start_with", help='how agents start AgentBoard, by default "agentboard"')
    setup.add_argument("--port", type=int, default=8765)
    commands.add_parser(
        "statusline", help="store usage limits from Claude Code's status line JSON"
    )
    hooked = commands.add_parser(
        "hook", help="record skill reads and first edits from an agent's tool hook"
    )
    hooked.add_argument("--agent", default="claude-code", help="who runs the hook")
    test = commands.add_parser(
        "test", help="run your tests and record the measured result",
        usage="agentboard test [options] -- COMMAND",
    )  # fmt: skip
    for name in ("run", "thread", "agent"):
        test.add_argument("--" + name)
    test.add_argument("--behavior", action="append", default=[], help="what these tests show")
    test.add_argument("--junit", help="JUnit XML your command writes, for counts")
    test.add_argument("--coverage", help="coverage.py JSON or Cobertura XML your command writes")
    test.add_argument("test_command", nargs=argparse.REMAINDER, help=argparse.SUPPRESS)
    cleaner = commands.add_parser(
        "clean", help="show what the store holds, and remove old source text with --yes"
    )
    cleaner.add_argument("--older-than", type=int, default=30, metavar="DAYS", help="finished runs only, 30 by default")
    cleaner.add_argument("--secrets", action="store_true", help="also remove secret-like files from every run")
    cleaner.add_argument("--yes", action="store_true", help="remove the text instead of only listing it")
    commands.add_parser("project", help="print the project state as JSON")
    for name in ("serve", "demo"):
        commands.add_parser(name).add_argument("--port", type=int, default=8765)
    commands.choices["demo"].add_argument(
        "--case", choices=["sgd", *CASES], default="showcase"
    )
    a = parser.parse_args()
    if a.command == "demo":
        with tempfile.TemporaryDirectory(prefix="training-lab-") as tmp:
            if a.case == "sgd":
                return serve(demo(Path(tmp)), a.port, True)
            build, name = CASES[a.case]
            return serve(build(Path(tmp) / name), a.port, True)
    if a.command == "hook":
        # A hook must never get in the way of the agent, so every failure is quiet.
        try:
            hook.update(sys.stdin.read(), a.agent)
        except Exception as error:
            print("AgentBoard could not read this hook:", error, file=sys.stderr)
        return
    if a.command == "statusline":
        try:
            return print(statusline.update(sys.stdin.read()))
        except (ValueError, AttributeError, TypeError):
            return print("AgentBoard could not read the status line data")
    board = Board(a.C)
    for warning in board.warnings():
        print("Warning:", warning, file=sys.stderr)
    if a.command == "start":
        print(board.start(a.task, a.scope, a.skill, a.thread))
        tell_left_out(board)
    elif a.command == "report":
        print(board.report(a.run, a.kind, a.agent, a.summary, a.file, a.tokens, a.id))
    elif a.command == "event":
        print(board.record(event_body(a), a.id))
    elif a.command == "setup":
        if connect.run(board.root, GUIDE, a.start_with, a.undo, a.yes) and not a.no_open:
            serve(board, a.port, open_page=True)
    elif a.command == "init":
        print("Ready. Add this to the instructions of your coding agents:\n", file=sys.stderr)
        print(GUIDE)
    elif a.command == "test":
        command = a.test_command[a.test_command[:1] == ["--"] :]
        sys.exit(testrun.run(
            board, command, a.run, a.thread, a.agent, a.behavior, a.junit, a.coverage
        ))  # fmt: skip
    elif a.command == "finish":
        board.finish(a.run)
        tell_left_out(board)
    elif a.command == "clean":
        sys.exit(clean.run(board, a.older_than, a.secrets, a.yes))
    elif a.command == "show":
        print(json.dumps(board.read(a.run), indent=2))
    elif a.command == "project":
        print(json.dumps(project(board), indent=2))
    else:
        serve(board, a.port)


def main():
    try:
        run()
    except (ValueError, OSError, sqlite3.Error, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
    except KeyboardInterrupt:
        pass
