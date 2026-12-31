"""What a task touched and what else may be affected. All files are invented."""

import json
import re
import subprocess
import unittest
from unittest import mock

from agentboard import impact
from agentboard.repository import changes

from tests.test_i2 import Case, git
from tests.test_u2 import LINKS, NODE, example, module, words

HEADER = "#pragma once\nvoid blur(float *a);\ninline int twice(int n) { return n * 2; }\n"
KERNEL = '#include "blur.h"\n__global__ void blur(float *a) { a[0] /= 3.0f; }\n'
WRAPPER = '#include <kernels/blur.h>\nvoid run(float *p) { blur<<<1, 1>>>(p); }\n'


def tree(files):
    return {path: dict(hash=str(hash(text)), mode=33188, text=text) for path, text in files.items()}


def reach(before, **edits):
    """{path: ["how target names places"]} after replacing files, and what stays unknown."""
    now = before | edits.pop("files")
    old, new = tree(before), tree({k: v for k, v in now.items() if v is not None})
    found, unknown = impact.affects(old, new, changes(old, new, [])[0])
    text = {
        entry["path"]: [" ".join([link["how"], link["of"], *link["names"], str(link["places"])]) for link in entry["links"]]
        for entry in found
    }
    return text, unknown


class AffectedTest(unittest.TestCase):
    def test_python_imports(self):
        before = {
            "src/lab/__init__.py": "", "src/lab/train.py": "def step(): return 1\n", "src/lab/other.py": "train = 1\n",
            "src/lab/loop.py": "from . import train\n\ntrain.step()\n", "src/lab/deep/__init__.py": "",
            "src/lab/deep/a.py": "from ..train import step\n", "src/lab/deep/b.py": "from .train import step\n",
            "tests/test_train.py": "from lab.train import step as s\n", "run.py": "import lab.train as t\n",
            "word.py": "# import lab.train\nx = 'lab.train'\n", "elsewhere.py": "import train\n",
            "broken.py": "import lab.train\ndef (:\n",
        }  # fmt: skip
        found, unknown = reach(before, files={"src/lab/train.py": "def step(): return 2\n"})
        self.assertEqual(
            found,
            {
                "run.py": ["imports src/lab/train.py 1"],
                "src/lab/deep/a.py": ["imports src/lab/train.py step 1"],
                "src/lab/loop.py": ["imports src/lab/train.py step 1"],
                "tests/test_train.py": ["imports src/lab/train.py step 1"],
            },
        )
        self.assertEqual(unknown, dict(unread=1, shared=[], other=0))
        # A package runs its __init__ for every import below it.
        found, _ = reach(before, files={"src/lab/__init__.py": "x = 1\n"})
        self.assertEqual(sorted(found), ["run.py", "src/lab/deep/a.py", "src/lab/loop.py", "tests/test_train.py"])

    def test_python_names_that_fit_several_files(self):
        before = {"a/util.py": "x = 1\n", "b/util.py": "x = 1\n", "util.py": "x = 1\n",
                  "a/main.py": "import util\n", "b/main.py": "import util\n", "c/main.py": "import a.util\n"}  # fmt: skip
        found, _ = reach(before, files={"a/util.py": "x = 2\n"})
        self.assertEqual(found, {"a/main.py": ["imports a/util.py 2"], "c/main.py": ["imports a/util.py 1"]})
        # The importer of a file that is gone is listed too.
        found, _ = reach(before, files={"a/util.py": None})
        self.assertEqual(sorted(found), ["a/main.py", "c/main.py"])

    def test_includes_and_mentions(self):
        before = {
            "kernels/blur.h": HEADER, "kernels/blur.cu": KERNEL, "app/run.cu": WRAPPER, "old/blur.h": HEADER,
            "old/use.c": '#include "blur.h"\n', "far.c": '#include "blur.h"\n',
            "note.c": '// #include "blur.h" and blur()\nconst char *s = "blur";\n', "blur.py": "blur = 1\n",
        }  # fmt: skip
        found, unknown = reach(before, files={"kernels/blur.h": HEADER.replace("2", "3")})
        self.assertEqual(
            found,
            {
                "app/run.cu": ["includes kernels/blur.h 1"],
                "far.c": ["includes kernels/blur.h 2"],
                "kernels/blur.cu": ["includes kernels/blur.h 1"],
            },
        )
        self.assertEqual(unknown["shared"], ["twice"])  # both headers define it
        found, unknown = reach(before, files={"kernels/blur.cu": KERNEL.replace("3.0f", "2.0f")})
        self.assertEqual(
            found,
            {
                "app/run.cu": ["mentions kernels/blur.cu blur 1"],
                "kernels/blur.h": ["mentions kernels/blur.cu blur 1"],
                "old/blur.h": ["mentions kernels/blur.cu blur 1"],
            },
        )
        self.assertEqual(unknown, dict(unread=0, shared=[], other=0))

    def test_what_stays_unknown(self):
        old = tree({"a.py": "def f(): pass\n", "notes.md": "a", "data.bin": "a"})
        new = tree({"a.py": "def f(): return 1\n", "notes.md": "b"}) | {
            "secret.py": dict(hash="1", mode=1, reason="left out"), "large.cu": dict(hash="2", mode=1),
        }  # fmt: skip
        found, unknown = impact.affects(old, new, changes(old, new, [])[0])
        self.assertEqual((found, unknown), ([], dict(unread=2, shared=[], other=2)))


