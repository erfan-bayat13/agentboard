# AgentBoard development briefing

Updated 2026-12-31 20:00 UTC · The first milestone works. The reviewed list in [TODO.md](TODO.md) is done, except what needs a person, Codex or a real project

**Resume here.** Read [TODO.md](TODO.md) for what is open, then the [coordinator thread](docs/dev/threads/coordinator.md).

## Where the project stands

| Area | State | Next step |
| --- | --- | --- |
| Decisions | [AB-001 to AB-020](docs/dev/decisions.md) agreed | The user reviews the [defaults](docs/dev/decisions.md#defaults-waiting-for-the-users-agreement) chosen for TODO.md |
| Reviews | Refused if the code or the latest answer changed since the page loaded, on Board and Runs | None |
| Dashboard | Board, Decisions, Code, Tests, Skills, Usage and Runs, with forms for requirements and watched code | A first reader, a screen reader |
| Code structure | Python, C, C++ and CUDA. Impact map on the Code page | Try on a real CUDA project |
| Stored data | Secret-like files excluded, `.agentboardignore`, `agentboard clean` | None |
| Agents | `agentboard setup`. Checked live with [two Claude Code sessions](docs/dev/verification.md#live-provider-check--2026-12-31) | Codex |
| Checks | 256 tests, CI on Python 3.11 and 3.14 | See whether CI passes on GitHub |
| Release | Installs from GitHub under the MIT license | The PyPI name `agentboard` belongs to another project |

Try it with `uv run agentboard demo` or `--case solo`.

## Known limits

- Secrets are recognized by file name only. A password in `config.py` is stored.
- The hook sees edits made with edit tools, not files changed by shell commands. Their order is shown as unknown.
- A skill loaded before `agentboard start` belongs to no run.
- C, C++ and CUDA are read without a compiler. Unclear files fall back to line ranges.
- Code can be watched only in the worktree that the page serves.
- After a file changes, a review of a finished run and one of the live file can make each other ask again.
- A finished run shows its frozen diff. Current file text is shown only for selected code.
- Code rules read Python only, plus dependency files of several languages.
- Tokens appear only if an agent reports them.

## Git

Pull requests 1 to 3 are merged into `master` as squashes. Start each new branch from the current `master`, not from a merged branch. The work on TODO.md is on `judge-fixes`.

## Live reports

Read **all** [current threads](docs/dev/threads/) directly. This briefing may lag them.
