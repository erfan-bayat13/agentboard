"""The review panel, run in Node on the contract example with a stand-in for the page."""

import json
import shutil
import subprocess
import unittest
from base64 import b64encode
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DASHBOARD = ROOT / "src/agentboard/dashboard"
NODE = shutil.which("node")

HARNESS = """
globalThis.FormData = class { constructor(form) { this.form = form; }
  [Symbol.iterator]() { return Object.entries(this.form.fields)[Symbol.iterator](); } };
const calls = {code: 0, run: 0};
async function page(ref, {code, run} = {}) {
  const slots = {}, root = {style: {}, offsetHeight: 0,
    querySelector: name => slots[name] ??= {isConnected: true, innerHTML: ''}};
  await render(root, project, {ref,
    code: async () => { calls.code++; if (!code) throw Error('<i>offline</i>'); return code; },
    run: async () => { calls.run++; if (!run) throw Error('<i>offline</i>'); return run; }});
  return root.innerHTML + Object.values(slots).map(slot => slot.innerHTML).join('');
}
function sent(dataset, fields = {}, value) {
  const save = body => body;
  return send({dataset, fields}, {value}, project, {review: save, decide: save, propose: save});
}
"""


def example():
    contract = (ROOT / "docs/dev/contract.md").read_text()
    text = contract.split("### Project response")[1].split("```json")[1]
    return json.loads(text.split("```")[0])


def target(worktree="main", **fields):
    review = dict(state="pending", freshness="none", note=None)
    return dict(
        dict(
            id="loop", worktree=worktree, path="train.py", status="ok",
            selector=dict(kind="function", name="train"), version="v-" + worktree,
            selected_version="old", review=review, needs_you=True, basis="observed", sources=[],
        ),
        **fields,
    )  # fmt: skip


CODE = dict(
    status="ok", version="v-main", text="def train():\n    a = '<b>'", start=4, end=5,
    run="a1b2c3d4e5f6", run_finished="2026-12-30T20:05:00Z", diff="--- a\n+++ b\n+<b>x</b>",
)  # fmt: skip