class RouteTest(Case):
    def setUp(self):
        super().setUp()
        self.board = self.empty("lab")
        self.root = self.board.root
        (self.root / "kernels").mkdir()
        for name, text in {"kernels/blur.h": HEADER, "kernels/blur.cu": KERNEL, "run.cu": WRAPPER,
                           "train.py": "def step():\n    return 1\n\n\ndef stop():\n    return 0\n",
                           "test_train.py": "from train import step\n"}.items():  # fmt: skip
            (self.root / name).write_text(text)
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "start")
        self.client = self.serve(self.board)

    def edit(self, name, old, new):
        text = (self.root / name).read_text()
        self.assertIn(old, text)
        (self.root / name).write_text(text.replace(old, new))

    def watch(self, target, path, name):
        body = dict(target=target, path=path, selector=dict(kind="function", name=name))
        self.assertEqual(self.client.post("/watch", body)[0], 200)

    def test_one_task_from_workstream_to_what_it_may_affect(self):
        for target, path, name in (("k", "kernels/blur.cu", "blur"), ("s", "train.py", "step"), ("e", "train.py", "stop"), ("r", "run.cu", "run")):
            self.watch(target, path, name)
        record = self.board.record
        record(dict(v=2, type="workstream", source="reported", agent="a", workstream="speed", title="Speed"))
        record(dict(v=2, type="thread", source="reported", agent="a", thread="fft", title="Kernel", state="active", workstreams=["speed"]))
        run = self.board.start("Make it faster", thread="fft")
        self.edit("kernels/blur.cu", "3.0f", "2.0f")
        self.edit("train.py", "return 1", "return 2")
        named = record(dict(v=2, type="decision", source="reported", agent="a", run=run, files=["train.py", "run.cu"], summary="Step twice"))
        loose = record(dict(v=2, type="decision", source="reported", agent="a", run=run, summary="Wait"))
        record(dict(v=2, type="decision", source="reported", agent="a", files=["train.py"], summary="Before any run"))
        test = record(dict(v=2, type="test", source="observed", run=run, command="t", exit_code=0, seconds=1.0, code="x",
                           outcome="passed", behaviors=[], untested={"train.py": [2], "gone.py": [1]}))  # fmt: skip
        before = self.board.position()
        found = self.client.get("/impact?run=" + run)
        self.assertEqual(self.board.position(), before)  # reading stores nothing
        self.assertEqual(
            [found[k] for k in ("run", "task", "thread", "workstreams", "basis", "worktree", "compared")],
            [run, "Make it faster", "fft", ["speed"], "reported", "main", True],
        )
        self.assertEqual(
            [(f["path"], f["functions"], f["kernels"], f["basis"], f["functions_basis"]) for f in found["files"]],
            [("kernels/blur.cu", ["blur"], ["blur"], "observed", "inferred"), ("train.py", ["step"], [], "observed", "observed")],
        )
        self.assertEqual([(d["item"], d["files"], d["basis"]) for d in found["decisions"]],
                         [(loose, [], "reported"), (named, ["train.py"], "reported")])  # fmt: skip
        self.assertEqual([(t["event"], t["basis"], t["current"], t["missed"]) for t in found["tests"]],
                         [("event:" + test, "observed", False, [dict(path="train.py", lines=1)])])  # fmt: skip
        self.assertEqual({w["target"]: (w["changed"], w["basis"]) for w in found["watched"]},
                         {"k": (True, "inferred"), "s": (True, "observed"), "e": (False, "observed")})  # fmt: skip
        self.assertEqual([entry["path"] for entry in found["affected"]], ["kernels/blur.h", "run.cu", "test_train.py"])
        self.assertEqual({entry["basis"] for entry in found["affected"]}, {"inferred"})
        self.assertEqual(self.client.send("GET", "/impact?run=nope")[0], 400)
        self.assertEqual(self.client.send("GET", "/impact", Host="evil.example")[0], 403)

    def test_without_a_run(self):
        self.edit("train.py", "return 1", "return 2")
        found = self.client.get("/impact")
        self.assertEqual((found["run"], found["thread"], found["basis"], found["decisions"], found["tests"]), (None, None, "unknown", [], []))
        self.assertEqual([entry["path"] for entry in found["affected"]], ["test_train.py"])

    def test_a_removed_worktree_is_unknown(self):
        run = self.board.start("Make it faster")
        with mock.patch.object(self.board, "root_of", return_value=None):
            found = self.client.get("/impact?run=" + run)
        self.assertEqual((found["compared"], found["files"], found["affected"], found["unknown"]), (False, [], [], None))


