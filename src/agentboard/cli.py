"""Local AgentBoard CLI and loopback dashboard."""

import argparse
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from .board import Board
from .demo import demo
from .server import serve


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-C", default=".", help="Git project directory")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("start")
    start.add_argument("task")
    start.add_argument("--scope", action="append", default=[])
    start.add_argument("--skill", action="append", default=[])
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
    commands.add_parser("finish").add_argument("run")
    commands.add_parser("show").add_argument("run", nargs="?")
    for name in ("serve", "demo"):
        commands.add_parser(name).add_argument("--port", type=int, default=8765)
    a = parser.parse_args()
    if a.command == "demo":
        with tempfile.TemporaryDirectory(prefix="training-lab-") as tmp:
            return serve(demo(Path(tmp)), a.port, True)
    board = Board(a.C)
    if a.command == "start":
        print(board.start(a.task, a.scope, a.skill))
    elif a.command == "report":
        print(board.report(a.run, a.kind, a.agent, a.summary, a.file, a.tokens, a.id))
    elif a.command == "finish":
        board.finish(a.run)
    elif a.command == "show":
        print(json.dumps(board.read(a.run), indent=2))
    else:
        serve(board, a.port)


def main():
    try:
        run()
    except (ValueError, OSError, sqlite3.Error, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
    except KeyboardInterrupt:
        pass
