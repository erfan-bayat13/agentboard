# D3 · Demo scenarios

State: done, accepted at G1
Updated: 2026-12-31 10:16 UTC
Owner: Claude Code, demo author session (D3)
Branch: shared checkout, uncommitted
Editing: none. Wrote only docs/dev/scenarios.md and this handoff

## Current handoff

- Result: [scenarios.md](../../scenarios.md) has both cases with exact file contents and hashes, input records, expected values with their basis, and follow-ups for refresh, mark as seen and reopening a review.
- It keeps D1's story, names and token totals, and uses D2's record format as of 10:10 UTC.
- Next concrete action: the coordinator settles the points below at G1. F1 can then load the records.

### For the coordinator

1. **What does "Since last visit" count?** The contract and D4 use 15 records. D1's written rule gives 13, because it leaves out run finishes, and its sketch shows nine. I recommend 15, with any shorter headline list labelled separately.
2. **One target or two?** The scenario selects only `train()`, as D4 recommends. D1's thread page also shows the kernel as selected and previously reviewed. Remove that from the sketch.
3. **Fixture clock and IDs (F1, B1).** The current code generates times and run IDs itself. Fixtures need a way to supply them.

Settled since the first draft: "Needs you" follows AB-010 and has three entries, and the contract now defines target reviews.

### Assumptions

- Both cases use only the `main` worktree. Linked worktrees are not covered here. D4-21, 33 and 34 cover them.
- Times are UTC. D1 gives no time zone.
- A run finishing does not count as a thread's last update, because no agent reported it.
- The coordinator's agent label is `lead`, as in D2.
- The solo case changes two files, matching D1, so that it includes one scope warning.

No disagreement with accepted decisions.

### Checkpoints

- 2026-12-31 10:06 UTC: draft complete. A temporary script read the finished document and passed 72 checks: hashes, record order, references, milestone counts, token sums, durations and the visit boundary. It also replayed the file changes in temporary Git repositories using the current `Board`, which confirmed both diffs, duplicate handling and the whole solo case, including reopening. It rejected three deliberately wrong copies. The script was not added to the repository.
- Not run: the review results for `T3` and `T4` and the workstream attention values depend on unbuilt features. They were worked out from the contract. The script confirmed only that `T3` changes the function and `T4` does not.
- `uv run python -m unittest` passed 5 tests. `uv build` and the browser were not run, since no code changed.

- 2026-12-31 10:16 UTC: updated expected values for AB-009 to AB-012, the revised contract and D4. The input records are unchanged. Reran the script, now 75 checks, all passing. The new workstream states and target rule were checked by reading only.

## Original brief

Reserved output: docs/dev/scenarios.md and this handoff only. See [dispatch plan](../../tasks.md). Work independently from the common scenario below. Record assumptions and questions for the coordinator. Leave production code unchanged.

### Assignment

Write two synthetic narratives with stable example IDs, timestamps, expected visible values and provenance. Use the existing SGD demo as a reference. No live cluster or model calls.

1. Overnight research. A 12-hour GPU run ends after the worker leaves. Benchmarking waits on a CUDA kernel. The coordinator flags AdamW against the accepted SGD requirement. Include one critical code target, a weak test, one skill loaded after an edit, token deltas by phase and a duplicate delivery. Establish what changed since a prior visit.
2. Solo Git project. One uninstrumented session, pre-existing edits, a new change and no agent reports. Show exactly what remains unknown.

Completion check: reconcile milestone counts, time order and token totals by hand. Distinguish evidence from narrative. Provide expected results for refreshing twice and reopening a reviewed change. F1 should be able to reproduce both cases without guessing.
