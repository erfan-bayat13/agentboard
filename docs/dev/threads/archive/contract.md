# D2 · Project data contract

State: done, accepted at G1
Updated: 2026-12-31 10:21 UTC
Owner and session: Claude Code, systems architect (D2)
Branch or worktree: shared checkout, uncommitted
Editing: none. Wrote docs/dev/contract.md, this handoff and AB-011 to AB-019 in decisions.md

## Current handoff

- Goal: a minimal versioned project response, input rules and module interfaces for G1. See [dispatch plan](../../tasks.md).
- Result: [contract.md](../../contract.md). It proposes a new `GET /project` built from one event sequence. `/data` and existing commands stay as they are. It contains the field mapping, one example with 19 input records, traces for the four required cases, and interfaces for B1–B6, I2 and U1.
- Remaining: coordinator and user review at G1. AB-008 to AB-019 are agreed. The remaining details are a proposal.
- Next concrete action: reconcile D1–D4 at G1. Q1–Q6 are answered. Still unanswered: may agents add milestones and so change the total, and do separate clones stay separate projects (assumed yes).

## Findings in the prototype

Reproduced in temporary repositories. No production code was changed.

1. An accepted assessment review stays accepted after the cited file changes. This conflicts with AB-006. The contract adds evidence versions.
2. Reports after `finish` are rejected, so a GPU result that arrives later has nowhere to go. Experiments are project-level in the contract.
3. Linked Git worktrees have separate databases and cannot see each other's runs.
4. `Board.read` raises an error when there are no runs.

## For the coordinator

- **Logged as AB-011**, at the user's request: linked worktrees share one project and their existing history is copied in. That separate clones stay separate is my assumption, so it is only in the contract.
- **Effects of Q1.** B1 moves the store to the shared Git directory and adds a worktree to runs and records. `Board.read` and `finish` must use the run's own worktree instead of `self.root`, or they will compare the wrong files. B4 and I2 take one snapshot per worktree. D3 and D4 should add a case with two worktrees, including one that is removed.
- **Also agreed 2026-12-31:** copy in history already saved in linked worktrees. The [copy rules](../../contract.md#copying-existing-history) are proposed details for B1. D4 should check copying twice, an ID conflict and an unchanged old file.
- **Ownership gaps in tasks.md.** Experiments and visits have no named owner beyond the general B1 and B2 rows. The contract gives storage of both, plus review freshness, to B1. B1 also captures file hashes on receipt, so I1 needs no extra dependency on B4.
- **D1's eight gaps are closed in the contract**, at the user's request:

  | # | Gap | Now in the contract |
  | --- | --- | --- |
  | 1 | Event text and times | `events`, keyed by ID. Without reporter text the UI uses `subject` and `state` |
  | 2 | Kernel question | `question` and `waiting_on` on threads |
  | 3 | Item to workstream | `thread` on items |
  | 4 | Decision and assessment as one entry | `about` on assessments. Never guessed from a shared file |
  | 5 | Which run has the diff | `run` on items, with its basis |
  | 6 | Propose an amendment | `POST /intent` accepts proposals. Accepting stays a separate step |
  | 7 | Experiment code version | Optional `code_version`, reported only |
  | 8 | Workstream state and next milestone | Computed `state` and `next_milestone`. `state` replaces the earlier `attention` field |

- **AB-010 added too.** Changed critical code sets `needs_you` on a target, even if never reviewed. Targets can now be reviewed through `POST /review`, which answers D3's third question.
- **Differences from D1 settled:** show "Active", not "On track" (AB-015), and no diff against the reviewed version in the first release (AB-014). D1's layouts already match both.
- **Skill timing settled as AB-012:** observed file changes decide the order. The contract already worked this way. D1's evidence panel and D3's scenario already match. D1's thread page still says "after the first reported edit", and its story table and field table need the same wording fix.
- **D3 and D4 now match** the new workstream states and the three "Needs you" entries. `ov-42` has no `about`, so it is not linked to `ov-26`. Adding `"about":["event:ov-26"]` would link them.
- **Change count settled as AB-016:** run finishes count, giving 15 in D3's case. D1's display rule needs updating.
- **D3:** the example IDs and times here are placeholders. If D3 differs, use D3's and rerun the consistency checks. To show skill timing as `after`, the scenario needs a report that captures the edited file before the skill's `occurred_at`.
- **D4:** useful checks are stale assessment reviews, a late GPU result, refreshing twice, marking an old page as seen, and two proposals amending the same version.

## Assumptions

- One local user and one "seen" marker per store.
- Milestones and their counts are agent reports.
- Received order decides current state, because clocks differ between machines. A delayed old report can win, and is then flagged `out_of_order`.
- Dashboard actions count as human. The token does not stop a hostile local process.

No disagreement with accepted decisions.

## Checkpoints

- 2026-12-31 09:58 UTC: claimed D2. All other threads were unassigned.
- 2026-12-31 10:02 UTC: draft complete. `PYTHONPATH=src python3 -m unittest` passed 5 tests on the unchanged code (run this way, not through `uv`). A temporary script parsed both JSON blocks and passed 24 checks, including reference resolution, milestone counts, token sums, state computed from the input records, and the visit boundary. It caught deliberately wrong totals. The script was not added to the repository. Item versions, tree digests, file changes and skill timing in the example were checked by reading only. `uv build` and the browser were not run, since no code changed.
- 2026-12-31 10:03 UTC: compared with D1's draft, revised the contract and reran the consistency script on the new example. D3 and D4 had no drafts to compare.
- 2026-12-31 10:05 UTC: user agreed to Q1. Added the linked worktree rules and put the kernel run of the example in a second worktree. In a temporary repository, confirmed that both worktrees report the same common directory, that the worktree name survives `git worktree move`, and that `git worktree remove` deletes a database stored in the worktree's own Git directory. The consistency script passes on the revised example. D3 was still drafting.
- 2026-12-31 10:06 UTC: user agreed to copy existing worktree history. Added the rules. They are design only and have not been tried.
- 2026-12-31 10:08 UTC: closed D1's eight gaps and added support for AB-010. The consistency script passes 29 checks. Run on D3's records, the new state, next-milestone and `needs_you` item rules give the same results as D1's sketch, and `ov-42` resolves to the run holding the optimizer diff. The critical-code rule was checked by reading only.
- 2026-12-31 10:10 UTC: added AB-011 to decisions.md, normally a coordinator file, at the user's request.
- 2026-12-31 10:10 UTC: the user chose observed file changes for skill timing. Logged as AB-012 and clarified the contract.
- 2026-12-31 10:21 UTC: the user agreed to seven recommendations. Logged as AB-013 to AB-019 and updated the contract.
