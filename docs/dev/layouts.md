# D1 · First-screen layouts

**Layout A chosen by the user on 2026-12-31**, recorded as [AB-008](decisions.md). Layout B is kept for comparison. AB-009 and AB-010 settle milestone reports and critical code. Other details remain proposals for G1.

**The choice.** Both layouts show the same facts. They differ in what gets the space.

- **Layout A, Progress board:** workstreams fill the top of the screen. Problems appear on the workstream they affect.
- **Layout B, Decision desk:** workstreams shrink to a strip. Open decisions fill the screen with their evidence already expanded.

**Recommendation: A**, with B's side-by-side evidence used as the page A opens when you click a decision. Reasons and trade-offs are [below](#recommendation).

## The story in both layouts

All names, times and numbers are **illustrative**. D3 owns the final fixture values.

A researcher left the `training-lab` project on Dec 30 at 18:10 and returns on Dec 31 at 08:40. They must choose what to work on: benchmarking, data generation, training or the CUDA kernel.

| Time | Event | Evidence |
| --- | --- | --- |
| 18:10 | Researcher's last visit | You |
| 18:20 | `stabilize-training` reports switching SGD to AdamW in `train.py` | Reported, diff observed |
| 18:45 | `exp-07` starts on the GPU | Reported |
| 19:02 | The session that launched `exp-07` ends | Reported |
| 20:12 | `attention-kernel` reports its first kernel edit | Reported |
| 21:05 | `attention-kernel` reports loading the `cuda-kernels` skill, after the changed kernel was first seen | Reported |
| 21:40 | `attention-kernel` reports a batch-64 mismatch, asks a question and stops | Reported |
| 23:30 | `shard-gen` reports the shard validation milestone complete | Reported |
| 06:45 | `exp-07` finishes after 12h 00m | Reported |
| 07:05 | Coordinator reports that AdamW conflicts with REQ-01 "Keep SGD" | Reported |

These are the nine headlines. The full list has 15 records, because it includes supporting reports and run finishes (AB-016). Two need the researcher: the AdamW conflict and the kernel question.

**Evidence labels**, used on every claim: `[obs]` AgentBoard saw it · `[rep]` an agent said it · `[inf]` AgentBoard derived it · `[you]` a human judgment · `unknown` no evidence. The real UI should use words, never color alone.

## Layout A · Progress board