@unittest.skipUnless(NODE, "Node is not installed")
class PageTest(unittest.TestCase):
    def draw(self, **changed):
        found = dict(
            run="a1b2c3d4e5f6", task="Tune <b>", thread="stabilize", worktree="main", workstreams=["training"],
            basis="reported", compared=True, tests=[], decisions=[], watched=[], affected=[],
            files=[dict(path="k.cu", status="modified", functions=["blur"], kernels=["blur"], basis="observed", functions_basis="inferred")],
            unknown=dict(unread=0, shared=[], other=0),
        )  # fmt: skip
        page = module("pages/impact.js", LINKS)
        script = f"""const {{map}} = await import({json.dumps(page)});
console.log(JSON.stringify(map({json.dumps(found | changed)}, {json.dumps(example())})));"""
        result = subprocess.run([NODE, "--input-type=module"], input=script, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_each_link_opens_a_page_and_says_how_it_is_known(self):
        link = dict(how="imports", of="lab/train.py", names=["step"], places=2)
        html = self.draw(
            affected=[dict(path=f"f{n}.py", changed=n == 0, basis="inferred", links=[link]) for n in range(9)],
            decisions=[dict(item="e09", kind="decision", summary="<img>", files=["k.cu"], basis="reported")],
            tests=[dict(event="event:t", outcome="passed", summary="3 passed", command="t", basis="observed",
                        current=False, missed=None, files=[])],
            watched=[dict(target="k", path="k.cu", selector=dict(kind="function", name="blur"), changed=None, basis="unknown")],
            unknown=dict(unread=2, shared=["init"], other=1),
        )  # fmt: skip
        self.assertNotRegex(html, "<img|<b>")
        self.assertEqual(
            re.findall(r'data-(?:open|change|watch-path)="([^"]*)"', html)[:7],
            ["workstream:training", "thread:stabilize", "run:a1b2c3d4e5f6", "main\nk.cu", "item:e09", "target:k", "f0.py"],
        )
        text = words(html)
        for expected in (
            "Part of reported", "Changed files observed", "May be affected inferred", "Show all 9",
            "kernel blur(), found without a compiler", "Measured. The files changed since. Which changed lines it reached is unknown",
            "Whether this task changed it is unknown", "Imports train.py and mentions step, or another of 2 files that fit. Also changed by this task",
            "2 files could not be read.", "init is defined in several files", "What uses the 1 changed file in other languages",
        ):  # fmt: skip
            self.assertIn(expected, text)

    def test_nothing_known_is_said_so(self):
        text = words(self.draw(thread=None, workstreams=[], basis="unknown"))
        for expected in ("No thread was reported", "No test result belongs to this task", "No other file was found", "can still be affected"):
            self.assertIn(expected, text)
        self.assertIn("is unknown", words(self.draw(compared=False)))


if __name__ == "__main__":
    unittest.main()
