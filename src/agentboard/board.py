"""Run storage, event ingestion and review state."""

import json
import os
import secrets
import sqlite3
import subprocess
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import intent, privacy, watchlist
from .history import ID, Conflict, answers, check_seen, code_digest, modern, review_status, validate
from .history import REVIEW_STATES as STATES
from .repository import UNREADABLE, changes, composed, ignore_rules, last_commit, same, scope_id, snapshot, spelled


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def encode(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False)


def linked_name(folder):
    """Name a linked worktree without colliding with the main one."""
    return "linked/main" if folder == "main" else folder


def run_view(body):
    """Give version 2 events the fields the run page reads."""
    if body["v"] == 2:
        body["file"] = next(iter(body.get("files") or []), None)
        if body["type"] == "skill":
            body["summary"] = body["skill"]
    return body


def new_names(old, new):
    """IDs and versions of a finished run that change when plain hashes of secret-like
    files become keyed ones, so earlier reviews and tests still fit."""
    before, after = old
    if before == new[0] and after == new[1]:
        return {}
    paths = [p for p in before.keys() | after.keys() if not same(before.get(p), after.get(p))]
    result = {
        scope_id(p, before.get(p), after.get(p)): scope_id(p, new[0].get(p), new[1].get(p))
        for p in paths
    }
    for was, now in zip(old, new):
        result[code_digest(was)] = code_digest(now)
        # What proof.acceptance covers.
        changed = [{p: tree.get(p, dict(hash="")) for p in paths} for tree in (was, now)]
        result[code_digest(changed[0])] = code_digest(changed[1])
    return {was: now for was, now in result.items() if was != now}


def renamed(body, names):
    known = {f: body.get(f) for f in ("item", "version", "code")}
    return body | {f: names[v] for f, v in known.items() if isinstance(v, str) and v in names}


def hidden(text, names, key):
    """A stored event as this version would have stored it."""
    body = renamed(json.loads(text), names)
    if "snapshot" in body:
        body["snapshot"] = privacy.private(body["snapshot"], key)
    return body


def bare(tree):
    return {path: [entry["hash"], entry["mode"]] for path, entry in tree.items()}


def copy_store(db, path, worktree, key):
    """Copy one old store without the text of secret-like files. Any conflict raises,
    and the caller rolls back. A copy whose text was cleaned since is no conflict."""
    names = {}

    def clean_run(row):
        return (*row[:5], bare(privacy.private(json.loads(row[5]), key)))

    def clean_event(row):
        body = renamed(json.loads(row[3]), names)
        if "snapshot" in body:
            body["snapshot"] = bare(privacy.private(body["snapshot"], key))
        return (*row[:3], body)

    source = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        finals = source.execute(
            """SELECT baseline, json_extract(body,'$.snapshot') FROM runs JOIN events
            ON run=runs.id AND json_extract(body,'$.type')='finish'
            AND json_extract(body,'$.snapshot') IS NOT NULL"""
        )
        for old in finals:
            old = [json.loads(tree) for tree in old]
            names |= new_names(old, [privacy.private(tree, key) for tree in old])
        for row in source.execute(
            "SELECT id,task,started,scope,skills,baseline FROM runs ORDER BY rowid"
        ):
            mine = db.execute(
                "SELECT id,task,started,scope,skills,baseline,worktree FROM runs WHERE id=?",
                row[:1],
            ).fetchone()
            if mine and (clean_run(mine), mine[6]) != (clean_run(row), worktree):
                raise ValueError(f"run {row[0]} already exists with different content")
            if not mine:
                db.execute(
                    """INSERT INTO runs(id,task,started,scope,skills,baseline,worktree)
                    VALUES(?,?,?,?,?,?,?)""",
                    (*row[:5], encode(privacy.private(json.loads(row[5]), key)), worktree),
                )
        for row in source.execute("SELECT id,run,time,body FROM events ORDER BY rowid"):
            mine = db.execute(
                "SELECT id,run,time,body FROM records WHERE id=?", row[:1]
            ).fetchone()
            if mine and clean_event(mine) != clean_event(row):
                raise ValueError(f"event {row[0]} already exists with different content")
            if not mine:
                db.execute(
                    """INSERT INTO records(id,run,time,body,worktree,observed,imported)
                    VALUES(?,?,?,?,?,'{}',1)""",
                    (*row[:3], encode(hidden(row[3], names, key)), worktree),
                )
    finally:
        source.close()


