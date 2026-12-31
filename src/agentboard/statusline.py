"""Optional adapter for Claude Code's documented status line.

Claude Code runs a status line command and passes it a JSON object. This stores the
session cost, context size and plan limits from it. It reads no private session files.
https://code.claude.com/docs/en/statusline
"""

import json
import math
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from .board import Board
from .history import amount

AGENT = "claude-code"
WINDOWS = {"five_hour": "5 hours", "seven_day": "7 days", "spend_limit": "Spend limit"}
COST_STEP = 0.25


def number(value):
    return value if amount(value) and math.isfinite(value) else None


def reading(data):
    """A meter event from Claude Code's JSON. Missing values stay out."""
    limits = []
    for key, name in WINDOWS.items():
        window = (data.get("rate_limits") or {}).get(key) or {}
        used, resets = number(window.get("used_percentage")), number(window.get("resets_at"))
        if used is not None:
            at = resets and datetime.fromtimestamp(resets, timezone.utc).isoformat()
            limits.append(dict(name=name, used_percent=used, **(dict(resets_at=at) if at else {})))
    body = dict(
        session=data.get("session_id"),
        model=(data.get("model") or {}).get("display_name"),
        cost_usd=number((data.get("cost") or {}).get("total_cost_usd")),
        context_percent=number((data.get("context_window") or {}).get("used_percentage")),
        limits=limits or None,
    )
    return {name: value for name, value in body.items() if value is not None}


def moved(old, new):
    """Claude Code calls this very often. Store only a change someone would notice."""

    def rough(body):
        limits = [(w["name"], int(w["used_percent"]), w.get("resets_at")) for w in body.get("limits") or []]
        return int(body.get("cost_usd", 0) / COST_STEP), body.get("model"), limits

    return old is None or rough(old) != rough(new)


def show(body):
    parts = [body.get("model")]
    parts += [f"{w['name']} {w['used_percent']:.0f}% used" for w in body.get("limits") or []]
    if "context_percent" in body:
        parts.append(f"context {body['context_percent']:.0f}%")
    if "cost_usd" in body:
        parts.append(f"${body['cost_usd']:.2f}")
    return ", ".join(filter(None, parts))


def has_store(folder):
    """Only a project that already uses AgentBoard gets readings."""
    found = subprocess.run(
        ["git", "-C", folder, "rev-parse", "--path-format=absolute", "--git-common-dir"],
        capture_output=True, text=True,
    )  # fmt: skip
    return found.returncode == 0 and (Path(found.stdout.rstrip("\n")) / "agentboard.sqlite").is_file()


def update(text):
    """Store a reading if it moved. Return the line Claude Code shows."""
    data = json.loads(text)
    body = reading(data)
    folder = (data.get("workspace") or {}).get("project_dir") or data.get("cwd") or "."
    if body.keys() - {"session", "model"} and has_store(folder):
        board = Board(folder)
        last = board.latest("meter", AGENT, body.get("session"))
        if moved(last, body):
            board.record(dict(body, v=2, type="meter", source="reported", agent=AGENT))
    return show(body)
