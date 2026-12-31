# Module interfaces

Working agreement for the parallel build · 2026-12-31. The [contract](contract.md) defines every field and rule. This page fixes the names and arguments, so modules written side by side fit together. Request changes through the coordinator.

## Shared inputs, provided by B1

| Name | From | Shape |
| --- | --- | --- |
| `records` | `board.records()` | List in `seq` order: `seq`, `id`, `received_at`, `worktree`, `observed`, `imported`, `body`. Version 1 bodies already use version 2 names. File snapshots are removed. Reviews from the old page have `source: "review"` |
| `runs` | `board.runs()` | Newest first: `id`, `task`, `started`, `thread`, `worktree` |
| `state` | `history.fold(records, runs)` | `workstream`, `milestone`, `thread`, `experiment`, each `{id: entity}`. Entities have their contract fields plus `sources`, `set_by` and `set_at` per field, `updated_at` and `out_of_order`. Threads also have `contributors`, `last_update` and the resolved `waiting_on` |
| `trees` | `board.trees()` | `{worktree: {path: {"hash", "mode", "text"?}}}`, live files. A removed worktree is absent |
| `evidence` | `board.evidence(trees)` | `{run_id: {"baseline", "current", "files", "items", "finished", "skills", "worktree"}}`, oldest first. `files` and `items` come from `repository.changes`. `current` is `None` if unknown |
| `visit` | `board.last_visit()` | `None` or `{"at", "through_seq", "trees": {worktree: {path: hash}}}` |

Helpers in `history.py`: `claim(value, basis, sources)` for wrapped values, `shown_at(record)`, `moment(text)`, `thread_of(body, run_threads, experiments)`, `review_status(version, records, item=… or target=…, worktree=…)`, `hashes(trees)`, `tree_digest(hashes)`, `Conflict` for HTTP 409, and `validate(body)`.

Event references are written `event:<id>`. Functions never read files, the clock or the database. They receive everything as arguments and do not modify it.

## Functions

| Task | File | Functions |
| --- | --- | --- |
| B2 | `briefing.py` | `coordinator(records)` · `workstreams(state, items)` · `milestones(state)` · `threads(state, thread_tokens)` · `experiments(state, now)` · `changes(records, visit, trees, evidence, runs)` · `events(records, runs, state, wanted)`, where `wanted` is a set of event IDs to include besides those of open threads |
| B3 | `intent.py` | `requirements(records)` · `items(records, runs, state, evidence, trees)` for assessments, decisions and questions · `check_decision(records, proposal, state)`, raising `Conflict` or `ValueError` |
| B4 | `watchlist.py` | `select(entry, selector, path=None)` returning `{"status", "text", "start", "end", "version"}` for one tree entry or `None` · `targets(records, trees, evidence)` · `scope_items(records, runs, evidence)` · `gap_items(records, runs, evidence)` · `code(records, trees, evidence, target, worktree)` |
| B5 | `telemetry.py` | `tokens(records, runs, state)` · `thread_tokens(records, runs, state)` returning `{thread_id: claim}` · `skills(records, runs, state, evidence)` |
| B6 | `verification.py` | `tests(records, runs, evidence)` |
| F1 | `demo.py`, `fixtures/` | `demo(path)` unchanged · `overnight(path, through=44)` · `solo(path)`, each returning a `Board` |

Every item has all fields shown in the contract example: `id`, `kind`, `thread`, `run`, `about`, `needs_you`, `summary`, `verdict`, `requirements`, `requirement_current`, `files`, `version`, `review`, `answers`, `basis`, `sources`.

**Selected text.** The version of a selection is the SHA-256 hex digest of its exact text in UTF-8. For a function this is every line from its first decorator, or `def` if it has none, to its last line, joined with `\n` and without a final newline. For a line range it is those lines, joined the same way. For a whole file it is the file's `hash`.

## Browser

`index.html` loads `/board.js` as an ES module. It fetches `/project` once and gives it to each panel:

```js
export function render(root, project, actions) {}
```

| Module | Panel |
| --- | --- |
| `overview/overview.js` | Workstreams, needs you, changes, briefings (U2) |
| `review/review.js` | Decision page, thread page, code and review (U3) |
| `evidence/evidence.js` | Tests, skills, tokens (U4) |

`actions` has `ref` (the open reference, such as `item:e17`), `open(ref)`, `back()`, `refresh()`, `review({item | target, worktree, version, seen, state, note})`, `markSeen()`, `decide({proposal, state})`, `propose({requirement, kind, text, base_version})`, `code(target, worktree)` and `run(id)`. The calls that load or save return promises. A 409 rejects with `error.conflict === true` and the page reloads its data without discarding typed text.

`shared.js` exports `escape`, `when`, `basis` and `text(event, project)`. All text from reports and repositories is untrusted. The content security policy forbids inline scripts and styles. Each panel has its own stylesheet beside its script, with every rule scoped to the panel's ID. `board.css` holds the shared styles. `target:<id>` names no worktree, so its page shows every `targets` entry with that ID.

The existing run review moves to `/run`, with the files `run.html` and `run.js`.

## Working rules for parallel tasks

- Edit only the files listed for your task, `tests/test_<id>.py` and `docs/dev/threads/<id>.md`.
- Do not commit, switch branches, stash or change the Git index. The coordinator commits.
- Run `uv run python -m unittest tests.test_<id> tests.test_board tests.test_b1`. Other test files may be half written.
- Report anything in the contract that is wrong or unclear instead of working around it silently.
