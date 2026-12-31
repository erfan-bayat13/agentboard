"""Loopback HTTP interface for the dashboard."""

import json
import secrets
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from . import impact, intent, overview, watchlist
from .board import encode
from .history import Conflict, answers, check_seen, hashes
from .privacy import secret

HERE = Path(__file__).resolve().parent / "dashboard"
ASSETS = {
    "/": "index.html",
    "/run": "run.html",
    **{
        "/" + name: name
        for name in (
            "board.css", "board.js", "shared.js", "run.js",
            "overview/overview.css", "overview/overview.js", "overview/timeline.js",
            "fonts/archivo.woff2",
            "review/review.css", "review/review.js",
            "pages/pages.css", "pages/charts.js", "pages/findings.js",
            "pages/decisions.js", "pages/code.js", "pages/watch.js", "pages/impact.js", "pages/tests.js", "pages/usage.js", "pages/skills.js",
        )
    },
}  # fmt: skip
MIME = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}
MIME[".woff2"] = "font/woff2"
MAX_BODY = 16384
KEPT_TREES = 32
MAX_REQUIREMENT = 1600  # characters


def text_field(data, name, default=None):
    value = data.get(name, default)
    if not isinstance(value, str):
        raise ValueError(f"{name} must be text")
    return value


class Api:
    """What the routes do. One lock keeps each check and its write together."""

    def __init__(self, board):
        self.board = board
        self.lock = threading.Lock()
        self.served = {}  # tree digest to path hashes, oldest first

    def project(self):
        view = overview.read(self.board)
        response = overview.compose(self.board, view)
        digest = response["as_of"]["tree"]
        with self.lock:
            self.served.pop(digest, None)
            self.served[digest] = hashes(view.trees)
            while len(self.served) > KEPT_TREES:
                del self.served[next(iter(self.served))]
        return response

    def code(self, target, worktree):
        trees = self.board.trees()
        return watchlist.code(
            self.board.records(), trees, self.board.evidence(trees), target, worktree
        )

    def diff(self, worktree, path):
        """One file against the last commit, for work that no run covers."""
        found = self.board.uncommitted(self.board.trees())
        if not found or found["worktree"] != worktree:
            raise ValueError("Only the worktree this page serves has such a diff")
        file = next((f for f in found["files"] if f["path"] == path), None)
        if not file:
            raise ValueError("This file has no uncommitted change")
        return file

    def impact(self, run):
        """What one run touched, or the work since the last commit without a run."""
        records, runs = self.board.records(), self.board.runs()
        row = next((r for r in runs if r["id"] == run), None)
        if run and not row:
            raise ValueError("Unknown run")
        worktree = row["worktree"] if row else self.board.worktree
        root = self.board.root_of(worktree)
        trees = {worktree: self.board.snapshot(root)} if root else {}
        proof = self.board.evidence(trees)[run] if row else self.board.uncommitted(trees)
        if proof is None:
            raise ValueError("The worktree cannot be read")
        return impact.build(row, proof, records, runs)

    def files(self):
        """Paths of the readable text files Git can see in the served worktree."""
        root = self.board.root_of(self.board.worktree)
        tree = self.board.snapshot(root) if root else {}
        paths = [path for path, entry in tree.items() if "text" in entry]
        return dict(worktree=self.board.worktree, paths=paths)

    def file(self, path):
        """One such file, for selecting code in it. `snapshot` leaves out ignored
        files, links, anything outside the repository, binaries and large files."""
        text = self.visible(path).get("text")
        if text is None:
            raise ValueError("This file is binary, a link or too large to show")
        return dict(
            worktree=self.board.worktree, path=path, lines=watchlist.split_lines(text),
            functions=watchlist.functions(text, path), repeated=watchlist.repeated(text, path),
        )  # fmt: skip

    def visible(self, path):
        root = self.board.root_of(self.board.worktree)
        entry = self.board.snapshot(root, {path}).get(path) if root else None
        if entry is None:
            raise ValueError("Choose a file in this worktree that Git can see")
        if secret(path):
            raise ValueError("This file looks like a secret, so its text is never read here")
        return entry

    def post(self, route, data):
        with self.lock:
            return self.ROUTES[route](self, data)

    def visit(self, data):
        trees = self.served.get(text_field(data, "tree"))
        if trees is None:
            raise Conflict("This page is too old to mark as seen")
        self.board.save_visit(data.get("seq"), trees)
        return {}

    def review(self, data):
        after = self.board.position()  # before reading what the answer is compared with
        state, note = text_field(data, "state"), text_field(data, "note", "")
        version, seen = text_field(data, "version"), data.get("seen")
        if seen is not None and not isinstance(seen, str):
            raise ValueError("seen must be the ID of a review")
        if "run" in data:  # the run page, which can show frozen evidence
            run, item = text_field(data, "run"), text_field(data, "item")
            return dict(id=self.board.review(run, item, state, note, version, seen))
        if ("item" in data) == ("target" in data):
            raise ValueError("Review one item or one target")
        body = dict(v=2, type="review", source="human", state=state, summary=note)
        body["version"] = version
        if "target" in data:
            body["target"] = text_field(data, "target")
            body["worktree"] = text_field(data, "worktree")
            current = self.code(body["target"], body["worktree"])["version"]
            subject = dict(target=body["target"], worktree=body["worktree"])
            given = answers(current, self.board.records(), **subject)
        else:
            body["item"] = text_field(data, "item")
            view = overview.read(self.board)
            if body["item"].startswith("task/"):
                return self.accept(body, view, seen, after)
            item = next((i for i in view.items if i["id"] == body["item"]), None)
            if not item:
                # Scope warnings and questions disappear when their evidence changes.
                known = {r["id"] for r in view.records}
                if body["item"] in known or body["item"].startswith(("scope/", "skill/", "finding/")):
                    raise Conflict("This item is no longer open")
                raise ValueError("Unknown review item")
            current, given = item["version"], item["answers"]
            # Link the run only if its own page lists the item. An inferred run does not.
            if item["run"]["basis"] in ("reported", "observed"):
                body["run"] = item["run"]["value"]
        if body["version"] != current:
            raise Conflict("The evidence changed since this page was loaded")
        check_seen(given, seen)
        return dict(id=self.board.record(body, after=after))

    def accept(self, body, view, seen, after):
        """Accept a whole task, or take that back."""
        found = overview.proofs(view)
        task = next((t for t in found if "task/" + str(t["run"]) == body["item"]), None)
        if not task or body["state"] not in ("accepted", "pending"):
            raise ValueError("Unknown task or answer")
        if not task["acceptance"]:
            raise Conflict("Review the decisions and warnings of this task first")
        if body["version"] != task["acceptance"]["version"]:
            raise Conflict("The code changed since this page was loaded")
        check_seen(task["acceptance"]["answers"], seen)
        return dict(id=self.board.record(body, after=after))

    def intent(self, data):
        after = self.board.position()
        records = self.board.records()
        if "proposal" in data:
            proposal, state = text_field(data, "proposal"), text_field(data, "state")
            intent.check_decision(records, proposal, state)
            body = dict(type="requirement_decision", proposal=proposal, state=state)
        else:
            body = dict(type="requirement_proposal", base_version=data.get("base_version"))
            for name in ("requirement", "kind", "text"):
                body[name] = text_field(data, name)
            if not body["text"].strip():
                raise ValueError("Write the requirement first")
            if len(body["text"]) > MAX_REQUIREMENT:
                raise ValueError(
                    f"Use at most {MAX_REQUIREMENT:,} characters. This has {len(body['text']):,}"
                )
            if data.get("new") and any(
                r["body"]["type"] == "requirement_proposal"
                and r["body"]["requirement"] == body["requirement"]
                for r in records
            ):
                raise Conflict(f"{body['requirement']} is already used")
            accepted = {
                r["id"]: r["accepted"]["version"]
                for r in intent.requirements(records)
                if r["accepted"]
            }
            if body["base_version"] != accepted.get(body["requirement"]):
                raise Conflict(f"{body['requirement']} changed since this page was loaded")
        return dict(id=self.board.record(dict(body, v=2, source="human"), after=after))

    def watch(self, data):
        target, active = text_field(data, "target"), data.get("active", True)
        if type(active) is not bool:
            raise ValueError("active must be true or false")
        replaces, records = data.get("replaces"), self.board.records()
        if replaces is not None and (
            not active or replaces == target
            or replaces not in watchlist.watched(records) or target in watchlist.selections(records)
        ):  # fmt: skip
            raise ValueError("Replace a watched target with a new one")
        if active and "path" in data:
            path = text_field(data, "path")
            selector, version = checked_selector(self.visible(path), data.get("selector"), path)
            body = dict(path=path, selector=selector, selected_version=version)
        elif active:  # Undo. The baseline stays, so a change made since still shows.
            record = watchlist.selections(records).get(target)
            if not record:
                raise ValueError("Unknown target")
            fields = ("path", "selector", "selected_version")
            body = {name: record["body"][name] for name in fields if name in record["body"]}
        else:
            body = self.stop(records, target)
        body |= dict(v=2, type="watch", source="human", target=target, active=active)
        key = self.board.record(body)
        if replaces is not None:
            self.board.record(self.stop(records, replaces))
        return dict(id=key)

    def stop(self, records, target):
        record = watchlist.watched(records).get(target)
        if not record:
            raise ValueError("Unknown target")
        body = {name: record["body"][name] for name in ("path", "selector")}
        return dict(body, v=2, type="watch", source="human", target=target, active=False)

    ROUTES = {"/visit": visit, "/review": review, "/intent": intent, "/watch": watch}


