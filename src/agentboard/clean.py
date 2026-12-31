"""`agentboard clean`: say what the store holds and remove stored source text on request.

Nothing here runs by itself. Without --yes nothing changes.
"""

import json
import sqlite3
from datetime import datetime, timedelta, timezone

from . import privacy
from .board import encode, new_names, now, renamed
from .history import moment


def size(count):
    for unit in ("bytes", "KB", "MB"):
        if count < 1000 or unit == "MB":
            return f"{count:,.0f} {unit}" if unit == "bytes" else f"{count:,.1f} {unit}"
        count /= 1000


def plural(count, one):
    return f"{count:,} {one if count == 1 else one + 's'}"


def texts(trees):
    """Stored text per file, without the ignore file, which is kept."""
    found = {}
    for tree in trees:
        for path, entry in tree.items():
            if path != privacy.IGNORE and "text" in entry:
                found[path] = found.get(path, 0) + len(entry["text"].encode())
    return found


def runs(db):
    """Each run with its stored trees: the start, and the end if it finished."""
    ends = {
        r["run"]: r
        for r in db.execute(
            """SELECT seq, run, time FROM records
            WHERE json_extract(body,'$.type')='finish' ORDER BY seq DESC"""
        )
    }
    for key in [r[0] for r in db.execute("SELECT id FROM runs ORDER BY datetime(started), rowid")]:
        row = db.execute("SELECT id, task, scope, baseline FROM runs WHERE id=?", (key,)).fetchone()
        end, body = ends.get(key), None
        trees = [json.loads(row["baseline"])]
        if end:
            body = json.loads(db.execute("SELECT body FROM records WHERE seq=?", (end["seq"],)).fetchone()[0])
            if "snapshot" in body:
                trees.append(body["snapshot"])
        yield dict(id=key, task=row["task"], end=end, body=body, trees=trees, texts=texts(trees))


def survey(db, days):
    """What the store holds, as counts, and which runs are old enough to clean."""
    limit = datetime.now(timezone.utc) - timedelta(days=days)
    found = dict(runs=0, open=0, bytes=0, old=[], secrets={}, hashes=0)
    for run in runs(db):
        found["runs"] += 1
        found["open"] += not run["end"]
        total = sum(run["texts"].values())
        found["bytes"] += total
        for path in filter(privacy.secret, run["texts"]):
            found["secrets"].setdefault(path, []).append(run["id"])
        found["hashes"] += sum(
            privacy.keyed(path, entry["hash"], b"") != entry["hash"]
            for tree in run["trees"] for path, entry in tree.items()
        )  # fmt: skip
        if total and run["end"] and moment(run["end"]["time"]) <= limit:
            found["old"].append(
                dict(id=run["id"], task=run["task"], end=run["end"]["time"], bytes=total, files=len(run["texts"]))
            )
    found["records"] = db.execute("SELECT count(*) FROM records").fetchone()[0]
    return found


def bytes_on_disk(board):
    return sum(p.stat().st_size for p in board.git_dir.glob(board.db.name + "*") if p.is_file())


def describe(board, found, days, secret):
    lines = [
        f"Store: {board.db}, {size(bytes_on_disk(board))}",
        f"It holds {plural(found['runs'], 'run')} ({found['open']} open), {plural(found['records'], 'record')} "
        f"and {size(found['bytes'])} of source text.",
        "",
        f"Finished more than {plural(days, 'day')} ago, with source text: {plural(len(found['old']), 'run')}",
    ]
    lines += [
        f"  {run['id']}  finished {run['end'][:10]}, {plural(run['files'], 'file')}, {size(run['bytes'])}: {run['task']}"
        for run in found["old"]
    ]
    if found["old"]:
        lines += [
            "  Lost for good: their diffs, line counts, names of changed functions and automatic findings.",
            "  Kept: tasks, file names, hashes, decisions, tests, reviews and requirements.",
        ]
    if found["secrets"] or found["hashes"]:
        lines += ["", f"Files that look like secrets, stored by an earlier version: {plural(len(found['secrets']), 'file')} with text"]
        lines += [f"  {path}  in {plural(len(ids), 'run')}" for path, ids in sorted(found["secrets"].items())]
        lines += [
            "  Their text is removed from every run, open ones too, and their hashes are replaced by keyed ones."
            if secret else "  Add --secrets to remove their text from every run, open ones too."
        ]  # fmt: skip
    if old := sorted(board.git_dir.glob("worktrees/*/agentboard.sqlite")):
        lines += ["", "Old stores of the first prototype. This command never changes them. Delete them yourself if you no longer need them:"]
        lines += [f"  {path}" for path in old]
    return "\n".join(lines)


