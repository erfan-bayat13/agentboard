"""Critical code, scope warnings and gaps. D4 IDs refer to docs/dev/acceptance.md."""

import hashlib
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from agentboard.board import Board
from agentboard.repository import changes
from agentboard.watchlist import code, gap_items, scope_items, select, targets

DOC = (Path(__file__).parents[1] / "docs/dev/scenarios.md").read_text()


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def block(name):
    return re.search(rf"^`{name}`[^\n]*\n\n```\w+\n(.*?)^```", DOC, re.M | re.S)[1]


T1, K1 = block("T1"), block("K1")
T2 = T1.replace("SGD(model.parameters(), lr=0.01)", "AdamW(model.parameters(), lr=0.001)")
T3 = T2.replace("lr=0.001", "lr=0.0005")
T4 = "# Training entry point\n" + T2
TRAIN = {"kind": "function", "name": "train"}


def entry(text):
    return dict(hash=sha(text), mode=33188, text=text)


def tree(text, path="train.py"):
    return {path: entry(text)}


def body_of(text):
    """The function is the last thing in every T state."""
    return text[text.index("def train") :].rstrip("\n")


def record(seq, kind, worktree="main", **body):
    return dict(
        seq=seq, id=f"e{seq}", worktree=worktree, received_at="2026-12-29T16:12:00Z",
        observed={}, imported=False, body=dict(v=2, type=kind, source="human", **body),
    )  # fmt: skip


def watch(seq=1, path="train.py", selector=TRAIN, version=sha(body_of(T1)), **body):
    return record(
        seq, "watch", target="train-loop", path=path, selector=selector,
        selected_version=version, **body,
    )  # fmt: skip


def review(seq, version, worktree="main", state="accepted", **body):
    body = body or dict(target="train-loop", worktree=worktree)
    fields = dict(body, version=version, state=state, summary="checked")
    row = record(seq, "review")
    return dict(row, body=row["body"] | fields)


def proof(before, after, finished=None, scope=(), skills=(), worktree="main"):
    files, items = changes(before, after, scope) if after is not None else ([], [])
    return dict(baseline=before, current=after, files=files, items=items,
                finished=finished, skills=list(skills), worktree=worktree)  # fmt: skip


def run_row(key, worktree="main", thread=None):
    return dict(id=key, task="t", started="", thread=thread, worktree=worktree)


class SelectTest(unittest.TestCase):
    def check(self, text, name, expected, start):
        found = select(entry(text), dict(kind="function", name=name))
        self.assertEqual(
            (found["status"], found["text"], found["start"]), ("ok", expected, start)
        )
        self.assertEqual(found["version"], sha(expected))

    def test_scenario_texts_match_the_document(self):
        for text in (T1, T2, T3, T4, K1):
            self.assertIn(sha(text), DOC)

    def test_functions(self):
        text = (
            "class Trainer:\n    @(\n        cache)\n    @other\n    async def step(self):\n"
            "        return 1\n\n    def last(self): pass\n\n"
            "def twice(): return 1\ndef twice(): return 2\n"
        )
        lines = text.splitlines()
        self.check(text, "Trainer.step", "\n".join(lines[1:6]), 2)
        self.check(text, "twice", "def twice(): return 2", 11)
        self.assertEqual(
            select(entry(text), dict(kind="function", name="step"))["status"], "missing"
        )
        # Windows line endings and form feeds do not shift the parser's line numbers.
        self.check(
            "\ufeffx = 1\r\n\f\r\ndef f():\r\n    pass\r\n", "f", "def f():\n    pass", 3
        )

    def test_what_cannot_be_judged(self):
        binary = dict(hash="h", mode=33188)
        for item, selector, path in (
            (binary, TRAIN, "train.py"),
            (entry("def train(:\n"), TRAIN, "train.py"),
            (entry(K1), dict(kind="function", name="attention_scores"), "a.rs"),
            (entry(K1 + "}"), dict(kind="function", name="attention_scores"), "a.cu"),
            (entry(T1), dict(kind="lines", start=0, end=2), "train.py"),
            (entry(T1), {}, "train.py"),
        ):
            with self.subTest(selector=selector, path=path):
                found = select(item, selector, path)
                self.assertEqual((found["status"], found["text"]), ("unavailable", None))
        whole = select(entry(T1), {"kind": "file"})
        self.assertEqual(
            (whole["text"], whole["end"], whole["version"]), (T1, 11, sha(T1))
        )
        self.assertEqual(select(None, {"kind": "file"})["status"], "missing")

    def test_line_range_in_a_kernel(self):
        lines = K1.splitlines()
        start = next(i for i, x in enumerate(lines, 1) if "for (int col" in x)
        selector = dict(kind="lines", start=start, end=start + 6)
        chosen = select(entry(K1), selector)
        self.assertEqual(chosen["text"], "\n".join(lines[start - 1 : start + 6]))
        selector["hash"] = chosen["version"]

        def found(text):
            return select(entry(text), selector, "kernels/attention.cu")

        self.assertEqual(found(K1), chosen)
        self.assertEqual(
            found("// a\n// b\n" + K1),
            dict(chosen, status="moved", start=start + 2, end=start + 8),
        )
        changed = found(K1.replace("score = 0.0f", "score = 1.0f"))
        self.assertEqual((changed["status"], changed["start"]), ("ok", start))
        self.assertIn("score = 1.0f", changed["text"])
        self.assertEqual(changed["version"], sha(changed["text"]))
        self.assertEqual(found("#define MAX_ROWS 32\n")["status"], "missing")
        twice = found("// a\n" + K1 + K1)
        self.assertEqual((twice["status"], twice["version"]), ("unavailable", None))
        # At its own place the block is certain, whatever was copied elsewhere.
        self.assertEqual(found(K1 + K1), chosen)


