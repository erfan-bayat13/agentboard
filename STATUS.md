# AgentBoard development briefing

Updated 2026-12-31 17:10 UTC · Phase 1 (design) done · Phase 2 (core build) checked · Returned to the brief: checks without a model, tests, decisions, skills and usage

**Resume here.** Read the [dashboard plan](docs/dev/dashboard-plan.md), then the [coordinator thread](docs/dev/threads/coordinator.md). One Claude Code session coordinates. Subagents build and check the components, one thread file each.

## Where the project stands

| Area | State | Next step |
| --- | --- | --- |
| Decisions | [AB-001 to AB-020](docs/dev/decisions.md) agreed | None pending |
| Data (B1–B6, F1) | Built, reviewed, committed | Q1-1 and Q1-2 fixed |
| Command line and API (I1, I2) | Built, reviewed, committed | None |
| Dashboard (U1–U4) | Second redesign: one light surface, a calm timeline, a proof line per task and pages for Decisions, Code, Tests, Skills and Usage | Get the user's opinion, then record the decision that changes AB-008 |
| Setup | `agentboard setup` connects a project and takes it back. Turned on in this repository with `uv run agentboard`. Tests in `tests/test_c2.py` | Use the board while working here |
| Checks without a model | Code rules, `agentboard test`, `hook`, `statusline` and `init` built. Tests in `tests/test_c1.py` | Try on a real project. Agree on the rules, then record a decision |
| Q1 acceptance checks | 29 of 35 pass, 2 partly, 4 open | [Results](docs/dev/verification.md). Screen checks must be repeated for the new pages |

Try it with `uv run agentboard demo` or `--case solo`.

## Known limits

- A line range whose number of lines changes must be selected again. Functions are followed by name.
- A scope warning shared by several runs is cleared on the project page by one review. Older run pages still show it as pending.
- A finished run shows its frozen diff. Current file text is shown only for selected code.
- Critical code and new requirements have no form in the dashboard yet. `POST /watch` exists without a screen.
- The Runs page accepts a review of code that changed after the page loaded (Q1-3). The board refuses it.
- Code rules read Python only, plus dependency files of several languages.
- The hook adapter and the status line work in a live Claude Code session (2.1.358). Codex is untested.
- The hook sees edits made with edit tools, not files changed by shell commands. The Skills page therefore misses those when it says what was edited before or after a skill. The Code page still shows them.
- Nobody has tried the dashboard with a screen reader (D4-26).

## Git

Work happens on the branch `dashboard-core`, with a pull request into `master`. Merge it with a merge commit, not a squash, if work continues on the branch.

## Live reports

Read **all** [current threads](docs/dev/threads/) directly. This briefing may lag them.
