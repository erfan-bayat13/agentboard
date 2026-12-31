# Cross-provider development handoff

State: done · 2026-12-31 · Codex

The user requested shared project memory across Codex, Claude Code and simultaneous development threads. Root AGENTS.md owns the workflow. CLAUDE.md imports it. STATUS.md is the coordinator briefing, while individual files in docs/dev/threads hold each writer's latest report.

No automatic session export, agent spawning, model switching or remote synchronization was added. A real switch to another provider remains untested. New sessions should check the live checkout and continue the existing objective.
