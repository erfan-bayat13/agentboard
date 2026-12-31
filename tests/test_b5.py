"""Token and skill checks. D4 IDs refer to docs/dev/acceptance.md."""

import json
import re
import unittest
from pathlib import Path

from agentboard.history import fold
from agentboard.telemetry import skills, thread_tokens, tokens

DOCS = Path(__file__).parents[1] / "docs/dev"
UNKNOWN = dict(value=None, basis="unknown", sources=[])


def blocks(name):
    text = (DOCS / name).read_text(encoding="utf-8")
    return [json.loads(b) for b in re.findall(r"^```json\n(.*?)^```", text, re.M | re.S)]


def records_in(name):
    return next(b for b in blocks(name) if isinstance(b, list) and "seq" in b[0])


def run(name, thread=None):
    return dict(id=name, thread=thread)


def record(seq, kind="progress", observed=None, minute=None, **body):
    return dict(
        seq=seq, id=f"r{seq}", received_at=f"2026-12-30T12:{minute or seq:02}:00+00:00",
        worktree="main", observed=observed or {}, body=dict(type=kind, run="run", **body),
    )  # fmt: skip


def skill(seq, observed=None, used=None, **body):
    if used is not None:
        body["occurred_at"] = f"2026-12-30T12:{used:02}:00Z"
    return record(seq, "skill", observed, skill="debug", files=["a.py"], **body)


class ExampleTest(unittest.TestCase):
    def test_contract_example(self):
        records = records_in("contract.md")
        expected = next(b for b in blocks("contract.md") if "tokens" in b)
        runs = [run("0f1e2d3c4b5a", "cuda-fft"), run("a1b2c3d4e5f6", "stabilize")]
        evidence = {r["id"]: dict(baseline={}, current=None) for r in runs}
        state = fold(records, runs)
        self.assertEqual(tokens(records, runs, state), expected["tokens"])
        self.assertEqual(skills(records, runs, state, evidence), expected["skills"])
        self.assertEqual(
            thread_tokens(records, runs, state),
            {t["id"]: t["tokens"] for t in expected["threads"]},
        )


class OvernightTest(unittest.TestCase):
    def setUp(self):
        self.records = records_in("scenarios.md")
        self.runs = [
            run("0f1e2d3c4b5a", "attention-kernel"),
            run("a1b2c3d4e5f6", "stabilize-training"),
        ]

    def test_token_tables(self):  # D4-32
        state = fold(self.records, self.runs)
        result = tokens(self.records, self.runs, state)
        sources = ["event:ov-25", "event:ov-27", "event:ov-33", "event:ov-36", "event:ov-43"]
        self.assertEqual(
            result.pop("total"), dict(value=35860, basis="reported", sources=sources)
        )
        self.assertEqual(
            {name: {g["key"]: g["value"] for g in groups} for name, groups in result.items()},
            {
                "by_agent": {"worker-a": 12440, "worker-b": 21300, "lead": 2120},
                "by_thread": {
                    "stabilize-training": 12440, "attention-kernel": 21300, None: 2120,
                },
                "by_phase": {
                    "diagnosis": 4280, "design": 6900, "implementation": 22560,
                    "review": 2120,
                },
            },
        )  # fmt: skip
        threads = thread_tokens(self.records, self.runs, state)
        self.assertEqual(threads["shard-gen"], UNKNOWN)
        self.assertEqual(threads["stabilize-training"]["value"], 12440)
        self.assertEqual(threads["attention-kernel"]["value"], 21300)

    def test_kernel_skill(self):  # D4-29
        evidence = {"0f1e2d3c4b5a": dict(baseline={}, current=None)}
        state = fold(self.records, self.runs)

        def entry():
            (result,) = skills(self.records, self.runs, state, evidence)
            return result

        result = entry()
        self.assertEqual((result["skill"], result["reports"]), ("cuda-kernels", 1))
        self.assertEqual(result["loads"], UNKNOWN)
        self.assertEqual(
            result["uses"][0]["timing"],
            dict(value="after", basis="inferred", sources=["event:ov-32", "event:ov-34"]),
        )
        body = next(r["body"] for r in self.records if r["id"] == "ov-34")
        del body["occurred_at"]
        self.assertEqual(entry()["uses"][0]["timing"], UNKNOWN)


