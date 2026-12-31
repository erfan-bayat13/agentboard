# Project data contract

Proposal for G1 · project response version 1 · D2 · 2026-12-31

The user agreed on 2026-12-31 that linked worktrees share one project (Q1), and that their existing history is copied in. It also follows AB-008 to AB-019. Everything else here is still a proposal. All example data is illustrative. AB references point to [decisions](decisions.md), task IDs to the [task board](tasks.md).

## Summary

- Add one read endpoint, `GET /project`. It answers "what is the state of the project?" The existing `GET /data` keeps answering "what happened in this run?".
- Everything except Git evidence comes from one append-only event sequence. Workstreams, milestones, threads, experiments and requirements are computed from it.
- Agents are labels on events. They own nothing, so a thread or experiment survives any agent, session or provider.
- Each claim says how it is known. A missing value is `null` with basis `unknown`, never zero.
- Reviews and "seen" markers name the exact version the person was looking at. Later changes cannot inherit an approval.

## What the prototype does today

I ran these against temporary repositories on 2026-12-31. They drive several choices below.

| Observed behavior | Consequence for this contract |
| --- | --- |
| An accepted review of an assessment stays accepted after the cited file changes. Only scope items reopen, because their ID contains the file hashes. | Reviews need an evidence version. |
| Any report after `finish` fails with "Run already finished". | A GPU result arriving 12 hours later cannot belong to the run. Experiments are project-level. |
| Each linked Git worktree gets its own database. | Parallel threads in separate worktrees cannot see each other, and `git worktree remove` deletes that worktree's history. See [Linked worktrees](#linked-worktrees). |
| `Board.read` fails when no run exists. | `/project` must return a valid empty response. |
| The server records receipt time only, to the second. All eight demo events share one timestamp. | Ordering needs a sequence number. |
| Reusing an event ID with the same body is a no-op, even after finish. A different body is rejected. | Keep this rule. |
| `--file` accepts paths that do not exist. | A reported path is a claim until matched to a snapshot. |
| Edits are seen only by comparing snapshots. No edit time exists. | Skill-before-edit is usually unknown unless hashes are captured along the way. |

## Vocabulary

### Basis

| `basis` | Meaning | Prototype `source` |
| --- | --- | --- |
| `observed` | AgentBoard measured it from Git or its own clock | `observed` |
| `reported` | An agent said so | `reported` |
| `inferred` | AgentBoard computed a conclusion that could be wrong | none |
| `human` | Entered through the dashboard review controls | `review` |
| `unknown` | No evidence. The value is `null` | `coverage` |

An entity's `basis` covers its fields. A field that can be unknown on its own is wrapped as `{"value", "basis", "sources"}`. `sources` lists event references. A total of reported values stays `reported`, since adding does not make it more certain.

`human` describes the route used, not a verified identity. Any local process able to reach the loopback server can fetch the token and post. The CLI must therefore offer no accept or review command, but this is a guard against accidents, not against a hostile local agent.

### References

- Internal links are strings, `kind:id`. Split on the first colon only.
- Kinds: `workstream`, `milestone`, `thread`, `run`, `experiment`, `requirement`, `event`, `item`, `target`.
- Chosen IDs match `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`. They never change. Titles can.
- A requirement link includes its version, as in `requirement:REQ-01@1`.
- Existing item IDs such as `scope/<hash>` stay valid after `item:`.
- Files are objects, `{"worktree", "path", "hash"}`, never reference strings. Paths can contain any character.
- A reference to something not yet reported is kept and shown as unresolved. Reports can arrive in any order.

## Input: events

A stored record separates what the reporter sent from what AgentBoard measured on receipt.

| Field | Set by | Meaning |
| --- | --- | --- |
| `seq` | store | Durable increasing integer across all events, run-level and project-level |
| `id` | reporter or store | Idempotency key, unique in the store |
| `received_at` | store | UTC receipt time |
| `worktree` | store | Worktree the report's files belong to, see [Linked worktrees](#linked-worktrees) |
| `observed` | store | Hashes of the paths in `body.files` at receipt. `null` means the path was missing |
| `body` | reporter | The claim. Only this is compared on retry |

Common body fields are `v`, `type`, `source`, `agent`, `summary`, and optional `role`, `occurred_at`, `run`, `thread` and `files`. New bodies use `v: 2`. Existing `v: 1` bodies stay readable as they are, with `file` read as a one-element `files`.

| Type | Additional fields | Written by |
| --- | --- | --- |
| `workstream` | `workstream`, `title` | agent |
| `milestone` | `milestone`, `workstream`, `title`, `state`, `blocked_by` | agent |
| `thread` | `thread`, `title`, `state`, `workstreams`, `next_action`, `question`, `waiting_on` | agent |
| `experiment` | `experiment`, `title`, `state`, `launched_from`, `started_at`, `ended_at`, `expected_end`, `result`, `code_version` | agent |
| `briefing` | `role: "coordinator"` | agent |
| `progress` | `requirements` | agent |
| `decision` | `requirements`, `reason`, `alternatives` (list of text) | agent |
| `assessment` | `requirements`, `verdict`: `conflict`, `consistent` or `unclear`, `about`: the decision events it judges | agent |
| `usage` | `tokens` (delta), `phase`, `model`, `input`, `output`, `cache_read`, `cache_write`, `cost_usd` | agent |
| `meter` | `session`, `model`, `cost_usd`, `context_percent`, `limits`: a list of `name`, `used_percent`, `resets_at`. The latest reading per session counts, unlike the deltas of `usage` | agent or `agentboard statusline` |
| `skill` | `skill`, `session` | agent, or `agentboard hook` with source `observed` |
| `edit` | `session`, one path in `files`. Only the first edit of a file per session, agent and set of open runs. Files changed by shell commands or scripts give no event | `agentboard hook` |
| `test` | `outcome`, `tests`, `behaviors` | agent |
| `test`, measured | also `command`, `exit_code`, `seconds`, `code` (digest of all files), `counts`, `failures`, `coverage`, `untested`, `not_in_coverage` (changed code files the coverage report does not mention). Only with source `observed` | `agentboard test` |
| `requirement_proposal` | `requirement`, `kind`, `text`, `base_version` | agent or human |
| `requirement_decision` | `proposal`, `state`: `accepted` or `rejected` | human |
| `watch` | `target`, `path`, `selector`, `active`, `selected_version` (added by the server) | human |
| `review` | `item`, or `target` and `worktree`, then `version`, `state` | human |
| `finish` | `snapshot`, kept out of every response | AgentBoard |

States:

- Milestone: `planned`, `active`, `blocked`, `done`.
- Thread: `active`, `waiting`, `blocked`, `review`, `done`.
- Experiment: `queued`, `running`, `succeeded`, `failed`, `cancelled`, `unknown`.

### Rules

1. **Duplicates.** Same ID and same body stores nothing new and returns the original. Same ID and a different body is an error. The client must not fill in `occurred_at` or hashes inside the body, or an honest retry would look like a conflict. Two reports with different IDs count twice. AgentBoard cannot tell they describe the same thing.
2. **Updates are patches.** An omitted field is unchanged. An explicit `null` clears it. `workstreams` and `blocked_by` merge as sets, with `remove` to take entries out, so two concurrent writers both keep their additions. An empty list adds nothing. Moving a milestone out of `blocked` clears `blocked_by`.
3. **Current state follows `seq`.** The last received value of a field wins. Clocks on different machines cannot be trusted to decide this. When the winning event claims an earlier `occurred_at` than the one it replaced, the entity gets `out_of_order: true` and both events stay in the history.
4. **Displayed time** is `occurred_at` if given and not later than `received_at`, otherwise `received_at`. Ties sort by `seq`.
5. **Finished runs stay closed** to new reports. Later project events omit `run` and use `thread` or `launched_from`. An experiment without a thread takes the one of its launching run.
6. **Reopening.** A thread event with an existing ID continues that thread, whatever the agent label.
7. **Thread activity** includes updates to experiments linked to that thread. Their reporters count as contributors.

## Output: `GET /project`

