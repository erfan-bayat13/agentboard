# Refuse outdated and overlapping reviews (T02, T03)

State: done, merged into judge-fixes
Updated: 2026-12-31 19:30 UTC
Owner and session: Claude Code, worker `reviews`
Branch or worktree: `worktree-agent-a453defc451d916c7`
Editing: `history.py`, `intent.py` (`standing`, `accepted_versions`), `watchlist.py`, `proof.py`, `board.py` (`review`, `read`), `server.py` (`review`, `accept`), `run.js`, `board.js`, `review/review.js`, `shared.js`, `findings.js`, `overview.js`, `board.css`, contract, interfaces, verification

## Current handoff

- Goal: a review is stored only for the evidence and the latest answer the page showed (Q1-3, Q1-6).
- Latest result: `POST /review` requires `version` and checks `seen`, the ID of the latest answer shown. A mismatch gives 409 and stores nothing. This covers Board items, critical code, whole tasks and the Runs page. Items, targets, `acceptance` and `/data` items list `answers`. Runs items also have `version`, calculated as on the Board, from frozen files if the run finished.
- One answer covers a `scope/…` or `skill/…` item in every run that lists it. Both pages show the same history and say when an answer came from another run.
- Remaining work: coordinator merge. STATUS.md still lists Q1-3 and the shared scope warning as known limits.
- Uncertain: see below.

## Uncertain or left alone

- Only the latest answer counts. If a file changed after a run finished, an answer to the frozen version on Runs makes an earlier Board answer to the live version stale, and the reverse. It asks again and never hides a change.
- The check and the write are one step inside a server process. Two servers on one store could still both save within the same fraction of a second.
- `Board.review` in Python still accepts a call without a version, which tests use to create old reviews. HTTP does not.
- No screen reader was used.

## Checkpoints

- 2026-12-31: wrote `tests/integration/test_reviews.py` first. All 11 tests failed on the old code.
- 2026-12-31: headless Chrome with two and three real tabs on temporary repositories, at 1360 and 360 px. Checked: two tabs on one item, a shared warning in another run, changed evidence, a warning that disappeared, a finished run, a server restart and two tabs on "Accept this task".
- The error text was hidden behind the details panel on the Board. It now appears in the bar of that panel.

Coordinator, at the merge: saving now also checks inside the write transaction, so two servers on one store cannot both save (`append(after=…)`). Covered by `test_two_servers_cannot_save_at_the_same_moment`.
