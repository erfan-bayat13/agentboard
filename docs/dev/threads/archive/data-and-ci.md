# Local data controls, CI and two small gaps

State: done, merged into judge-fixes
Updated: 2026-12-31 19:40 UTC
Owner and session: Claude Code, worker `data-and-ci`
Branch or worktree: worktree-agent-a5d0b2ac9b5c94731
Editing: `privacy.py`, `clean.py`, `repository.py`, `board.py`, `cli.py`, `.github/workflows/ci.yml`, `tests/test_data.py`, `tests/smoke_wheel.py`, README. Small edits in `server.py` (`watch`), `intent.py`, `proof.py`, `watchlist.py`, `telemetry.py`, `briefing.py`, `overview.py`, `testrun.py`, the contract and five dashboard scripts.

## Current handoff

- Goal and completion criteria: T09, T10 and T13 of the TODO list.
- Latest result and evidence: all three done locally. 177 tests pass on Python 3.11.14 and 3.14.5 on macOS. The wheel was built, installed in new environments with both versions outside the checkout, and passed `tests/smoke_wheel.py`. With one file deleted the smoke test exits with 1.
- Remaining work or blocker: the workflow has never run on GitHub. Nothing was run on Linux.
- Next concrete action: review, merge, then look at the first CI run.

## What changed

- **T09.** The text of secret-like files is never stored. `.agentboardignore` leaves files out. `agentboard clean` previews, and removes text only with `--yes`. The rules are in README.md and in the contract under "What is not stored".
- **T10.** Three jobs: Ubuntu with 3.11 and 3.14, macOS with 3.14. uv comes from pip. The actions are `actions/checkout@v5` and `actions/setup-python@v6`.
- **T13.** Before: `/project` had no total since the visit, and a decomposed `--file` path gave evidence `unknown`. A decomposed `--scope` also raised a false warning. Now `usage.since_visit` is 31,580 for the overnight case, and paths are stored as Git spells them.

## Worth knowing

- Opening a store with this version adds the column `runs.cleaned` and the table `settings` with a random key. Nothing else is rewritten. Older code can still read the store.
- The key is in the same database as the keyed hashes. It protects hashes shown in responses, not a copy of the database.
- Hashes from older versions are converted when read. IDs and versions of finished runs are mapped, so reviews of scope warnings, whole tasks and tests on the final files still fit. Not mapped, and so shown as changed once: reviews of decisions or selected code that cite a secret-like file, and tests of a run that is still open if its worktree has such a file.
- `secrets.*` also matches source files such as `secrets.py`, which then have no diff.
- An unsupported pattern stops every snapshot with an error, including the dashboard, until it is fixed.
- Removing a pattern between two visits lists the files as added, because a visit does not store patterns. Within a run they stay hidden and are counted.
- If a cleaned run changed test files, its `tested` step is at most `weak`. Otherwise removing text would have made weakened tests look proven.
- Cleaning needs a moment without other readers to rebuild the file. If it does not get one, the text is already overwritten, the command says so and exits with 1.
- Old prototype stores inside linked worktrees are listed by `clean`, never changed.

## Checkpoints

- 2026-12-31: base 519db18 reproduced: a made-up `.env` value was in the SQLite file, no total since the visit, decomposed path `unknown`.
- 2026-12-31: `uv run python -m unittest` with 3.11 and 3.14, `uv build`, smoke test with both. Code page checked at 1360 and 360 px, Runs and Usage at 1360 px, in headless Chrome with invented data.
- 2026-12-31: every `clean` run used a temporary repository. The real store was only opened read-only, to confirm that its tables are unchanged.