def checked_selector(entry, selector, path):
    """Return the selector, with only its known fields, and the selected version."""
    fields = {"file": (), "function": ("name",), "lines": ("start", "end")}
    kind = selector.get("kind") if isinstance(selector, dict) else None
    if not isinstance(kind, str) or kind not in fields:
        raise ValueError("Select a file, a function or lines")
    found = watchlist.select(entry, selector, path)
    # A posted hash names the code the user saw.
    seen = selector.get("hash")
    if seen and (found["status"], found["version"]) != ("ok", seen):
        raise Conflict("This code changed since this page was loaded")
    if found["status"] != "ok":
        raise ValueError(f"The selected code is {found['status']}")
    if kind == "lines":
        # Otherwise a copy would be followed without a word once these lines are deleted.
        size = selector["end"] - selector["start"] + 1
        copies = watchlist.find_block(watchlist.split_lines(entry["text"]), size, found["version"])
        if len(copies) > 1:
            raise ValueError(
                f"The same lines appear {len(copies)} times in this file. "
                "Include a line that differs, so that they can be found again"
            )
    clean = {name: selector[name] for name in ("kind", *fields[kind])}
    if kind == "lines":
        clean["hash"] = found["version"]
    return clean, found["version"]


class Server(ThreadingHTTPServer):
    # The default of 5 resets connections when a page or several tabs load at once.
    request_queue_size = 128


