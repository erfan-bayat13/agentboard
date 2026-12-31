"""Intent and decision checks. D4 IDs refer to docs/dev/acceptance.md."""

import json
import re
import unittest
from pathlib import Path

from agentboard.history import Conflict, fold, modern
from agentboard.intent import check_decision, items, requirements

DOCS = Path(__file__).parents[1] / "docs/dev"
RUN = "a1b2c3d4e5f6"


def blocks(name):
    found = re.findall(r"^```json\n(.*?)^```", (DOCS / name).read_text(), re.M | re.S)
    return [json.loads(block) for block in found]


class IntentTest(unittest.TestCase):
    def setUp(self):
        self.records = [dict(r, worktree="main") for r in blocks("scenarios.md")[0]]
        self.runs = [
            dict(id="0f1e2d3c4b5a", thread="attention-kernel", worktree="main",
                 started="2026-12-30T20:00:00Z"),
            dict(id=RUN, thread="stabilize-training", worktree="main",
                 started="2026-12-30T17:50:00Z"),
        ]  # fmt: skip
        self.evidence = {
            "0f1e2d3c4b5a": {"files": [{"path": "kernels/attention.cu"}]},
            RUN: {"files": [{"path": "tests/test_train.py"}, {"path": "train.py"}]},
        }

    def add(self, key, kind, source="reported", /, observed=None, worktree="main", **body):
        seq = self.records[-1]["seq"] + 1 if self.records else 1
        self.records.append(
            dict(
                seq=seq, id=key, received_at="2026-12-31T08:45:00Z", worktree=worktree,
                observed=observed or {}, body=dict(v=2, type=kind, source=source, **body),
            )
        )  # fmt: skip

    def items(self, train="T2", trees=None):
        trees = {"main": {"train.py": {"hash": train}}} if trees is None else trees
        state = fold(self.records, self.runs)
        found = items(self.records, self.runs, state, self.evidence, trees)
        return {i["id"]: i for i in found}

    def accept(self, item, version):
        self.add("review-" + item, "review", "human", item=item, version=version,
                 state="accepted", summary="checked")  # fmt: skip

    def propose(self, key, text, base=1):
        self.add(key, "requirement_proposal", agent="lead", requirement="REQ-01",
                 kind="constraint", text=text, base_version=base)  # fmt: skip

    def decide(self, key, proposal, state="accepted"):
        self.add(key, "requirement_decision", "human", proposal=proposal, state=state)

    def test_contract_example(self):
        records, expected = blocks("contract.md")
        trees = {"main": {"train.py": {"hash": "t1"}}, "fft": {"kernels/fft.cu": {"hash": "k1"}}}
        found = items(records, expected["runs"], fold(records, expected["runs"]), {}, trees)
        for item in found + expected["items"]:
            item.pop("version")  # The document uses placeholders
        self.assertEqual(found, expected["items"])
        self.assertEqual(requirements(records), expected["requirements"])

    def test_overnight_items(self):  # D4-04
        found = self.items()
        self.assertEqual(list(found), ["ov-42", "ov-38", "ov-26"])
        self.assertEqual([i["needs_you"] for i in found.values()], [True, True, False])
        self.assertEqual(
            found["ov-42"]["run"], dict(value=RUN, basis="inferred", sources=["event:ov-42"])
        )
        self.assertEqual(found["ov-42"]["about"], [])
        self.assertEqual(found["ov-26"]["run"]["basis"], "reported")
        self.runs[1]["worktree"] = "gpu"
        self.assertEqual(self.items()["ov-42"]["run"]["basis"], "unknown")

    def test_two_amendments_on_one_base(self):  # D4-07
        self.accept("ov-42", self.items()["ov-42"]["version"])
        self.propose("p1", "Allow AdamW")
        self.propose("p2", "Require momentum")
        before = requirements(self.records)[0]
        self.assertEqual(before["accepted"]["text"], "Keep SGD")
        self.assertEqual([p["outdated"] for p in before["proposals"]], [False, False])
        self.assertFalse(self.items()["ov-42"]["needs_you"])
        check_decision(self.records, "p1", "accepted")
        self.decide("d1", "p1")
        with self.assertRaises(Conflict):
            check_decision(self.records, "p2", "accepted")
        after = requirements(self.records)
        self.decide("d2", "p2")  # Stored by a race, must change nothing
        self.assertEqual(requirements(self.records), after)
        self.assertEqual(
            [(h["version"], h["text"]) for h in after[0]["history"]],
            [(1, "Keep SGD"), (2, "Allow AdamW")],
        )
        self.assertEqual([(p["id"], p["outdated"]) for p in after[0]["proposals"]], [("p2", True)])
        item = self.items()["ov-42"]
        self.assertEqual(item["requirements"], ["requirement:REQ-01@1"])
        self.assertIs(item["requirement_current"], False)
        self.assertEqual((item["review"]["freshness"], item["needs_you"]), ("stale", True))
        check_decision(self.records, "p2", "rejected")
        self.decide("d3", "p2", "rejected")
        self.assertEqual(requirements(self.records)[0]["proposals"], [])
        for proposal in ("p1", "p2", "nothing"):
            with self.assertRaises(ValueError) as caught:
                check_decision(self.records, proposal, "accepted")
            self.assertNotIsInstance(caught.exception, Conflict)

    def test_later_run_is_not_inferred(self):
        late = dict(self.runs[1], id="late", started="2026-12-31T08:00:00Z")
        self.runs.insert(0, late)
        self.evidence["late"] = self.evidence[RUN]
        self.assertEqual(self.items()["ov-42"]["run"]["value"], RUN)

    def test_reopen_a_reviewed_change(self):  # D4-08, D4-09
        self.accept("ov-42", self.items()["ov-42"]["version"])
        for train, evidence, freshness in (
            ("T2", "unchanged", "current"),
            ("T3", "changed", "stale"),
            ("T4", "changed", "stale"),
            ("T2", "unchanged", "current"),
        ):
            with self.subTest(train):
                item = self.items(train)["ov-42"]
                self.assertEqual(item["files"][0]["evidence"], evidence)
                self.assertEqual(
                    item["review"], dict(state="accepted", freshness=freshness, note="checked")
                )
                self.assertEqual(item["needs_you"], freshness == "stale")

    def test_evidence_that_cannot_be_compared(self):
        self.add("gone", "decision", agent="w", summary="x", worktree="gpu",
                 files=["train.py"], observed={"train.py": "T1"})  # fmt: skip
        self.add("unmeasured", "decision", agent="w", summary="x", files=["train.py"])
        found = self.items()
        for key, live in (("gone", None), ("unmeasured", "T2")):
            file = found[key]["files"][0]
            self.assertEqual((file["evidence"], file["hash"]), ("unknown", live))
        self.accept("gone", found["gone"]["version"])
        self.accept("ov-42", found["ov-42"]["version"])
        removed = self.items(trees={})
        for key in ("gone", "ov-42"):
            self.assertEqual(removed[key]["review"]["freshness"], "unknown")
            self.assertFalse(removed[key]["needs_you"])
        deleted = self.items(trees={"main": {}})
        self.assertTrue(deleted["ov-42"]["needs_you"])
        self.assertEqual(deleted["ov-42"]["files"][0]["evidence"], "missing")

    def test_version_1_events(self):
        self.records = []
        for key, kind in (("a", "assessment"), ("d", "decision")):
            self.add(key, kind)
            body = dict(v=1, type=kind, source="reported", agent="lead", summary="Old",
                        file="train.py", tokens=None)  # fmt: skip
            self.records[-1]["body"] = modern(body, RUN)
        found = self.items()
        self.assertEqual([found[k]["needs_you"] for k in "ad"], [True, False])
        self.assertEqual(found["a"]["thread"], "stabilize-training")
        self.assertEqual((found["a"]["verdict"], found["a"]["requirements"]), (None, []))
        for key in "ad":
            self.add("r" + key, "review", "review", item=key, state="accepted", summary="ok")
        for item in self.items().values():
            self.assertEqual((item["review"]["freshness"], item["needs_you"]), ("unknown", True))

    def test_questions_appear_and_clear(self):
        def ask(key, question):
            self.add(key, "thread", agent="w", thread="attention-kernel", question=question)

        ask("again", "Fix batch 64, or benchmark at 32?")
        self.assertIn("ov-38", self.items())
        self.accept("ov-38", self.items()["ov-38"]["version"])
        self.assertFalse(self.items()["ov-38"]["needs_you"])
        ask("new", "Use float16?")
        self.assertEqual([i for i, v in self.items().items() if v["kind"] == "question"], ["new"])
        self.add("elsewhere", "thread", agent="w", thread="attention-kernel",
                 waiting_on="thread:shard-gen")  # fmt: skip
        self.assertFalse(self.items()["new"]["needs_you"])
        self.add("finished", "thread", agent="w", thread="attention-kernel", state="done")
        self.assertNotIn("new", self.items())
        ask("later", "Ship it?")
        ask("clear", None)
        self.assertNotIn("question", {i["kind"] for i in self.items().values()})
