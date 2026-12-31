# AgentBoard development briefing

Updated 2026-12-31 10:50 UTC · Phase 1 (design) done · Phase 2 (core build) assembled, acceptance checks next

**Resume here.** Read the [dashboard plan](docs/dev/dashboard-plan.md), then the [coordinator thread](docs/dev/threads/coordinator.md). One Claude Code session coordinates. Subagents build and check the components, one thread file each.

## Where the project stands

| Area | State | Next step |
| --- | --- | --- |
| Decisions | [AB-001 to AB-020](docs/dev/decisions.md) agreed | None pending |
| Data (B1–B6, F1) | Built, reviewed, committed | Fix what Q1 finds |
| Command line and API (I1, I2) | Built, reviewed, committed | Fix what Q1 finds |
| Dashboard shell, overview, reviews (U1–U3) | Built, reviewed, committed | Fix what Q1 finds |
| Q1 acceptance checks | In progress | [Checks](docs/dev/acceptance.md), results go to `docs/dev/verification.md` |
| U4 evidence panel | In progress | One-line placeholder until then |

Try it with `uv run agentboard demo --case overnight` or `--case solo`.

## Known limits

- A line range whose number of lines changes must be selected again. Functions are followed by name.
- A scope warning shared by several runs is cleared on the project page by one review. Older run pages still show it as pending.
- A finished run shows its frozen diff. Current file text is shown only for selected code.
- Critical code and new requirements have no form in the dashboard yet. `POST /watch` exists without a screen.
- Nobody has tried the dashboard with a screen reader (D4-26).

## Git

Work happens on the local branch `dashboard-core`, which has not been pushed. It starts from `d1-dashboard-layouts`.

## Live reports

Read **all** [current threads](docs/dev/threads/) directly. This briefing may lag them.
