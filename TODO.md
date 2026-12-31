# AgentBoard TODO

Handoff for Claude Code and other contributors · Reviewed against `32f8ff7` on 2026-12-31.

**Next milestone:** A developer can return to a real project, see what changed, inspect the original agreement and safely review the exact code they saw. Prioritize that workflow before adding more integrations.

## Start here

Read [AGENTS.md](AGENTS.md), [STATUS.md](STATUS.md), the [current threads](docs/dev/threads/) and [accepted decisions](docs/dev/decisions.md). Check the current branch and working tree. This list reflects a source review. Reproduce suspected issues before changing behavior. If a fix has landed, verify it and record the evidence.

**State on 2026-12-31:** All tasks through T18 are done except T06 for Codex, the human part of T08, and T12. T19 to T22 are separate design decisions. Defaults that still need the user's agreement are in the [decision log](docs/dev/decisions.md#defaults-waiting-for-the-users-agreement).

For each task, record the task ID, files touched, checks run, results and remaining uncertainty in its thread. Use the [thread template](docs/dev/thread-template.md). Agree on new UI or product behavior with the user before building it. The priorities below are recommendations.

## P0 · Protect the integrity of reviews

- [x] **T01 — Show the requirement version the agent actually cited.** Start in [proof.py](src/agentboard/proof.py#L39-L41), [intent.py](src/agentboard/intent.py) and `ProofTest` in [test_c1.py](tests/test_c1.py). The proof line currently drops the version and reads the latest accepted text.
  - Reproduce with REQ-01@1 requiring SGD, a run citing @1, and a later @2 allowing AdamW.
  - **Done when** the old task still shows the original SGD constraint, the amendment is distinguishable, and a missing or unresolvable citation never silently inherits today's text. Add regression cases for each.
- [x] **T02 — Reject stale reviews on Runs (Q1-3).** Inspect [run.js](src/agentboard/dashboard/run.js), [server.py](src/agentboard/server.py#L92-L124) and [board.py](src/agentboard/board.py). The current unversioned save path bypasses the Board's evidence check.
  - Open a review, change the relevant file elsewhere, then submit the old page. Check both Board and Runs. Include an unchanged control and a finished run with frozen evidence.
  - **Done when** stale saves are rejected without writing a review, the user's note survives, and explicitly reviewing refreshed evidence works. Cover the HTTP path in an integration test.

## P1 · Finish the daily workflow

- [x] **T03 — Reconcile simultaneous and shared reviews.** After T02, reproduce [Q1-6](docs/dev/verification.md) with two tabs and unchanged evidence. Also check one scope warning shared across two runs. Agree on review scope. **Done when** conflicting saves cannot silently overwrite one another and the Board and Runs explain the same review history.
- [x] **T04 — Let users mark critical code from the Code page.** Connect [code.js](src/agentboard/dashboard/pages/code.js) to the existing `/watch` route and [watchlist.py](src/agentboard/watchlist.py). **Done when** a user can select, inspect and remove a Python function or CUDA line range, see a subsequent edit under Needs you, and recover from a moved or ambiguous selection without silently tracking the wrong code.
- [x] **T05 — Create requirements from the dashboard.** Reuse the proposal and amendment workflow in [review.js](src/agentboard/dashboard/review/review.js) and `/intent`. **Done when** a user can propose a first requirement, explicitly accept or reject it, amend it and inspect prior versions. Keep acceptance human-controlled under AB-013. Verify with T01.
- [ ] **T06 — Validate Codex and Claude Code on the same project.** Use a disposable Git repository and [the terminal workflow](examples/terminal.md). Exercise setup, a thread handoff, skill use, an edit, a measured test, a usage report, restart and setup undo. **Done when** a provider-by-provider table records what was observed, reported or unavailable, and a second session resumes the same thread without duplicate events. Mark live checks blocked if the relevant provider is unavailable.
  - **Open:** Claude Code is done, see [the provider table](docs/dev/verification.md#live-provider-check--2026-12-31). Codex is blocked, because it was not installed.
- [x] **T07 — Make incomplete skill timing visible.** Compare an edit-tool change with a shell-only change before and after a skill load. Inspect [hook.py](src/agentboard/hook.py), [telemetry.py](src/agentboard/telemetry.py) and [skills.js](src/agentboard/dashboard/pages/skills.js). **Done when** the UI distinguishes access from reported use, exposes observation gaps and leaves unsupported ordering unknown.
- [ ] **T08 — Recheck the redesigned dashboard.** Use both demo cases and [the acceptance matrix](docs/dev/acceptance.md). Repeat D4-01, 02, 04, 05, 25 and 26, plus the screen portions of D4-29 through 32. Check keyboard navigation, narrow screens and a real screen reader. **Done when** [verification.md](docs/dev/verification.md) includes the tested commit, evidence and unresolved items. Keep human-only checks open until performed. The prior 29/35 result predates the redesign.
  - **Open:** All listed checks were repeated. Open: a screen reader, and D4-02 and D4-04 with a new reader.
- [x] **T09 — Define local data controls.** Inspect [repository.py](src/agentboard/repository.py) and storage in [board.py](src/agentboard/board.py). Document what snapshots retain. Agree on exclusions, retention, redaction and deletion semantics before implementation. **Done when** a synthetic sensitive file can be excluded before storage and a user can preview cleanup and understand what history will be lost. Test only with disposable data.
- [x] **T10 — Automate regression checks.** Add CI for Python 3.11 and a newer supported Python version. Run the suite, build distributions and smoke-test the installed wheel outside the checkout. **Done when** CI verifies bundled dashboard assets and demo fixtures without real provider credentials, and test failures fail the job.
  - **Note:** Every step passed locally. The first run on GitHub is still to come.
- [x] **T11 — Refresh documentation and handoffs.** Reconcile [README.md](README.md), STATUS.md, the decision log and thread reports against Git. Archive superseded reports while preserving links. Document measured tests, optional hooks and their limits. **Done when** a new assistant can identify active work, reproduce setup and distinguish accepted decisions from proposals. Record the redesign's relationship to AB-008 only after user feedback.
  - **Note:** The link between the redesign and AB-008 waits for user feedback.
- [ ] **T12 — Try a real ML or CUDA workflow.** After T02 and T06, follow an approved project through an overnight job and a provider switch. **Done when** the user can identify the blocker, inspect the relevant code and explain which tests ran. Record missing context, incorrect alerts, storage growth and reporting overhead without copying private data into the repository.
  - **Open:** Needs a real project from the user.

## P2 · Follow-up investigations

- [x] **T13 — Recheck smaller Q1 gaps.** Verify token totals since the last visit against D4-32 and decomposed Unicode paths on macOS. Record current behavior before deciding what to change. The solo demo heading already uses the project name in the current source.
- [x] **T14 — Extend structural analysis to C++ and CUDA.** Prototype kernel selection, changed-function detection and an explicit fallback when parsing fails. Use fixtures containing wrappers and kernels. Keep optimization claims tied to measurements.
- [x] **T15 — Map repository impact.** Design a compact path from workstream to changed file, function, test and decision. Mark inferred relationships explicitly.
- [x] **T16 — Evaluate instruction drift.** Start with one explicit project rule and one required skill. Demonstrate confirmed evidence, a possible mismatch and insufficient evidence. Avoid treating missing reports as violations.
- [x] **T17 — Review the word “proven.”** Walk through [the proof line](src/agentboard/dashboard/overview/overview.js) with a passing but weak test. Agree on labels that convey the evidence without implying correctness.
- [x] **T18 — Prepare distribution.** Verify the MIT and install changes are present on the intended release branch. Check package name availability, wheel contents, font license and a clean install. Keep publishing a separate release decision.
  - **Note:** MIT and the install command are on `master`, and the wheel holds both licenses. The PyPI name `agentboard` belongs to another project, so a release needs another name.

## Later · Separate design decisions

- [ ] **T19 — Additional provider integrations.** Prioritize gaps evidenced by T06. Preserve the generic CLI and solo Git workflow.
- [ ] **T20 — Remote reporting and private clusters.** Define the trust boundary, authentication, offline behavior and data ownership before choosing HTTP or MCP. Preserve loopback defaults and AB-019 until amended.
- [ ] **T21 — Skill effectiveness experiments.** Compare controlled tasks with identical acceptance checks, model settings and measurement units. Report uncertainty.
- [ ] **T22 — Requirements workspace.** Revisit richer authoring and traceability after T05 and T12. Keep lightweight conversational entry available.

## Verification before closing a batch

Run focused regression tests, then `uv run python -m unittest -v`. For packaging or asset changes run `uv build` and inspect the installed demo. For UI work check both `uv run agentboard demo` and `uv run agentboard demo --case solo`. Record the tested revision, skips and any checks that still require a human.

Q1-1, Q1-2, Q1-4 and Q1-5 are documented as fixed. Keep their regression coverage. The [original task breakdown](docs/dev/tasks.md) is historical context for the initial build.
