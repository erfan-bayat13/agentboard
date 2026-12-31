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

AB-008 builds on AB-001. None of AB-008 to AB-010 supersedes an earlier decision. The field gaps, display rules and other questions in the layouts document stay open for G1.

## Still open

The requirements representation, provider adapters and delivery of remote access remain undecided. The current Python, SQLite and browser prototype is implementation evidence, not a commitment to a final stack.
