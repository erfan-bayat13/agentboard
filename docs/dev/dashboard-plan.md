# Dashboard plan

G1 reconciliation of D1–D4 · 2026-12-31 · **G1 passed, core first ([AB-020](decisions.md))**

## What we are building

The first milestone is unchanged: a researcher returns after a 12-hour GPU run, sees that benchmarking is blocked, finds a change to an agreed constraint, opens the code and records a review. The same dashboard works for a solo developer with only Git evidence.

| Part | Source of truth |
| --- | --- |
| Agreed decisions | [AB-001 to AB-020](decisions.md) |
| Screen | [Layout A](layouts.md#layout-a--progress-board), with its decision page and thread page |
| Data | [Contract, response version 1](contract.md) |
| Test data and expected values | [Scenarios](scenarios.md) |
| Done means | [Acceptance checks](acceptance.md) |

If they disagree, decisions win, then the contract, then the scenarios. Layout sketches are illustrations.

## Settled while reconciling

These are coordinator choices within the agreed decisions. The user can overrule any of them.

1. **Names and numbers** come from D3. The contract's FFT example only illustrates the format.
2. **"Needs you" has three entries** in the overnight case. The changed `train()` target and the AdamW conflict share one row because they concern the same file. Each keeps its own review. The row does not claim that one caused the other.
3. **"Since last visit" counts 15 records.** The first screen shows a few and a *Show all* control with the full count.
4. **One critical target**, `train-loop`. The kernel is not selected in the scenario.
5. **The board does not call a test weak.** It says "not linked to a behavior".
6. **Fixture clock and IDs.** Internal storage functions accept a time and a run ID, for fixtures and copied history. The CLI does not expose them.
7. **New CLI input.** `start` can name a thread, and reports can carry the contract's new fields. Existing commands keep working.
8. **Agents may add milestones**, which changes totals. This follows from AB-009. New milestones appear in the change list.
9. **Separate clones are separate projects.** Nothing connects their Git directories.

## Scope

| Option | Included | Effect |
| --- | --- | --- |
| **Core first (chosen by the user)** | F1, B1–B4, I1, I2, U1–U3, Q1 | The whole first milestone. Skill timing, test and token detail stay in the response as unknown or simple reported values, without a panel (AB-018) |
| Everything | Core plus B5, B6, U4 | Adds skill timing, tests by behavior and token breakdown before the first release |

With core first, B5, B6 and U4 come directly afterwards. They are the parts that answer whether a CUDA skill was consulted before the kernel was written, so they should not be dropped. Checks D4-29 to D4-32 move with them.

## Build order

On 2026-12-31 the user asked for subagents to build components side by side. The coordinator reviews and commits their work. [Interfaces](interfaces.md) fixes the names they share.

| Wave | Tasks | Starts after |
| --- | --- | --- |
| 1 | B1 | G1 |
| 2 | F1, B2, B3, B4, B5, B6, U1 | B1 |
| 3 | I1 with I2, U2, U3 | Wave 2 reviewed |
| 4 | Q1 | Wave 3 reviewed |

B5 and B6 move into wave 2, because they no longer delay anything. Their panel, U4, still follows the core (AB-020).

| Step | Task | Finished when |
| --- | --- | --- |
| 1 | B1 storage | Shared store, copied history, sequence numbers, visits and versioned reviews work. Checks D4-17, 18, 20, 21, 33, 34. D4-14, 16 and 28 already work and must keep working. Existing tests pass |
| 2 | F1 fixtures | Both D3 cases load with matching hashes. The SGD demo still works |
| 3 | B4 critical code | Targets resolve, move, go missing and need review. Checks D4-10, 35 |
| 4 | B3 intent | Requirements, amendments, item versions. Checks D4-07, 08, 09 |
| 5 | B2 briefing | Workstream state, changes, events. Checks D4-03, 12, 13 |
| 6 | I2 and I1 | `/project` matches D3's expected values. Thread continuation from the CLI. Checks D4-06, 11, 19, 23 |
| 7 | U1 and U2 | The first screen in Layout A, plus solo and empty states. Checks D4-01, 02, 15, 27 |
| 8 | U3 | Decision page, code and review. Checks D4-04, 05 |
| 9 | Q1 | All core checks again, plus D4-22, 24 and 25 for the installed package, unsafe text and narrow screens. D4-26 needs a person with a keyboard and screen reader |

Storage comes first because every other part reads from it, and because copying old history is the only step that touches existing user data. The UI can be shown to the user after step 7, before the decision page is built.

## Risks

- **Nothing in the contract has been built.** Its example is consistent on paper. Steps 1 and 6 are the first real test.
- **Speed.** Each page load takes one snapshot per worktree. Measure this in step 6 with several worktrees.
