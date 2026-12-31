# Development decisions

The user agreed to the following product direction on 2026-12-31. IDs are stable references for future discussions. Record proposed changes in the relevant thread. After human agreement, append a dated decision referencing the superseded one and update [product direction](../product.md).

| ID | Agreement | Why it matters |
| --- | --- | --- |
| AB-001 | Lead with project progress, persistent workstreams and milestones. Threads, agents and runs contribute evidence. | A research project persists across sessions and providers. |
| AB-002 | Keep data on user-controlled infrastructure, including private clusters. No mandatory hosted service or inference provider. | Teams retain control of code and telemetry. |
| AB-003 | Support one terminal session through many coordinated agents. The coordinator is optional. | Visibility remains useful without orchestration or private session parsers. |
| AB-004 | Separate observations, agent reports, inferences and human reviews. Missing telemetry stays unknown. | A report of skill use or a passing test cannot establish compliance by itself. |
| AB-005 | Compare accepted intent with implementation. Preserve amendment history and human review authority. | A coordinator can drift or change a requirement to fit its output. |
| AB-006 | Prioritize human-selected code and show the surrounding implementation. Revisit reviewed code when it changes. | A kernel or training loop may warrant inspection even when its wrappers do not. |
| AB-007 | Design the dashboard first. Keep contributor handoffs separate from conventions offered to future users. | A developer can adopt the product in an existing repository. |
| AB-008 | Use the Progress board (Layout A) for the first screen. Workstreams fill the top, followed by what needs the user and what changed since the last visit. Agreed 2026-12-31. | The user can see where to spend their time before opening anything. See [layouts](layouts.md#layout-a--progress-board). |
| AB-009 | An agent's report is enough to mark a milestone complete. The screen labels it "reported". No human confirmation is required. Agreed 2026-12-31. | Progress stays current without extra upkeep. The label shows the claim has not been checked (AB-004). |
| AB-010 | Show every change to code the user marked as critical under "Needs you", including code never reviewed. Agreed 2026-12-31. | The first edit to a critical kernel must not be missed. Extends AB-006. |
| AB-011 | Linked Git worktrees of a repository share one project. History already saved in linked worktrees is copied in. Agreed 2026-12-31. | Parallel threads in separate worktrees appear on one dashboard. See the [proposed rules](contract.md#linked-worktrees). |
| AB-012 | Judge skill timing against observed file changes, not reported edits. If the order cannot be established, show it as unknown. Agreed 2026-12-31. | An agent's account of when it edited a file cannot confirm that it consulted a skill first. Applies AB-004. |
| AB-013 | In the first release, requirements can be accepted only in the dashboard, not from the command line. Agreed 2026-12-31. | An agent with a terminal could otherwise accept its own proposal. Applies AB-005. |
| AB-014 | In the first release, show "changed since review" with the run's diff. Do not store reviewed source text for a diff against the reviewed version. Agreed 2026-12-31. | Reviews keep hashes only, so the database holds less source code. |
| AB-015 | Do not show "On track". Show "Active". Agreed 2026-12-31. | The absence of reported problems does not show that work is going well. Applies AB-004. |
| AB-016 | Run finishes count as changes since the last visit. Token reports do not. Agreed 2026-12-31. | A finished run is news. Tokens have their own section. The demo story has 15 such records. |
| AB-017 | Only a button marks changes as seen. Opening or refreshing the page does not. Agreed 2026-12-31. | Changes nobody read must not disappear. |
| AB-018 | If the skills, tests and token work is postponed, keep those fields in the project response. Agreed 2026-12-31. | Existing reports fill what they can. The rest shows as unknown (AB-004). |
| AB-019 | For the first release, cluster results are reported by running the CLI where the store is. Remote reporting waits. Agreed 2026-12-31. | Experiments can be tracked without a new network service. |
| AB-020 | Build the core first: F1, B1–B4, I1, I2, U1–U3 and Q1. The panel for skill timing, tests by behavior and token breakdown (B5, B6, U4) follows directly after. Agreed 2026-12-31. | The first milestone works end to end sooner. See the [plan](dashboard-plan.md). |

AB-008 builds on AB-001. None of AB-008 to AB-010 supersedes an earlier decision. The field gaps, display rules and other questions in the layouts document stay open for G1.

## Still open

The requirements representation, provider adapters and delivery of remote access remain undecided. The current Python, SQLite and browser prototype is implementation evidence, not a commitment to a final stack.

## Defaults waiting for the user's agreement

The user asked on 2026-12-31 for the issues in [TODO.md](../../TODO.md) to be fixed. Where a task said to agree on a design first, the coordinator chose a careful default. These work today but are not accepted decisions. Change or accept them.

| Topic | Default |
| --- | --- |
| Shared scope warnings (T03) | One answer covers the same change in every run that lists it |
| Secrets (T09) | Decided by file name. Path, mode and a keyed hash are kept, never the text |
| Cleanup (T09) | Only on command, with a preview. It removes source text and keeps hashes, decisions, tests and reviews |
| Project rules (T16) | Two kinds of rule in `.agentboard.toml`. A mismatch is a finding and not under “Needs you” |
| Wording (T17) | “Checked” replaces “proven”. A passing test gets the green check only if coverage shows it reached every changed line |
| New look and pages | Replace the look in AB-008, once the user has said what they think |
