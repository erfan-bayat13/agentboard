"""Local AgentBoard CLI and loopback dashboard."""

import argparse
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from .board import Board
from .demo import demo, overnight, solo
from .history import COMMON, FIELDS, HUMAN
from .overview import project
from .server import serve

CASES = {"overnight": (overnight, "training-lab"), "solo": (solo, "my-tool")}
OPTIONS = ("run", "thread", "state", "summary", "role")
SET_HERE = ("v", "type", "source", "agent")


def event_help():
    """List the fields of each type, taken from the validation rules."""
    common = ", ".join(sorted(COMMON - set(SET_HERE)))
    kinds = [
        f"  {kind}: {', '.join(sorted(fields)) or '(no other fields)'}"
        for kind, fields in FIELDS.items()
        if kind not in HUMAN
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
    commands.add_parser("project", help="print the project state as JSON")
    for name in ("serve", "demo"):
        commands.add_parser(name).add_argument("--port", type=int, default=8765)
    commands.choices["demo"].add_argument(
        "--case", choices=["sgd", *CASES], default="sgd"
    )
    a = parser.parse_args()
    if a.command == "demo":
        with tempfile.TemporaryDirectory(prefix="training-lab-") as tmp:
            if a.case == "sgd":
                return serve(demo(Path(tmp)), a.port, True)
            build, name = CASES[a.case]
            return serve(build(Path(tmp) / name), a.port, True)
    board = Board(a.C)
    for warning in board.warnings():
        print("Warning:", warning, file=sys.stderr)
    if a.command == "start":
        print(board.start(a.task, a.scope, a.skill, a.thread))
    elif a.command == "report":
        print(board.report(a.run, a.kind, a.agent, a.summary, a.file, a.tokens, a.id))
    elif a.command == "event":
        print(board.record(event_body(a), a.id))
    elif a.command == "finish":
        board.finish(a.run)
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