| Field | Content | Origin |
| --- | --- | --- |
| `v` | `1`. Added fields keep the version. Removed or redefined fields increase it | new |
| `project` | `name` | existing `project` |
| `generated_at` | Server time, so ages are reproducible in tests | observed |
| `csrf`, `demo`, `states` | Token for `X-Board`, demo flag and the review states, as in `/data` | observed |
| `warnings` | Storage problems as plain text, such as a store that could not be copied | observed |
| `as_of` | `seq` and `tree` digest of this response | observed |
| `visit` | Last saved visit, or `null` | human |
| `coordinator` | Latest `briefing`, or `null` | reported |
| `workstreams` | Title, milestone IDs, thread IDs, `done` and `total` counts, `state`, `next_milestone` | reported, last two inferred |
| `milestones` | State, blockers, last update | reported |
| `threads` | State, workstreams, contributors, last update, next action, open question, `waiting_on`, tokens | reported |
| `experiments` | State, times, origin, result, `code_version`, last update, `overdue` | reported, `overdue` inferred |
| `runs` | ID, task, start, finish, thread, worktree. Details stay in `/data` | existing `runs`, thread and worktree are new |
| `requirements` | Accepted version, history, open proposals | human and reported |
| `next_requirement` | First `REQ` number never proposed or cited, offered for a new requirement | inferred |
| `items` | Assessments, decisions, questions, scope warnings and gaps, with thread, run, evidence, version, review and `needs_you` | mixed |
| `changes` | What changed since the visit | mixed |
| `targets` | Selected critical code and its status. Source text comes from `/code` | human and observed |
| `skills` | Reports per skill, observed loads, timing | reported, loads unknown |
| `tests` | Outcome, behaviors, changed assertions, coverage | reported or unknown |
| `tokens` | Total and groups by agent, thread and phase | reported |
| `events` | Text, time and subject of events, keyed by event ID | as recorded |

Lists are always present and may be empty. Milestones, threads and experiments hold links upward only. The lists inside a workstream are computed. One thread in two workstreams therefore appears in both and is still counted once.

### Events

`events` resolves every `event:` reference in the response, so the UI can show text and times without another request. It also holds all events of threads that are not `done`, for the thread page.

- Each entry has `seq`, `type`, `basis`, `at` (displayed time), `received_at`, `agent`, `role`, `run`, `thread`, `subject`, `state`, `summary`, `tokens` and `phase`. Fields that do not apply are `null`. A missing `thread` is filled from the event's run or experiment.
- `subject` is what the event is about, such as `milestone:bench-gpu`. `state` is the state that event reported.
- `summary` is the first present of the reporter's `summary`, `question`, `result`, `text` or `skill`. If all are absent it is `null`, and the UI writes a line from `subject` and `state`, such as "GPU latency measured: blocked".
- Summaries are untrusted text. Snapshots and diffs are never included.

### Workstream state

AgentBoard computes `state` from reports, so its basis is `inferred`. The first match wins:

| `state` | Condition |
| --- | --- |
| `blocked` | A milestone or thread in the workstream is `blocked` |
| `waiting_on_you` | One of its threads has `waiting_on: "you"` |
| `needs_decision` | One of its threads has another item with `needs_you: true` |
| `active` | A milestone is `active`, or a thread is `active`, `waiting` or `review` |
| `done` | It has milestones and all are `done` |
| `planned` | It has milestones, none of the above applies |
| `null`, unknown | Nothing reported |

There is no "on track" value (AB-015), because the absence of reported problems does not show that work is going well. `next_milestone` is the first `blocked` milestone, else the first `active`, else the first `planned`, else `null`. Milestones are listed in the order they were first reported.

### Threads waiting

`waiting_on` is `"you"`, a reference such as `thread:cuda-fft`, or `null`. If a thread has an open `question` and no `waiting_on` was reported, the value is `"you"`. The question becomes an item until a later thread event clears it with `null` or marks the thread `done`. Its item ID is the ID of the event that first asked it. Repeating the same text does not ask again.

### Items

- **`thread`** comes from the report, or from the run if the report names only a run. The UI reaches the workstream through the thread.
- **`run`** tells the UI which `/data` response holds the diff. It is `reported` if the report names a run, and `observed` for scope warnings. Otherwise it is `inferred`: first the run of a decision listed in `about`, then the latest run in the same thread and worktree that started before the report and changed one of the item's files. If neither exists it is unknown and the UI shows no diff.
- **`about`** links an assessment to the decisions it judges. The UI shows them as one entry. AgentBoard never groups two items just because they mention the same file.
- **Order:** newest event first. An old assessment without a verdict counts as unclear.
- **`needs_you`** is true for conflicts and unclear assessments, scope warnings and questions waiting on you, while their review is `pending`, and for any item whose review is `stale` or `unknown`. Plain agent decisions and reporting gaps are listed but do not need you. This is D1's rule, which D3 also recommends. Critical code follows its own rule below.

### Critical code

Each entry in `targets` has `id`, `worktree`, `path`, `selector`, `status`, `version`, `selected_version`, `review`, `answers`, `needs_you`, `basis`, `sources`, `start`, `end` and `places`. `start` and `end` are the current lines, or `null`. `places` counts the matches when a line block or the name of a function is ambiguous, otherwise it is `null`. `selected_version` is the version recorded when the user selected the code.

Every change to selected code needs you, including code never reviewed (AB-010). `needs_you` is therefore true when `version` differs from the last reviewed version, or from `selected_version` if there is no review. Unchanged code does not need you.

- **Deleted or unreadable code** needs you once. Its `version` starts with `missing` or `unavailable`, so it can be reviewed like any other change, and the next change alerts again.
- **Line ranges** are found again after they move, using the text last accepted in that worktree or else the selected text. If the text matches several places the target is `unavailable` with `places` set, and none of them is followed. A new selection must be unique in its file. Otherwise its copy would be followed without a word once the selected lines are deleted.
- **Functions in C, C++ and CUDA** are found by a scanner without a compiler, so names and lines are approximate. A name that occurs once stands alone. An overload is named with its parameters, such as `blur(float *a, int n)`. If a name later fits several functions, the target is `unavailable` with `places` set. If the structure of the file is not clear, it is `unavailable`. The scanner never guesses.
- **Selecting again** makes a new target that replaces the old one, so reviews of the old text cannot apply to it.
- **Stopping and undo.** Watching a stopped target again without a `path` restores the original selection, its baseline and its reviews. A change made in between still needs you.
- **Worktrees.** Code is selected in the worktree the page serves. A target is listed where it was selected, and in other worktrees when it needs you there. A worktree that never had the file raises no alert. If the worktree where it was selected was removed, the target is followed in `main`.
- **Approval by content.** Accepting a version covers identical text in every worktree. A revision request does not carry over.

The UI merges `items` and `targets` with `needs_you: true` into one list. Targets have no workstream, so they do not affect workstream state.

A target is reviewed like an item, with `target` and `worktree` in place of `item`.

`code_version` on an experiment is what the reporter says it ran, for example a commit ID. AgentBoard cannot verify it. When absent it is unknown, even if the launching run is known.

The response contains no source text or diffs. That keeps it small and limits how far secrets in snapshots can travel.

### What is not stored

- **Secret-like files.** The name decides, see `privacy.py`. A snapshot holds their path, mode and a hash, never their text. The hash starts with `keyed:` and is an HMAC of the plain SHA-256 with a random key kept in the store, because the plain hash of a short secret can be guessed from a response. Trees and `observed` hashes from older versions are converted when read, and IDs or versions derived from them in finished runs are mapped, so comparisons and reviews still fit.
- **`.agentboardignore`** leaves files out of snapshots. The ignore file itself is always in the snapshot, with its text. A run is compared without the files that either side leaves out, so adding or removing a pattern shows nothing as deleted or new. A cited or selected file that is left out is `unknown` or `unavailable`, not missing.
- **`code.left_out[]`** has `worktree` and `files`, the number of existing files left out there. `/data` has the same number for its run as `left_out`, as counted when the run finished, or `null` if the worktree is gone.
- **`note`** on a changed file says why it has no diff: a secret-like name, or source text removed by `agentboard clean`. It is `null` otherwise. `/code` also has `hidden`, the reason why the selected file has no text.
- **`text_removed`** on a run in `/project`, and at the top of `/data`, is when `agentboard clean` removed its source text, or `null`. Hashes stay, so versions and reviews stay valid. If such a run changed tests, its `tested` step is at most `weak`, because weakened tests can no longer be found.

