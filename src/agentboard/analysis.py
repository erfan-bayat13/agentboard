"""Deterministic checks on changed code and tests. Pure, no model involved.

A finding is a candidate for review, never a verdict. Structure is read only from
Python. Dependencies are read from the manifests listed in `PARSERS`. Suppressed
checks are counted in any text file. The rules are in docs/dev/contract.md.
"""

import ast
import difflib
import hashlib
import json
import re
import tomllib
from collections import defaultdict
from functools import lru_cache
from pathlib import PurePosixPath
from types import SimpleNamespace

RULES = {
    "swallowed-error": "Error caught and ignored",
    "broad-except": "Catches every error",
    "extra-fallbacks": "Several new fallbacks",
    "complexity": "Much more complex",
    "dependency": "New dependency",
    "suppressed-check": "Checker silenced",
    "test-removed": "Test removed",
    "test-skipped": "Test skipped",
    "assertions-removed": "Fewer assertions",
    "no-assertion": "Test without an assertion",
    "similar-tests": "Tests with the same structure",
    "overlap": "Changed in two places at once",
}
TEST_RULES = {
    "test-removed", "test-skipped", "assertions-removed", "no-assertion", "similar-tests",
}  # fmt: skip
CODE = re.compile(r"\.(?:py|pyx|[cm]?[jt]sx?|go|rs|java|kt|rb|cs|c|cc|cpp|h|hpp|cu|cuh|swift|scala|php|sh)$")
SILENCED = re.compile(
    r"#\s*(?:type:\s*ignore|noqa|pylint:\s*disable|pragma:\s*no cover)"
    r"|//\s*@ts-(?:ignore|nocheck|expect-error)|eslint-disable|//\s*nolint|#\[allow\("
)
BRANCHES = (
    ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp,
    ast.comprehension, ast.match_case,
)  # fmt: skip
NESTED = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)


def is_test_file(path):
    p = PurePosixPath(path)
    return (
        bool({"test", "tests", "__tests__"} & set(p.parts[:-1]))
        or p.name.startswith("test_")
        or p.stem.endswith("_test")
        or ".test." in p.name
        or ".spec." in p.name
    )


def is_code(path):
    """A source file that is not a test. Configuration and text are left out."""
    return bool(CODE.search(path)) and not is_test_file(path)


def body(node):
    """Everything inside a function, except nested functions and classes."""
    todo = list(ast.iter_child_nodes(node))
    while todo:
        child = todo.pop()
        yield child
        if not isinstance(child, NESTED):
            todo += ast.iter_child_nodes(child)


def is_assertion(node):
    if isinstance(node, ast.Assert):  # `assert True` cannot fail, so it checks nothing
        return not (isinstance(node.test, ast.Constant) and node.test.value)
    if not isinstance(node, ast.Call):
        return False
    name = getattr(node.func, "attr", None) or getattr(node.func, "id", "")
    return name.lower().startswith("assert") or name in ("raises", "warns", "fail")


def called(node):
    node = node.func if isinstance(node, ast.Call) else node
    return getattr(node, "attr", None) or getattr(node, "id", "")


def skip_kind(decorators, calls):
    """`always` for skip and xfail, `sometimes` if it depends on a condition."""
    names = {called(d).lower() for d in decorators}
    if names & {"skip", "xfail", "expectedfailure"}:
        return "always"
    inside = {called(c).lower() for c in calls}
    return "sometimes" if names & {"skipif", "skipunless"} or inside & {"skip", "skiptest", "xfail"} else None


def is_broad(handler):
    kinds = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return any(k is None or getattr(k, "id", "") in ("Exception", "BaseException") for k in kinds)


def is_silent(handler):
    """The handler drops any error, or passes over a specific one without a trace.

    Turning a specific error into a value is usually on purpose, so it is left out.
    """

    def idle(node):
        if isinstance(node, (ast.Pass, ast.Continue, ast.Break)):
            return True
        value = getattr(node, "value", None)
        if isinstance(node, ast.Expr):
            return isinstance(value, ast.Constant)
        return isinstance(node, ast.Return) and (
            value is None
            or isinstance(value, ast.Constant)
            or isinstance(value, (ast.List, ast.Tuple, ast.Set)) and not value.elts
            or isinstance(value, ast.Dict) and not value.keys
        )

    dropped = all(isinstance(n, (ast.Pass, ast.Expr)) and idle(n) for n in handler.body)
    return dropped or (is_broad(handler) and all(map(idle, handler.body)))


class Shape(ast.NodeTransformer):
    """Blank out values, so tests that differ only in their data look the same."""

    def visit_Constant(self, node):
        return ast.Constant(value=type(node.value).__name__)

    def visit_JoinedStr(self, node):
        return ast.Constant(value="str")