```text
┌────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ AgentBoard   training-lab                    Last visit Dec 30 18:10    [Refresh] [Mark caught up] │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ (1) WORKSTREAMS                                                         confirmed Dec 31 07:05     │
│                                                                                                    │
│  Workstream        Milestones   State               Next milestone / why             Updated       │
│  Benchmarking      1 of 3       BLOCKED [rep]       Compare throughput               21:40         │
│                                                     waits on: CUDA kernel >                        │
│  CUDA kernel       1 of 3       WAITING ON YOU      Match CPU reference              21:40         │
│                                 [rep]               batch 64 fails > unblocks 1                    │
│  Training          2 of 4       DECISION NEEDED     12 h stable run                  07:05         │
│                                 [rep]               optimizer differs from REQ-01 >                │
│  Data generation   3 of 4       Active [rep]        Publish manifest                 23:30         │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ (2) NEEDS YOU · 2                           │ (3) SINCE LAST VISIT · 15                            │
│                                             │                                                      │
│  1 Kernel question        CUDA kernel       │  07:05 Coordinator flagged AdamW    [rep]            │
│    "Fix batch 64, or benchmark at 32?"      │  06:45 exp-07 finished, 12h 00m     [rep]            │
│    unblocks Benchmarking    [Open thread]   │  23:30 Shard validation done        [rep]            │
│                                             │  21:40 Kernel mismatch at batch 64  [rep]            │
│  2 Optimizer changed      Training          │  21:05 Skill loaded after edit      [rep]            │
│    REQ-01 Keep SGD  ->  code uses AdamW     │  + 10 more                     [Show all]            │
│    train.py : train()       [Compare]       │                                                      │
│    critical code changed: train()           │                                                      │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ (4) BRIEFINGS                                                                                      │
│  Coordinator  07:05   "Kernel blocks benchmarking. Training result used AdamW."          [rep]     │
│  > stabilize-training   ended 19:02     Training                    exp-07 finished later          │
│  > attention-kernel     waiting 21:40   CUDA kernel, Benchmarking   question open                  │
│  > shard-gen            active 23:30    Data generation             tokens unknown                 │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ (5) EVIDENCE   Tests 1 weak, 1 failing   Skills 1 loaded after edit   Tokens 35,860 + unknown  >   │
└────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

1. **Workstreams come first** (AB-001). Rows sort by blocked, waiting on you, decision needed, then the rest. "Waits on" links to the blocking row. Counts are completed outcomes, so there is no percentage or progress bar that could imply remaining effort.
2. **Needs you** lists only items a human must settle. Items that unblock other work come first. The order is a visible rule, not a priority AgentBoard guessed.
3. **Since last visit** stays until the researcher clicks *Mark caught up*. Refreshing or opening the page never clears it.
4. **Briefings** expand in place. The coordinator line disappears when there is no coordinator. A thread can list several workstreams.
5. **Evidence** is one line that opens the detail in [Evidence panel](#evidence-panel).

## Layout B · Decision desk

```text
┌────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ AgentBoard   training-lab                    Last visit Dec 30 18:10    [Refresh] [Mark caught up] │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ (1) Benchmarking 1/3 BLOCKED > | CUDA kernel 1/3 WAITING | Training 2/4 DECISION | Data 3/4        │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ (2) DECISIONS · 2                    │ (3) Optimizer changed                Training               │
│                                      │                                                             │
│  > Optimizer changed                 │  YOU ASKED          REQ-01 Keep SGD            [you]        │
│    Training · 07:05                  │  WHAT CHANGED       SGD -> AdamW               [obs]        │
│                                      │  FLAGGED BY         coordinator, 07:05         [rep]        │
│    Kernel question                   │                                                             │
│    CUDA kernel · 21:40               │  train.py : train()        [Diff] [Full function]           │
│    unblocks Benchmarking             │  - optim = SGD(model.parameters(), lr=0.01)                 │
│                                      │  + optim = AdamW(model.parameters(), lr=0.001)              │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ (4) CHANGES · 9                      │  AFFECTS  exp-07 started after this change     [inf]        │
│  07:05 AdamW flagged                 │  TESTS    1 smoke test, does not check REQ-01  [rep]        │
│  06:45 exp-07 finished               │                                                             │
│  23:30 Shard validation done         │  ( ) Request revision   ( ) Accept this change              │
│  + 6 more                            │  ( ) Dismiss      [Propose amendment]                       │
│  (5) THREADS · 3            [Show]   │  Note [______________________]     [Save review]            │
└────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

1. **Workstream strip** keeps progress first, but only as a count and a state. The reason for a blocker needs a click.
2. **Decisions** is a list of open items. Selecting one fills the right side.
3. **The selected decision** opens with its evidence expanded, so the researcher can act without leaving the screen.
4. **Changes** gets a narrow column with shorter text.
5. **Threads and the coordinator briefing** start collapsed.

## Three tasks, compared