### Existing data mapping

| Existing | Project response |
| --- | --- |
| `runs[].id`, `task`, `started` | `runs[]`, basis `human` for the task, `observed` for times |
| `finished` | `runs[].finished` |
| `events[]` with `agent` | The same events. `role` stays unknown, even if the label is "coordinator" |
| `events[].time` | `received_at`. `occurred_at` is absent |
| `items[]` `scope/…` | `items[]` kind `scope`, observed |
| `items[]` `skill/…` | `items[]` kind `gap`, unknown |
| `items[]` assessment, decision | Same ID, with `requirements: []` |
| `items[].review` | `review`, with freshness as described under Reviews |
| `tokens` | Per-run value in `/data`. `tokens.total` sums all runs and project events |
| `events[].tokens`, `summary` | `phase` is `null`. The old summary is a label, not a known phase |
| skill event `summary` | `skill` name |
| test event `summary` | Summary text. `outcome` is `null` because "1 smoke test passed" is prose |
| `files`, `functions`, `diff` | Remain in `/data`. `kernels` lists the names in `functions` that are CUDA kernels |

The run's task is not converted into a requirement. Someone must propose it and the human must accept it (AB-005).

## Intent, evidence and review

```text
requirement:REQ-01@1  <- cited by <-  assessment event  -> files[] {path, hash}
        ^                                   |
   proposal (base_version 1)                v
        |                             item + version  <- review {item, version, state, note}
   human accepts -> REQ-01@2                (stale when the version differs)
```

- **Acceptance.** A proposal names the `base_version` it amends, or `null` for a new requirement. Accepting it creates the next version. If another version was accepted first, the server answers 409 and the proposal stays open. Old versions are never edited or removed. An agent can only propose. Each open proposal has `id`, `kind`, `text`, `base_version`, `agent`, `at`, `outdated`, `basis` and `sources`.
- **Assessments** cite an exact requirement version. After an amendment the old assessment still points to `@1` and gets `requirement_current: false`. It is not silently re-evaluated.
- **Citations** always show the text of the cited version, followed by "Changed since" and the current text if it was amended. A citation of an unknown requirement, without a version, or of a version that was never accepted says so. It never shows the current text and never counts as an agreement.
- **Item version** is the SHA-256 of canonical JSON containing the item ID, the sorted worktree names, paths and current hashes of its files, and the currently accepted version of each cited requirement. Any change yields a new version. For `scope/…` and `skill/…` items the ID alone decides, because several runs can share them.
- **Target version** is the hash of the selected text, so edits elsewhere in the file do not reopen it.
- **Evidence state** compares the hash at report time with the current one: `unchanged`, `changed`, `missing`, or `unknown` for old events with no captured hash and for files that cannot be read.

### Reviews

`review.freshness` is separate from `review.state`, so an outdated approval stays visible.

| Situation | `freshness` |
| --- | --- |
| No review | `none`, state `pending` |
| Reviewed version equals current version | `current` |
| Versions differ | `stale`. It counts as needing attention |
| Old review of a `scope/…` item | `current`. Its ID already fixes the content |
| Any other review without a version | `unknown`. It counts as needing attention |
| The worktree was removed, or Git cannot see a cited file | `unknown`. It does not reopen a review, because no change was seen |

Reviews store hashes, not the reviewed text. The UI shows "changed since review" with the run's diff (AB-014).

Returning a file to exactly the bytes that were approved makes that approval current again. The prototype already does this for scope items.

`POST /review` requires the `version` the page showed. If it differs from the current version, answer 409 and store nothing. Without a version the answer is 400. Reviews stored earlier without one stay readable.

It also takes `seen`, the ID of the latest answer the page showed, or `null` if there was none. If the latest answer is another one, answer 409, name that answer and store nothing. Leaving `seen` out means the same as `null`. This applies to items, critical code and whole tasks (`task/<run>`).

**`answers`** lists every review of an item, target or whole task, newest first. Each has `id`, `state`, `freshness`, `note`, `at`, `run` and `worktree`. `worktree` is set for critical code only, where a review of the same text in another worktree is listed too. Items in `/data` carry the same `version`, `review` and `answers`.

**One answer for the same change.** A `scope/…` ID is a fingerprint of the change to one file, so one review covers that change in every run that lists it. The same holds for `skill/…`. Both pages show the same answers and say when one was given in another run.

`/data` shows a finished run's frozen files. `/project` compares against the live working tree. The same assessment can therefore be stale in one and settled in the other. A body with `run` is compared with the evidence of that run, so a finished run stays reviewable. The UI labels which one it shows.

## Last visit

- `GET` never moves the marker. Refreshing twice gives the same `changes`.
- The user marks the page as seen. `POST /visit` returns the displayed `as_of` values, so events that arrived after rendering stay new.
- `through_seq` only increases. An older tab cannot move it back.
- A visit stores `through_seq`, `at` and path-to-hash pairs for each covered worktree, with no text. The server keeps the hash maps of recently served trees in memory. If it no longer has the posted digest, it answers 409 and the page refreshes.
- `changes.events` lists agent and AgentBoard events with `seq` above the marker. The user's own actions are left out, and so are `usage` events, which appear under `tokens`. Run finishes are included (AB-016). `changes.files` lists paths whose hash differs from the visited tree. A worktree that cannot be compared, for example because it was removed, gives one entry with `path` and `status` `null` and basis `unknown`.
- First visit: `visit` is `null`, and `changes` has `since: null` with empty lists. The UI says "First visit" instead of calling everything new.
- There is one marker per store. The prototype has no user accounts.

## Skills, tests and tokens

**Skill timing** is `before`, `after` or `unknown`, relative to the first observed change of the cited file in that run (AB-012). A reported edit never decides it.

- `before`: the report was *received* while the file still matched the run baseline, no earlier record shows a change, and the file changed later. The access cannot be later than its report.
- `after`: an earlier record already shows changed content, and the report's `occurred_at` is later than that record. This relies on the agent's clock. A late report alone does not prove late access, and an `occurred_at` after the report's own receipt is a wrong clock and proves nothing. Restoring the file later does not undo the first change.
- `unknown`: everything else, including existing data. A report that names no file has one use with `path: null`.

Only content changes count, not file mode changes.

The exact edit time is not known, only the first record that shows the change. The UI says "loaded after the file had already changed" and does not present the gap as time since the edit.

Timing is always `inferred`, because the skill access itself is still an agent's report. `loads` counts observed accesses and stays unknown until an adapter can see them. It must not be filled from reports.

**Skill log.** `skill_log[]` has one entry per use, newest first. `ready` and `late` list the files first edited after and before the use, `unknown` those without a known order. With basis `observed`, a tool hook saw both the use and the edits of the same session and agent, so the order of those edits is observed. `unseen` lists the files that changed in the run without any edit the hook saw while the run was open, for example through a shell command. When they changed is unknown, so they are never in `ready` or `late`. It is `null` for a reported use, without exactly one open run, or if the worktree is gone. A file with a seen edit may still have been changed earlier in a way the hook could not see, so the UI speaks of the first seen edit. With basis `reported`, the order is the inferred timing above. `run` is filled for an observed use only if exactly one run was open in that worktree. `available_skills` names the skills kept in the repository. Loading a skill never proves that it was followed.

The hook stores the skill name, the session ID and file paths. It never stores prompts, reasoning, commands or file content.

**Findings.** Items of kind `finding` come from fixed rules in `analysis.py`, without a language model. They have `rule`, `label`, `line` and `about_tests`, and never `needs_you`. Rules read Python structure, dependency manifests of several languages and comments that silence a checker. Only what a change added counts, not older code. `assert True` cannot fail, so it does not count as an assertion. A file that does not parse gives no finding. A finding is a reason to look, not a verdict.

