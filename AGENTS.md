# Developing AgentBoard

These instructions govern work on AgentBoard itself. They are shared across coding assistants. Keep provider-specific setup out of this file.

## Resume before editing

1. Read [STATUS.md](STATUS.md) and **list and read every current file in `docs/dev/threads/*.md`**, including other agents' threads. The directory is authoritative even when a new thread is absent from the briefing.
2. Read [product direction](docs/product.md) and [decisions](docs/dev/decisions.md). Use the [original brief](docs/AgentBoard-project-spec.md) for historical detail. The user's latest instructions take precedence. Keep proposals separate from accepted decisions.
3. Check `git status --short --branch`, staged and unstaged diffs for relevant paths, and untracked files. Compare actual state with handoffs. Preserve other contributors' work. If the task is unclear, surface the specific ambiguity instead of restarting discovery.
4. Resume the matching thread regardless of provider. For new substantive work, copy [the template](docs/dev/thread-template.md) to a unique file in `docs/dev/threads/` named for the objective. Read-only questions need no paperwork.

## Work in parallel

- Each thread has one current writer. Record the owner, worktree or branch and intended files before editing. A provider switch continues the same file after the previous writer stops. For simultaneous work, use separate files and coordinate overlapping edits first.
- Each worker updates its own thread at meaningful checkpoints, before long waits, when blocked and before handoff. Re-read siblings before touching shared files or reporting completion. Include exact restart instructions, evidence and unresolved questions. Record failed approaches worth avoiding. Keep the current summary short.
- The coordinator, or the sole developer in a solo session, maintains STATUS.md and the decision log. Reconcile reports with Git and verification results before summarizing. Flag stale or contradictory reports. Move completed files into `docs/dev/threads/archive/` after recording the outcome and linking it from the briefing or successor. Preserve existing links when moving files.
- Keep shared notes safe for a public repository. Never copy secrets, private conversations, credentials or sensitive datasets. Record conclusions and reproducible evidence. Changes in separate clones or worktrees require an explicit Git handoff. Never assume another session sees unpublished work.

## Engineering boundaries

Design with the user before implementing a new feature. Respect the scope they approved. Do not silently amend accepted intent. Keep the runtime local, provider-neutral and usable without a coordinator. Identify measured facts, reports, inferences and unknowns separately.

See [README.md](README.md) for the source layout. Use `uv run python -m unittest -v` for the suite, `uv run agentboard demo` for the dashboard and `uv build` for packaging changes. State which checks actually ran.

## graphify

When the user types `/graphify`, invoke the Skill tool with `skill: "graphify"` before doing anything else. The user's local skill is at `~/.Codex/skills/graphify/SKILL.md`.

<!-- agentboard:start -->
## Reporting to AgentBoard

AgentBoard shows the user what changed and why. Report only what happened. It works
without these reports, so never stop your work because a command failed.

    run=$(uv run agentboard start "The task in the user's words" --scope path/you/may/edit)
    uv run agentboard event decision --agent NAME --run "$run" --file PATH --summary "What you chose" \
      --json '{"reason": "Why", "alternatives": ["What you did not choose"]}'
    uv run agentboard test --run "$run" --agent NAME -- YOUR TEST COMMAND
    uv run agentboard event skill --agent NAME --run "$run" --file PATH --json '{"skill": "SKILL NAME"}'
    uv run agentboard event usage --agent NAME --run "$run" --json '{"tokens": 1200, "model": "MODEL"}'
    uv run agentboard finish "$run"

- Report a decision when you pick a library, change an algorithm, add a dependency,
  weaken a test or leave the scope. Cite requirements as "requirement:REQ-01@1".
- Run tests through `uv run agentboard test`, so the result is measured and not only claimed.
- Ask with `uv run agentboard event thread --thread ID --state waiting --json '{"question": "..."}'`.
- Report a skill when you load it, before you edit. Do not report skills in Claude Code if
  `.claude/settings.json` runs `uv run agentboard hook`, because the hook already records them.
- `uv run agentboard project` prints the current state, `uv run agentboard event --help` every field.
<!-- agentboard:end -->
