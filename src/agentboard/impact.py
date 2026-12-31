"""What one task touched, and which other files may be affected by it.

Everything here is pure. A link says how it is known. That a file imports, includes or
mentions something is read from its text, so it is only inferred that a change may
affect it. What cannot be read is counted, never assumed to be unaffected.
"""

import ast
import posixpath
import re
from collections import defaultdict
from functools import partial

from . import cfamily, watchlist
from .history import code_digest, fold
from .proof import owner_of

PYTHON = (".py", ".pyi")


def build(run, proof, records, runs):
    """The map for one run, or for the work since the last commit if `run` is None."""
    name, thread = run and run["id"], run and run["thread"]
    known = fold(records, runs)["thread"].get(thread) or {}
    base, now, files = proof["baseline"], proof["current"], proof["files"]
    paths = {file["path"] for file in files}
    mine = [r for r in records if r["body"]["type"] in ("decision", "assessment", "test")
            and owner_of(r, runs) == name and (name or r["worktree"] == proof["worktree"])]  # fmt: skip
    affected, unknown = affects(base, now, files) if now is not None else ([], None)
    return dict(
        run=name, task=run and run["task"], thread=thread, worktree=proof["worktree"],
        workstreams=known.get("workstreams") or [], basis="reported" if thread else "unknown",
        compared=now is not None,
        files=[changed_file(file) for file in files],
        tests=[measured(r, now, paths) for r in reversed(mine) if r["body"]["type"] == "test"],
        decisions=[d for r in reversed(mine) if r["body"]["type"] != "test"
                   if (d := decided(r, paths)) and (name or d["files"])],
        watched=[] if now is None else touched(records, base, now, proof["worktree"], paths),
        affected=affected, unknown=unknown,
    )  # fmt: skip


def changed_file(file):
    how = "inferred" if cfamily.handles(file["path"]) else "observed"
    return dict(
        path=file["path"], status=file["status"], functions=file["functions"],
        kernels=file["kernels"], basis="observed",
        functions_basis="unknown" if file["functions"] is None else how,
    )  # fmt: skip


def decided(record, paths):
    body = record["body"]
    named = [path for path in body.get("files") or [] if path in paths]
    return dict(item=record["id"], kind=body["type"], summary=body.get("summary"), files=named, basis=body["source"])


def measured(record, now, paths):
    """A test result of this task. `missed` counts changed lines it is known not to have
    reached. A file that is not in it may be covered or may not have been measured."""
    body, seen = record["body"], record["body"]["source"] == "observed"
    missed = body.get("untested")
    return dict(
        event="event:" + record["id"], outcome=body.get("outcome"), summary=body.get("summary"),
        command=body.get("command"), basis=body["source"],
        current=code_digest(now) == body["code"] if seen and now is not None else None,
        missed=None if missed is None else
        [dict(path=path, lines=len(lines)) for path, lines in missed.items() if path in paths],
        files=[path for path in body.get("files") or [] if path in paths],
    )  # fmt: skip


def touched(records, base, now, worktree, paths):
    """Watched code in the changed files, and whether this task changed it."""
    result = []
    for target, record in watchlist.watched(records).items():
        body = record["body"]
        path, selector = body["path"], body["selector"]
        if record["worktree"] != worktree or path not in paths:
            continue
        old, new = (watchlist.select(tree.get(path), selector, path) for tree in (base, now))
        unclear = "unavailable" in (old["status"], new["status"]) or old["status"] == new["status"] == "missing"
        scanned = selector["kind"] == "function" and cfamily.handles(path)
        result.append(
            dict(target=target, path=path, selector=selector,
                 changed=None if unclear else old["version"] != new["version"],
                 basis="unknown" if unclear else "inferred" if scanned else "observed")
        )  # fmt: skip
    return result


def affects(base, now, files):
    """Other files that import, include or mention what changed, and what stays unknown."""
    changed = {file["path"]: file for file in files}
    links, unread = defaultdict(list), set()
    python = {path for path in changed if path.endswith(PYTHON)}
    scanned = {path for path in changed if cfamily.handles(path)}
    if python:
        importers(python, changed, now, links, unread)
    shared = set()
    if scanned:
        includers(scanned, now, links)
        shared = callers(scanned, changed, base, now, links, unread)
    kinds = (PYTHON if python else ()) + (tuple(cfamily.SUFFIXES) if scanned else ())
    unread |= {path for path, entry in now.items() if path.lower().endswith(kinds) and entry.get("text") is None}
    found = [dict(path=path, changed=path in changed, basis="inferred", links=links[path]) for path in sorted(links)]
    return found, dict(unread=len(unread), shared=sorted(shared), other=len(changed.keys() - python - scanned))


def link(how, of, names=(), places=1):
    """`places` counts the files in the repository that the statement could mean."""
    return dict(how=how, of=of, names=sorted(names), places=places)


# Python