**Project rules.** The user can write `.agentboard.toml` in the repository root. It is optional. Git must be able to see it, tracked or not. It holds two kinds of rule:

```toml
[[rules]]
text = "Read the CUDA guide before editing a kernel"
when = "src/**/*.cu"
skill = "cuda-review"    # must be loaded before a matching file is edited

[[rules]]
text = "Change or run the tests with every code change"
when = "src/**"
tests = "tests/**"       # a run that changes `when` must change this too, or measure a test
```

Patterns cover the whole path from the repository root and are case sensitive. `*` and `?` stay inside one name. `**` stands for any number of folders, also none, so `src/**` is everything below `src`. Nothing else is special. At most 50 rules.

`rules.rules[]` holds `text`, `when`, `skill`, `tests` (one of the two is `null`) and `runs`, newest first. A run is listed only if it changed a file matching `when`, or if its changes are unknown. Each entry has `run`, `result`, `detail`, `basis`, `files`, `ref` (an item, a run, or the page `skills` or `tests`) and `sources`. No model is used.

| `result` | Skill rule | Tests rule |
| --- | --- | --- |
| `followed` | Loaded before the first edit of every matching file. Seen by the hook, or inferred from a report | A matching file was added or modified, or a test command was measured on the final files of the run |
| `mismatch` | Loaded only after a matching file was edited | The only matching change deleted a file, or the measured command ran no test |
| `unknown` | Anything else: no hook data, no report, or no known order | Anything else: nothing measured, only claimed, or measured before the last change |

A missing report is never a mismatch (AB-004). If a hook saw several sessions or agents edit a file, each is judged on its own. Which test files a measured command ran is not recorded, and `detail` says so. Loading a skill does not prove that it was followed.

Each mismatch is also an item of kind `finding` with `rule` `project-rule`, one per rule and run, and never `needs_you`. The rules are read from the worktree serving the page, as they are now, also for older runs. `problem` is one sentence if the file is invalid, and then no rule is used. `changed_by` lists the runs during which the file changed, because an agent could weaken a rule. Who changed it is not known.

**Without a run,** changes are compared with the last commit and `since_commit` is `true`. `code.files` lists every changed file once, against the last run that changed it.

**Proof.** `proof[]` has one entry per run, newest first, or one entry without a run for work since the last commit. Its `steps` are `asked`, `chose`, `changed`, `tested` and `you`. The request is `given`. Its `detail` holds the cited requirement versions. Each later step has a `state`:

| State | Meaning |
| --- | --- |
| `proven` | Measured by AgentBoard, or decided by the user. The page says "Measured" or "Decided by you", after `basis` |
| `weak` | Only an agent's claim, or a measurement that is partial or out of date |
| `broken` | Contradicted: a conflict with an accepted requirement, a file outside the scope, a failed test or a requested change |
| `missing` | Nothing is known |

`stops_at` names the first step that is neither `given` nor `proven`, or is `null`. A missing decision report alone does not stop it, because many tasks need none. If several decisions differ, the worst one is shown. A test is `proven` only if it was measured, passed, ran on the final files of the run, left nothing worth a look and is known to reach every changed line that can run. Without coverage, or if a changed code file is not in the coverage report, its reach is unknown and it is `weak`. If no code file changed, coverage is not needed. `detail` says what is known. A test or decision that names no run belongs to the latest run of its thread that had started by then. `acceptance` lets the user accept a task as a whole, or take that back with `pending`. Its `item` is `task/<run>` and its `version` covers the files the run changed, so a later change makes the answer stale. It is `null` while the task has any decision or scope warning, because those are answered one by one. It never changes the other steps: a failed test stays failed. A check means that this step has evidence, not that the code is right.

**Measured tests.** `tests.measured[]` holds results of `agentboard test`, newest first. The outcome is the exit code. `code_current` says whether the files are still the ones tested. `not_in_coverage` is `null` without coverage and for older results. `suite` counts Python tests and assertions, with `null` for files that cannot be read. `changes` lists tests added, changed or removed.

**Usage.** `usage.limits[]` is what each agent last read about its plan. `expired` is `true` after `resets_at`, and the remaining amount is then unknown. Cost is an estimate made by the agent's own tool and is never computed here. `since_visit` sums the token reports received after the last visit. Without a visit or a new report it is unknown.

**Tests reported by agents.** `coverage` stays unknown without a measurement. A pass without `behaviors` is shown as "not linked to a behavior". The board shows what a test checks and never calls it weak.

- `reports[]`: `event`, `summary`, `outcome` (claim), `tests`, `behaviors`, `files` (`worktree`, `path`, `hash` at receipt), `thread`, `run`, `at`, `agent`, `basis`.
- `changed_files[]`, one per run and test file: `run`, `worktree`, `path`, `status`, `assertions_changed` (claim), `after_failure` (claim), `basis`.
- `assertions_changed` compares assertions in the run's baseline and current file, ignoring position and formatting. It is unknown for added, deleted, non-Python or unreadable files. A test written and weakened within the same run cannot be detected.
- `after_failure` is `true` or unknown, never `false`. It needs a reported failure citing the file, then a sighting of the unchanged file at or after that failure, then the change. "Assertions changed after a failure" requires both claims to be `true`, and never implies a motive.

**Tokens.** Values are deltas. Each grouping sums to the total, with a `null` key for unattributed usage. A thread with no usage event has `null`. A reported `0` stays `0`. Totals are a lower bound, since silent agents cannot be counted.

**Age.** Send times and let the UI show ages. `overdue` is inferred only for a `running` experiment past its `expected_end`. A silent experiment is never assumed to have finished.

### Impact

`GET /impact` follows one task from its workstream to the code. The Code page asks for it only when that page is shown. Every link has a basis.

- `run`, `task`, `thread`, `workstreams`, `worktree`, and `basis` for the thread and workstreams: `reported`, or `unknown` without a thread. `compared` is `false` if the worktree of the run is gone. Then nothing is known about its files.
- `files[]`: `path`, `status`, `functions`, `kernels`, `basis` (`observed`) and `functions_basis`: `observed` for Python, `inferred` for C, C++ and CUDA, `unknown` if `functions` is `null`.
- `tests[]`, newest first: `event`, `outcome`, `summary`, `command`, `basis`, `current` (whether the files are still the ones tested), `missed` and `files`. `missed` counts, per changed file, the lines that a coverage report says were not reached. It is `null` without a report. A changed file that is not in `missed` may not have been measured, so this never says that a file was covered.
- `decisions[]`, newest first: `item`, `kind`, `summary`, `basis` and `files`, the changed files that the report names.
- `watched[]`: watched code in the changed files, with `target`, `path`, `selector`, `basis` and `changed`, which compares it with the start of the run. `null` means unknown.
- `affected[]`: other files with `path`, `changed`, `basis` (always `inferred`) and `links[]`. A link has `how`, `of`, `names` and `places`. `how` is `imports` for a Python import, `includes` for an `#include`, and `mentions` for a C, C++ or CUDA file that uses the name of a changed function outside comments and strings. `of` is the changed file and `names` are the changed functions that the file mentions. `places` counts the files in the repository the statement could mean, because import paths and include folders are unknown. Only direct links are listed.
- `unknown`: `unread` counts files that could not be read or parsed, `shared` lists function names that several files define, so mentions of them are not listed, and `other` counts changed files in other languages or formats. It is `null` if nothing was compared.

A file in `affected` can be unaffected. A file that is missing from it can still be affected, for example through a dynamic import.

## Example

A researcher last visited at 18:00, before a 12-hour GPU run. Hashes are shortened. Records 1–7 precede the visit.

### Input records

