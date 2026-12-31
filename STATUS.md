# AgentBoard development briefing

Updated 2026-12-31 10:27 UTC · Phase 1 (design) done · Phase 2 (core build) started

**Resume here.** Read the [dashboard plan](docs/dev/dashboard-plan.md), then the [coordinator thread](docs/dev/threads/coordinator.md). One Claude Code session now coordinates and builds. B1 storage is done. Seven components are being built in parallel by subagents, one thread file each.

## Where the project stands

| Area | State | Next step |
| --- | --- | --- |
| Decisions | [AB-001 to AB-020](docs/dev/decisions.md) agreed | None pending |
| D1 layout | [Layout A chosen](docs/dev/layouts.md) | Build in U1–U3 |
| D2 data contract | [Ready](docs/dev/contract.md), untested in code | Build in B1–B4 and I2 |
| D3 scenarios | [Ready](docs/dev/scenarios.md) | Build in F1 |
| D4 acceptance | [Ready](docs/dev/acceptance.md) | Run in Q1 |
| G1 checkpoint | Passed, core first | Build in the order of the plan |
| Prototype | [Working run review](docs/dev/threads/archive/prototype.md), 5 tests pass | Keep working throughout |

## Known problems in the prototype

- An accepted assessment stays accepted after its file changes.
- A finished run rejects later reports.
- Linked worktrees have separate databases, and removing a worktree deletes its history.

B1, B3 and I2 address these.

## Git

Work happens on the local branch `dashboard-core`, which has not been pushed. It starts from `d1-dashboard-layouts`.

## Live reports

Read **all** [current threads](docs/dev/threads/) directly. This briefing may lag them.
