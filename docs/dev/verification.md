# Q1 · Acceptance results

Independent check on 2026-12-31 of commit `0fa6e47`, against the [acceptance checks](acceptance.md). Q1 did not build the product.

**Result after the recheck: 32 pass, 3 partly, 0 open, 0 fail.** The screen rows were repeated on 2026-12-31 on commit `855c961`, marked “recheck”. The first check gave 29, 2 and 4. D4-29 to D4-31 still cover the data only. Two problems found outside the list should be fixed before a release (Q1-1 and Q1-2).

The user rejected the visual design during the first check. The coordinator, who also built parts of the new design, repeated the screen rows. That is weaker evidence than a new reader.

**How to read "checked by".** CLI is the real `agentboard` process. HTTP is the real `serve` or `demo` process on a free loopback port. Chrome is a real headless Chrome with a temporary profile, real mouse and key input, and all other hosts blocked. Store means the Python API with a chosen clock. Everything ran in temporary directories. The browser and data checks used a frozen copy of the commit, because the redesign had begun in the checkout.

## Results

| ID | Result | Evidence | Checked by |
| --- | --- | --- | --- |
| D4-01 | pass | Workstreams first, then checks and Needs you. Dots show 1/3, 1/3, 2/4, 3/4 | Chrome, recheck |
| D4-02 | partly | The heading says Benchmarking is blocked, an arrow leads to the kernel, and card 1 shows the chain and the 32 or 64 question. A new reader has not tried it | Chrome, recheck |
| D4-03 | pass | `exp-07` ended 06:45, received 06:50, code version unknown. Last updates `ov-42`, `ov-38`, `ov-40`. Briefing by lead 07:08 | HTTP |
| D4-04 | partly | The conflict opens with “Keep SGD” @1, its date, the reporter, the judged decision, the run marked inferred and the diff. A new reader has not tried it | Chrome, recheck |
| D4-05 | pass | The panel shows lines 4 to 11, all of `train` to `return model`, beside the SGD to AdamW diff and before the review form | Chrome, recheck |
| D4-06 | pass | One review with note and version after a restart, REQ-01@1 and source unchanged | HTTP, store |
| D4-07 | pass | First proposal gives @2, second 409 and stays open, `ov-42` still cites @1 and is marked not current. The CLI refuses to accept | CLI, HTTP |
| D4-08 | pass | T3 stale/stale, T4 stale/current, T3 → T2 current/current, note kept, finished run still at T2 | HTTP |
| D4-09 | pass | 409, nothing stored, typed note kept, choice cleared, new code shown, second save works. The run page has no such guard, see Q1-3 | HTTP, Chrome |
| D4-10 | pass | Renamed: missing. Deleted: missing. NUL: unavailable. No text returned in any case | HTTP |
| D4-11 | pass | Empty project answers, page gives a start command, no invented changes | HTTP, Chrome |
| D4-12 | pass | 15 records and 3 files on both reads, empty after marking, three entries remain. Reads were 2 s apart, not one minute | HTTP |
| D4-13 | pass | Boundary 44 and T2, "rerun" and T3 still new. 409 after a restart | HTTP, Chrome |
| D4-14 | pass | `parser.py` +1 −6, `setup.cfg` +1 −0, one item, tokens null, reads identical | CLI |
| D4-15 | pass | 0 records and 2 files, then 0 and 0. Empty sections hidden, unknown stays unknown | HTTP, Chrome |
| D4-16 | pass | New pending ID at S2, original ID accepted again at S1. Only the current one is listed, as the contract says | HTTP |
| D4-17 | pass | Nine reports from nine processes, eight of them at once, each stored once | CLI |
| D4-18 | pass | One delta, conflict refused, next event is 37 | CLI |
| D4-19 | pass | `worker-a` and `worker-z`, two runs, one thread | CLI, HTTP |
| D4-20 | pass | Active wins, out-of-order flag, both times kept, no automatic completion a day later | store |
| D4-21 | pass | Shared history, separate diffs. After removal the finished run keeps T3 and the open one is unknown | CLI, HTTP |
| D4-22 | pass | Wheel installed outside the checkout holds every asset and both fixtures. Demo shows 14,560 and AdamW. Every page worked with outside network blocked by the operating system, and Chrome asked only 127.0.0.1 | wheel, Chrome |
| D4-23 | pass | Listens on 127.0.0.1 only. Wrong Host, Origin or token gives 403 on all four write routes with no change. Unlisted files 404 | HTTP |
| D4-24 | pass | The text returns literally in the run review, overview, thread, item and requirement pages and in the note field. No extra element or request | Chrome |
| D4-25 | pass | At 360 px no page of either demo scrolls sideways. A few text links are 16 to 19 px high | Chrome, recheck |
| D4-26 | partly | With keys only: visible focus on each of 21 stops in reading order, Enter opens, Escape returns to the same control, Refresh keeps focus, arrows choose, a note is saved and “Review saved” is a live status. Not tried with a screen reader | Chrome, recheck |
| D4-27 | pass | Content and focus stay while loading. HTTP 500 shows "Not updated since" and Retry. Recovery clears it, visit unchanged | Chrome |
| D4-28 | pass | null, then 0. Skill and test stay reported, loads, outcome and coverage unknown | CLI, HTTP |
| D4-29 | pass (data) | `after` from `ov-32` and `ov-34`, unknown without a time, loads unknown | CLI, store |
| D4-30 | pass (data) | Smoke test without behavior, kernel failure with its behavior, coverage unknown. The screen is not judged | CLI |
| D4-31 | pass (data) | Assertion change flagged in both cases, "after failure" only in the first | CLI |
| D4-32 | pass | 35,860 and every group correct. `usage.since_visit` gives 31,580 | CLI, tests |
| D4-33 | pass | Store written by the prototype at `5d6fe76`: same files, IDs, times and review, no new changes, old file's checksum unchanged | CLI, HTTP |
| D4-34 | pass | One warning naming gpu, nothing partly copied, main usable, checksum unchanged | CLI, HTTP |
| D4-35 | pass | Quiet at T1, alert after the edit, survives marking seen and a review of `ov-26`, cleared by reviewing the target | CLI, HTTP |