```json
[
 {"seq":1,"id":"e01","received_at":"2026-12-30T17:00:00Z","worktree":"main","observed":{},"body":{"v":2,"type":"workstream","source":"reported","agent":"lead","workstream":"benchmarking","title":"Benchmarking"}},
 {"seq":2,"id":"e02","received_at":"2026-12-30T17:01:00Z","worktree":"main","observed":{},"body":{"v":2,"type":"workstream","source":"reported","agent":"lead","workstream":"training","title":"Training"}},
 {"seq":3,"id":"e03","received_at":"2026-12-30T17:02:00Z","worktree":"main","observed":{},"body":{"v":2,"type":"requirement_proposal","source":"reported","agent":"lead","requirement":"REQ-01","kind":"constraint","text":"Keep SGD","base_version":null}},
 {"seq":4,"id":"e04","received_at":"2026-12-30T17:05:00Z","worktree":"main","observed":{},"body":{"v":2,"type":"requirement_decision","source":"human","proposal":"e03","state":"accepted"}},
 {"seq":5,"id":"e05","received_at":"2026-12-30T17:10:00Z","worktree":"main","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"lead","milestone":"bench-baseline","workstream":"benchmarking","title":"CPU baseline measured","state":"done"}},
 {"seq":6,"id":"e06","received_at":"2026-12-30T17:11:00Z","worktree":"main","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"lead","milestone":"bench-gpu","workstream":"benchmarking","title":"GPU latency measured","state":"planned"}},
 {"seq":7,"id":"e07","received_at":"2026-12-30T17:30:00Z","worktree":"main","observed":{},"body":{"v":2,"type":"thread","source":"reported","agent":"worker-a","thread":"cuda-fft","title":"Write the FFT kernel","state":"active","workstreams":["benchmarking","training"]}},
 {"seq":8,"id":"e08","received_at":"2026-12-30T19:00:00Z","worktree":"main","observed":{},"body":{"v":2,"type":"thread","source":"reported","agent":"worker-b","thread":"stabilize","title":"Stabilize training","state":"active","workstreams":["training"]}},
 {"seq":9,"id":"e09","received_at":"2026-12-30T19:40:00Z","worktree":"main","observed":{"train.py":"t1"},"body":{"v":2,"type":"decision","source":"reported","agent":"worker-b","run":"a1b2c3d4e5f6","thread":"stabilize","files":["train.py"],"summary":"Switched to AdamW to stabilize updates"}},
 {"seq":10,"id":"e10","received_at":"2026-12-30T19:45:00Z","worktree":"main","observed":{},"body":{"v":2,"type":"usage","source":"reported","agent":"worker-b","run":"a1b2c3d4e5f6","thread":"stabilize","phase":"implementation","tokens":8160,"summary":"Optimizer change"}},
 {"seq":11,"id":"e11","received_at":"2026-12-30T20:00:00Z","worktree":"main","observed":{},"body":{"v":2,"type":"experiment","source":"reported","agent":"worker-b","experiment":"gpu-12h","title":"12-hour training run","state":"running","launched_from":"run:a1b2c3d4e5f6","thread":"stabilize","started_at":"2026-12-30T20:00:00Z","expected_end":"2026-12-31T08:30:00Z"}},
 {"seq":12,"id":"e12","received_at":"2026-12-30T20:05:00Z","worktree":"main","observed":{},"body":{"v":1,"type":"finish","source":"observed","run":"a1b2c3d4e5f6"}},
 {"seq":13,"id":"e13","received_at":"2026-12-30T21:30:00Z","worktree":"fft","observed":{"kernels/fft.cu":"k1"},"body":{"v":2,"type":"progress","source":"reported","agent":"worker-a","run":"0f1e2d3c4b5a","thread":"cuda-fft","files":["kernels/fft.cu"],"summary":"First kernel draft"}},
 {"seq":14,"id":"e14","received_at":"2026-12-30T22:11:00Z","worktree":"fft","observed":{"kernels/fft.cu":"k1"},"body":{"v":2,"type":"skill","source":"reported","agent":"worker-a","run":"0f1e2d3c4b5a","thread":"cuda-fft","skill":"cuda-review","files":["kernels/fft.cu"],"occurred_at":"2026-12-30T22:10:00Z"}},
 {"seq":15,"id":"e15","received_at":"2026-12-30T22:30:00Z","worktree":"main","observed":{},"body":{"v":2,"type":"milestone","source":"reported","agent":"worker-a","milestone":"bench-gpu","state":"blocked","blocked_by":[{"ref":"thread:cuda-fft","reason":"Kernel is wrong for odd sizes"}]}},
 {"seq":16,"id":"e16","received_at":"2026-12-31T08:05:00Z","worktree":"main","observed":{},"body":{"v":2,"type":"experiment","source":"reported","agent":"watcher","experiment":"gpu-12h","state":"succeeded","ended_at":"2026-12-31T08:00:00Z","result":"Loss 0.31"}},
 {"seq":17,"id":"e17","received_at":"2026-12-31T08:10:00Z","worktree":"main","observed":{"train.py":"t1"},"body":{"v":2,"type":"assessment","source":"reported","agent":"lead","role":"coordinator","thread":"stabilize","files":["train.py"],"requirements":["requirement:REQ-01@1"],"about":["event:e09"],"verdict":"conflict","summary":"AdamW conflicts with keeping SGD"}},
 {"seq":18,"id":"e18","received_at":"2026-12-31T08:12:00Z","worktree":"main","observed":{},"body":{"v":2,"type":"briefing","source":"reported","agent":"lead","role":"coordinator","summary":"Benchmarking waits on the FFT kernel. Check the optimizer change."}},
 {"seq":19,"id":"e19","received_at":"2026-12-31T08:20:00Z","worktree":"main","observed":{},"body":{"v":2,"type":"thread","source":"reported","agent":"worker-a","thread":"cuda-fft","state":"waiting","waiting_on":"you","question":"Fix odd sizes first, or benchmark even sizes only?"}}
]
```

### Project response

