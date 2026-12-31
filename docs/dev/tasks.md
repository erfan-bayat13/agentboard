# Dashboard delivery plan

**First milestone:** A researcher returns after a 12-hour GPU run, sees that benchmarking is blocked, finds a change to an agreed constraint, opens the relevant code and records a review. The same dashboard works for a single developer with only Git evidence.

This is a proposed division of work. The first four assignments are ready for design work now. The remaining assignments describe implementation after the user and coordinator agree on the design. IDs identify tasks, not permanent agents. D1–D4 are finished. See [STATUS.md](../../STATUS.md) for current ownership.

## Dispatch

Give each session a different ID. Paste this prompt, replacing D1 with the assignment.

> Take D1 from docs/dev/tasks.md. Follow AGENTS.md, read STATUS.md and every current thread. Claim only this assignment in its thread, check dependencies, and stay within the listed files. Use the existing prototype as evidence. Deliver the requested artifact and checks, then leave a short handoff with remaining questions. Do not start downstream tasks or change accepted decisions.

Use the same checkout while the prototype and notes are uncommitted. A separate branch or clone from the existing commit alone will lack them. Before using separate worktrees, agree on a common committed baseline and share each completed change and handoff through Git.

| ID | Session | Deliverable | Start |
| --- | --- | --- | --- |
| [D1](threads/archive/dashboard.md) | Dashboard designer | Two annotated first-screen layouts | Now |
| [D2](threads/archive/contract.md) | Data model designer | Project data contract and mapping from current runs | Now |
| [D3](threads/archive/scenarios.md) | Demo author | Research and solo scenarios with expected facts | Now |
| [D4](threads/archive/acceptance.md) | Independent reviewer | Acceptance checks and gaps in current behavior | Now |

With two sessions start D1 and D2. With three add D3. The coordinator can take D4. Each session can finish without waiting for another's draft. Record disagreements in the handoff.

**Coordinator checkpoint G1** — Compare D1–D4 with the user. Agree on the first screen, minimum scope, evidence labels and missing states. Match every visible value to a source or an explicit unknown. Reconcile example IDs, event order, visit boundaries, review invalidation, module inputs and outputs, and the UI extension points. Record the chosen layout, contract version, fixture expectations and any cuts in `docs/dev/dashboard-plan.md`. Update STATUS.md with the assignments actually released. Keep open questions visible. The reconciliation is in [dashboard-plan.md](dashboard-plan.md), which also sets the current build order. G1 passed on 2026-12-31 with the core-first scope.

## Implementation backlog

All rows require G1. The paths below reserve separate write areas under `src/agentboard/` unless prefixed with `/` for repository root. They are proposals until G1. Each owner also owns `tests/test_<id>.py` using the lowercase task ID, plus their own handoff. Create that handoff from [the template](thread-template.md) when claiming work, e.g. `threads/b1.md`. Reuse the current CLI, SQLite database and browser where appropriate.

### First implementation wave

These tasks can develop against the agreed examples and interfaces. Do not wait for live integration to test a component.

| ID | Component and write area | What to deliver and demonstrate |
| --- | --- | --- |
| F1 | Demo fixtures · `demo.py`, `fixtures/` | Translate D3 into reproducible local data. Start from an empty project, reproduce the overnight and solo cases, and keep the SGD example available. Validate fixture IDs and timestamps against D2. |
| B1 | Project history · `history.py`, `board.py` | Persist workstreams, milestones, threads, runs, experiments and linked reports. Preserve existing runs. Prove a reopened thread survives a provider switch, duplicate reports count once, and concurrent writers retain both updates. |
| B2 | Project briefing · `briefing.py` | Compute milestone counts, blockers, latest thread and coordinator updates and changes since the last visit. Test a first visit, stale reports, an experiment outliving its thread and a missing coordinator. Reading data must not silently clear unread work. |
| B3 | Intent and decisions · `intent.py` | Connect an accepted requirement to a decision, evidence and review. Show the SGD conflict as a reported assessment. Prove a proposed amendment cannot overwrite accepted intent and changed evidence reopens review. |
| B4 | Critical code · `repository.py`, `watchlist.py` | Resolve human-selected files, functions or line ranges. Return surrounding code and diff. Test a Python training loop, a CUDA range, moved or missing targets and an unavailable preview. Preserve scope checks. |
| B5 | Resources and skills · `telemetry.py` | Group token deltas by agent, thread and phase without double counting. Count skill reports separately from observed loads. Test zero vs unknown, repeated access, access after edits and missing ordering evidence. |
| B6 | Test evidence · `verification.py` | Link behaviors to test results and changed tests. Distinguish reported passes, observed failures, missing links and unmeasured coverage. Flag changed assertions for review with evidence. Avoid inferring effectiveness from raw counts. |
| U1 | Dashboard shell · `dashboard/index.html`, `dashboard/board.js`, `dashboard/board.css` | Implement the chosen layout, navigation and shared styling using sample data. Expose agreed panel slots. Keep existing run review reachable. Verify empty, loading, failure, narrow-screen and keyboard states. |

### Assembly and review

| ID | Depends on | Component and write area | Acceptance check |
| --- | --- | --- | --- |
| I1 | B1 | Reporting · `cli.py`, `/examples/terminal.md` | Two differently named reporters can continue a thread through the CLI. Existing start, report, show and finish commands still work. |
| I2 | B1–B6 | Project API · `server.py`, `overview.py` | Compose all components into the agreed response. Compare with fixtures when available. Preserve loopback binding, review protection and existing run routes. Serve the agreed local assets without exposing arbitrary files. |
| U2 | U1, F1 | Overview · `dashboard/overview/` | Render workstreams, changes since last visit, experiments and thread briefings. A reader can identify the blocker and its source. Solo mode hides empty hierarchy. |
| U3 | U1, F1 | Review · `dashboard/review/` | Go from requirement to reported divergence to the relevant code and a saved review. Distinguish changed evidence from an unchanged approved version. |
| U4 | U1, F1 | Evidence · `dashboard/evidence/` | Show test behavior, skill timing and token distribution with sources and unknown states. Render repository text and reports safely. |
| Q1 | I1, I2, U2–U4 | End-to-end verification · `/tests/integration/`, `/docs/dev/verification.md` | Run D4 against the assembled demo and a clean solo repository. Check restart, persistence, conflicting reports and packaged assets. Report failures with reproductions to their owners. |

**Integration ownership:** U1 wires the three panel modules into the shared shell once U2–U4 deliver them. I2 owns server route and asset changes. B1 owns calls into storage. Request interface changes through the coordinator instead of editing another owner's files. Q1 starts after the wiring is present. The coordinator owns STATUS.md, shared contracts after G1, root documentation, packaging and final regression checks.

**Smallest useful delivery:** If capacity is limited, prioritize F1, B1–B4, U1, I1, I2, U2, U3 and Q1. Explicitly defer B5, B6 and U4 together at G1 and remove those dependencies from I2 and Q1. Preserve existing reported token, skill and test data.

## Handoff standard

Each worker reports what changed, evidence or test commands, limitations, dependencies affected and the next concrete action. Mark ready for review after checking sibling reports. For implementation, run targeted checks and the available regression suite. The coordinator verifies `uv run python -m unittest -v`, `uv build` and the installed demo before declaring the milestone complete.

Defer provider-specific adapters, orchestration, cluster deployment, a requirements editor, advanced test analytics and conventions for other repositories. They do not block this dashboard.
