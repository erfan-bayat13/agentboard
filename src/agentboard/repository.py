"""Compare Git-visible working files, including uncommitted and untracked work."""

import ast
import difflib
import hashlib
import os
import stat
import subprocess
from pathlib import Path

from . import cfamily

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
UNREADABLE = "unreadable"  # stands in for the hash of a file that cannot be read


def snapshot(root, only=None):
    """Read Git-visible files, or just the named ones."""
    paths = subprocess.check_output(
        [
            "git",
            "-c",
            "core.fsmonitor=false",
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
        ],
        cwd=root,
    ).split(b"\0")
    files = {}
    remaining = MAX_TOTAL
    for name in sorted(set(filter(None, paths))):
        rel = os.fsdecode(name)
        if only is not None and rel not in only:
            continue
        path, info = root / rel, None
        if not path.parent.resolve().is_relative_to(root):
            continue
        try:
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode):
                digest = hashlib.sha256(os.fsencode(os.readlink(path))).hexdigest()
                files[rel] = dict(hash=digest, mode=info.st_mode)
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
        entry = files[rel] = dict(hash=digest.hexdigest(), mode=info.st_mode)
        if len(raw) <= min(MAX_TEXT, remaining) and b"\0" not in raw:
            try:
                entry["text"] = raw.decode()
                remaining -= len(raw)
            except UnicodeDecodeError:
                pass
    return files


def last_commit(root, tree):
    """The files as last committed. `tree` is the current snapshot of `root`."""

    def git(*args, **options):
        command = ["git", "-c", "core.fsmonitor=false", *args]
        return subprocess.run(command, cwd=root, capture_output=True, **options)

    changed = git("diff", "--name-only", "--no-renames", "--no-ext-diff", "-z", "HEAD")
    if changed.returncode:  # No commit yet, so everything is new.
        return {}
    added = git("ls-files", "-z", "--others", "--exclude-standard").stdout
    result, remaining = dict(tree), MAX_TOTAL
    for name in filter(None, added.split(b"\0")):
        result.pop(os.fsdecode(name), None)
    for name in filter(None, changed.stdout.split(b"\0")):
        path = os.fsdecode(name)
        result.pop(path, None)
        # `./` would be relative to the current folder, so the path stays as it is.
        found = git("cat-file", "blob", b"HEAD:" + name)
        if found.returncode:
            continue
        raw = found.stdout
        entry = dict(hash=hashlib.sha256(raw).hexdigest(), mode=tree.get(path, {}).get("mode", 0))
        if len(raw) <= min(MAX_TEXT, remaining) and b"\0" not in raw:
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


def changes(before, after, scope):
    files, items = [], []
    for path in sorted(before.keys() | after.keys()):
        old, new = before.get(path), after.get(path)
        if old == new:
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
            path == s.rstrip("/") or path.startswith(s.rstrip("/") + "/") or s == "."
            for s in scope
        ):
            tags.append("outside scope")
            fingerprint = hashlib.sha256(
                repr(
                    (
                        path,
                        old and old["hash"],
                        new and new["hash"],
                        old and old["mode"],
                        new and new["mode"],
                    )
                ).encode()
            ).hexdigest()
            items.append(
                dict(
                    id="scope/" + fingerprint,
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
        )
        files.append(file)
        a, b = [entry.get("text") if entry else "" for entry in (old, new)]
        if a is None or b is None:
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