```json
{
 "v":1,
 "project":{"name":"training-lab"},
 "generated_at":"2026-12-31T09:00:00Z",
 "as_of":{"seq":19,"tree":"tree-b"},
 "visit":{"at":"2026-12-30T18:00:00Z","through_seq":7,"tree":"tree-a"},
 "coordinator":{"agent":"lead","summary":"Benchmarking waits on the FFT kernel. Check the optimizer change.","at":"2026-12-31T08:12:00Z","basis":"reported","sources":["event:e18"]},
 "workstreams":[
  {"id":"benchmarking","title":"Benchmarking","milestones":["bench-baseline","bench-gpu"],"threads":["cuda-fft"],"done":1,"total":2,"state":{"value":"blocked","basis":"inferred","sources":["event:e15"]},"next_milestone":"bench-gpu","basis":"reported","sources":["event:e01"]},
  {"id":"training","title":"Training","milestones":[],"threads":["cuda-fft","stabilize"],"done":0,"total":0,"state":{"value":"waiting_on_you","basis":"inferred","sources":["event:e19"]},"next_milestone":null,"basis":"reported","sources":["event:e02"]}
 ],
 "milestones":[
  {"id":"bench-baseline","workstream":"benchmarking","title":"CPU baseline measured","state":"done","blocked_by":[],"updated_at":"2026-12-30T17:10:00Z","out_of_order":false,"basis":"reported","sources":["event:e05"]},
  {"id":"bench-gpu","workstream":"benchmarking","title":"GPU latency measured","state":"blocked","blocked_by":[{"ref":"thread:cuda-fft","reason":"Kernel is wrong for odd sizes"}],"updated_at":"2026-12-30T22:30:00Z","out_of_order":false,"basis":"reported","sources":["event:e06","event:e15"]}
 ],
 "threads":[
  {"id":"cuda-fft","title":"Write the FFT kernel","state":"waiting","workstreams":["benchmarking","training"],"contributors":["worker-a"],"next_action":null,"question":"Fix odd sizes first, or benchmark even sizes only?","waiting_on":"you","last_update":{"event":"event:e19","at":"2026-12-31T08:20:00Z","agent":"worker-a"},"tokens":{"value":null,"basis":"unknown","sources":[]},"out_of_order":false,"basis":"reported","sources":["event:e07","event:e19"]},
  {"id":"stabilize","title":"Stabilize training","state":"active","workstreams":["training"],"contributors":["lead","watcher","worker-b"],"next_action":null,"question":null,"waiting_on":null,"last_update":{"event":"event:e17","at":"2026-12-31T08:10:00Z","agent":"lead"},"tokens":{"value":8160,"basis":"reported","sources":["event:e10"]},"out_of_order":false,"basis":"reported","sources":["event:e08"]}
 ],
 "experiments":[
  {"id":"gpu-12h","title":"12-hour training run","state":"succeeded","thread":"stabilize","launched_from":"run:a1b2c3d4e5f6","started_at":"2026-12-30T20:00:00Z","ended_at":"2026-12-31T08:00:00Z","expected_end":"2026-12-31T08:30:00Z","result":"Loss 0.31","code_version":{"value":null,"basis":"unknown","sources":[]},"updated_at":"2026-12-31T08:05:00Z","overdue":false,"out_of_order":false,"basis":"reported","sources":["event:e11","event:e16"]}
 ],
 "runs":[
  {"id":"0f1e2d3c4b5a","task":"Write the FFT kernel","started":"2026-12-30T21:00:00Z","finished":null,"thread":"cuda-fft","worktree":"fft","text_removed":null},
  {"id":"a1b2c3d4e5f6","task":"Fix training instability while keeping SGD","started":"2026-12-30T19:30:00Z","finished":"2026-12-30T20:05:00Z","thread":"stabilize","worktree":"main","text_removed":null}
 ],
 "requirements":[
  {"id":"REQ-01","kind":"constraint","accepted":{"version":1,"text":"Keep SGD","at":"2026-12-30T17:05:00Z","basis":"human","sources":["event:e03","event:e04"]},"history":[{"version":1,"text":"Keep SGD","sources":["event:e03","event:e04"]}],"proposals":[]}
 ],
 "next_requirement":"REQ-02",
 "rules":{"file":".agentboard.toml","worktree":"main","problem":null,"changed_by":[],"rules":[]},
 "proof":[
  {"run":"0f1e2d3c4b5a","thread":"cuda-fft","worktree":"fft","finished":null,"stops_at":"tested","acceptance":{"item":"task/0f1e2d3c4b5a","version":"task-0f1e-k1","review":{"state":"pending","freshness":"none","note":null},"answers":[]},"steps":[
   {"key":"asked","state":"given","summary":"Write the FFT kernel","detail":null,"basis":"reported","ref":"run:0f1e2d3c4b5a","sources":[]},
   {"key":"chose","state":"missing","summary":"No decision reported","detail":null,"basis":"unknown","ref":null,"sources":[]},
   {"key":"changed","state":"proven","summary":"fft.cu","detail":"+40 −0","basis":"observed","ref":"run:0f1e2d3c4b5a","sources":[]},
   {"key":"tested","state":"missing","summary":"No test reported","detail":null,"basis":"unknown","ref":null,"sources":[]},
   {"key":"you","state":"missing","summary":"Not reviewed","detail":"No decision to review","basis":"unknown","ref":null,"sources":[]}
  ]},
  {"run":"a1b2c3d4e5f6","thread":"stabilize","worktree":"main","finished":"2026-12-30T20:05:00Z","stops_at":"chose","acceptance":null,"steps":[
   {"key":"asked","state":"given","summary":"Fix training instability while keeping SGD","detail":"You agreed: Keep SGD (REQ-01@1)","basis":"reported","ref":"run:a1b2c3d4e5f6","sources":[]},
   {"key":"chose","state":"broken","summary":"Switched to AdamW to stabilize updates","detail":"Conflicts with what you agreed","basis":"reported","ref":"item:e17","sources":["event:e09","event:e17"]},
   {"key":"changed","state":"proven","summary":"train.py","detail":"+1 −1","basis":"observed","ref":"run:a1b2c3d4e5f6","sources":[]},
   {"key":"tested","state":"missing","summary":"No test reported","detail":null,"basis":"unknown","ref":null,"sources":[]},
   {"key":"you","state":"missing","summary":"Not reviewed","detail":"1 thing to review","basis":"unknown","ref":"item:e17","sources":[]}
  ]}
 ],
 "items":[
  {"id":"e19","kind":"question","summary":"Fix odd sizes first, or benchmark even sizes only?","thread":"cuda-fft","run":{"value":null,"basis":"unknown","sources":[]},"about":[],"needs_you":true,"verdict":null,"requirements":[],"requirement_current":null,"files":[],"version":"item-e19","review":{"state":"pending","freshness":"none","note":null},"answers":[],"basis":"reported","sources":["event:e19"]},
  {"id":"e17","kind":"assessment","thread":"stabilize","run":{"value":"a1b2c3d4e5f6","basis":"inferred","sources":["event:e09"]},"about":["event:e09"],"needs_you":true,"summary":"AdamW conflicts with keeping SGD","verdict":"conflict","requirements":["requirement:REQ-01@1"],"requirement_current":true,"files":[{"path":"train.py","worktree":"main","hash":"t1","evidence":"unchanged"}],"version":"item-e17-t1-r1","review":{"state":"pending","freshness":"none","note":null},"answers":[],"basis":"reported","sources":["event:e17"]},
  {"id":"e09","kind":"decision","thread":"stabilize","run":{"value":"a1b2c3d4e5f6","basis":"reported","sources":["event:e09"]},"about":[],"needs_you":false,"summary":"Switched to AdamW to stabilize updates","verdict":null,"requirements":[],"requirement_current":null,"files":[{"path":"train.py","worktree":"main","hash":"t1","evidence":"unchanged"}],"version":"item-e09-t1","review":{"state":"pending","freshness":"none","note":null},"answers":[],"basis":"reported","sources":["event:e09"]}
 ],
 "changes":{
  "since":"2026-12-30T18:00:00Z",
  "events":["event:e08","event:e09","event:e11","event:e12","event:e13","event:e14","event:e15","event:e16","event:e17","event:e18","event:e19"],
  "files":[{"worktree":"fft","path":"kernels/fft.cu","status":"added","basis":"observed"},{"worktree":"main","path":"train.py","status":"modified","basis":"observed"}]
 },
 "targets":[],
 "skills":[
  {"skill":"cuda-review","reports":1,"loads":{"value":null,"basis":"unknown","sources":[]},"uses":[{"thread":"cuda-fft","path":"kernels/fft.cu","timing":{"value":"after","basis":"inferred","sources":["event:e13","event:e14"]}}],"basis":"reported","sources":["event:e14"]}
 ],
 "skill_log":[
  {"event":"event:e14","skill":"cuda-review","agent":"worker-a","at":"2026-12-30T22:10:00Z","basis":"reported","run":"0f1e2d3c4b5a","thread":"cuda-fft","ready":[],"late":["kernels/fft.cu"],"unknown":[],"edits":[],"unseen":null}
 ],
 "available_skills":[],
 "tests":{"reports":[],"changed_files":[],"coverage":{"value":null,"basis":"unknown","sources":[]},"measured":[],"suite":{"worktree":"main","files":[]},"changes":[]},
 "code":{"files":[
  {"path":"kernels/fft.cu","status":"added","added":40,"removed":0,"functions":["fft"],"kernels":["fft"],"tags":[],"note":null,"worktree":"fft","run":"0f1e2d3c4b5a"},
  {"path":"train.py","status":"modified","added":1,"removed":1,"functions":["train"],"kernels":[],"tags":[],"note":null,"worktree":"main","run":"a1b2c3d4e5f6"}
 ],"since_commit":false,"left_out":[]},
 "tokens":{
  "total":{"value":8160,"basis":"reported","sources":["event:e10"]},
  "by_agent":[{"key":"worker-b","value":8160}],
  "by_thread":[{"key":"stabilize","value":8160}],
  "by_phase":[{"key":"implementation","value":8160}]
 },
 "usage":{
  "cost_usd":{"value":null,"basis":"unknown","sources":[]},"kinds":[],"by_model":[{"key":null,"value":8160}],
  "reports":[{"at":"2026-12-30T19:45:00Z","agent":"worker-b","model":null,"thread":"stabilize","phase":"implementation","tokens":8160}],
  "sessions":[],"limits":[],"since_visit":{"value":8160,"basis":"reported","sources":["event:e10"]}
 },
 "events":{
  "e01":{"seq":1,"type":"workstream","basis":"reported","at":"2026-12-30T17:00:00Z","received_at":"2026-12-30T17:00:00Z","agent":"lead","role":null,"run":null,"thread":null,"subject":"workstream:benchmarking","state":null,"summary":null,"tokens":null,"phase":null,"reason":null,"alternatives":[]},
  "e02":{"seq":2,"type":"workstream","basis":"reported","at":"2026-12-30T17:01:00Z","received_at":"2026-12-30T17:01:00Z","agent":"lead","role":null,"run":null,"thread":null,"subject":"workstream:training","state":null,"summary":null,"tokens":null,"phase":null,"reason":null,"alternatives":[]},
  "e03":{"seq":3,"type":"requirement_proposal","basis":"reported","at":"2026-12-30T17:02:00Z","received_at":"2026-12-30T17:02:00Z","agent":"lead","role":null,"run":null,"thread":null,"subject":null,"state":null,"summary":"Keep SGD","tokens":null,"phase":null,"reason":null,"alternatives":[]},
  "e04":{"seq":4,"type":"requirement_decision","basis":"human","at":"2026-12-30T17:05:00Z","received_at":"2026-12-30T17:05:00Z","agent":null,"role":null,"run":null,"thread":null,"subject":"event:e03","state":"accepted","summary":null,"tokens":null,"phase":null,"reason":null,"alternatives":[]},
  "e05":{"seq":5,"type":"milestone","basis":"reported","at":"2026-12-30T17:10:00Z","received_at":"2026-12-30T17:10:00Z","agent":"lead","role":null,"run":null,"thread":null,"subject":"milestone:bench-baseline","state":"done","summary":null,"tokens":null,"phase":null,"reason":null,"alternatives":[]},
  "e06":{"seq":6,"type":"milestone","basis":"reported","at":"2026-12-30T17:11:00Z","received_at":"2026-12-30T17:11:00Z","agent":"lead","role":null,"run":null,"thread":null,"subject":"milestone:bench-gpu","state":"planned","summary":null,"tokens":null,"phase":null,"reason":null,"alternatives":[]},
  "e07":{"seq":7,"type":"thread","basis":"reported","at":"2026-12-30T17:30:00Z","received_at":"2026-12-30T17:30:00Z","agent":"worker-a","role":null,"run":null,"thread":"cuda-fft","subject":"thread:cuda-fft","state":"active","summary":null,"tokens":null,"phase":null,"reason":null,"alternatives":[]},
  "e08":{"seq":8,"type":"thread","basis":"reported","at":"2026-12-30T19:00:00Z","received_at":"2026-12-30T19:00:00Z","agent":"worker-b","role":null,"run":null,"thread":"stabilize","subject":"thread:stabilize","state":"active","summary":null,"tokens":null,"phase":null,"reason":null,"alternatives":[]},
  "e09":{"seq":9,"type":"decision","basis":"reported","at":"2026-12-30T19:40:00Z","received_at":"2026-12-30T19:40:00Z","agent":"worker-b","role":null,"run":"a1b2c3d4e5f6","thread":"stabilize","subject":null,"state":null,"summary":"Switched to AdamW to stabilize updates","tokens":null,"phase":null,"reason":null,"alternatives":[]},
  "e10":{"seq":10,"type":"usage","basis":"reported","at":"2026-12-30T19:45:00Z","received_at":"2026-12-30T19:45:00Z","agent":"worker-b","role":null,"run":"a1b2c3d4e5f6","thread":"stabilize","subject":null,"state":null,"summary":"Optimizer change","tokens":8160,"phase":"implementation","reason":null,"alternatives":[]},
  "e11":{"seq":11,"type":"experiment","basis":"reported","at":"2026-12-30T20:00:00Z","received_at":"2026-12-30T20:00:00Z","agent":"worker-b","role":null,"run":null,"thread":"stabilize","subject":"experiment:gpu-12h","state":"running","summary":null,"tokens":null,"phase":null,"reason":null,"alternatives":[]},
  "e12":{"seq":12,"type":"finish","basis":"observed","at":"2026-12-30T20:05:00Z","received_at":"2026-12-30T20:05:00Z","agent":null,"role":null,"run":"a1b2c3d4e5f6","thread":"stabilize","subject":"run:a1b2c3d4e5f6","state":null,"summary":null,"tokens":null,"phase":null,"reason":null,"alternatives":[]},
  "e13":{"seq":13,"type":"progress","basis":"reported","at":"2026-12-30T21:30:00Z","received_at":"2026-12-30T21:30:00Z","agent":"worker-a","role":null,"run":"0f1e2d3c4b5a","thread":"cuda-fft","subject":null,"state":null,"summary":"First kernel draft","tokens":null,"phase":null,"reason":null,"alternatives":[]},
  "e14":{"seq":14,"type":"skill","basis":"reported","at":"2026-12-30T22:10:00Z","received_at":"2026-12-30T22:11:00Z","agent":"worker-a","role":null,"run":"0f1e2d3c4b5a","thread":"cuda-fft","subject":null,"state":null,"summary":"cuda-review","tokens":null,"phase":null,"reason":null,"alternatives":[]},
  "e15":{"seq":15,"type":"milestone","basis":"reported","at":"2026-12-30T22:30:00Z","received_at":"2026-12-30T22:30:00Z","agent":"worker-a","role":null,"run":null,"thread":null,"subject":"milestone:bench-gpu","state":"blocked","summary":null,"tokens":null,"phase":null,"reason":null,"alternatives":[]},
  "e16":{"seq":16,"type":"experiment","basis":"reported","at":"2026-12-31T08:05:00Z","received_at":"2026-12-31T08:05:00Z","agent":"watcher","role":null,"run":null,"thread":"stabilize","subject":"experiment:gpu-12h","state":"succeeded","summary":"Loss 0.31","tokens":null,"phase":null,"reason":null,"alternatives":[]},
  "e17":{"seq":17,"type":"assessment","basis":"reported","at":"2026-12-31T08:10:00Z","received_at":"2026-12-31T08:10:00Z","agent":"lead","role":"coordinator","run":null,"thread":"stabilize","subject":null,"state":null,"summary":"AdamW conflicts with keeping SGD","tokens":null,"phase":null,"reason":null,"alternatives":[]},
  "e18":{"seq":18,"type":"briefing","basis":"reported","at":"2026-12-31T08:12:00Z","received_at":"2026-12-31T08:12:00Z","agent":"lead","role":"coordinator","run":null,"thread":null,"subject":null,"state":null,"summary":"Benchmarking waits on the FFT kernel. Check the optimizer change.","tokens":null,"phase":null,"reason":null,"alternatives":[]},
  "e19":{"seq":19,"type":"thread","basis":"reported","at":"2026-12-31T08:20:00Z","received_at":"2026-12-31T08:20:00Z","agent":"worker-a","role":null,"run":null,"thread":"cuda-fft","subject":"thread:cuda-fft","state":"waiting","summary":"Fix odd sizes first, or benchmark even sizes only?","tokens":null,"phase":null,"reason":null,"alternatives":[]}
 }
}
```

