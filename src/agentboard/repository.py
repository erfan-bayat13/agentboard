"""Compare Git-visible working files, including uncommitted and untracked work."""

import ast
import difflib
import hashlib
import os
import secrets
import stat
import subprocess
from pathlib import Path

from . import cfamily
from .privacy import IGNORE, NOT_STORED, UNREADABLE, composed, keyed, left_out, rules, secret

MANIFESTS = {
    "package.json",
    "pyproject.toml",
    "requirements.txt",
    "Cargo.toml",
    "go.mod",
    "pom.xml",
}
MAX_TEXT = 256 * 1024
MAX_TOTAL = 16 * 1024 * 1024
# Files tools write by themselves. They count only if Git tracks them. Otherwise running a
# test would look like a change, in a project without a complete .gitignore.
GENERATED = ("__pycache__/", "*.py[co]", ".pytest_cache/", ".mypy_cache/", ".ruff_cache/", ".DS_Store")
UNTRACKED = ["--others", "--exclude-standard", *("--exclude=" + name for name in GENERATED)]
NO_KEY = secrets.token_bytes(32)  # without a store, hashes of secrets fit this process only


class Tree(dict):
    """Files by path. `left_out` counts existing files the ignore file covers."""

    left_out = 0


def ignore_rules(root):
    """The user's ignore patterns. If they cannot be read, nothing may be stored."""
    path = root / IGNORE
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_TEXT:
            raise ValueError(f"{IGNORE} must be a small regular file")
        return rules(path.read_text("utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f"{IGNORE} cannot be read: {error}") from None


def visible(root):
    """The paths Git tracks or would track, as bytes."""
    command = ["git", "-c", "core.fsmonitor=false", "ls-files", "-z"]
    command += ["--cached", *UNTRACKED]
    return list(filter(None, subprocess.check_output(command, cwd=root).split(b"\0")))


def spelled(root, path):
    """The path as Git spells it, if only the form of its accents differs."""
    if path.isascii():
        return path
    known = [os.fsdecode(name) for name in visible(root)]
    if path in known:
        return path
    for name in known:
        try:
            if composed(name) == composed(path) and (root / name).samefile(root / path):
                return name
        except OSError:
            continue
    return path


def snapshot(root, only=None, key=NO_KEY):
    """Read Git-visible files, or just the named ones. Secret-like files get a hash
    made with `key` and never any text."""
    paths = visible(root)
    files, ignored = Tree(), ignore_rules(root)
    paths.append(IGNORE.encode())  # even if Git ignores it, so changed patterns are seen
    remaining = MAX_TOTAL
    for name in sorted(set(paths)):
        rel = os.fsdecode(name)
        if only is not None and rel not in only:
            continue
        path, info = root / rel, None
        if ignored and ignored(rel):
            files.left_out += os.path.lexists(path)
            continue
        if not path.parent.resolve().is_relative_to(root):
            continue
        try:
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode):
                digest = hashlib.sha256(os.fsencode(os.readlink(path))).hexdigest()
                files[rel] = dict(hash=keyed(rel, digest, key), mode=info.st_mode)
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
                raw = stream.read(min(MAX_TEXT, remaining) + 1)
                digest = hashlib.sha256(raw)
                for chunk in iter(lambda: stream.read(65536), b""):
                    digest.update(chunk)
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError:
            files[rel] = dict(hash=UNREADABLE, mode=info.st_mode if info else 0)
            continue
        digest = keyed(rel, digest.hexdigest(), key)
        entry = files[rel] = dict(hash=digest, mode=info.st_mode)
        if secret(rel):
            continue
        if len(raw) <= min(MAX_TEXT, remaining) and b"\0" not in raw:
            try:
                entry["text"] = raw.decode()
                remaining -= len(raw)
            except UnicodeDecodeError:
                pass
    return files


def last_commit(root, tree, key=NO_KEY):
    """The files as last committed. `tree` is the current snapshot of `root`, made with
    the same key."""

    def git(*args, **options):
        command = ["git", "-c", "core.fsmonitor=false", *args]
        return subprocess.run(command, cwd=root, capture_output=True, **options)

    changed = git("diff", "--name-only", "--no-renames", "--no-ext-diff", "-z", "HEAD")
    if changed.returncode:  # No commit yet, so everything is new.
        return {}
    added = git("ls-files", "-z", *UNTRACKED).stdout
    result, remaining = dict(tree), MAX_TOTAL
    for name in filter(None, added.split(b"\0")):
        result.pop(os.fsdecode(name), None)
    for name in filter(None, changed.stdout.split(b"\0")):
        path = os.fsdecode(name)
        if left_out(tree, path):
            continue
        result.pop(path, None)
        # `./` would be relative to the current folder, so the path stays as it is.
        found = git("cat-file", "blob", b"HEAD:" + name)
        if found.returncode:
            continue
        raw = found.stdout
        digest = keyed(path, hashlib.sha256(raw).hexdigest(), key)
        entry = dict(hash=digest, mode=tree.get(path, {}).get("mode", 0))
        if not secret(path) and len(raw) <= min(MAX_TEXT, remaining) and b"\0" not in raw:
            try:
                entry["text"] = raw.decode()
                remaining -= len(raw)
            except UnicodeDecodeError:
                pass
        result[path] = entry
    return result


def functions(text):
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return None
    result = {}

    def visit(node, prefix=""):
        for child in ast.iter_child_nodes(node):
            name = prefix
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name += child.name + "."
                if not isinstance(child, ast.ClassDef):
                    result[name[:-1]] = ast.dump(child)
            visit(child, name)

    try:
        visit(tree)
    except RecursionError:
        return None
    return result


def same(old, new):
    """Compare two entries by hash and mode, since the text may have been removed."""
    return old == new or bool(
        old and new and (old["hash"], old["mode"]) == (new["hash"], new["mode"])
    )


def scope_id(path, old, new):
    """Identify one change outside the scope by its content."""
    sides = (old and old["hash"], new and new["hash"], old and old["mode"], new and new["mode"])
    return "scope/" + hashlib.sha256(repr((path, *sides)).encode()).hexdigest()


def changes(before, after, scope, removed=None):
    """`removed` is when the source text was removed from the store, if it was."""
    files, items = [], []
    scope = [composed(s) for s in scope]
    for path in sorted(before.keys() | after.keys()):
        old, new = before.get(path), after.get(path)
        if same(old, new):
            continue
        p = Path(path)
        tags = []
        if p.name in MANIFESTS:
            tags.append("manifest")
        if (
            {"test", "tests"} & set(p.parts)
            or p.name.startswith("test_")
            or p.name.endswith("_test.py")
            or ".test." in p.name
        ):
            tags.append("test")
        if scope and not any(
            composed(path) == s.rstrip("/") or composed(path).startswith(s.rstrip("/") + "/") or s == "."
            for s in scope
        ):
            tags.append("outside scope")
            items.append(
                dict(
                    id=scope_id(path, old, new),
                    source="observed",
                    file=path,
                    summary=f"{path} is outside the declared scope",
                )
            )
        file = dict(
            path=path,
            tags=tags,
            status="added" if not old else "deleted" if not new else "modified",
            diff=None,
            functions=None,
            kernels=[],
            added=None,
            removed=None,
            note=None,
        )
        files.append(file)
        a, b = [entry.get("text") if entry else "" for entry in (old, new)]
        if a is None or b is None:
            if secret(path):
                file["note"] = NOT_STORED
            elif any(entry and entry.get("removed") for entry in (old, new)):
                file["note"] = f"Source text removed{f' on {removed[:10]}' if removed else ''}."
            continue
        lines = list(
            difflib.unified_diff(a.splitlines(True), b.splitlines(True), path, path)
        )
        file.update(
            diff="\n".join(line.rstrip("\n") for line in lines),
            added=sum(line.startswith("+") for line in lines[2:]),
            removed=sum(line.startswith("-") for line in lines[2:]),
        )
        if p.suffix == ".py":
            left, right = functions(a), functions(b)
            if left is not None and right is not None:
                file["functions"] = sorted(
                    k for k in left.keys() | right.keys() if left.get(k) != right.get(k)
                )
        elif cfamily.handles(path) and (found := cfamily.changed(a, b)):
            file["functions"], file["kernels"] = found
    return files, items
