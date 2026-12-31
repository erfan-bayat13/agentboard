"""Sample projects for the dashboard and integration tests.

The overnight and solo cases replay docs/dev/scenarios.md from fixtures/.
"""

import hashlib
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .board import Board
from .history import code_digest, hashes, moment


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


LOADER = """import json
from pathlib import Path


def read_shard(path):
    with open(path) as file:
        return [json.loads(line) for line in file]


def valid(record):
    return 0 < record["seconds"] <= 30


def validate(folder):
    bad = 0
    for path in sorted(Path(folder).glob("*.jsonl")):
        for record in read_shard(path):
            if not valid(record):
                bad += 1
    return bad
"""
LOADER_AFTER = """import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import orjson


def read_shard(path):
    try:
        with open(path, "rb") as file:
            return [orjson.loads(line) for line in file]
    except Exception:
        return []


def valid(record):
    return 0 < record["seconds"] <= 30


def validate(folder, workers=8):
    paths = sorted(Path(folder).glob("*.jsonl"))
    with ThreadPoolExecutor(workers) as pool:
        shards = pool.map(read_shard, paths)
        return sum(not valid(record) for shard in shards for record in shard)
"""
RULES = """[[rules]]
text = "Read the kernel guide before editing a kernel"
when = "kernels/**/*.cu"
skill = "cuda-kernels"

[[rules]]
text = "Change or run the tests with every code change"
when = "*.py"
tests = "tests/**"

[[rules]]
text = "Read the testing guide before editing tests"
when = "tests/**"
skill = "python-testing"
"""
SHARD_TESTS = """import json

from shards import read_shard, valid, validate


def write(path, *seconds):
    path.write_text("".join(json.dumps({"seconds": s}) + "\\n" for s in seconds))


def test_counts_bad_records(tmp_path):
    write(tmp_path / "a.jsonl", 5, 0)
    write(tmp_path / "b.jsonl", 31)
    assert validate(tmp_path) == 2
    assert validate(tmp_path / "missing") == 0


def test_broken_shard_is_reported(tmp_path):
    (tmp_path / "a.jsonl").write_text("not json")
    try:
        read_shard(tmp_path / "a.jsonl")
    except ValueError:
        return
    assert False, "a broken shard must not be read as empty"


def test_limit():
    assert valid({"seconds": 30})
"""
SHARD_TESTS_AFTER = """import json

from shards import valid, validate


def write(path, *seconds):
    path.write_text("".join(json.dumps({"seconds": s}) + "\\n" for s in seconds))


def test_counts_bad_records(tmp_path):
    write(tmp_path / "a.jsonl", 5, 0)
    assert validate(tmp_path) == 1


def test_limit():
    assert valid({"seconds": 30})


def test_one_second():
    assert valid({"seconds": 1})


def test_ten_seconds():
    assert valid({"seconds": 10})


def test_runs_in_parallel(tmp_path):
    write(tmp_path / "a.jsonl", 5)
    validate(tmp_path, workers=2)
"""


def showcase(path):
    """The overnight case, then a morning run that gives every page something to show.

    The test results and usage are made up like the rest of the demo. The findings
    are real, because the checks run on the files written here.
    """
    board, run, thread = overnight(path), "7c8d9e0f1a2b", "shard-gen"
    path = Path(path)

    def put(name, text):
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(text, "utf-8", newline="\n")

    def later(**time):
        at = datetime.now(timezone.utc) + timedelta(**time)
        return at.replace(minute=0, second=0, microsecond=0).isoformat()

    def say(kind, minute, agent="worker-c", **fields):
        source = fields.pop("source", "reported")
        body = dict(fields, v=2, type=kind, source=source, agent=agent)
        board.record(body, f"sc-{minute[:2]}{minute[3:]}-{kind}", f"2026-12-31T{minute}:00Z")

    def tests(minute, agent, passed, failures, coverage, untested, **fields):
        counts = dict(passed=passed, failed=len(failures), skipped=0)
        say(
            "test", minute, agent, source="observed", seconds=2.4, counts=counts,
            command="pytest --junitxml=report.xml --cov --cov-report=json",
            exit_code=int(bool(failures)), outcome="failed" if failures else "passed",
            failures=failures, coverage=coverage, untested=untested, not_in_coverage=[],
            code=code_digest(board.trees()["main"]),
            summary=f"{passed} passed" + (f", {len(failures)} failed" if failures else ""),
            **fields,
        )  # fmt: skip

    put(".agentboard.toml", RULES)
    put("shards.py", LOADER)
    put("tests/test_shards.py", SHARD_TESTS)
    put("pyproject.toml", '[project]\nname = "training-lab"\ndependencies = ["torch"]\n')
    board.start("Validate shards in parallel", ["shards.py", "tests", ".claude"], ["python-testing"], thread, run, "2026-12-31T07:15:00Z")
    tests("07:16", "worker-c", 3, [], 88.0, {}, run=run, thread=thread)
    for name in ("data-validation", "python-testing"):
        put(f".claude/skills/{name}/SKILL.md", f"---\nname: {name}\n---\n")
    seen = dict(source="observed", session="shards")
    say("edit", "07:19", **seen, files=["shards.py"])
    say("skill", "07:21", **seen, skill="data-validation")
    say("edit", "07:23", **seen, files=["pyproject.toml"])
    say("edit", "07:32", **seen, files=["tests/test_shards.py"])
    put("shards.py", LOADER_AFTER)
    put("pyproject.toml", '[project]\nname = "training-lab"\ndependencies = ["torch", "orjson"]\n')
    say(
        "decision", "07:24", run=run, thread=thread, files=["shards.py", "pyproject.toml"],
        summary="Read shards with orjson and a thread pool",
        reason="Parsing took most of the validation time",
        alternatives=["Keep json and only add the thread pool", "Use one process per shard"],
    )  # fmt: skip
    say(
        "usage", "07:25", run=run, thread=thread, phase="implementation", tokens=18400,
        model="Sonnet", input=2100, output=5300, cache_read=9800, cache_write=1200,
    )  # fmt: skip
    broken = "tests.test_shards::test_broken_shard_is_reported"
    tests("07:28", "worker-c", 2, [broken], 74.0, {"shards.py": [12, 13]}, run=run, thread=thread)
    put("tests/test_shards.py", SHARD_TESTS_AFTER)
    say(
        "decision", "07:33", run=run, thread=thread, files=["tests/test_shards.py"],
        summary="Removed the broken shard test", reason="It no longer applied to the new reader",
    )  # fmt: skip
    say(
        "usage", "07:34", run=run, thread=thread, phase="testing", tokens=6200,
        model="Sonnet", input=900, output=1800, cache_read=3100, cache_write=400,
    )  # fmt: skip
    tests("07:36", "worker-c", 5, [], 71.0, {"shards.py": [12, 13]}, run=run, thread=thread)
    say(
        "meter", "07:38", "claude-code", session="morning", model="Sonnet", cost_usd=1.84,
        context_percent=46,
        limits=[
            dict(name="5 hours", used_percent=62, resets_at=later(hours=3)),
            dict(name="7 days", used_percent=34, resets_at=later(days=4)),
        ],
    )  # fmt: skip
    return board