### Traces

| Question | Input | Output |
| --- | --- | --- |
| Why is benchmarking blocked? | `e15` patches `bench-gpu` | `milestones[bench-gpu].blocked_by` leads to `thread:cuda-fft`. The workstream shows 1 of 2 done. The basis is a report from `worker-a` |
| Did the work keep SGD? | `e03` and `e04` create REQ-01@1. `e09` reports the switch. `e17` reports the conflict | `items[e17]` cites REQ-01@1 and `train.py` at `t1`, review pending. `about` groups it with `e09`, and `run` points to the diff in `/data?a1b2c3d4e5f6`. If `train.py` becomes `t2`, evidence becomes `changed` and an earlier review `stale` |
| Was the CUDA skill read first? | `e13` observes the kernel at `k1`, absent from the run baseline. `e14` claims access at 22:10 | `skills[0].uses[0].timing` is `after`, inferred. `loads` stays unknown |
| How many tokens did the kernel use? | No usage event for `cuda-fft` | `threads[cuda-fft].tokens.value` is `null`, unknown. The project total of 8160 excludes it |
| What if `e10` is delivered twice? | Same ID, same body | No new record. The total stays 8160 |

## Linked worktrees

All linked worktrees of a repository are one project with one store. Separate clones remain separate projects.

- **Location.** The store is `agentboard.sqlite` in `git rev-parse --git-common-dir`. For the main worktree this is the current location.
- **Name.** The main worktree is `main`. A linked one uses its directory name under `.git/worktrees/`, prefixed `linked/` if that name is itself `main`. The name survives `git worktree move`. Filesystem paths stay out of the response.
- **Default.** Records and runs without a worktree, including existing rows in the shared location, belong to `main`.
- **Runs** belong to the worktree where they started. Comparing or finishing a run always uses that worktree, wherever the command or server was started.
- **Reported files** belong to the run's worktree if the report names a run, otherwise to the worktree the CLI ran in. A coordinator working elsewhere should name the run or use `-C`.
- **The same path in two worktrees** is two pieces of evidence. Item versions include the worktree name. Target reviews approve content, so identical text in another worktree is covered and different text is not.
- **Tree digest and `changes.files`** cover the main worktree, the one serving the page, and any other named in a record or in the last visit. A worktree first seen after the visit has no earlier tree to compare, so it is compared with the start snapshot of its first run.
- **Removed worktrees** keep their history. Finished runs still show frozen evidence. Unfinished runs and live comparisons become `unknown`, not "deleted".
- **Default run.** `show` and `/data` without a run ID pick the latest run of the current worktree, as they do today.

