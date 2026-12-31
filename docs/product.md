# Product direction

AgentBoard helps developers return to a project, understand delegated work and decide what to inspect. The dashboard is the first deliverable. The [original brief](AgentBoard-project-spec.md) preserves the earlier exploration. The [README](../README.md) describes the working prototype.

## The first screen

The user chose the [Progress board layout](dev/layouts.md#layout-a--progress-board) on 2026-12-31 ([AB-008](dev/decisions.md)).

Lead with project progress across workstreams. Show concrete milestones, blockers, dependencies and the last confirmed update. A milestone count describes completed outcomes. It cannot predict remaining effort. An agent's report can complete a milestone, and the screen labels it as reported ([AB-009](dev/decisions.md)). A thread can contribute to several workstreams, and a cluster experiment can outlive the session that launched it.

Then show what changed since the last visit, the coordinator's briefing and individual thread updates. Keep the single-session case simple. A coordinator is optional.

Put the evidence beside the decisions that need attention. Prioritize human-selected code, show the full relevant function and flag changes since its last review. Every change to that code needs the user's attention, even if it was never reviewed ([AB-010](dev/decisions.md)). Show which behaviors tests exercise, where evidence is weak, and whether assertions changed after failures. Distinguish reported skill use from observed access and show timing relative to edits. Attribute token usage only where telemetry supports it.

## Requirements through conversation

A developer should be able to start with a sentence. During design, an agent can propose stable IDs for constraints, preferences and acceptance criteria. The human decides which become the baseline. Keep subsequent proposals and amendments visible without silently replacing the accepted version.

For example, REQ-01 might say “Keep SGD.” A coordinator reports an optimizer change, the dashboard links the relevant diff, and the developer decides whether to request a revision or amend the requirement. A passing test alone cannot settle that decision.

Support this comparison before building a dedicated requirements editor or prescribing a folder convention for monitored projects.

## Ownership and evidence

Local-first means the user controls where AgentBoard runs and stores data, whether on a workstation or their own infrastructure. No mandatory hosted service, model provider or external telemetry. The current server is loopback-only.

Keep observations, agent reports, inferences and human judgments distinct. Show missing evidence as unknown. Use a provider-neutral reporting interface so changing coding assistants does not require changing the dashboard.
