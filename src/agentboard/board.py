"""Run storage, event ingestion and review state."""

import json
import sqlite3
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .repository import changes, snapshot

STATES = ("pending", "accepted", "revision requested", "dismissed")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def encode(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False)


class Board:
    def __init__(self, path):
        def git(*args):
            return subprocess.check_output(
                ["git", "-C", path, "rev-parse", *args], text=True
            ).rstrip("\n")

        self.root = Path(git("--show-toplevel"))
        self.db = Path(git("--absolute-git-dir")) / "agentboard.sqlite"
        with self.connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS runs(
                    id TEXT PRIMARY KEY, task TEXT, started TEXT, scope TEXT, skills TEXT, baseline TEXT);
                CREATE TABLE IF NOT EXISTS events(
                    id TEXT PRIMARY KEY, run TEXT, time TEXT, body TEXT);
                CREATE INDEX IF NOT EXISTS by_run ON events(run);
            """
            )

    def connect(self):
        db = sqlite3.connect(self.db, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def start(self, task, scope=(), skills=()):
        key = uuid.uuid4().hex[:12]
        with self.connect() as db:
            db.execute(
                "INSERT INTO runs VALUES(?,?,?,?,?,?)",
                (
                    key,
                    task,
                    now(),
                    encode(scope),
                    encode(skills),
                    encode(snapshot(self.root)),
                ),
            )
        return key

    def append(self, run, body, key=None):
        key = key or uuid.uuid4().hex
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM runs WHERE id=?", (run,)).fetchone():
                raise ValueError("Unknown run")
            existing = db.execute(
                "SELECT run, body FROM events WHERE id=?", (key,)
            ).fetchone()
            if existing:
                if tuple(existing) != (run, encode(body)):
                    raise ValueError("Event ID already used")
                return key
            if (
                body["type"] != "review"
                and db.execute(
                    "SELECT 1 FROM events WHERE run=? AND json_extract(body,'$.type')='finish'",
                    (run,),
                ).fetchone()
            ):
                raise ValueError("Run already finished")
            db.execute(
                "INSERT INTO events VALUES(?,?,?,?)", (key, run, now(), encode(body))
            )
        return key

    def report(self, run, kind, agent, summary, file=None, tokens=None, key=None):
        if key is not None and (not key or "/" in key):
            raise ValueError("Provide a nonempty ID without slashes")
        if kind not in ("decision", "assessment", "skill", "usage", "test", "progress"):
            raise ValueError("Unknown event type")
        if not summary.strip() or not agent.strip():
            raise ValueError("Agent and summary required")
        if kind == "usage":
            if type(tokens) is not int or not 0 <= tokens <= 2**53 - 1:
                raise ValueError("Usage requires a nonnegative integer token delta")
        elif tokens is not None:
            raise ValueError("Only usage events take tokens")
        return self.append(
            run,
            dict(
                v=1,
                type=kind,
                source="reported",
                agent=agent,
                summary=summary,
                file=file,
                tokens=tokens,
            ),
            key,
        )

    def finish(self, run):
        self.append(
            run,
            dict(v=1, type="finish", source="observed", snapshot=snapshot(self.root)),
        )

    def review(self, run, item, state, note):
        if state not in STATES or not isinstance(note, str):
            raise ValueError("Invalid review")
        if item not in {i["id"] for i in self.read(run)["items"]}:
            raise ValueError("Unknown review item")
        self.append(
            run,
            dict(
                v=1,
                type="review",
                source="review",
                item=item,
                state=state,
                summary=note,
            ),
        )

    def read(self, key=None):
        with self.connect() as db:
            db.execute("BEGIN")
            runs = [
                dict(r)
                for r in db.execute(
                    "SELECT id,task,started FROM runs ORDER BY rowid DESC"
                )
            ]
            if not runs:
                raise ValueError("Start a run first")
            key = key or runs[0]["id"]
            row = db.execute("SELECT * FROM runs WHERE id=?", (key,)).fetchone()
            if not row:
                raise ValueError("Unknown run")
            events = [
                dict(json.loads(r["body"]), id=r["id"], time=r["time"])
                for r in db.execute(
                    "SELECT * FROM events WHERE run=? ORDER BY rowid", (key,)
                )
            ]
        end = next((e for e in events if e["type"] == "finish"), None)
        current = end.pop("snapshot") if end else snapshot(self.root)
        scope, skills = json.loads(row["scope"]), json.loads(row["skills"])
        files, items = changes(json.loads(row["baseline"]), current, scope)
        used = {e["summary"] for e in events if e["type"] == "skill"}
        for skill in skills:
            if skill not in used:
                items.append(
                    dict(
                        id="skill/" + skill,
                        source="coverage",
                        summary=f"No usage reported for {skill}",
                    )
                )
        reviews = {}
        for e in events:
            if e["type"] in ("assessment", "decision"):
                items.append(e.copy())
            if e["type"] == "review":
                reviews[e["item"]] = e
        for item in items:
            item["review"] = reviews.get(item["id"], {"state": "pending"})
        usage = [e["tokens"] for e in events if e["type"] == "usage"]
        return dict(
            project=self.root.name,
            runs=runs,
            run=key,
            scope=scope,
            skills=skills,
            finished=end and end["time"],
            events=events,
            files=files,
            items=items,
            tokens=sum(usage) if usage else None,
            states=STATES,
        )