| Task | Layout A | Layout B |
| --- | --- | --- |
| Find the benchmarking blocker | 0 clicks. The first row names the CUDA kernel. | 1 click. The strip says blocked, the reason is behind it. |
| Investigate the optimizer change | 1 click on *Compare* opens the [decision page](#decision-page). | 0 clicks if it is selected first, otherwise 1. |
| Return to the kernel thread | 1 click on *Open thread* or its briefing. | 2 clicks. Expand threads, then open. |
| Choose which workstream to work on | All four are visible with reasons. | Needs clicks to compare reasons. |

These counts come from the sketches. No user has tested them.

## Pages both layouts open

### Decision page

Opened by *Compare* in A. In B it is the right-hand side.

```text
┌────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ < Overview    Training    Optimizer changed                                   Review: PENDING      │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ ACCEPTED INTENT                      │ IMPLEMENTATION                                              │
│ REQ-01 "Keep SGD"              [you] │ train.py : train()   changed Dec 30           [obs]         │
│ accepted Dec 29 · no amendments      │ worker: "Switched to AdamW to stabilize"      [rep]         │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ [Changes only] [Full function]    Selected by you as critical · last reviewed: never               │
│    def train(model, loader):                                                                       │
│  -     optim = torch.optim.SGD(model.parameters(), lr=0.01)                                        │
│  +     optim = torch.optim.AdamW(model.parameters(), lr=0.001)                                     │
│        for batch in loader:                                                                        │
│            ...the rest of the training loop, not collapsed                                         │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ EVIDENCE  exp-07 started after this change [inf]    code version used by exp-07: unknown           │
│           test_train.py checks only that train is callable [rep]    no test linked to REQ-01       │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ ( ) Request revision  ( ) Accept this change  ( ) Dismiss      [Propose amendment to REQ-01]       │
│ Note [________________________________________________]                          [Save review]     │
│ Saved on this board only. Nothing is sent to an agent.                                             │
└────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

- *Accept this change* closes this deviation. It leaves REQ-01 as it was. *Propose amendment* creates a proposal shown beside the accepted text, and a human must accept it separately (AB-005).
- If the code changes after a review, the page shows **"Changed since you accepted it"** with the current code, and the item returns to *Needs you* (AB-006).
- **Prototype gap, reproduced:** after accepting a coordinator's `assessment`, editing the file again leaves it accepted. Scope warnings do reopen. Reported items need to record which code version was reviewed.
- *Full function* is the default for human-selected code. If the target moved or cannot be read, say so and show the last known location.

### Thread page

```text
┌────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ < Overview    attention-kernel      CUDA kernel, Benchmarking        WAITING ON YOU since 21:40    │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ QUESTION     "Fix batch 64, or benchmark at 32?"                                      [rep]        │
│ LAST RESULT  2 of 3 reference cases pass, batch 64 mismatches                         [rep]        │
│ NEXT STEP    Fix the padding path, then rerun                                         [rep]        │
│ CODE         kernels/attention.cu         added since the run started                 [obs]        │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ 20:12  Reported first edit to attention.cu                                                         │
│ 21:05  Reported loading skill cuda-kernels   (after the change was seen)                           │
│ 21:40  Reported mismatch and stopped                                                               │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ Continue this thread: [Copy resume note]        Contributors: worker-b                             │
└────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

*Copy resume note* gives the user text to paste into any assistant. It is optional for the first release. The board does not start or message agents.

### Evidence panel

```text
┌────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ TESTS BY BEHAVIOR                                                                                  │
│  Kernel matches CPU reference    failing: 1 of 3 cases                                [rep]        │
│  Optimizer is SGD (REQ-01)       no linked test                                                    │
│  Training runs                   weak: checks only that train is callable             [rep]        │
│  Assertions changed after a failure: unknown                                                       │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ SKILLS                                                                                             │
│  cuda-kernels   loaded 21:05 [rep], AFTER the first edit seen at 20:12                [inf]        │
│                 access observed by AgentBoard: unknown                                             │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ TOKENS REPORTED · 35,860 (not a project total, shard-gen is unknown)                               │
│  attention-kernel      21,300    design 6,900 · implementation 14,400                 [rep]        │
│  stabilize-training    12,440    diagnosis 4,280 · implementation 8,160               [rep]        │
│  coordinator            2,120    review 2,120                                         [rep]        │
│  shard-gen            unknown                                                                      │
└────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

The skill row leads with order relative to the edit, because an invocation count cannot answer whether the skill informed the kernel. If either time is missing, show "order unknown".

## Narrow screens

One column below 850 px, the prototype's existing breakpoint. No horizontal scrolling except inside code.

```text
┌────────────────────────────────────────────┐
│ LAYOUT A                                   │
│ training-lab                     [Refresh] │
│ Last visit Dec 30 18:10                    │
├────────────────────────────────────────────┤
│ Benchmarking               1/3 BLOCKED     │
│   waits on CUDA kernel >                   │
│ CUDA kernel                1/3 WAITING     │
│   batch 64 fails, unblocks 1 >             │
│ Training                   2/4 DECISION    │
│   optimizer differs from REQ-01 >          │
│ Data generation            3/4 Active      │
├────────────────────────────────────────────┤
│ NEEDS YOU · 2                              │
│  Kernel question          [Open thread]    │
│  Optimizer changed            [Compare]    │
├────────────────────────────────────────────┤
│ > Since last visit · 9                     │
│ > Briefings · 3 threads                    │
│ > Evidence                                 │
├────────────────────────────────────────────┤
│ [Mark caught up]                           │
└────────────────────────────────────────────┘
```

```text
┌────────────────────────────────────────────┐
│ LAYOUT B                                   │
│ training-lab                     [Refresh] │
│ Last visit Dec 30 18:10                    │
├────────────────────────────────────────────┤
│ 1 blocked · 2 need you · 1 active       >  │
├────────────────────────────────────────────┤
│ DECISIONS · 2                              │
│  Optimizer changed                         │
│  REQ-01 Keep SGD                           │
│  now uses AdamW                [Compare]   │
│                                            │
│  Kernel question                           │
│  unblocks Benchmarking     [Open thread]   │
├────────────────────────────────────────────┤
│ > Changes · 9                              │
│ > Threads · 3                              │
├────────────────────────────────────────────┤
│ [Mark caught up]                           │
└────────────────────────────────────────────┘
```

A survives the change well because its rows stack naturally. B loses its main advantage: evidence no longer fits beside the list, so it needs the same extra click as A. On the decision page, intent stacks above implementation and the review form follows the code.

## Solo mode

One developer, Git evidence only, no agent reports. Both layouts reduce to this:

```text
┌────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ AgentBoard   my-tool                         Last visit Dec 30 18:10    [Refresh] [Mark caught up] │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ CURRENT WORK   "Speed up the parser"                          started Dec 30 17:55                 │
│  No milestones set                                                                                 │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ NEEDS YOU · 1                               │ SINCE LAST VISIT · 2 files changed      [obs]        │
│  setup.cfg is outside the scope you set     │  parser.py    +18 -4   parse()                       │
│                                   [Compare] │  setup.cfg    +1  -0   outside scope                 │
├────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ Not reported: tests, skills, tokens. Edits present before the run are excluded.                    │
└────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

| Removed in solo mode | Kept | Shown as unknown |
| --- | --- | --- |
| Workstream table, dependencies, coordinator, thread list, agent names, experiments | Task, scope, changed files, watched code, reviews, last visit | Tests, skills and tokens, in one line rather than three empty panels |

Each section returns when its first record arrives. There is no mode switch to set. Who made an edit also stays unknown, since Git changes may come from anyone.

## States the shell must cover

| State | What the user sees |
| --- | --- |
| First visit | "First visit" replaces the timestamp. Show current state and no "new" markers. *Since last visit* is empty. |
| Nothing recorded | One command to start a run, with a link to the terminal example. |
| Nothing needs you | "Nothing needs your decision", plus the age of the newest report. Never "All good". |
| Loading | Section headings stay in place. A refresh keeps old content and focus. |
| Load failure | Keep the last content, marked "Not updated since 08:40", with *Retry*. |
| Stale report | Show its age beside the state. Do not turn silence into "blocked" or "finished". |
| Save conflict | Keep the typed note and explain that the evidence changed. |
| Conflicting reports | For assessments, show both with reporter and time. For a thread or milestone state, show the last one received and keep the other in its history. |

**Keyboard and screen readers.** Tab order follows reading order. Rows and disclosures are real links and buttons with visible focus. *Back* returns focus to the row that was opened. State is always written as text. Refresh and save results are announced. Dates appear whenever an event was not today, because overnight times are otherwise ambiguous.

## Required fields

"Exists" means the current prototype returns it from `Board.read`.

| Shown | Fields needed | Source | Today |
| --- | --- | --- | --- |
| Workstream row | id, name, state, state reason, updated time | Reported or set by you | Absent |
| Milestones | id, title, state, reporter | Reported (AB-009) | Absent |
| "Waits on" | blocking milestone or thread id | Reported | Absent |
| Thread | id, title, workstream ids (many), state, question, next step, contributors | Reported | Absent. Only an `agent` label exists. |
| Experiment | id, launching thread, start, end, status, code version | Reported | Absent |
| Coordinator briefing | text, time, reporter | Reported | Partial. `assessment` and `progress` events exist. |
| Last visit | explicit "caught up" marker | You | Absent |
| Changes since | event id, time, type, link to its subject | Reported and observed | Partial. Events exist within one run. |
| Requirement | id, text, accepted time, amendments and their status | You | Absent. Only free-text `task`. |
| Deviation | requirement id, decision id, file and symbol, reporter | Reported | Partial. Has summary and file, no requirement link. |
| Diff | path, diff, changed functions | Observed | Exists |
| Full function or range | target, surrounding code, selected by whom | Observed, selection by you | Absent. Only a diff is returned. |
| Review | state, note, time, evidence version reviewed | You | Partial. No version for reported items. |
| Test evidence | behavior, result, linked test, weakness, assertion changes | Reported | Partial. Free text only. |
| Skill timing | skill, load time, related edit, edit time | Reported, order inferred | Partial. No edit time exists. |
| Tokens | thread, phase, delta | Reported | Partial. Has agent and phase text, no thread. |
| Scope and changed files | scope, path, status, tags | Observed | Exists |

## Compared with the D2 contract

**All nine gaps below are now closed in the contract.** The table is kept as a record.

Checked against [contract.md](contract.md) as of 11:02 local time on 2026-12-31. The two agree on evidence labels, optional coordinator, explicit "seen" button, stale reviews, agent-reported milestones and unknown tokens. D3 and D4 had no drafts to compare.

**Missing from the contract, needed on screen**

| # | Shown | Gap | Suggested change |
| --- | --- | --- | --- |
| 1 | Text of each change and briefing | `changes.events` and `sources` hold only event references. `/project` returns no event text or times to resolve them. | Return the referenced events, without source text |
| 2 | Kernel question under *Needs you* | A thread can be `waiting`, but nothing says for whom or what the question is. | Add `waiting_on` and `question` to threads |
| 3 | Training row says "Decision needed" | Items carry no thread or workstream. | Return `thread` on items |
| 4 | One entry for the optimizer change | The worker's decision and the coordinator's assessment are two separate items. | Let an assessment cite the decision, and group them |
| 5 | Diff on the decision page | Items carry no run, so the UI cannot tell which `/data` run has the diff. | Return `run` on items |
| 6 | *Propose amendment* button | `/intent` only accepts or rejects an existing proposal. | Add a way to create one, or cut the button |
| 7 | Code version `exp-07` used | Experiments have no code version. | Optional field. The sketch shows "unknown" until it exists |
| 8 | Workstream state and next milestone | Workstreams have no state, and milestones have no order. | Derive both with the rules below |
| 9 | Critical code under *Needs you* (AB-010) | Changed targets are not items, and `/review` does not say how to name a target. D3 reports the second gap too. | Return changed targets as reviewable items, with the version at selection |

**Display rules I propose where the contract leaves it open**

- Workstream state is the first that applies: blocked milestone, thread waiting on you, open conflict, active, planned. It is computed from reports.
- Next milestone is the blocked one, then the active one, then the earliest planned one.
- *Needs you* holds every change to critical code (AB-010), conflicts, unclear assessments, scope warnings, stale reviews and questions for you. A plain agent decision stays in the change list.
- A critical change is measured from your last review, or from when you selected the code if you never reviewed it. It clears when you review the current version.
- If a critical change belongs to an entry already listed, mark that entry "critical code changed" instead of adding a second one. Otherwise it gets its own entry.
- *Since last visit* leaves out token events, which appear elsewhere. It includes run finishes (AB-016).

**Example data differs.** D2 uses an FFT kernel thread, UTC times and 8,160 tokens. This document uses an attention kernel as its own workstream and 35,860 tokens. D3 should pick one set. The user named the CUDA kernel as a possible focus, so I suggest keeping it as a workstream. Show local time with the zone available on hover and focus.

## Recommendation

**Choose A.** The researcher's first question is where to spend the day. A answers it without a click, because the blocker, its cause and the other three workstreams are visible together. It also fits AB-001 most directly, holds up on narrow screens and reduces cleanly to solo mode.

| Trade-off | Consequence |
| --- | --- |
| A costs one extra click to see code | *Needs you* already shows the requirement and the change in one line. |
| A gives deviations less space | With many open deviations, B would be faster. Show five in A, then *Show all*. |
| A depends on workstream data | If nobody maintains workstreams, the table goes stale. Show report ages and fall back to solo mode when there are none. |
| B puts evidence first | B is stronger for daily code review and weaker for planning. Its detail view is reused as A's decision page. |

**If capacity is short,** cut in this order: *Copy resume note*, the evidence panel (B5, B6 and U4, as the plan already allows), then the coordinator line. Keep workstreams, *Needs you*, *Since last visit* and the decision page.

## Questions for the user

1. **A, B or a different balance?** Answered: A.
2. **Is an agent's report enough to mark a milestone complete?** Answered: yes, labelled "reported" (AB-009).
3. **Should "Needs you" include every change to code you selected as critical,** or only flagged changes? Answered: every change, reviewed before or not (AB-010).