class TargetTest(unittest.TestCase):
    def one(self, records, text):
        entries = targets(records, {"main": tree(text)}, {})
        self.assertEqual(len(entries), 1)
        return entries[0]

    def test_d4_08_and_35_review_follows_the_function(self):
        records = [watch()]
        self.assertFalse(self.one(records, T1)["needs_you"])
        first = self.one(records, T2)
        self.assertTrue(first["needs_you"])
        self.assertEqual(first["review"]["freshness"], "none")
        self.assertEqual(first["sources"], ["event:e1"])
        records.append(review(2, first["version"]))
        for text, freshness in (
            (T2, "current"),
            (T3, "stale"),
            (T4, "current"),
            (T2, "current"),
        ):
            with self.subTest(freshness=freshness):
                now = self.one(records, text)
                self.assertEqual(
                    now["review"],
                    dict(state="accepted", freshness=freshness, note="checked"),
                )
                self.assertEqual(now["needs_you"], freshness == "stale")
        # Withdrawing the review brings the changed code back.
        records.append(review(3, first["version"], state="pending"))
        self.assertTrue(self.one(records, T2)["needs_you"])

    def test_d4_10_never_shows_other_text(self):
        records = [watch(), record(2, "finish", run="r")]
        renamed = tree(T2.replace("def train", "def fit"))
        binary = {"train.py": dict(hash=sha("\0"), mode=33188)}
        for trees, status, version in (
            ({"main": renamed}, "missing", "missing:" + renamed["train.py"]["hash"]),
            ({"main": {}}, "missing", "missing"),
            ({"main": binary}, "unavailable", "unavailable:" + sha("\0")),
            ({}, "unavailable", None),
        ):
            with self.subTest(status=status):
                [found] = targets(records, trees, {})
                self.assertTrue(found["needs_you"])
                if version:  # It can be accepted, until something changes again.
                    seen = [*records, review(3, version)]
                    self.assertFalse(targets(seen, trees, {})[0]["needs_you"])
                    back = {"main": tree(T3)}
                    self.assertTrue(targets(seen, back, {})[0]["needs_you"])
                evidence = {"r": proof(tree(T1), tree(T2), finished="then")}
                shown = code(records, trees, evidence, "train-loop", "main")
                self.assertEqual(
                    [shown[k] for k in ("status", "text", "start", "end", "version")],
                    [status, None, None, None, version],
                )
                self.assertEqual((shown["run"], shown["run_finished"]), ("r", "then"))

    def test_latest_selection_and_unknown_baseline(self):
        self.assertEqual(
            targets([watch(), watch(2, active=False)], {"main": tree(T2)}, {}), []
        )
        trees = {"main": tree(T1), "copy": tree(T1), "other": tree(T3)}
        entries = targets([watch(version=None)], trees, {})
        self.assertEqual([e["worktree"] for e in entries], ["main", "other"])
        self.assertTrue(entries[0]["needs_you"])

    def test_reviews_approve_content_across_worktrees(self):
        trees = {"main": tree(T2), "same": tree(T4), "old": tree(T1), "new": tree(T3)}
        v2, v3 = sha(body_of(T2)), sha(body_of(T3))

        def needs(*reviews):
            entries = targets([watch(), *reviews], trees, {})
            self.assertEqual(entries[0]["worktree"], "main")
            return [e["worktree"] for e in entries if e["needs_you"]]

        self.assertEqual(needs(), ["main", "new", "same"])
        self.assertEqual(needs(review(2, v2)), ["new"])
        self.assertEqual(needs(review(2, v2), review(3, v3, "new")), [])
        # Accepted elsewhere, so main is covered. A revision request does not travel.
        self.assertEqual(needs(review(2, v2, "same")), ["new"])
        self.assertEqual(
            needs(review(2, v2, "same", "revision requested")), ["main", "new"]
        )


    def test_other_and_removed_worktrees(self):
        trees = {"main": tree(T1), "docs": {}}
        self.assertEqual(len(targets([watch()], trees, {})), 1)
        had_it = {"r": proof(tree(T1), {}, worktree="docs")}
        found = targets([watch()], trees, had_it)
        self.assertEqual([(e["worktree"], e["status"]) for e in found[1:]], [("docs", "missing")])
        chosen = dict(watch(), worktree="removed")
        [followed] = targets([chosen], {"main": tree(T1)}, {})
        self.assertEqual((followed["worktree"], followed["needs_you"]), ("main", False))

    def test_accepted_lines_are_followed(self):
        lines = {"kind": "lines", "start": 2, "end": 2, "hash": sha("b")}
        chosen = watch(path="k.cu", selector=lines, version=sha("b"))
        records = [chosen, review(2, sha("B"))]
        [found] = targets(records, {"main": tree("new\na\nB\nc\n", "k.cu")}, {})
        self.assertEqual((found["status"], found["needs_you"]), ("moved", False))


