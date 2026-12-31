# Coordinate the dashboard build

State: active
Updated: 2026-12-31 10:27 UTC
Owner and session: Claude Code, coordinator (previously D2)
Branch or worktree: local branch dashboard-core
Editing: STATUS.md, docs/dev/. The user is closing the other sessions and continuing in this one

## Current handoff

- Goal: take the first milestone from agreed design to a verified dashboard.
- Latest result: D1–D4 reconciled in [dashboard-plan.md](../dashboard-plan.md). All four reports were ready for review with no active writer.
- G1 passed. The user chose core first (AB-020). D1–D4 threads are archived.
- B1 is done. The user asked for parallel subagents.
- Next concrete action: review wave 2 of the [plan](../dashboard-plan.md#build-order), commit it, then start wave 3.

## Notes for wave 3

- I2: `POST /watch` must add `selected_version` using `watchlist.select`. Storage does not add it.
- I1: demo cases take the project name from their folder, so use `<temp>/training-lab` and `<temp>/my-tool`.
- U4: a skill use can have `path: null`.
- I2: call `intent.check_decision` before storing a decision. `briefing.events` takes plain IDs. Pass `evidence` and `runs` to `briefing.changes`.
- I2: for `POST /watch`, call `watchlist.select(entry, selector, path)` and refuse anything but `ok`. For lines, store the returned version as the selector's `hash` too.
- U3: `code` returns `run_finished`. If set, label the diff as frozen.
- U2: a removed worktree appears in `changes.files` with `path: null`. Show open requirement proposals beside "Needs you", because only the user can accept them.
- U3: open proposals have an `outdated` flag. An outdated one can be rejected but not accepted.

## Checkpoints

- 2026-12-31 10:27 UTC: the user asked this session to act as coordinator. Read all threads, wrote the plan, corrected outdated lines in layouts.md and refreshed STATUS.md. `uv run python -m unittest` passed 5 tests on the unchanged code.
- 2026-12-31 10:29 UTC: verified the design phase. Tests and `uv build` pass, record order, references, milestone counts, token totals and file hashes in the examples agree, and no secrets were found in the files to commit.
