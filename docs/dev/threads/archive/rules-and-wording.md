# Say what was checked, and compare runs with the user's rules (T17, T16)

State: done, merged into judge-fixes
Updated: 2026-12-31 19:45 UTC
Owner and session: Claude Code, worker `rules-and-wording`
Branch or worktree: `worktree-agent-a5d818130f176f665`
Editing: new `rules.py` and `tests/test_rules.py`; `proof.py`, `analysis.py`, `testrun.py`, `history.py`, `verification.py`, `overview.py`, `demo.py`, `overview.js`, `decisions.js`, `tests.js`, `review.js` (one line), CSS, contract, README, `test_c1.py`, `test_u2.py`

## Current handoff

- T17: the section is called "How far each task is checked". The API state `proven` reads "Measured" or "Decided by you". A measured pass says what it is known to reach. It counts as checked only if coverage shows that every changed line that can run was reached and no test finding is open.
- T16: `.agentboard.toml` holds skill rules and tests rules. Decisions shows "Your project rules" with one result per rule and run: followed, possible mismatch or not enough evidence. A possible mismatch is also a finding on Code or Tests, never under "Needs you".
- Remaining work: coordinator merge.

## The weak test, before and after

Headless Chrome on temporary repositories with three finished tasks. coverage.py is not installed here, so a small line tracer wrote the report in the same JSON format.

| Task | Before | After |
| --- | --- | --- |
| `assert True`, no coverage | Green check. "Tests passed. Measured on this code" | Half circle. "Passed. Measured on this code. No coverage recorded, so what it reaches is unknown. 1 thing worth a look in the tests" |
| `assert True`, imports the module, coverage | Half circle. "Tests passed. 1 changed line not reached" | Half circle. "Passed. Measured on this code. 1 changed line not reached. 1 thing worth a look in the tests" |
| Real test, coverage | Green check. "Tests passed. Measured on this code" | Green check. "Passed. Measured on this code. Every changed line that can run was reached" |

Before, the first and the third task looked the same.

## Behaviour that changed

- A measured pass without coverage is now `weak`, so such a task is no longer checked all the way. No coverage is needed if the task changed no code file.
- `agentboard test --coverage` also stores `not_in_coverage`: changed code files the report does not mention. Before, a file no test imported looked fully reached. For older results this is unknown.
- `assert True` no longer counts as an assertion.

## Uncertain or left alone

- Coverage shows that a line ran, not that a test checks its result. A test that calls the code and compares nothing useful can still look fully reached.
- `assertTrue(True)` or `assert x == x` are not recognised as empty.
- A tests rule cannot tell which test files a measured command ran. The page says so.
- The current rules also judge older runs. The rules are read from the worktree that serves the page.
- `skill_log` lists are the only source for order. A path in `unknown`, or in no list, gives "not enough evidence".
- No screen reader was used, and no real project has tried the rules.

## Checkpoints

- 2026-12-31: rendered Board and Decisions at 1360 and 360 px, an invalid rules file, and the finding page.