def remove(db, key, found, secret):
    """Rewrite the rows inside the caller's transaction."""
    old, names = {run["id"] for run in found["old"]}, {}
    for run in runs(db):
        trees = run["trees"]
        if secret:
            trees = [privacy.private(tree, key) for tree in trees]
            if len(trees) == 2:
                names |= new_names(run["trees"], trees)
        if run["id"] in old:
            trees = [privacy.cut(tree) for tree in trees]
            db.execute("UPDATE runs SET cleaned=? WHERE id=?", (now(), run["id"]))
        if trees[0] != run["trees"][0]:
            db.execute("UPDATE runs SET baseline=? WHERE id=?", (encode(trees[0]), run["id"]))
        if trees[1:] != run["trees"][1:]:
            body = dict(run["body"], snapshot=trees[1])
            db.execute("UPDATE records SET body=? WHERE seq=?", (encode(body), run["end"]["seq"]))
    if not secret:
        return

    def rekeyed(hashes):
        return {path: privacy.keyed(path, digest, key) for path, digest in hashes.items()}

    for row in db.execute(
        "SELECT seq, observed, json_remove(body,'$.snapshot') AS body FROM records"
    ).fetchall():
        seen, body = json.loads(row["observed"]), json.loads(row["body"])
        if rekeyed(seen) != seen:
            db.execute("UPDATE records SET observed=? WHERE seq=?", (encode(rekeyed(seen)), row["seq"]))
        if body["type"] != "finish" and renamed(body, names) != body:
            db.execute("UPDATE records SET body=? WHERE seq=?", (encode(renamed(body, names)), row["seq"]))
    for row in db.execute("SELECT id, trees FROM visits").fetchall():
        trees = json.loads(row["trees"])
        new = {name: rekeyed(tree) for name, tree in trees.items()}
        if new != trees:
            db.execute("UPDATE visits SET trees=? WHERE id=?", (encode(new), row["id"]))


def shrink(db):
    """Rebuild the file without its free pages. Return why that failed, or None."""
    try:
        db.execute("VACUUM")
        if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
            return "its write-ahead log is in use"
    except sqlite3.OperationalError as error:
        return str(error)
    return None


def run(board, days=30, secret=False, yes=False):
    """Print the preview, or clean. Return the exit code."""
    if days < 0:
        raise ValueError("--older-than cannot be negative")
    with board.connect() as db:
        if not yes:
            print(describe(board, survey(db, days), days, secret))
            print("\nNothing was changed. Add --yes to remove what is listed above.")
            return 0
        db.execute("PRAGMA secure_delete=ON")
        # Choosing and removing in one transaction, so nothing changes in between.
        db.execute("BEGIN IMMEDIATE")
        found = survey(db, days)
        print(describe(board, found, days, secret), flush=True)
        remove(db, board.key, found, secret)
        db.commit()
        problem = shrink(db)
    done = f"Removed the source text of {plural(len(found['old']), 'run')}"
    done += f" and of {plural(len(found['secrets']), 'secret-like file')}" if secret else ""
    print(f"\n{done}. The store now takes {size(bytes_on_disk(board))}.")
    if problem:
        print(
            f"The file could not be rebuilt, because {problem}. Traces of old text may remain in it. "
            "Close other AgentBoard windows and run this again."
        )
        return 1
    return 0