class Board:
    """One store per repository, shared by all of its linked worktrees."""

    def __init__(self, path):
        def git(*args):
            return subprocess.check_output(["git", "-C", path, *args], text=True)

        def parse(*args):
            return Path(git("rev-parse", "--path-format=absolute", *args).rstrip("\n"))

        self.root = parse("--show-toplevel")
        self.git_dir = parse("--git-common-dir")
        self.db = self.git_dir / "agentboard.sqlite"
        own = parse("--git-dir")
        self.worktree = "main" if own == self.git_dir else linked_name(own.name)
        first = git("worktree", "list", "--porcelain").splitlines()[0]
        self.main_root = Path(first.removeprefix("worktree "))
        self.settled = {}  # evidence of finished runs
        self.names, self.named = {}, set()  # see new_names, and the runs it covers
        self.left_out = 0  # files the latest full snapshot left out
        self.prepare()
        with self.connect() as db:
            self.key = bytes.fromhex(db.execute("SELECT value FROM settings WHERE name='key'").fetchone()[0])
        self.copy_old_stores()

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.db, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def prepare(self):
        """Create the tables, moving events from the prototype's table if present."""
        with self.connect() as db:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master")}
            if {"records", "visits", "imports", "settings"} <= tables and "events" not in tables:
                return
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """CREATE TABLE IF NOT EXISTS runs(
                    id TEXT PRIMARY KEY, task TEXT, started TEXT, scope TEXT,
                    skills TEXT, baseline TEXT)"""
            )
            columns = {r["name"] for r in db.execute("PRAGMA table_info(runs)")}
            for name, kind in (("thread", "TEXT"), ("worktree", "TEXT DEFAULT 'main'"), ("cleaned", "TEXT")):
                if name not in columns:
                    db.execute(f"ALTER TABLE runs ADD COLUMN {name} {kind}")
            db.execute(
                """CREATE TABLE IF NOT EXISTS records(
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL,
                    run TEXT, time TEXT NOT NULL, body TEXT NOT NULL,
                    worktree TEXT NOT NULL, observed TEXT NOT NULL,
                    imported INTEGER NOT NULL DEFAULT 0)"""
            )
            db.execute("CREATE INDEX IF NOT EXISTS records_run ON records(run)")
            db.execute(
                """CREATE TABLE IF NOT EXISTS visits(
                    id INTEGER PRIMARY KEY, at TEXT, through_seq INTEGER, trees TEXT)"""
            )
            db.execute(
                """CREATE TABLE IF NOT EXISTS imports(
                    worktree TEXT PRIMARY KEY, stamp TEXT, warning TEXT)"""
            )
            db.execute("CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, value TEXT)")
            db.execute("INSERT OR IGNORE INTO settings VALUES('key',?)", (secrets.token_hex(32),))
            if db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='events'"
            ).fetchone():
                db.execute(
                    """INSERT INTO records(id,run,time,body,worktree,observed)
                    SELECT id,run,time,body,'main','{}' FROM events ORDER BY rowid"""
                )
                db.execute("DROP TABLE events")

    def copy_old_stores(self):
        """Copy history the prototype saved inside linked worktrees."""
        old = {
            linked_name(p.parent.name): p
            for p in sorted(self.git_dir.glob("worktrees/*/agentboard.sqlite"))
        }
        with self.connect() as db:
            known = {r["worktree"]: r["stamp"] for r in db.execute("SELECT * FROM imports")}
        for gone in known.keys() - old.keys():
            with self.connect() as db:
                db.execute("DELETE FROM imports WHERE worktree=?", (gone,))
        for name, path in old.items():
            info = path.stat()
            stamp = f"{info.st_size}/{info.st_mtime_ns}"
            if known.get(name) == stamp:
                continue
            warning = None
            try:
                with self.connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    copy_store(db, path, name, self.key)
            except (ValueError, TypeError, KeyError, AttributeError, sqlite3.DatabaseError) as error:
                warning = f"History in worktree {name} was not copied: {error}"
            with self.connect() as db:
                db.execute(
                    "INSERT OR REPLACE INTO imports VALUES(?,?,?)", (name, stamp, warning)
                )

    def warnings(self):
        with self.connect() as db:
            return [
                r[0]
                for r in db.execute(
                    "SELECT warning FROM imports WHERE warning IS NOT NULL ORDER BY worktree"
                )
            ]

    def root_of(self, worktree):
        """The folder of a worktree, or None if it no longer exists."""
        if worktree == "main":
            root = self.root if self.worktree == "main" else self.main_root
            return root if root.is_dir() else None
        admin = self.git_dir / "worktrees" / worktree.removeprefix("linked/")
        try:
            pointer = (admin / "gitdir").read_text().rstrip("\n")
        except OSError:
            return None
        root = (admin / pointer).parent
        return root.resolve() if (root / ".git").exists() else None

    def snapshot(self, root, only=None):
        tree = snapshot(root, only, self.key)
        if only is None:
            self.left_out = tree.left_out
        return tree

    def stored(self, text):
        """Read a stored tree. Older versions kept the text of secret-like files."""
        return privacy.private(json.loads(text), self.key)

    def start(self, task, scope=(), skills=(), thread=None, key=None, at=None):
        if thread is not None and not ID.fullmatch(thread):
            raise ValueError("Invalid thread ID")
        key = key or uuid.uuid4().hex[:12]
        values = (
            key, task, at or now(), encode(scope), encode(skills),
            encode(self.snapshot(self.root)), thread, self.worktree,
        )  # fmt: skip
        with self.connect() as db:
            db.execute(
                """INSERT INTO runs(id,task,started,scope,skills,baseline,thread,worktree)
                VALUES(?,?,?,?,?,?,?,?)""",
                values,
            )
        return key

    def run_row(self, run):
        with self.connect() as db:
            row = db.execute("SELECT * FROM runs WHERE id=?", (run,)).fetchone()
        if not row:
            raise ValueError("Unknown run")
        return row

    def position(self):
        """The number of the newest record, to pass as `after` when saving."""
        with self.connect() as db:
            return db.execute("SELECT coalesce(max(seq), 0) FROM records").fetchone()[0]

    def append(self, run, body, key=None, at=None, after=None):
        """Store one event. Repeating an ID with the same body changes nothing.

        With `after`, refuse if another process saved an answer about the same subject
        since that position. This closes the gap between checking and saving.
        """
        worktree = self.run_row(run)["worktree"] if run else self.worktree
        root, file = self.root_of(worktree), body.get("file")
        if root and body.get("files"):
            body = dict(body, files=[spelled(root, path) for path in body["files"]])
        elif root and file:
            body = dict(body, file=spelled(root, file))
        observed = self.observe(worktree, body.get("files") or ([body["file"]] if file else []))
        key = key or uuid.uuid4().hex
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT run, body FROM records WHERE id=?", (key,)
            ).fetchone()
            if existing:
                # A file that is gone by now keeps the spelling of the report.
                if existing["run"] != run or composed(
                    json.dumps(json.loads(existing["body"]), sort_keys=True, ensure_ascii=False)
                ) != composed(json.dumps(body, sort_keys=True, ensure_ascii=False)):
                    raise ValueError("Event ID already used")
                return key
            for name in ("item", "target", "requirement", "proposal"):
                if after is not None and body.get(name) and db.execute(
                    "SELECT 1 FROM records WHERE seq>? AND json_extract(body,'$.type')=?"
                    f" AND json_extract(body,'$.{name}')=?",
                    (after, body["type"], body[name]),
                ).fetchone():  # fmt: skip
                    raise Conflict("Another answer was saved at the same moment")
            if (
                run
                and body["type"] != "review"
                and db.execute(
                    "SELECT 1 FROM records WHERE run=? AND json_extract(body,'$.type')='finish'",
                    (run,),
                ).fetchone()
            ):
                raise ValueError("Run already finished")
            db.execute(
                """INSERT INTO records(id,run,time,body,worktree,observed)
                VALUES(?,?,?,?,?,?)""",
                (key, run, at or now(), encode(body), worktree, encode(observed)),
            )
        return key

    def observe(self, worktree, files):
        """Hash reported files now. None means missing, an absent key means unknown."""
        root = self.root_of(worktree)
        if not files or not root:
            return {}
        seen, ignored = self.snapshot(root, set(files)), ignore_rules(root)
        result = {p: e["hash"] for p, e in seen.items() if e["hash"] != UNREADABLE}
        for path in files:
            if ignored and ignored(path):
                continue
            target = root / path
            inside = target.parent.resolve().is_relative_to(root.resolve())
            if path not in seen and inside and not os.path.lexists(target):
                result[path] = None
        return result

    def record(self, body, key=None, at=None, after=None):
        """Store a project event, version 2 of the contract."""
        validate(body)
        if key is not None and not ID.fullmatch(key):
            raise ValueError("Invalid event ID")
        return self.append(body.get("run"), body, key, at, after)

    def known_names(self):
        """`new_names` of all finished runs, worked out once per run."""
        with self.connect() as db:
            done = db.execute(
                """SELECT run, baseline, json_extract(body,'$.snapshot') FROM records
                JOIN runs ON run=runs.id WHERE json_extract(body,'$.type')='finish'
                AND json_extract(body,'$.snapshot') IS NOT NULL AND run NOT IN (SELECT value FROM json_each(?))""",
                (encode(sorted(self.named)),),
            ).fetchall()
        for run, *old in done:
            new = [self.stored(tree) for tree in old]
            self.names |= new_names([json.loads(tree) for tree in old], new)
            self.named.add(run)
        return self.names

    def records(self):
        """All events in order, without file snapshots."""
        names = self.known_names()
        with self.connect() as db:
            return [
                dict(
                    seq=r["seq"],
                    id=r["id"],
                    received_at=r["time"],
                    worktree=r["worktree"],
                    observed={
                        path: privacy.keyed(path, digest, self.key)
                        for path, digest in json.loads(r["observed"]).items()
                    },
                    imported=bool(r["imported"]),
                    body=modern(renamed(json.loads(r["body"]), names), r["run"]),
                )
                for r in db.execute(
                    """SELECT seq,id,run,time,worktree,observed,imported,
                    json_remove(body,'$.snapshot') AS body FROM records ORDER BY seq"""
                )
            ]

    def latest(self, kind, agent, session=None):
        """The newest body of this type from one agent and session, or None."""
        with self.connect() as db:
            row = db.execute(
                """SELECT body FROM records WHERE json_extract(body,'$.type')=?
                AND json_extract(body,'$.agent')=? AND json_extract(body,'$.session') IS ?
                ORDER BY seq DESC LIMIT 1""",
                (kind, agent, session),
            ).fetchone()
        return row and json.loads(row[0])

    def runs(self):
        """All runs, newest first."""
        with self.connect() as db:
            return [
                dict(r)
                for r in db.execute(
                    """SELECT id,task,started,thread,worktree,cleaned FROM runs
                    ORDER BY datetime(started) DESC, rowid DESC"""
                )
            ]

    def trees(self):
        """Live files of every covered worktree that still exists."""
        visit = self.last_visit()
        with self.connect() as db:
            names = {r[0] for r in db.execute(
                "SELECT worktree FROM runs UNION SELECT worktree FROM records"
            )}  # fmt: skip
        roots = {n: self.root_of(n) for n in sorted(names | {"main", self.worktree, *(visit or {}).get("trees", ())})}
        return {name: self.snapshot(root) for name, root in roots.items() if root}

    def uncommitted(self, trees):
        """Changes since the last commit, for a worktree where no run was started."""
        tree, root = trees.get(self.worktree), self.root_of(self.worktree)
        if tree is None or not root:
            return None
        before = last_commit(root, tree, self.key)
        files, _ = changes(before, tree, [])
        return dict(baseline=before, current=tree, files=files, worktree=self.worktree)

    def baseline(self, run=None):
        """What the current work started from: this run, else the last commit."""
        if run:
            return self.stored(self.run_row(run)["baseline"])
        root = self.root_of(self.worktree)
        return last_commit(root, self.snapshot(root), self.key)

    def evidence(self, trees):
        """Compare each run with its baseline, oldest first.

        Unavailable runs have None for current. A finished run never changes, so its
        result is kept in memory.
        """
        with self.connect() as db:
            rows = db.execute(
                """SELECT runs.*, (SELECT json_extract(body,'$.snapshot') FROM records
                WHERE run=runs.id AND json_extract(body,'$.type')='finish'
                ORDER BY seq LIMIT 1) AS final,
                (SELECT time FROM records WHERE run=runs.id
                AND json_extract(body,'$.type')='finish' ORDER BY seq LIMIT 1) AS finished
                FROM runs ORDER BY datetime(started), rowid"""
            ).fetchall()
        result = {}
        for row in rows:
            kept = self.settled.get(row["id"])
            if kept and kept["cleaned"] == row["cleaned"]:
                result[row["id"]] = self.settled[row["id"]]
                continue
            before = self.stored(row["baseline"])
            after = self.stored(row["final"]) if row["final"] else trees.get(row["worktree"])
            files, items, extra = [], [], 0
            if after is not None:
                old, new, extra = privacy.aligned(before, after)
                files, items = changes(old, new, json.loads(row["scope"]), row["cleaned"])
            result[row["id"]] = dict(
                baseline=before, current=after, files=files, items=items,
                finished=row["finished"], skills=json.loads(row["skills"]),
                worktree=row["worktree"], cleaned=row["cleaned"], unhidden=extra,
            )  # fmt: skip
            if row["final"]:
                self.settled[row["id"]] = result[row["id"]]
        return result

    def save_visit(self, through_seq, trees, at=None):
        """Remember what the user has seen. An older page cannot move this back."""
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            newest = db.execute("SELECT coalesce(max(seq),0) FROM records").fetchone()[0]
            if type(through_seq) is not int or not 0 <= through_seq <= newest:
                raise ValueError("Unknown sequence number")
            last = db.execute("SELECT max(through_seq) FROM visits").fetchone()[0]
            if last is None or through_seq >= last:
                db.execute(
                    "INSERT INTO visits(at,through_seq,trees) VALUES(?,?,?)",
                    (at or now(), through_seq, encode(trees)),
                )
        return self.last_visit()

    def last_visit(self):
        with self.connect() as db:
            row = db.execute("SELECT * FROM visits ORDER BY id DESC LIMIT 1").fetchone()
        return row and dict(
            at=row["at"], through_seq=row["through_seq"],
            trees={
                name: {path: privacy.keyed(path, digest, self.key) for path, digest in tree.items()}
                for name, tree in json.loads(row["trees"]).items()
            },
        )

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

    def finish(self, run, key=None, at=None):
        root = self.root_of(self.run_row(run)["worktree"])
        if not root:
            raise ValueError("The worktree of this run no longer exists")
        tree = self.snapshot(root)
        body = dict(v=1, type="finish", source="observed", snapshot=tree, left_out=tree.left_out)
        self.append(run, body, key, at)

    def review(self, run, item, state, note, version=None, seen=None):
        """Store a review of an item as this run shows it. A finished run is frozen.

        The server always passes the version its page showed. Without one nothing is
        compared, and the review counts as given for an unknown version.
        """
        after = None if version is None else self.position()
        if state not in STATES or not isinstance(note, str):
            raise ValueError("Invalid review")
        found = next((i for i in self.read(run)["items"] if i["id"] == item), None)
        if not found:
            if item.startswith(("scope/", "skill/")):
                raise Conflict("The evidence changed since this page was loaded")
            raise ValueError("Unknown review item")
        body = dict(
            v=1, type="review", source="review", item=item, state=state, summary=note
        )
        if version is not None:
            if version != found["version"]:
                raise Conflict("The evidence changed since this page was loaded")
            check_seen(found["answers"], seen)
            body["version"] = version
        return self.append(run, body, after=after)

    def read(self, key=None):
        runs = self.runs()
        if not runs:
            raise ValueError("Start a run first")
        if not key:
            here = [r for r in runs if r["worktree"] == self.worktree]
            key = (here or runs)[0]["id"]
        row, names = self.run_row(key), self.known_names()
        with self.connect() as db:
            events = [
                dict(run_view(renamed(json.loads(r["body"]), names)), id=r["id"], time=r["time"])
                for r in db.execute(
                    "SELECT * FROM records WHERE run=? ORDER BY seq", (key,)
                )
            ]
        end = next((e for e in events if e["type"] == "finish"), None)
        records = self.records()
        root = self.root_of(row["worktree"])
        scope, skills = json.loads(row["scope"]), json.loads(row["skills"])
        files, items, unavailable, omitted, trees = [], [], None, None, {}
        if end or root:
            if end:
                current = privacy.private(end.pop("snapshot"), self.key)
                omitted = end.pop("left_out", 0)
            else:
                current = self.snapshot(root)
                omitted = current.left_out
            trees = {row["worktree"]: current}
            before, current, extra = privacy.aligned(self.stored(row["baseline"]), current)
            omitted += extra
            files, items = changes(before, current, scope, row["cleaned"])
        else:
            unavailable = "The worktree of this run was removed. Its changes are unknown."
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
        # The version and the answers of an item are calculated as on the board.
        for item in items:
            item["version"] = version = watchlist.shared_version(item["id"])
            item["review"] = review_status(version, records, item=item["id"])
            item["answers"] = answers(version, records, item=item["id"])
        reports = {r["id"]: r for r in records}
        accepted = intent.accepted_versions(records)
        for e in events:
            if e["type"] in ("assessment", "decision"):
                shown, _ = intent.standing(reports[e["id"]], trees, accepted, records)
                del shown["files"]
                items.append(e | shown)
        usage = [e["tokens"] for e in events if e["type"] == "usage"]
        return dict(
            project=self.main_root.name,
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
            worktree=row["worktree"],
            unavailable=unavailable,
            left_out=omitted,
            text_removed=row["cleaned"],
        )