**Where the contract differs from the checks.** The time of `exp-07` shown is when it ended (rule 4). The receipt time stays in its event. A review imported from the prototype has no version, so it is kept as accepted but asks for attention again. Both are as the contract says.

## Findings

### Q1-1 · High · One unreadable path makes the whole project unavailable · blocked release, fixed 2026-12-31

`repository.snapshot` handles only `FileNotFoundError`. Any other file error stops every page.

1. In a repository with a running server: `echo x > secret.key; chmod 000 secret.key`. The file is untracked and not ignored.
2. Or commit `pkg/a.py`, then replace the directory `pkg` with a file.
3. Open or refresh the page.

- Expected: the project loads, and that file is unknown or deleted.
- Actual: `/project` answers 500. The page says "Something failed. See the terminal", and the terminal names the error but not the file. `start` fails for the first case and `finish` for the second.
- Likely file: `src/agentboard/repository.py`, `snapshot`.
- Tests: `test_unreadable_file_does_not_hide_the_project`, `test_directory_replaced_by_a_file`.

### Q1-2 · Medium · Removing the worktree that serves the page breaks it · fixed 2026-12-31

1. Run `serve` from a linked worktree and open the page.
2. `git worktree remove` that worktree.
3. Refresh.

- Expected: history stays and live evidence becomes unknown, as when another worktree is removed.
- Actual: `/project` and `/data` answer 500. Nothing is lost. Serving from the main worktree works.
- Likely file: `src/agentboard/board.py`, `root_of` returns its own folder without checking that it exists.
- Test: `test_worktree_serving_the_page_is_removed`.

### Q1-3 · Medium · The run page accepts code the user has not seen · fixed 2026-12-31

1. Report an assessment on `parser.py` in an open run and open `/run`.
2. Edit `parser.py`. Do not refresh.
3. Choose accepted and save.

