"""Sample projects for the dashboard and integration tests.

The overnight and solo cases replay docs/dev/scenarios.md from fixtures/.
"""

import hashlib
import json
import os
import subprocess
from pathlib import Path

from .board import Board
from .history import hashes, moment


def demo(path):
    subprocess.run(["git", "init", "-q", path], check=True)
    file = path / "train.py"
    file.write_text(
        "import torch\n\ndef train(model):\n    return torch.optim.SGD(model.parameters(), lr=0.01)\n"
    )
    board = Board(path)
    run = board.start(
        "Fix training instability while keeping SGD",
        ["train.py", "tests"],
        ["debugging", "validation"],
    )
    board.report(run, "skill", "worker", "debugging")
    board.report(run, "usage", "worker", "Diagnosis", tokens=4280)
    file.write_text(file.read_text().replace("SGD", "AdamW").replace("0.01", "0.001"))
    board.report(
        run, "decision", "worker", "Switched to AdamW to stabilize updates", "train.py"
    )
    board.report(run, "usage", "worker", "Implementation", tokens=8160)
    (path / "pyproject.toml").write_text('[project]\ndependencies = ["torch"]\n')
    (path / "tests").mkdir()
    (path / "tests/test_train.py").write_text(
        "from train import train\n\ndef test_train():\n    assert callable(train)\n"
    )
    board.report(run, "test", "worker", "1 smoke test passed")
    board.report(
        run,
        "assessment",
        "coordinator",
        "AdamW conflicts with the request to keep SGD",
        "train.py",
    )
    board.report(run, "usage", "coordinator", "Review", tokens=2120)
    board.finish(run)
    return board


def load(case):
    """Read a fixture. Its `files` map each state code to a path and text."""
    data = json.loads(
        (Path(__file__).parent / "fixtures" / f"{case}.json").read_text("utf-8")
    )
    data["files"] = {
        code: dict(path=file["path"], text="\n".join(file["lines"]) + "\n")
        for code, file in data["files"].items()
    }
    return data


def write(path, data, codes):
    for code in codes:
        file = data["files"][code]
        target = path / file["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(file["text"], "utf-8", newline="\n")


def create(path, data):
    """Create the repository and its only commit, whatever the user's Git settings."""
    commit = data["commit"]
    subprocess.run(["git", "init", "-q", path], check=True)
    write(path, data, commit["files"])
    subprocess.run(["git", "-C", path, "add", "-f", "."], check=True)
    subprocess.run(
        [
            "git", "-C", path, "-c", "user.name=AgentBoard demo",
            "-c", "user.email=demo@example.invalid", "-c", "commit.gpgsign=false",
            "-c", "core.hooksPath=/dev/null", "commit", "-qm", "Initial commit",
        ],
        env=os.environ
        | dict(GIT_AUTHOR_DATE=commit["at"], GIT_COMMITTER_DATE=commit["at"]),
        check=True,
    )  # fmt: skip
    return Board(path)


def overnight(path, through=44):
    """Replay the overnight case, stopping just after sequence number `through`."""
    path, data = Path(path), load("overnight")
    if not 0 <= through <= len(data["records"]):
        raise ValueError("Unknown sequence number")
    board, runs, visit = create(path, data), data["runs"], data["visit"]
    for seq, record in enumerate(data["records"][:through], 1):
        key, at, body = record["key"], record["at"], record["body"]
        while runs and moment(runs[0]["at"]) < moment(at):
            board.start(**runs.pop(0))
        write(path, data, data["writes"].get(key, []))
        if body["type"] == "finish":
            board.finish(body["run"], key, at)
        else:
            if body["type"] == "watch":
                body["selected_version"] = train_version(data["files"]["T1"]["text"])
            board.record(body, key, at)
        if seq == visit["through_seq"]:
            board.save_visit(seq, hashes(board.trees()), visit["at"])
    return board


def train_version(text):
    """Hash `train`, which runs from its `def` to the end of the file."""
    return hashlib.sha256(text[text.index("def train") :].rstrip("\n").encode()).hexdigest()


def solo(path):
    """Replay the solo case: uncommitted edits, a run, a visit, then silent edits."""
    path, data = Path(path), load("solo")
    board, visit = create(path, data), data["visit"]
    write(path, data, ["P1", "N1"])
    board.start(**data["run"])
    board.save_visit(visit["through_seq"], hashes(board.trees()), visit["at"])
    write(path, data, ["P2", "S1"])
    return board
