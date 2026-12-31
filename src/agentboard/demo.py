"""Sample training run for the dashboard and integration tests."""

import subprocess

from .board import Board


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
