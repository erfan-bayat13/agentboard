# Design the project overview

State: ready for review, Layout A chosen by the user
Updated: 2026-12-31 10:07 UTC
Owner: Claude Code, UI/UX designer session (D1)
Branch: shared checkout
Editing: none. All changes uncommitted

## Current handoff

- Result: [layouts.md](../layouts.md) has two annotated layouts, the pages they open, narrow and solo variants, screen states, required fields and trade-offs.
- Recommendation: Layout A, Progress board, using B's side-by-side evidence as its decision page. The user chose Layout A on 2026-12-31, recorded as [AB-008](../decisions.md).
- Next concrete action: all three user questions are answered (AB-008 to AB-010). The coordinator settles the contract gaps at G1.

### For the coordinator

- **Contract gaps.** Nine on-screen items have no complete source in D2's contract. See [the table](../layouts.md#compared-with-the-d2-contract). Settle 1 to 5 and 9 before U1 and U2 start. The first matters most: `/project` returns references to events but not their text or times.
- **AB-009 and AB-010 affect other threads.** AB-009 answers D2's Q2 as D2 recommended. AB-010 means D2 needs changed targets as reviewable items, D3's changed `train-loop` belongs under "Needs you" (grouped with the AdamW conflict under D1's proposed rule), and D4 should check the first change to never-reviewed critical code. I did not edit their files.
- **D3:** choose one set of names, times and token totals. D1 and D2 differ. D1's values are placeholders.
- **D4:** useful checks are that refresh keeps "since last visit" intact, unknown is never shown as zero, and a changed file reopens an accepted review.
- **Dependencies:** The layout for U1, U2 and U3 is settled. They still wait for G1. The decision page needs B3 and B4. The evidence panel needs B5 and B6 and can be cut with them.

### Assumptions

- A critical change that is also flagged appears as one entry, not two.
- Saving a review sends nothing to an agent, as in the prototype.

No disagreement with accepted decisions. Layout B gives progress only a strip, which is a weaker fit with AB-001.

### Checkpoints

- 2026-12-31 10:00 UTC: claimed D1. D2 was already active.
- 2026-12-31 10:03 UTC: draft complete and compared with D2's finished draft. In a temporary repository I confirmed that an accepted assessment stays accepted after its file changes, while scope items reopen. Checked sketch alignment, internal links and token sums. The test suite, build and browser were not run, since no code changed. Click counts come from the sketches and are untested with users.
- 2026-12-31 10:05 UTC: the user chose Layout A. At their request this session added AB-008 to decisions.md and a line to product.md, both normally coordinator files. STATUS.md still says the layout is pending and needs the coordinator's update.
- 2026-12-31 10:07 UTC: the user answered both remaining questions with yes. Recorded AB-009 and AB-010 in decisions.md and product.md at their request, and updated layouts.md.

## Original brief

The user wants to co-design the screen before further implementation. Start with a researcher returning after a 12-hour GPU run. They want to decide whether to focus on benchmarking, data generation, training or a CUDA kernel without asking every agent for a recap.

Draft a compact view for discussion showing workstream milestones and blockers, changes since the last visit, coordinator and individual thread updates, and decisions needing attention. Use explicitly illustrative data. Compare a requested constraint with the actual change and link the relevant code. Keep the solo workflow understandable.

Show behavior-level test evidence, skill access timing relative to edits and token allocation where supported. The user cares about whether a CUDA skill was consulted before writing a kernel. A reported invocation count alone cannot answer that.

## Open design question (answered by AB-008)

How much of the first screen should go to overall project progress versus urgent deviations? Compare layouts with the user before editing the UI. See [product direction](../../product.md) and the [prototype handoff](archive/prototype.md).

## D1 · Ready for a design session

Branch: shared checkout · Reserved output: `docs/dev/layouts.md` and this handoff only.

Compare two annotated wireframes using the same research story. Show how a user finds the benchmarking blocker, investigates the optimizer discrepancy and returns to a thread. Include a narrow-screen variant and what disappears in solo mode. List required fields and a recommendation with trade-offs. Use Markdown sketches. Leave production files untouched.

Both layouts are drafted. See the current handoff above and the [dispatch plan](../tasks.md).
