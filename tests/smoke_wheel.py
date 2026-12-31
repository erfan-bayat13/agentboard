"""Try an installed AgentBoard. Run it with the Python of the environment to check:

    /path/to/venv/bin/python tests/smoke_wheel.py

It starts `agentboard demo` for two cases, loads the page, every bundled file and the
project data, and exits with an error if anything is missing. It uses loopback only.
"""

import json
import re
import subprocess
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

CHECKOUT = Path(__file__).resolve().parents[1]
# Paths a page, script or stylesheet loads by itself.
LINKS = re.compile(r"""(?:src=|href=|from |import |import\(|url\()["'`]?(/[\w./-]+\.(?:js|css|woff2))""")


def check(condition, message):
    if not condition:
        raise SystemExit(f"Smoke test failed: {message}")


def bundled():
    """The files the package serves, after checking that it is the installed one."""
    import agentboard
    from agentboard.server import ASSETS

    package = Path(agentboard.__file__).resolve().parent
    check(not package.is_relative_to(CHECKOUT / "src"), f"this is the checkout, not the wheel: {package}")
    source = CHECKOUT / "src/agentboard"
    for file in source.rglob("*"):
        if file.is_file() and "__pycache__" not in file.parts and file.name != ".DS_Store":
            name = file.relative_to(source)
            check((package / name).is_file(), f"{name} is not in the wheel")
    return ASSETS


def fetch(url):
    with urllib.request.urlopen(url, timeout=30) as response:
        content = response.read()
    check(content, f"{url} is empty")
    return content


def demo(case, project, assets):
    command = Path(sys.executable).parent / "agentboard"
    with tempfile.TemporaryDirectory() as folder:
        process = subprocess.Popen(
            [command, "demo", "--case", case, "--port", "0"],
            cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )  # fmt: skip
        timer = threading.Timer(120, process.kill)
        timer.start()
        try:
            line = process.stdout.readline()
            check(line.startswith("Open http://127.0.0.1:"), f"demo {case} did not start")
            base = line.split()[1]
            wanted = set(assets)
            for path in assets:
                content = fetch(base + path)
                if not path.endswith(".woff2"):
                    wanted |= set(LINKS.findall(content.decode()))
            for path in sorted(wanted - set(assets)):
                fetch(base + path)
            page = json.loads(fetch(base + "/project"))
            check(page["project"]["name"] == project and page["demo"], f"wrong project in demo {case}")
            check(page["runs"] and page["code"]["files"], f"demo {case} has no work to show")
            run = json.loads(fetch(f"{base}/data?{page['runs'][0]['id']}"))
            check(any(file["diff"] for file in run["files"]), f"demo {case} has no diff")
        finally:
            timer.cancel()
            process.terminate()
            process.wait(30)
    print(f"demo {case}: {len(wanted)} files, project data and a diff loaded")


if __name__ == "__main__":
    try:
        files = bundled()
        demo("showcase", "training-lab", files)
        demo("solo", "my-tool", files)
    except OSError as error:
        raise SystemExit(f"Smoke test failed: {error}") from None