class ItemTest(unittest.TestCase):
    def test_same_warning_in_several_runs_is_one_item(self):
        before, after = tree("a\n", "x.cfg"), tree("b\n", "x.cfg")
        runs = [run_row("new", "fft", "th"), run_row("old"), run_row("gone", "removed")]
        evidence = {
            "gone": proof(before, None, scope=["src"], skills=["cuda"]),
            "old": proof(before, after, "then", ["src"], ["cuda"]),
            "new": proof(before, after, None, ["src"], ["cuda", "tdd"]),
        }
        used = record(1, "skill", run="new", skill="cuda")
        [item] = scope_items([used], runs, evidence)
        self.assertEqual((item["run"]["value"], item["thread"]), ("new", "th"))
        self.assertEqual(
            [(f["worktree"], f["evidence"]) for f in item["files"]],
            [("fft", "unchanged"), ("main", "unknown")],
        )
        # The old page stores reviews without a version. Scope IDs fix the content.
        old = review(2, None, item=item["id"])
        [accepted] = scope_items([old], runs, evidence)
        self.assertEqual(accepted["review"]["freshness"], "current")
        self.assertFalse(accepted["needs_you"])

        gaps = {g["id"]: g for g in gap_items([used], runs, evidence)}
        self.assertEqual(gaps.keys(), {"skill/tdd", "skill/cuda"})
        gap = gaps["skill/cuda"]
        old = review(2, None, item="skill/tdd")
        self.assertFalse(any(g["needs_you"] for g in gap_items([old], runs, evidence)))
        self.assertEqual((gap["run"]["value"], gap["basis"]), ("old", "unknown"))
        self.assertFalse(gap["needs_you"])
        self.assertEqual(gap.keys(), item.keys())
        self.assertEqual(
            item.keys(),
            set(
                "id kind thread run about needs_you summary verdict requirements"
                " requirement_current files version review answers basis sources".split()
            ),
        )


class BoardTest(unittest.TestCase):
    """The same functions on a real repository and store."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def commit(self, **files):
        def git(*args):
            subprocess.check_call(["git", "-C", self.root, *args])

        git("init", "-q")
        for name, text in files.items():
            self.write(name, text)
        git("add", ".")
        git("-c", "user.name=t", "-c", "user.email=t@example.com",
            "-c", "commit.gpgsign=false", "commit", "-qm", "start")  # fmt: skip
        return Board(self.root)

    def write(self, name, text):
        (self.root / name.replace("__", ".")).write_bytes(text.encode())

    def test_d4_05_whole_function_beside_the_diff(self):
        board = self.commit(train__py=T1, other__py="x = 1\n")
        board.record(watch()["body"], "ov-07")
        first = board.start("Fix training")
        self.write("train__py", T2)
        self.write("other__py", "x = 2\n")
        board.finish(first)
        second = board.start("Silent")

        def show(target="train-loop", worktree="main"):
            trees = board.trees()
            return code(board.records(), trees, board.evidence(trees), target, worktree)

        shown = show()
        self.assertEqual(shown["text"], body_of(T2))
        self.assertTrue(shown["text"].endswith("return model"))
        self.assertEqual((shown["start"], shown["end"], shown["run"]), (4, 11, first))
        self.assertIn("+    optimizer = torch.optim.AdamW", shown["diff"])
        self.assertNotIn("x = 2", str(shown))
        # A run without any records is still found once it changes the file.
        self.write("train__py", T3)
        shown = show()
        self.assertEqual((shown["run"], shown["run_finished"]), (second, None))
        self.assertIn("lr=0.0005", shown["diff"])
        for bad in (("other", "main"), ("train-loop", "../main")):
            with self.assertRaises(ValueError):
                show(*bad)

    def test_solo_scope_warning(self):
        s1 = block("S1")
        s0 = s1.replace("version = 0.2.0\n", "")
        board = self.commit(parser__py=block("P1"), setup__cfg=s0)
        board.start("Speed up the parser", scope=["parser.py"])
        self.write("parser__py", block("P2"))

        def items(text):
            self.write("setup__cfg", text)
            return scope_items(
                board.records(), board.runs(), board.evidence(board.trees())
            )

        [item] = items(s1)
        self.assertEqual(item["summary"], "setup.cfg is outside the declared scope")
        self.assertTrue(item["needs_you"])
        board.record(
            dict(v=2, type="review", source="human", item=item["id"],
                 version=item["version"], state="accepted", summary="")
        )  # fmt: skip
        [other] = items(s1.replace("0.2.0", "0.3.0"))
        self.assertNotEqual(other["id"], item["id"])
        self.assertTrue(other["needs_you"])
        self.assertFalse(items(s1)[0]["needs_you"])


if __name__ == "__main__":
    unittest.main()
