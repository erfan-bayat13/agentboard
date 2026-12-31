"""Watching code from the Code page: choosing, following, replacing, stopping and undoing."""

import hashlib
import json
from urllib.parse import urlencode

from agentboard.board import Board
from agentboard.repository import MAX_TEXT

from tests.test_i2 import Case, git

PYTHON = "import os\n\n\ndef load():\n    return 1\n\n\nclass Trainer:\n    @property\n    def step(self):\n        return 2\n"
KERNEL = "__global__ void blur(float *a) {\n  int i = threadIdx.x;\n  a[i] /= 3.0f;\n}\n\nvoid run() {\n  int n = 1;\n}\n"


def sha(*lines):
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


class WatchTest(Case):
    def setUp(self):
        super().setUp()
        self.board = self.empty("lab")
        self.root = self.board.root
        self.put("train.py", PYTHON)
        self.put("blur.cu", KERNEL)
        self.put(".gitignore", "secret.txt\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "start")
        self.client = self.serve(self.board)

    def put(self, name, text):
        (self.root / name).write_text(text, "utf-8", newline="\n")

    def file(self, path):
        status, content = self.client.send("GET", "/file?" + urlencode(dict(path=path)))
        return status, json.loads(content)

    def watch(self, target, path=None, **more):
        body = dict(target=target, **more) | (dict(path=path) if path else {})
        return self.client.post("/watch", body)[0]

    def lines(self, target, start, end, seen=None, **more):
        seen = seen or self.file("blur.cu")[1]["lines"]
        selector = dict(kind="lines", start=start, end=end, hash=sha(*seen[start - 1 : end]))
        return self.watch(target, "blur.cu", selector=selector, **more)

    def targets(self):
        return {t["id"]: t for t in self.client.get("/project")["targets"]}

    def test_only_visible_text_files_are_shown(self):
        self.put("secret.txt", "hidden")
        (self.root / "link.py").symlink_to("train.py")
        (self.tmp / "outside.py").write_text("x = 1\n")
        (self.root / "folder").symlink_to(self.tmp)
        (self.root / "binary").write_bytes(b"\0\1")
        self.put("large.py", "#" * (MAX_TEXT + 1))
        found = self.client.get("/files")
        self.assertEqual(found, dict(worktree="main", paths=[".gitignore", "blur.cu", "train.py"]))
        for path in ("secret.txt", "link.py", "folder/outside.py", "../outside.py", "binary", "large.py",
                     str(self.tmp / "outside.py"), ".git/config", "", "nope.py"):  # fmt: skip
            with self.subTest(path):
                status, answer = self.file(path)
                self.assertEqual((status, list(answer)), (400, ["error"]))
        self.assertEqual(self.client.send("GET", "/file")[0], 400)
        for route in ("/files", "/file?path=train.py"):
            self.assertEqual(self.client.send("GET", route, Host="evil.example")[0], 403)

    def test_functions_to_choose_from(self):
        _, shown = self.file("train.py")
        self.assertEqual(shown["lines"], PYTHON.splitlines())
        self.assertEqual(
            [(f["name"], f["start"], f["end"]) for f in shown["functions"]],
            [("load", 4, 5), ("Trainer.step", 9, 11)],
        )
        self.assertEqual(shown["functions"][0]["hash"], sha("def load():", "    return 1"))
        self.assertEqual(shown["left_out"], [])
        kernels = self.file("blur.cu")[1]["functions"]
        self.assertEqual(
            [(f["name"], f["kind"], f["start"], f["end"]) for f in kernels],
            [("blur", "kernel", 1, 4), ("run", "function", 6, 8)],
        )
        self.assertEqual(kernels[0]["hash"], sha(*KERNEL.splitlines()[:4]))
        self.put("blur.cu", KERNEL + "}\n")
        self.assertIsNone(self.file("blur.cu")[1]["functions"])
        self.put("train.py", "def broken(:\n")
        self.assertIsNone(self.file("train.py")[1]["functions"])

    def test_a_function_that_changed_after_it_was_shown(self):
        step = self.file("train.py")[1]["functions"][1]
        selector = dict(kind="function", name=step["name"], hash=step["hash"])
        self.put("train.py", PYTHON.replace("return 2", "return 3"))
        self.assertEqual(self.watch("step", "train.py", selector=selector), 409)
        self.put("train.py", "import os\n")
        self.assertEqual(self.watch("step", "train.py", selector=selector), 409)
        self.put("train.py", PYTHON)
        self.assertEqual(self.watch("step", "train.py", selector=selector), 200)
        self.assertEqual(self.targets()["step"]["selector"], dict(kind="function", name="Trainer.step"))
        self.assertFalse(self.targets()["step"]["needs_you"])
        self.put("train.py", PYTHON.replace("return 2", "return 3"))
        self.assertTrue(self.targets()["step"]["needs_you"])

    def test_a_kernel_range_is_followed_but_never_guessed(self):
        seen = self.file("blur.cu")[1]["lines"]
        self.put("blur.cu", "// new\n" + KERNEL)
        self.assertEqual(self.lines("k", 2, 3, seen), 409)
        self.put("blur.cu", KERNEL)
        self.assertEqual(self.lines("k", 2, 3, seen), 200)

        def state(text):
            self.put("blur.cu", text)
            found = self.targets()["k"]
            return tuple(found[name] for name in ("status", "start", "end", "places", "needs_you"))

        self.assertEqual(state(KERNEL), ("ok", 2, 3, None, False))
        self.assertEqual(state("// new\n" + KERNEL), ("moved", 3, 4, None, False))
        self.assertEqual(state(KERNEL.replace("3.0f", "2.0f")), ("ok", 2, 3, None, True))
        self.assertEqual(state("// new\n" + KERNEL + KERNEL), ("unavailable", None, None, 2, True))
        self.assertEqual(state("// short\n"), ("missing", None, None, None, True))

    def test_a_kernel_is_followed_by_name(self):
        shown = self.file("blur.cu")[1]["functions"][0]
        selector = dict(kind="function", name="blur", hash=shown["hash"])
        self.put("blur.cu", KERNEL.replace("3.0f", "2.0f"))
        self.assertEqual(self.watch("k", "blur.cu", selector=selector), 409)
        self.put("blur.cu", KERNEL)
        self.assertEqual(self.watch("k", "blur.cu", selector=selector), 200)

        def state(text):
            self.put("blur.cu", text)
            found = self.targets()["k"]
            return tuple(found[name] for name in ("status", "start", "end", "places", "needs_you"))

        moved = "void before() {}\n" + KERNEL.replace("int n = 1", "int n = 2")
        self.assertEqual(state(moved), ("ok", 2, 5, None, False))
        self.assertEqual(state(KERNEL.replace("3.0f", "2.0f")), ("ok", 1, 4, None, True))
        overload = "__global__ void blur(double *a) {}\n"
        self.assertEqual(state(KERNEL + overload), ("unavailable", None, None, 2, True))
        self.assertEqual(state(KERNEL.replace("blur", "sharpen")), ("missing", None, None, None, True))
        self.assertEqual(state("#if A\nvoid blur() {\n#else\nvoid blur(int a) {\n#endif\n}\n"),
                         ("unavailable", None, None, None, True))  # fmt: skip

    def test_overloads_are_chosen_with_their_parameters(self):
        self.put("blur.cu", KERNEL + "__global__ void blur(double *a) { a[0] = 1; }\n")
        name = "blur(double *a)"
        self.assertEqual([f["name"] for f in self.file("blur.cu")[1]["functions"]], ["blur(float *a)", "run", name])
        self.assertEqual(self.watch("k", "blur.cu", selector=dict(kind="function", name="blur")), 400)
        self.assertEqual(self.watch("k", "blur.cu", selector=dict(kind="function", name=name)), 200)
        self.put("blur.cu", KERNEL.replace("3.0f", "2.0f") + "__global__ void blur(double *a) { a[0] = 1; }\n")
        self.assertFalse(self.targets()["k"]["needs_you"])
        self.put("blur.cu", KERNEL)  # the other overload is not taken for this one
        self.assertEqual(self.targets()["k"]["status"], "missing")

    def test_accepted_text_that_became_ambiguous(self):
        self.lines("k", 2, 3)
        changed = KERNEL.replace("3.0f", "2.0f")
        self.put("blur.cu", changed)
        version = self.targets()["k"]["version"]
        body = dict(target="k", worktree="main", version=version, state="accepted", note="")
        self.assertEqual(self.client.post("/review", body)[0], 200)
        self.put("blur.cu", "// new\n" + changed + changed)
        found = self.targets()["k"]
        self.assertEqual((found["places"], found["needs_you"]), (2, True))

    def test_lines_that_occur_twice_cannot_be_chosen(self):
        """Deleting the chosen copy would otherwise move the watch to the other one."""
        self.put("blur.cu", KERNEL + KERNEL)
        self.assertEqual(self.lines("k", 4, 4), 400)
        self.assertEqual(self.lines("k", 8, 9), 200)

    def test_selecting_again_replaces_the_old_target(self):
        self.lines("old", 2, 3)
        self.assertEqual(self.lines("new", 6, 7, replaces="nope"), 400)
        self.assertEqual(self.lines("old", 6, 7, replaces="old"), 400)
        self.assertEqual(self.lines("new", 7, 6, seen=["x"] * 9, replaces="old"), 409)
        self.assertEqual(list(self.targets()), ["old"])  # a refused choice keeps the old one
        self.assertEqual(self.lines("new", 6, 7, replaces="old"), 200)
        self.assertEqual(list(self.targets()), ["new"])

    def test_undo_keeps_the_baseline_and_the_review(self):
        self.lines("k", 2, 3)
        before = self.targets()["k"]
        self.assertEqual(self.watch("k", active=False), 200)
        self.assertEqual(self.targets(), {})
        self.assertEqual(self.watch("k"), 200)
        self.assertEqual(self.targets()["k"], before)
        self.watch("k", active=False)
        self.put("blur.cu", KERNEL.replace("3.0f", "2.0f"))
        self.watch("k")
        self.assertTrue(self.targets()["k"]["needs_you"])
        self.assertEqual(self.watch("never"), 400)

    def test_undo_from_another_worktree_keeps_the_place(self):
        self.lines("k", 2, 3)
        git(self.root, "worktree", "add", "-q", self.tmp / "side")
        self.watch("k", active=False)
        self.assertEqual(self.serve(Board(self.tmp / "side")).post("/watch", dict(target="k"))[0], 200)
        self.assertEqual(self.targets()["k"]["worktree"], "main")