class TokenTest(unittest.TestCase):
    def test_unknown_then_zero(self):  # D4-28
        state = fold([], [])
        empty = dict(total=UNKNOWN, by_agent=[], by_thread=[], by_phase=[])
        self.assertEqual(tokens([], [], state), empty)
        zero = [record(1, "usage", agent="bot", tokens=0)]
        self.assertEqual(
            tokens(zero, [run("run")], state)["total"],
            dict(value=0, basis="reported", sources=["event:r1"]),
        )

    def test_version_1_usage_takes_the_run_thread_but_no_phase(self):
        old = record(2, "usage", v=1, agent="bot", tokens=5, summary="Review", files=[])
        opened = record(1, "thread", v=2, source="reported", agent="bot", thread="t")
        records, runs = [opened, old], [run("run", "t")]
        state = fold(records, runs)
        result = tokens(records, runs, state)
        self.assertEqual(result["by_thread"], [dict(key="t", value=5)])
        self.assertEqual(result["by_phase"], [dict(key=None, value=5)])
        self.assertEqual(thread_tokens(records, runs, state)["t"]["value"], 5)


class TimingTest(unittest.TestCase):
    def check(self, value, sources, records, baseline="old", current="old"):
        """Hashes of a.py: None means the file is absent, "gone" means no evidence."""

        def tree(digest):
            return {"a.py": dict(hash=digest, mode=33188)} if digest else {}

        evidence = {
            "run": dict(
                baseline=tree(baseline),
                current=None if current == "gone" else tree(current),
            )
        }
        (entry,) = skills(records, [run("run")], fold(records), evidence)
        expected = UNKNOWN
        if value:
            expected = dict(value=value, basis="inferred", sources=sources)
        self.assertEqual([u["timing"] for u in entry["uses"]], [expected])

    def test_before(self):
        used, edited = skill(1, {"a.py": "old"}), record(2, observed={"a.py": "new"})
        self.check("before", ["event:r1", "event:r2"], [used, edited], current="gone")
        self.check("before", ["event:r1"], [used], current="new")
        self.check("before", ["event:r1"], [used], current=None)  # deleted later
        absent = skill(1, {"a.py": None})
        self.check("before", ["event:r1"], [absent], baseline=None, current="new")

    def test_restored_file_still_changed_first(self):
        edited, restored = record(1, observed={"a.py": "new"}), {"a.py": "old"}
        self.check("after", ["event:r1", "event:r5"], [edited, skill(5, restored, used=4)])
        # Without a time, a later second edit must not turn this into "before".
        self.check(None, [], [edited, skill(5, restored)], current="new")

    def test_unknown(self):
        edited = record(3, observed={"a.py": "new"})
        cases = {
            "never changed": [skill(1, {"a.py": "old"})],
            "not measured": [skill(1), edited],
            "already changed at the report": [skill(1, {"a.py": "new"}, used=1)],
            "claims a time before the change": [edited, skill(5, used=2)],
            "same time as the change": [edited, skill(5, used=3)],
            "claims a time after its receipt": [edited, skill(5, used=9)],
            "change seen in another worktree": [
                dict(edited, worktree="gpu"), skill(5, used=4),
            ],
            "change seen in another run": [
                dict(edited, body=dict(edited["body"], run="other")), skill(5, used=4),
            ],
        }  # fmt: skip
        for name, records in cases.items():
            with self.subTest(name):
                self.check(None, [], records)
        with self.subTest("evidence unavailable"):
            self.check(None, [], [skill(1, {"a.py": "old"})], current="gone")

    def test_reports_without_run_or_file(self):
        records = [
            skill(1, {"a.py": "old"}, used=1),
            record(2, "skill", skill="debug", files=[]),
        ]
        records[0]["body"]["run"] = None
        evidence = {"run": dict(baseline={}, current={})}
        (entry,) = skills(records, [run("run", "t")], fold(records), evidence)
        self.assertEqual((entry["reports"], entry["sources"]), (2, ["event:r1", "event:r2"]))
        self.assertEqual(
            entry["uses"],
            [
                dict(thread=None, path="a.py", timing=UNKNOWN),
                dict(thread="t", path=None, timing=UNKNOWN),
            ],
        )


if __name__ == "__main__":
    unittest.main()