### Copying existing history

The user agreed on 2026-12-31 to copy in history already saved in linked worktrees. The details below are proposed for B1.

- When the shared store opens, look for `worktrees/*/agentboard.sqlite` in the shared Git directory. Nobody has to open each worktree first.
- Copy runs, events and reviews with their original IDs and times. Set `worktree` to the directory name. Assign new `seq` values in the old order.
- Copy each database in one transaction. Leave the old file unchanged.
- Copying again adds nothing. A row with the same ID and content is skipped.
- If an ID exists with different content, copy nothing from that database, name it in a visible warning, and keep the rest of the project usable.
- Copied events are marked as imported and do not count as changes since the last visit.
- History from worktrees that were already removed is gone and cannot be recovered this way.

## Existing databases and solo projects

- An existing database in the main worktree needs no user action. Those in linked worktrees are [copied in](#copying-existing-history). Its events appear in `/project` with the mapping above. Its runs have `thread: null`.
- Do not invent a workstream or thread for old runs. `workstreams`, `milestones`, `threads`, `experiments` and `requirements` are empty, and `coordinator` is `null`. The UI hides these sections.
- With no runs or events, return the same shape with empty lists and `null` totals. Without a run there is no baseline, so changed files are unknown until the first visit is saved.
- Existing `start`, `report`, `finish` and `show` commands and `/data` keep their behavior.

B1 decides the storage details, within two limits. `seq` must be stored explicitly, because SQLite does not guarantee that the implicit row IDs used by the current `events` table survive `VACUUM`. Old rows must get `seq` in their current order.

## Interfaces

Names are proposals. Backend functions other than B1 are pure: records and snapshots in, response fields out. They can be built and tested from the example without a database.

| Task | Provides | Consumes |
| --- | --- | --- |
| B1 | `append(body, key) -> record`, `records() -> list`, `fold(records) -> state`, `save_visit`, `last_visit`, and review freshness from `(item, version, reviews)`. `append` captures `observed` using the existing `snapshot` | event bodies, snapshots |
| B2 | `coordinator`, `workstreams`, `changes`, `events`, thread `last_update`, `overdue` | state, records, visit, tree hashes, `now`, and the finished `items` for workstream `state` |
| B3 | `requirements`, assessment, decision and question `items` with versions and evidence state. Validates acceptance against `base_version` | records, current hashes, B1 freshness |
| B4 | `targets`, scope `items`, `code(target)` with text, range, diff and status `ok`, `moved`, `missing` or `unavailable` | watch events, baseline and current snapshots |
| B5 | `skills`, `tokens`, thread `tokens` | records, run baselines |
| B6 | `tests` | records, baseline and current snapshots |
| I2 | Routes below, one snapshot per covered worktree and request, shared by all modules | all of the above |
| U1 | Fetches `/project` once and passes it to each panel as `render(root, project, actions)`. `actions` offers `open(ref)`, `review`, `markSeen` and `decide`, and reloads after a 409 | `/project` |

| Route | Body or query | Notes |
| --- | --- | --- |
| `GET /project` | none | Never changes stored state |
| `GET /data?<run>` | existing | Items also have `version`, `review` as in `/project` and `answers` |
| `GET /diff?worktree=<name>&path=<path>` | a changed file in a known worktree | Compared with the last commit |
| `GET /code?target=<id>&worktree=<name>` | saved targets and known worktrees only | Cannot be used to read arbitrary paths |
| `GET /impact?run=<id>` | a run, or nothing for the work since the last commit | What one task touched and what may be affected, see [Impact](#impact). Separate because it reads the import and include statements of the repository. Never changes stored state |
| `GET /files` | none | Paths of the text files Git can see in the served worktree |
| `GET /file?path=<path>` | one of those paths | `worktree`, `path`, `lines`, `functions` (`name`, `start`, `end`, `kind`, `hash`) and `repeated`. `functions` is `null` unless the file is Python that parses, or C, C++ or CUDA whose structure is clear. `kind` is `function`, `kernel`, or `block` for a macro with a body, such as `TEST(Suite, Name)`. `repeated` names definitions that occur twice with the same parameters, for example in two branches of a condition. Refuses ignored files, links, binaries, files over the snapshot limit and paths outside the worktree |
| `POST /review` | `item`, including `task/<run>`, or `target` and `worktree`, then `state`, `note`, `version`, `seen`. `run` with an `item` compares with that run, as the Runs page does | 409 if the evidence changed or another answer was saved |
| `POST /visit` | `seq`, `tree` | 409 if the tree is no longer known |
| `POST /intent` | `proposal`, `state` to decide, or `requirement`, `kind`, `text`, `base_version` to propose, with `new: true` for a new ID. Proposing never accepts | 409 if `base_version` is outdated, or if a `new` ID was ever proposed. 400 if the text is blank or longer than 1,600 characters |
| `POST /watch` | `target`, `path`, `selector`, and optionally `replaces`, a watched target this one takes the place of. `target` and `active: false` stop watching. `target` alone undoes that | Path must be inside the worktree. 409 if the code no longer matches the `hash` in the selector |

A `selector` is `{"kind":"file"}`, `{"kind":"function","name":"Trainer.step"}` or `{"kind":"lines","start":10,"end":42,"hash":"…"}`. A function or file selector may carry a `hash` too when it is posted, naming the code the user saw. It is not stored. The line hash lets B4 find moved text or report it missing.

All POST routes keep the loopback, Host, Origin and token checks. All strings from reports and repositories are untrusted text for the UI to escape.

## Questions for G1

| ID | Question | Answer |
| --- | --- | --- |
| Q1 | Should linked worktrees share one project? | **Settled by AB-011: yes.** See [Linked worktrees](#linked-worktrees) |
| Q2 | Who defines milestones? | **Settled by AB-009:** an agent's report is enough, labelled "reported". Still open: an agent can also add milestones and so change the total |
| Q3 | Mark as seen by button or automatically? | **Settled by AB-017:** button |
| Q4 | Can a requirement be accepted from the CLI? | **Settled by AB-013:** not in the first release. An agent with a terminal could accept its own proposal |
| Q5 | If B5 and B6 are deferred, what happens to their fields? | **Settled by AB-018:** keep `skills`, `tests` and `tokens` in the shape. Existing reports fill what they can, and timing and coverage stay unknown |
| Q6 | How do cluster jobs report? | **Settled by AB-019:** someone runs the CLI where the store is, as `watcher` does in the example. Remote delivery is outside this contract |

## Not included

Storage schema and migration steps, provider adapters, remote ingestion, user accounts, and inferring requirement violations from code.
