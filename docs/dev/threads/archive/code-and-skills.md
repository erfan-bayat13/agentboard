# Code and skills · T04 and T07

State: done, merged into judge-fixes
Updated: 2026-12-31 18:30 UTC
Owner and session: Claude Code, subagent `code-and-skills`
Branch or worktree: `worktree-agent-a4260ce00a0838253`
Editing: `watchlist.py`, `telemetry.py`, `hook.py`, `server.py` (`watch`, `checked_selector`, two GET routes), `pages/watch.js` (new), `pages/code.js`, `pages/skills.js`, `pages/pages.css`, `board.js`, small edits in `overview.js` and `review.js`, `contract.md`, `terminal.md`, `test_watch.py` (new), `test_c1.py`, `test_u2.py`

## Current handoff

- Goal: watch a function or line range from the Code page (T04). Show what the hook could not see on the Skills page (T07).
- Result: both work. Details below.
- Remaining: the limits below. Nobody has tried a screen reader or real key presses.
- Next concrete action: review and merge.

## T04

- "Code you watch" lists each selection with its state, "Open", "Select again" and "Stop watching" with undo. "Watch more code" takes any text file Git can see. A changed file opens the same form.
- `GET /files` and `GET /file` are new and read only. `POST /watch` gained `replaces`, undo (a target without a path) and a hash check for functions as well as lines. Targets gained `start`, `end` and `places`.
- Lines that occur more than once in the file are refused. Before, deleting the chosen copy moved the watch to the other copy without an alert.
- Selecting again makes a new target. With the old ID, an earlier accepted text could still be found and followed.
- Undo restores the original record. A change made while the target was stopped still needs the user.
- Without a run, the Board and the details now show the diff against the last commit for watched code.

## T07

- Before the change, a shell-only edit gave an entry with no files and no hint, before or after the load. Reproduced with the real hook command.
- `skill_log[].unseen` lists files the run changed without a seen edit. They are never placed before or after. `null` means it cannot be told.
- The hook now stores the first edit per session, file and set of open runs. Before, a second run in one session had no edit event, so its edits would have looked unseen.
- Not built: a file comparison after each shell call. `snapshot` alone took 16 ms for 4 files and 42 ms for 113 files, so a small repository would stay under the limit. But it reads every file after every command, needs a stored file map, and cannot tell which session made a change.

## Checks

- All 17 test modules pass, run one by one, 172 tests.
- Headless Chrome on temporary repositories, at 1360 and 360 px: a Python function and a `.cu` range were selected, edited and seen under "Needs you". Also a moved, an ambiguous and a conflicting range (409), select again, stop, undo after a change, and accept followed by another edit. The four skill cases plus a mixed one. The demo's Code and Skills pages.
- Clicks and typed values were sent by script.

## Limits

- Code can be watched only in the worktree the page serves. The hint for other worktrees was not checked in a browser.
- The undo button is gone after a page reload.
- If a block is moved and edited, its old line numbers show other code. The board says the lines changed and offers to select again.
- A file with a seen edit may have been changed earlier by a shell command. The page speaks of the first seen edit and explains this.
- Edits stored before this change were recorded once per session, so an old second run can list them as unseen.