@lru_cache(4096)
def functions(text):
    """Facts about each function by qualified name. None if the text does not parse."""
    if text is None:
        return None
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return None
    result = {}

    def visit(node, prefix=""):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                result[prefix + child.name] = facts(child)
                visit(child, prefix + child.name + ".")
            elif isinstance(child, ast.ClassDef):
                visit(child, prefix + child.name + ".")
            elif not isinstance(child, ast.Lambda):
                visit(child, prefix)

    try:
        visit(tree)
    except RecursionError:
        return None
    return result


def facts(node):
    inside = list(body(node))
    handlers = [n for n in inside if isinstance(n, ast.ExceptHandler)]
    silent = [h for h in handlers if is_silent(h)]
    broad = [h for h in handlers if is_broad(h) and h not in silent]
    branches = sum(isinstance(n, BRANCHES) for n in inside)
    branches += sum(len(n.values) - 1 for n in inside if isinstance(n, ast.BoolOp))
    calls = [n for n in inside if isinstance(n, ast.Call)]
    return SimpleNamespace(
        line=node.lineno, end=node.end_lineno, complexity=branches + 1,
        silent=[h.lineno for h in sorted(silent, key=lambda h: h.lineno)],
        broad=[h.lineno for h in sorted(broad, key=lambda h: h.lineno)],
        fallbacks=sum(isinstance(n, ast.Try) for n in inside),
        assertions=sum(map(is_assertion, inside)),
        skipped=skip_kind(node.decorator_list, calls), calls={called(c) for c in calls},
        test=node.name.startswith("test"), shape=shape(node),
    )  # fmt: skip


def shape(node):
    """A digest of the structure without names given to the test or its data."""
    text = "".join(ast.dump(Shape().visit(ast.parse(ast.unparse(n)))) for n in node.body)
    return hashlib.sha256(text.encode()).hexdigest() if len(node.body) else None


def tests_in(path, entry):
    """Test functions of one file, or None if its tests cannot be read."""
    if not path.endswith(".py"):
        return None
    found = functions((entry or {}).get("text"))
    return found and {n: f for n, f in found.items() if f.test} if found is not None else None


# Dependencies


def requirement_name(line):
    match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", line)
    return match and re.sub(r"[-_.]+", "-", match[1]).lower()


def pyproject(text):
    data = tomllib.loads(text)
    project, tool = data.get("project", {}), data.get("tool", {})
    groups = [project.get("dependencies", []), *project.get("optional-dependencies", {}).values()]
    groups += data.get("dependency-groups", {}).values()
    names = {requirement_name(d) for group in groups for d in group if isinstance(d, str)}
    return names | set(tool.get("poetry", {}).get("dependencies", {})) - {"python"}


def package_json(text):
    data = json.loads(text)
    fields = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")
    return {name for field in fields for name in data.get(field) or {}}


def cargo(text):
    data = tomllib.loads(text)
    return {n for k in ("dependencies", "dev-dependencies", "build-dependencies") for n in data.get(k, {})}


def requirements_txt(text):
    lines = (line.split("#")[0] for line in text.splitlines())
    return {requirement_name(line) for line in lines if not line.lstrip().startswith("-")}


def go_mod(text):
    return set(re.findall(r"^(?:require\s+|\s+)([\w.-]+\.[\w./-]+)\s+v", text, re.M))


PARSERS = {
    "pyproject.toml": pyproject, "requirements.txt": requirements_txt,
    "package.json": package_json, "Cargo.toml": cargo, "go.mod": go_mod,
}  # fmt: skip


def dependencies(path, text):
    """Declared package names, or None if this file cannot be read as a manifest."""
    parser = PARSERS.get(PurePosixPath(path).name)
    if not parser or text is None:
        return None
    try:
        return parser(text) - {None}
    except (ValueError, TypeError, AttributeError):
        return None


# Findings