def importers(targets, changed, now, links, unread):
    """An importer that does not parse is counted in `unread`."""
    paths = {path for path in now.keys() | changed.keys() if path.endswith(PYTHON)}
    index = defaultdict(set)
    for path in paths:
        for name in module_names(path, paths):
            index[name].add(path)
    leaves = {module_parts(path)[-1] for path in targets if module_parts(path)}
    packages = tuple(posixpath.dirname(p) + "/" for p in targets if module_parts(p) != plain_parts(p) and "/" in p)
    if not leaves:
        return
    mention = re.compile(r"\b(?:" + "|".join(map(re.escape, sorted(leaves))) + r")\b")
    for path in paths:
        text = (now.get(path) or {}).get("text")
        if text is None or not (mention.search(text) or path.startswith(packages) and "from ." in text):
            continue
        try:
            nodes = list(ast.walk(ast.parse(text.removeprefix("\ufeff"))))
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            unread.add(path)
            continue
        found = {}
        for node in (n for n in nodes if isinstance(n, (ast.Import, ast.ImportFrom))):
            for options in imported(node, path, paths, index):
                for target in options & targets - {path}:
                    found[target] = min(found.get(target, len(options)), len(options))
        if not found:
            continue
        used = {n.id for n in nodes if isinstance(n, ast.Name)} | {n.attr for n in nodes if isinstance(n, ast.Attribute)}
        used |= {a.name for n in nodes if isinstance(n, ast.ImportFrom) for a in n.names}
        for target in sorted(found):
            names = {name.split(".")[-1] for name in changed[target]["functions"] or ()}
            links[path].append(link("imports", target, names & used, found[target]))


def plain_parts(path):
    return posixpath.splitext(path)[0].split("/")


def module_parts(path):
    parts = plain_parts(path)
    return parts[:-1] if parts[-1] == "__init__" else parts


def module_names(path, paths):
    """The absolute names a file can have: from its outermost package, from the top of the
    repository and from src/."""
    parts, folders = module_parts(path), path.split("/")[:-1]
    first = len(folders)
    while first and "/".join(folders[:first]) + "/__init__.py" in paths:
        first -= 1
    names = {".".join(parts)}
    if first < len(folders):
        names.add(".".join(parts[first:]))
    if parts[:1] == ["src"]:
        names.add(".".join(parts[1:]))
    return names - {""}


def imported(node, path, paths, index):
    """For each module an import statement names, the files it could be."""
    folder = posixpath.dirname(path)

    def at(place, name):
        stem = posixpath.join(place, *name.split(".")) if name else place
        options = [stem + ".py", stem + ".pyi", stem + "/__init__.py"] if name else [posixpath.join(place, "__init__.py")]
        return {option for option in options if option in paths}

    def absolute(name):
        # A script finds the files beside it. A module in a package does not.
        beside = set() if posixpath.join(folder, "__init__.py") in paths else at(folder, name)
        return beside | index.get(name, set())

    if isinstance(node, ast.Import):
        for alias in node.names:
            parts = alias.name.split(".")
            for size in range(1, len(parts) + 1):  # importing a.b runs a/__init__.py too
                yield absolute(".".join(parts[:size]))
    elif isinstance(node, ast.ImportFrom):
        module = node.module or ""
        if node.level:
            above = folder.split("/") if folder else []
            if node.level - 1 > len(above):
                return
            find = partial(at, "/".join(above[: len(above) - node.level + 1]))
        else:
            find = absolute
        parts = module.split(".") if module else []
        if node.level:
            yield find("")
        for size in range(1, len(parts) + 1):
            yield find(".".join(parts[:size]))
        for alias in node.names:
            yield find(".".join([*parts, alias.name]))


# C, C++ and CUDA


def includers(targets, now, links):
    paths = {path for path in now if cfamily.handles(path)} | targets
    named = defaultdict(set)
    for path in paths:
        named[posixpath.basename(path)].add(path)
    mention = re.compile("|".join(re.escape(posixpath.basename(path)) for path in sorted(targets)))
    for path in paths:
        text = (now.get(path) or {}).get("text")
        if text is None or not mention.search(text):
            continue
        found = {}
        for name, quoted in cfamily.includes(text):
            beside = posixpath.normpath(posixpath.join(posixpath.dirname(path), name))
            if quoted and beside in paths:
                options = {beside}
            else:  # The include folders of the build are unknown.
                name = posixpath.normpath(name)
                options = {p for p in named[posixpath.basename(name)] if ("/" + p).endswith("/" + name)}
            for target in options & targets - {path}:
                found[target] = len(options)
        for target in sorted(found):
            links[path].append(link("includes", target, places=found[target]))


def callers(targets, changed, base, now, links, unread):
    """Files that mention a changed function or kernel. Members of a class or namespace
    are left out, because the name alone does not say which one is meant. The same goes
    for a name that several files define. Those names are returned."""
    owner, shared = {}, set()
    for path in sorted(targets):
        for name in simple_names(changed[path], base.get(path), now.get(path)):
            if owner.setdefault(name, path) != path:
                shared.add(name)
    if not owner:
        return shared
    mention = re.compile(r"\b(?:" + "|".join(map(re.escape, sorted(owner))) + r")\b")
    found = defaultdict(lambda: defaultdict(set))
    for path, entry in now.items():
        text = entry.get("text") if cfamily.handles(path) else None
        if text is None or not mention.search(text):
            continue
        defined = {d.name for d in cfamily.read(text) or ()}
        shared |= {name for name in owner if name in defined and owner[name] != path}
        words = cfamily.words(text)
        if words is None:
            unread.add(path)
        for name in owner.keys() & (words or set()):
            if owner[name] != path:
                found[path][owner[name]].add(name)
    for path, targets_of in found.items():
        for target, names in sorted(targets_of.items()):
            if names := names - shared:
                links[path].append(link("mentions", target, names))
    return shared


def simple_names(file, *entries):
    result = set()
    for entry in entries:
        for label in file["functions"] or ():
            for found in cfamily.find((entry or {}).get("text") or "", label) or ():
                if found.kind != "block" and re.fullmatch(r"[\w$]+", found.name) and found.name != "main":
                    result.add(found.name)
    return result