def make_server(board, port, demo_mode=False):
    token = secrets.token_hex(24)
    api = Api(board)

    class Handler(BaseHTTPRequestHandler):
        def send_data(self, content, mime, status=200):
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.end_headers()
            self.wfile.write(content)

        def send_json(self, data, status=200):
            content = json.dumps(data, allow_nan=False).encode()
            self.send_data(content, "application/json", status)

        def fail(self, status, message):
            """The page shows this message to the user."""
            self.send_json(dict(error=str(message).rstrip(".") + "."), status)

        def answer(self, action):
            """Run a route. Every failure gets a short answer without internals."""
            try:
                action()
            except ConnectionError:
                pass  # The browser left.
            except Conflict as error:
                self.fail(409, error)
            except ValueError as error:
                self.fail(400, error)
            except Exception as error:
                print(f"{self.path}: {error!r}", file=sys.stderr, flush=True)
                self.fail(500, "Something failed. See the terminal running AgentBoard")

        def do_GET(self):
            self.answer(self.get)

        def do_POST(self):
            self.answer(self.post)

        def get(self):
            if self.headers.get("Host") != host:
                return self.fail(403, "Forbidden")
            route, _, query = self.path.partition("?")
            if route in ASSETS:
                file = HERE / ASSETS[route]
                if not file.is_file():
                    return self.fail(404, "Not found")
                self.send_data(file.read_bytes(), MIME[file.suffix])
            elif route == "/data":
                try:
                    data = board.read(query)
                except ValueError as error:
                    data = dict(error=str(error))
                content = encode(dict(data, csrf=token, demo=demo_mode)).encode()
                self.send_data(content, "application/json")
            elif route == "/project":
                self.send_json(dict(api.project(), csrf=token, demo=demo_mode))
            elif route == "/code":
                values = {name: found[-1] for name, found in parse_qs(query).items()}
                target = text_field(values, "target")
                self.send_json(api.code(target, text_field(values, "worktree")))
            elif route == "/impact":
                self.send_json(api.impact(parse_qs(query).get("run", [None])[-1]))
            elif route == "/files":
                self.send_json(api.files())
            elif route == "/file":
                values = {name: found[-1] for name, found in parse_qs(query).items()}
                self.send_json(api.file(text_field(values, "path")))
            elif route == "/diff":
                values = {name: found[-1] for name, found in parse_qs(query).items()}
                path = text_field(values, "path")
                self.send_json(api.diff(text_field(values, "worktree"), path))
            else:
                self.fail(404, "Not found")

        def post(self):
            size = self.headers.get("Content-Length", "")
            size = int(size) if size.isascii() and size.isdigit() else 0
            # Read even a refused body, or closing the socket could drop the answer.
            raw = self.rfile.read(min(size, 16 * MAX_BODY))
            if (
                self.path not in api.ROUTES
                or self.headers.get("Host") != host
                or self.headers.get("Origin") != "http://" + host
                or self.headers.get("X-Board") != token
            ):
                return self.fail(403, "The page is out of date. Refresh and try again")
            if not 0 < size <= MAX_BODY:
                raise ValueError("The request is empty or too large")
            try:
                data = json.loads(raw)
            except (ValueError, RecursionError):
                data = None
            if not isinstance(data, dict):
                raise ValueError("Send a JSON object")
            self.send_json(api.post(self.path, data))

    server = Server(("127.0.0.1", port), Handler)
    host = f"127.0.0.1:{server.server_port}"
    return server


def serve(board, port, demo_mode=False, open_page=False):
    with make_server(board, port, demo_mode) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        print("Open", url, flush=True)
        if open_page:
            webbrowser.open(url)
        server.serve_forever()