- Expected: a refusal, as on the project page (D4-09).
- Actual: saved without a message, and the run page shows accepted. The project page is safe: it shows the review as unknown and still asks for attention.
- The contract allows reviews without a version for this page, so this is a gap in the design.
- Likely files: `src/agentboard/dashboard/run.js`, `src/agentboard/server.py`.
- Tests: `tests/integration/test_reviews.py`.

### Q1-4 · Low · The run page can show the run chosen before · fixed 2026-12-31

Choose run A, then run B while A is still loading. If A answers last, the page returns to A. The labels match what is shown, so nothing is mixed up. Likely file: `run.js`, `load` does not check that its answer is still wanted.

### Q1-5 · Low · The run page loses a typed note after a server restart · fixed 2026-12-31

Open `/run`, restart the server, type a note and save. The message advises a refresh, and Refresh clears the note. The project page keeps it. Likely file: `run.js`.

### Q1-6 · Low · Two tabs can overwrite each other's review · fixed 2026-12-31

Open the same item in two tabs. Accept in one, dismiss in the other. The second save wins without a notice, because the evidence version is the same. Both reviews stay in the store. The contract does not cover this case. Tests: `test_two_tabs` and its variants in `tests/integration/test_reviews.py`.

### Q1-7 · Low · Small gaps · fixed 2026-12-31

- D4-32 expects 31,580 tokens since the visit. `/project` in this commit gives no such value and no amount per event. The contract does not ask for it. Uncommitted work already adds amounts to events.
- The run page of `demo --case solo` is headed "Demo / training-lab" instead of `my-tool` (`run.js`).
- On macOS, a `--file` path in decomposed Unicode is accepted, but its evidence stays unknown (`board.py`, `observe`).

## Also tried without problems

- Restart with an old tab open: the first save is refused with an explanation, typed text stays, the second save works.
- A late `/code` answer after leaving the page is ignored. Text typed during a refresh, or left on another page, survives.
- An older tab cannot move the visit back.
- A worktree deleted by hand while the page is open becomes unknown.
- A repository without commits, and names with spaces, quotes, line breaks, emoji, other scripts and 200 characters.
- 40 threads, 40 runs, 300 files and 1,000 reports: `/project` takes 0.35 to 0.65 s and about 550 kB.
- 60 page loads while files were constantly replaced: no failure.
- About 60 malformed events and requests: refused or stored harmlessly, and `/project` still worked. This includes the cases listed in [i2.md](threads/archive/i2.md).

## Still needs a person

- D4-02 and D4-04 with a reader who does not know the project.
- D4-26 with a real screen reader.
- The Tests, Skills and Usage pages for D4-29 to D4-31.
- Codex, and a real ML or CUDA project.

## Regression tests

## Live provider check · 2026-12-31

Two separate Claude Code 2.1.358 sessions (Haiku 5.5, `claude -p`) worked in a disposable repository that `agentboard setup` had connected. The first started a task on the thread `stats-work` and left it open. The second was told only to find and continue open work.

| Step | Claude Code | Codex |
| --- | --- | --- |
| Setup and undo | Observed. Undo left only the agents' work | Blocked, Codex is not installed here |
| Thread handoff | Observed. The second session continued and finished the same run | Blocked |
| Skill load | Observed by the hook, before the edits | Blocked |
| Edits | Observed by the hook | Blocked |
| Tests | Observed through `agentboard test`, in both sessions | Blocked |
| Decisions | Reported by the agent, one per session | Blocked |
| Tokens | Unavailable. No session reported them, and `claude -p` has no status line | Blocked |
| Duplicate events | None. An earlier trial recorded a skill twice, so the instructions now say when not to report it | Blocked |

The trial also showed that untracked Python caches counted as changes. They no longer do. A skill loaded before `agentboard start` belongs to no run.

`tests/integration/test_return.py` covers what no earlier test did, through real processes and HTTP: a night away with a restart, and unusual names without a commit. Three tests marked as expected failures reproduce Q1-1 and Q1-2. When a fix lands, remove the mark.

The whole suite passes on `0fa6e47` with these tests added: 126 tests, 3 expected failures. It also passed at the end in the shared checkout with the unfinished redesign: 127 tests, 3 expected failures. An earlier run there had 6 failures while the redesign was being written.
