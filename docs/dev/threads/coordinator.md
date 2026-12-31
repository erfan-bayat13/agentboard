# Coordinator

State: active
Updated: 2026-12-31 20:00 UTC
Owner and session: Claude Code, coordinator
Branch or worktree: `judge-fixes`
Editing: STATUS.md, TODO.md, docs/dev/

## Current handoff

- Goal: finish [TODO.md](../../../TODO.md). The user approved the whole list and parallel agents.
- Result: T01 to T05, T07, T09 to T11 and T13 to T18 are done. T06 lacks Codex, T08 lacks people and T12 needs a real project. See the notes in TODO.md. Six workers built them in separate worktrees, and their reports are in [archive](archive/). The coordinator read each change, resolved overlaps and ran the whole suite after every merge.
- Found while merging: two functions named `left_out` would have replaced each other, two servers could save at the same moment, and untracked Python caches counted as changes. All three are fixed.
- Checks: 256 tests in 22 modules on Python 3.11, the wheel smoke test on 3.14, and a walk through the overnight demo with real key presses.
- Next concrete action: the user reviews the pull request and the [defaults](../decisions.md#defaults-waiting-for-the-users-agreement). Then T12 with a real project.
- Open questions: does the user like the new look, and which name should a PyPI release use?

Earlier work is in the [first milestone](archive/coordinator-first-milestone.md).
