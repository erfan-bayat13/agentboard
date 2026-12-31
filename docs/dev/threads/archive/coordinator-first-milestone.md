# Coordinate the dashboard build

State: active
Updated: 2026-12-31 10:50 UTC
Owner and session: Claude Code, coordinator (previously D2)
Branch or worktree: local branch dashboard-core
Editing: STATUS.md, docs/dev/. The user is closing the other sessions and continuing in this one

## Current handoff

- Goal: take the first milestone from agreed design to a verified dashboard.
- Latest result: D1–D4 reconciled in [dashboard-plan.md](../../dashboard-plan.md). All four reports were ready for review with no active writer.
- G1 passed. The user chose core first (AB-020). D1–D4 threads are archived.
- Waves 1 to 3 are reviewed and committed. The user asked for parallel subagents.
- Next concrete action: review Q1 and U4, fix the findings, then run the full suite, `uv build` and the installed demo.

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
- 2026-12-31 10:50 UTC: `uv run python -m unittest` passes 121 tests. Random malformed agent events (about 1,350 stored) did not break `/project`.
- 2026-12-31: the user rejected the look of the dashboard and asked for horizontal workstreams, charts and more care. The redesign (timeline, decision cards, evidence charts, detail drawer, bundled Archivo font under OFL) is uncommitted and waits for their opinion. Accepting it needs a decision that replaces the look in AB-008, plus updates to `layouts.md`, `product.md` and `interfaces.md`. Q1-1, Q1-2, Q1-4 and Q1-5 are fixed. All 127 tests pass and the wheel holds the font.

## 2026-12-31, back to the brief

The user found the project had drifted from the [brief](../../../AgentBoard-project-spec.md): no page for tests, few checks without a model, skills hard to find.

- Built: code rules (`analysis.py`), measured tests (`testrun.py`), skill and first-edit capture (`hook.py`), plan limits (`statusline.py`), `agentboard init`, comparison with the last commit when there is no run, and pages for Decisions, Code, Tests, Skills and Usage.
- Proposed, not agreed: the new look and tabs (changes AB-008), the rule list, the hook adapter.
- Still missing from the brief: impact map, structure checks beyond Python, HTTP or MCP reporting, instruction drift, comparing work with and without a skill, redaction and retention.
- Restart: `uv run agentboard demo`, then `uv run python -m unittest -v`.

**Proof line.** The user approved it for the Board. `proof.py` builds `proof[]` for each run: asked, chose, changed, tested, reviewed. The rules are in the [contract](../../contract.md), the tests in `ProofTest`. A task with nothing else to review has an "Accept this task" button, also approved.

**Setup.** `connect.py` adds the agent instructions, the hook and the status line, shows a diff first and can undo it. The user approved it and had it turned on here. `AGENTS.md` and `.claude/settings.json` use `uv run agentboard`, so no global install is needed. A live session recorded a real edit and the plan limits. Installing from GitHub works. The license is MIT, chosen by the user. Next: PyPI, where the name is not checked yet.