@lru_cache(4096)
def check_file(path, before, after):
    """Findings for one changed file. `before` is None for a new file."""
    found = []

    def add(rule, detail, name=None, line=None):
        found.append(dict(rule=rule, path=path, name=name, line=line, detail=detail))

    if after is None:
        if path.endswith(".py") and is_test_file(path):
            for name in tests_in(path, dict(text=before)) or ():
                add("test-removed", f"{name}() was deleted with its file", name)
        return found
    old_names, new_names = dependencies(path, before or ""), dependencies(path, after)
    if new_names is not None and (old_names is not None or before is None):
        for name in sorted(new_names - (old_names or set())):
            add("dependency", f"{name} was added to {PurePosixPath(path).name}", name)
    old_lines, new_lines = (before or "").splitlines(), after.splitlines()
    silenced = [i for i, line in enumerate(new_lines, 1) if SILENCED.search(line)]
    if len(silenced) > sum(bool(SILENCED.search(line)) for line in old_lines):
        fresh = [i for i in silenced if new_lines[i - 1] not in old_lines] or silenced
        add("suppressed-check", new_lines[fresh[0] - 1].strip()[:120], line=fresh[0])
    if not path.endswith(".py"):
        return found
    old, new = functions(before) if before is not None else {}, functions(after)
    if old is None or new is None:
        return found
    is_test = is_test_file(path)
    asserting = {name.rsplit(".", 1)[-1] for name, f in new.items() if f.assertions}
    for name, now in new.items():
        was, label = old.get(name), f"{name}()"
        if len(now.silent) > len(was.silent if was else ()):
            add("swallowed-error", f"{label} catches an error and does nothing with it", name, now.silent[-1])
        if len(now.broad) > len(was.broad if was else ()):
            add("broad-except", f"{label} catches every kind of error", name, now.broad[-1])
        if now.fallbacks - (was.fallbacks if was else 0) >= 2:
            add("extra-fallbacks", f"{label} has {now.fallbacks} try blocks, up from {was.fallbacks if was else 0}", name, now.line)
        start = was.complexity if was else 0
        if now.complexity >= (15 if was else 20) and now.complexity - start >= 5:
            grew = f"grew from {start} to {now.complexity} paths" if was else f"is new and has {now.complexity} paths"
            add("complexity", f"{label} {grew}", name, now.line)
        if not (is_test and now.test):
            continue
        # A new test that needs a tool or a platform may skip itself without it.
        if now.skipped and not (was and was.skipped) and (was or now.skipped == "always"):
            add("test-skipped", f"{label} is now skipped or expected to fail", name, now.line)
        if was and now.assertions < was.assertions:
            add("assertions-removed", f"{label} went from {was.assertions} assertions to {now.assertions}", name, now.line)
        elif not was and not now.assertions and not now.calls & asserting:
            add("no-assertion", f"{label} checks nothing itself", name, now.line)
    if is_test:
        for name, was in old.items():
            if was.test and name not in new:
                add("test-removed", f"{name}() is gone", name)
        groups = defaultdict(list)
        for name, now in new.items():
            if now.test and now.shape:
                groups[now.shape].append(name)
        for names in groups.values():
            if len(names) > 2 and any(n not in old for n in names):
                shown = ", ".join(n + "()" for n in names[:4])
                more = f" and {len(names) - 4} more" if len(names) > 4 else ""
                add("similar-tests", f"{shown}{more} differ only in their values", names[0], new[names[0]].line)
    return found


def settle_moves(found, before, after):
    """A test that moved to another file was not removed."""
    present = {
        name.rsplit(".", 1)[-1]
        for path in after.keys() - before.keys() | {p for p in after if after[p] != before.get(p)}
        if is_test_file(path)
        for name in (tests_in(path, after[path]) or ())
        if name not in (tests_in(path, before.get(path)) or ())
    }
    return [f for f in found if f["rule"] != "test-removed" or f["name"].rsplit(".", 1)[-1] not in present]


def check(before, after, paths=None):
    """Findings between two trees, limited to `paths` if given."""
    found = []
    for path in sorted(before.keys() | after.keys() if paths is None else paths):
        old, new = before.get(path), after.get(path)
        if old == new or (old and "text" not in old) or (new and "text" not in new):
            continue
        found += check_file(path, old and old["text"], new and new["text"])
    return settle_moves(found, before, after)


# Tests


def suite(tree):
    """Every test file in one tree, with its tests where they can be read."""
    files = []
    for path in sorted(filter(is_test_file, tree)):
        found = tests_in(path, tree[path])
        if found is None or not found:
            if found is None and re.search(r"\.(?:[jt]sx?|go|rs|java|kt|rb|cs|cpp|cc|swift)$", path):
                files.append(dict(path=path, tests=None, assertions=None, skipped=None))
            continue
        files.append(
            dict(
                path=path, tests=len(found),
                assertions=sum(f.assertions for f in found.values()),
                skipped=sum(bool(f.skipped) for f in found.values()),
            )
        )  # fmt: skip
    return files


def test_changes(before, after, paths=None):
    """Python tests added, changed or removed between two trees."""
    result = []
    for path in sorted(before.keys() | after.keys() if paths is None else paths):
        old_entry, new_entry = before.get(path), after.get(path)
        if old_entry == new_entry or not is_test_file(path):
            continue
        old = tests_in(path, old_entry) if old_entry else {}
        new = tests_in(path, new_entry) if new_entry else {}
        if old is None or new is None:
            continue
        a, b = (e.get("text", "").splitlines() if e else [] for e in (old_entry, new_entry))
        for name in sorted(old.keys() | new.keys()):
            was, now = old.get(name), new.get(name)
            if was and now and a[was.line - 1 : was.end] == b[now.line - 1 : now.end]:
                continue
            result.append(
                dict(
                    path=path, name=name,
                    change="added" if not was else "removed" if not now else "changed",
                    assertions_before=was and was.assertions,
                    assertions_after=now and now.assertions,
                )
            )  # fmt: skip
    return result


def added_lines(before, after):
    """Line numbers in `after` that are new or changed."""
    match = difflib.SequenceMatcher(None, (before or "").splitlines(), after.splitlines(), False)
    return {
        line
        for tag, _, _, start, end in match.get_opcodes()
        if tag in ("insert", "replace")
        for line in range(start + 1, end + 1)
    }