@unittest.skipUnless(NODE, "Node is not installed")
class Review(unittest.TestCase):
    def setUp(self):
        self.project = example()

    def run_js(self, expression):
        shared = b64encode((DASHBOARD / "shared.js").read_bytes()).decode()
        source = (DASHBOARD / "review/review.js").read_text()
        source = source.replace("/shared.js", "data:text/javascript;base64," + shared)
        source += f"\nconst project = {json.dumps(self.project)};\n{HARNESS}"
        source += f"\nconsole.log(JSON.stringify(await ({expression})));"
        result = subprocess.run(
            [NODE, "--input-type=module"], input=source, capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def page(self, ref, **data):
        return self.run_js(f"page({json.dumps(ref)}, {json.dumps(data)})")

    def test_saves_send_the_displayed_version(self):
        self.project["targets"] = [target(), target("fft", answers=[dict(id="r2"), dict(id="r1")])]
        fields = json.dumps(dict(state="accepted", note="ok"))
        self.assertEqual(
            self.run_js(
                f"[sent({{review: 'item:e17'}}, {fields}),"
                f" sent({{review: 'target:loop', worktree: 'fft'}}, {fields}),"
                " sent({propose: 'REQ-01'}, {kind: 'constraint', text: 'Allow AdamW'}),"
                " sent({proposal: 'p1'}, {}, 'rejected')]"
            ),
            [
                dict(item="e17", version="item-e17-t1-r1", seen=None, state="accepted", note="ok"),
                dict(target="loop", worktree="fft", version="v-fft", seen="r2", state="accepted", note="ok"),
                dict(requirement="REQ-01", kind="constraint", text="Allow AdamW", base_version=1),
                dict(proposal="p1", state="rejected"),
            ],
        )

    def test_conflict_shows_selected_code_and_two_reviews(self):
        self.project["targets"] = [target()]
        run = dict(
            worktree="main", finished="2026-12-30T20:05:00Z",
            files=[dict(path="train.py", diff="--- a\n+++ b\n-SGD\n+AdamW")],
        )  # fmt: skip
        html = self.page("item:e17", code=CODE, run=run)
        for part in (
            "Keep SGD", 'data-review="item:e17"', 'data-review="target:loop"',
            'data-line="4">def train', "&lt;b&gt;", "+AdamW", "Diff frozen", "inferred",
            "Switched to AdamW",
        ):  # fmt: skip
            self.assertIn(part, html)
        run["worktree"] = "fft"
        html = self.page("item:e17", code=CODE, run=run)
        self.assertIn("another worktree", html)
        self.assertNotIn("+AdamW", html)

    def test_failures_and_unknown_runs_leave_the_form(self):
        html = self.page("item:e17")
        self.assertIn("Could not load this part. &lt;i&gt;offline", html)
        self.assertIn('data-review="item:e17"', html)
        self.project["items"][1]["run"]["value"] = None
        self.assertIn("The run is unknown", self.page("item:e17"))

    def test_lost_code_is_never_replaced(self):
        for status, version, words in (
            ("missing", "missing", "file no longer exists"),
            ("missing", "missing:h", "no longer in this file"),
            ("unavailable", None, "worktree can no longer be read"),
            ("unavailable", "unavailable:h", "cannot be shown"),
        ):
            with self.subTest(status=status, version=version):
                self.project["targets"] = [target(status=status, version=version)]
                gone = dict(CODE, status=status, version=version, text=None)
                html = self.page("target:loop", code=gone)
                self.assertIn(words, html)
                self.assertNotIn("data-line", html)
        self.project["targets"] = [target()]
        html = self.page("target:loop", code=dict(CODE, version="newer"))
        self.assertIn("changed while the page was loading", html)

    def test_only_a_current_review_counts(self):
        review = self.project["items"][1]["review"]
        review.update(state="accepted", freshness="stale", note="\n</textarea><b>")
        html = self.page("item:e17")
        self.assertIn("Changed since your review", html)
        self.assertNotIn("checked>", html)
        self.assertNotIn('<span class="status ">Accepted', html)
        self.assertIn("\n\n&lt;/textarea&gt;&lt;b&gt;", html)
        review["freshness"] = "unknown"
        self.assertIn("Unknown</span>", self.page("item:e17"))
        review["freshness"] = "current"
        self.assertIn("checked>", self.page("item:e17"))

    def test_an_unclear_citation_never_shows_the_current_text(self):
        item = self.project["items"][1]
        for ref, words in (
            ("requirement:REQ-01", "Cited REQ-01 without a version."),
            ("requirement:REQ-01@2", "a version that was never accepted."),
            ("requirement:REQ-09@1", "not an open or accepted requirement."),
        ):
            with self.subTest(ref):
                item["requirements"] = [ref]
                html = self.page("item:e17")
                self.assertIn(words, html)
                self.assertNotIn("Keep SGD</blockquote>", html)

    def test_earlier_answers_are_explained(self):
        def answer(key, state, **fields):
            return dict(dict(id=key, state=state, freshness="current", note=None, run=None,
                             at="2026-12-31T08:00:00Z", worktree=None), **fields)  # fmt: skip

        item = self.project["items"][1]
        item["review"].update(state="dismissed", freshness="current")
        item["answers"] = [
            answer("r3", "dismissed", run="other"),
            answer("r2", "accepted", run=item["run"]["value"], freshness="stale", note="<b>was fine"),
            answer("r1", "accepted", freshness="unknown"),
        ]
        html = self.page("item:e17")
        for part in ('for the same change in <a href="/run?other">another run</a>', "2 earlier answers",
                     "about a different version", "version unknown", "&lt;b&gt;was fine"):  # fmt: skip
            self.assertIn(part, html)
        self.assertEqual(html.count("another run</a>"), 1)

    def test_outdated_proposals_can_only_be_rejected(self):
        proposal = dict(
            id="p1", kind="constraint", text="<b>Allow AdamW</b>", base_version=None,
            agent="lead", at="2026-12-31T08:00:00Z", outdated=False, basis="reported", sources=[],
        )  # fmt: skip
        self.project["requirements"][0]["proposals"] = [proposal]
        html = self.page("requirement:REQ-01")
        self.assertIn('value="accepted">Accept as version 2', html)
        self.assertNotIn("<b>Allow", html)
        proposal["outdated"] = True
        html = self.page("requirement:REQ-01")
        self.assertNotIn('value="accepted"', html)
        self.assertIn('value="rejected"', html)
        self.assertIn("you can only reject it", html)

    def test_thread_can_be_continued(self):
        html = self.page("thread:cuda-fft")
        for part in ("Waiting on you", "Next action</dt><dd>Not reported", '"item:e19"'):
            self.assertIn(part, html)
        self.assertLess(html.index("First kernel draft"), html.index("kernel: waiting"))
        self.project["experiments"][0].update(state="running", overdue=True)
        self.assertIn("Overdue", self.page("thread:stabilize"))

    def test_unknown_references(self):
        for ref in ("thread:nope", "item:<b>", "constructor:x", "requirement:"):
            html = self.page(ref)
            self.assertIn("Not found", html)
            self.assertNotIn("<b>", html)


if __name__ == "__main__":
    unittest.main()
