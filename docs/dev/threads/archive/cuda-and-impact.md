# CUDA and impact · T14 and T15

State: done, merged into judge-fixes
Updated: 2026-12-31 20:00 UTC
Owner and session: Claude Code, subagent `cuda-and-impact`
Branch or worktree: `worktree-agent-a02786c88f27e4ef5`, based on `67f0e9b`
Editing: `cfamily.py`, `impact.py`, `pages/impact.js`, `test_cfamily.py`, `test_impact.py` (new), small edits in `repository.py`, `watchlist.py`, `server.py`, `shared.js`, `overview.js`, `run.js`, `board.js`, `pages/code.js`, `pages/watch.js`, `pages.css`, `contract.md`, `test_b4.py`, `test_watch.py`, `test_u2.py`

## Current handoff

- Goal: find functions and kernels in C, C++ and CUDA (T14). Show what a task touches and what may be affected (T15).
- Result: both work. Details below.
- Next concrete action: review and merge.

## T14

- `cfamily.read` returns definitions with their lines, or `None` for the whole file if anything is unclear. Overloads are named with their parameters. A macro with a body, such as `TEST(A, B) {…}`, is named by its literal text and has kind `block`.
- Used for changed functions, choosing code to watch, and following it by name. `functions` entries gained `kind`, files gained `kernels`, `GET /file` gained `left_out`.
- Refused on purpose: a condition that splits a signature or a body, macros that hide braces, unknown macros before a declaration, `requires`, function try blocks, old C parameters. Heavily macro-based headers are therefore refused: 744 of the libc++ headers stop at one such check alone.
- Failed approach: a brace after `=` was first taken for a value. A macro before `template <class T = int> class A {` then hid a whole class. A comparison with clang found this. It is refused now and has a test.

## T15

- `GET /impact?run=<id>` and "What this change touches" on the Code page. See Impact in the [contract](../../contract.md#impact).
- Members of classes and namespaces are not followed by name in C++, and names defined in several files are listed as unknown.
- 2,004 synthetic files, 2.6 MB: 1.3 s when 1,982 files depend on the change, 0.2 s for a module with 6 importers. `/project` took 0.13 s, so the map has its own route.

## Checks

- All 20 test modules pass, run separately, 216 tests.
- Scanner against clang on 141 libc++ headers, by the last line of each body: 1,412 agree. The 30 that clang alone listed were lambdas, `= default`, or lines that the throwaway comparison script misread. The 339 that the scanner alone listed were only sampled. The ones looked at were in branches that clang had not compiled.
- 256 KB of CUDA text is read in under 0.1 s. Repeated and damaged input never raised or hung in the tests.
- Headless Chrome at 1360 and 360 px on a temporary repository: choosing a kernel from a `.cu` file, the unreadable file, the task selector, "Show all", a refresh, and the links to a changed file, an affected file and watched code. Clicks were sent by script.

## Limits

- No real CUDA project was tried. Fixtures are invented.
- A header that hides declarations in macros can still give an incomplete list of functions.
- The link to a run was clicked, but the page it opened was not checked.
- `uv build` was not run.
