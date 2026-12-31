# AgentBoard — Project vision and engineering brief

**Status:** Initial design brief · 30 December 2026  
**Name:** AgentBoard is a working title, not a final branding decision.  
**Target:** A useful first release during the first days of January 2027.

## 1. Vision

Build the TensorBoard / Weights & Biases equivalent for agent-assisted software engineering: a standalone, agent-agnostic observability and engineering review framework that can be attached to any repository, IDE, coding assistant or multi-agent workflow.

AI made writing code cheap. Understanding and reviewing that code is becoming the expensive part. Developers increasingly ship changes in languages and frameworks they may not fully understand. Passing tests and successful compilation are not sufficient evidence that the implementation respects the intended design.

**Product promise: Understand what your agents built before you ship it.**

The product is not another coding agent, IDE, PR bot or provider-specific session viewer. It is an independent visibility and supervision layer for humans and agents.

## 2. Agreed principles

- Agent-agnostic from day one: Codex, Claude Code, Grok, other assistants, custom agents and coordinator agents should be able to integrate through a common contract.
- TensorBoard-like experience: start a process from the terminal and open a dashboard. W&B-like instrumentation: minimal setup and explicit reporting from the workflow.
- Do not depend on reading Codex or Claude Code private session files. Optional provider adapters may enrich the data later, but must not be required.
- Deterministic-first: never require an LLM for facts that can be measured directly.
- Evidence-first: every finding should distinguish observed facts, heuristics, agent-reported explanations and human judgments.
- Human engineering judgment remains authoritative. The framework must not silently modify code or approve engineering decisions.
- Local-first initial deployment, with no mandatory cloud service or paid model API. Standalone does not mean restricted to one local assistant.
- Visual understanding is a first-class feature, not a collection of raw logs or a chat interface.
- Design for multi-agent workflows, but make single-agent use effortless.

## 3. Problem definition: AI slop and decision drift

The problem is not simply bad syntax or broken tests. An agent may make an unauthorized or questionable engineering decision while producing apparently correct software.

| Category | Example | Potential evidence |
|---|---|---|
| Decision drift | Requested SGD is replaced with AdamW | Explicit requirement, code diff, reported decision |
| Scope creep | Unrelated modules rewritten | Task boundaries and Git changes |
| Overengineering | Unnecessary abstraction layers | AST and complexity changes, human review |
| Defensive bloat | Excessive fallback chains | Structural analysis |
| Silent failure | Exceptions swallowed to make tests pass | Static analysis and changed error paths |
| Test inflation | Many tests exercise equivalent paths | Test structure and optional coverage |
| Dependency inflation | External package added for a trivial task | Manifest diff and justification |
| Instruction drift | Agent ignores repository rules or skills | Explicit rules and supporting evidence |
| Coordination conflicts | Two agents edit overlapping modules | Task ownership and file activity events |

A finding is not automatically a defect. For example, adding a dependency may be appropriate, and similar tests may cover meaningful edge cases. Flag candidates for review, not unsupported verdicts.

## 4. Developer experience

The following is an illustrative interface, not a finalized CLI or API:

```bash
cd my-project
agentboard init
agentboard serve
```

The dashboard opens in a browser and shows repository changes and whatever agent telemetry has been reported. A generated integration guide explains how to connect an assistant using a project instruction, CLI, SDK, HTTP endpoint or MCP server.

Example instrumentation (illustrative Python API):

```python
import agentboard as ab

run = ab.start_run(project="training-pipeline", task="Implement SGD")
run.decision(summary="Use SGD with momentum", evidence=["train.py"])
run.finish(status="completed")
```

Equivalent reporting should be possible without Python, through a language-neutral interface. A coding assistant could use a tool or shell command instead of an SDK. Do not require application source code to import AgentBoard just to observe development activity.

### Integration tiers

1. **Zero agent instrumentation:** Git baseline and working-tree snapshots, changed files, manifests and supported static analysis. Useful even if the assistant exposes no telemetry.
2. **Minimal instrumentation:** project instructions and a small CLI or tool interface for reporting task boundaries, decisions, progress and test results.
3. **Rich instrumentation:** SDK, hooks, MCP or optional provider adapters reporting token usage, tool activity, agent hierarchy and timing where available.
4. **Coordinator integration:** supervising agents query findings, report assessments, associate work with tasks and request further investigation.

A generic integration cannot magically access private provider telemetry. Token counts, cache usage, hidden tool calls and agent relationships are available only when explicitly exposed or reported. Display unavailable values as unknown, not zero. Never invent model reasoning or token allocation by phase.

## 5. Product surfaces

### Overview

Project and run selection; active agents; tasks; elapsed time; changed files and functions; reported token usage; tests; review findings. Every metric should expose its source and coverage.

### Execution timeline

Show reported task starts and finishes, tool actions, file activity, decisions, test runs, failures and retries. Group by agent or task. Support parent-child relationships when reported. Correlate with repository snapshots where possible. Do not infer agent ownership of changes from timestamps alone.

### Code intelligence

Visual repository impact map, file and function-level changes, dependency changes, structural complexity changes, changed error handling and review prioritization. Start with a small supported language set; do not promise accurate semantic analysis of every language. Always offer a raw diff fallback.

### Test intelligence

Show added, modified and removed tests; reported pass/fail results; optional coverage changes; structurally similar tests; changed branches lacking coverage when coverage evidence exists. Separate test quantity from test effectiveness. Do not automatically delete tests.

### Context and resource intelligence

Reported input/output/cached tokens, model, timing, tool calls and repeated activity. Token attribution by task or phase is valid only when telemetry supports it; otherwise label it as an estimate or leave it unknown. Cost estimates require known pricing and units.

### Skills and instruction intelligence

Track explicit project rules, relevant instruction files and skill usage when available. Surface possible mismatches with evidence. Later compare workflows with and without a skill on controlled tasks using acceptance tests, token usage, time and change scope. Do not claim causal improvement from uncontrolled comparisons.

## 6. Core differentiator: engineering decision ledger

The decision ledger is the centerpiece, not token charts alone. It records significant engineering choices and highlights choices that may need human review.

Example:

- **Task:** Implement training using SGD.
- **Observed change:** `torch.optim.SGD` replaced with `torch.optim.AdamW`.
- **Agent-reported justification:** Improved convergence (only display if actually reported).
- **Evidence:** Original task requirement and `train.py` diff.
- **Finding:** Possible explicit requirement violation.
- **Review status:** Pending / accepted / revision requested / dismissed.

Each record should support a stable ID, task/run/agent references, summary, alternatives if reported, evidence references, provenance, confidence or evidence class, timestamp, review status and human feedback. Keep agent reports separate from independently verified facts. A stated justification is not access to internal model reasoning.

Prioritize consequential changes and surface the specific functions or lines worth reading. The goal is to make code review scale, not eliminate it. Revision requests should be recorded or passed to an explicitly connected agent; they must not silently edit code.

## 7. Proposed architecture

```mermaid
flowchart TD
  A[Any IDE or coding agent] --> I[Universal integration interface]
  C[Coordinator agent] --> I
  G[Git and repository snapshots] --> N[Normalized event store]
  I --> N
  N --> D[Deterministic analysis]
  N --> S[Optional semantic assessments]
  D --> F[Evidence and findings]
  S --> F
  F --> U[Human dashboard]
  F --> M[Query API or MCP]
  M --> C
  U --> R[Human review decisions]
  R --> N
```

### Components

- **Project registry:** identify repositories, worktrees, baseline revisions and configuration.
- **Ingestion:** versioned, provider-neutral event schema; CLI/HTTP/SDK/MCP entry points as appropriate.
- **Event store:** append-oriented events, snapshots, evidence references and review state. SQLite is a candidate, not a requirement.
- **Repository collector:** Git diffs, manifests and optional filesystem snapshots. Do not require commits for visibility into work in progress.
- **Analysis engine:** deterministic analyzers with explicit language support and versioned rules; Tree-sitter is a candidate for structural analysis.
- **Semantic layer:** optional assessments from the existing coding agent or another configured model. No mandatory external model.
- **Dashboard:** visual, responsive browser UI with drill-down from summary to source evidence.
- **Coordinator interface:** structured read/query operations and explicit reporting endpoints. Separate read-only access from state-changing actions.

### Proposed event contract

```json
{
  "schema_version": 1,
  "event_id": "unique-id",
  "project_id": "project-id",
  "run_id": "run-id",
  "task_id": "task-id",
  "agent_id": "agent-id",
  "parent_agent_id": null,
  "timestamp": "2027-01-01T10:00:00Z",
  "type": "decision.reported",
  "source": "agent-reported",
  "payload": {"summary": "Use SGD with momentum"},
  "evidence": []
}
```

Candidate event types: `run.started`, `run.finished`, `task.assigned`, `task.updated`, `agent.registered`, `decision.reported`, `tool.executed`, `usage.reported`, `test.completed`, `repository.snapshot`, `finding.created`, `review.updated`.

Design for idempotent ingestion, partial data, schema evolution, concurrent writers, stable identifiers and provenance. Event types and transport are proposals to validate, not locked specifications.

## 8. Multi-agent coordination

A coordinator should be able to query active tasks, reported agent ownership, overlapping file changes, unresolved findings, decisions and review priorities. It can submit its own assessment or assign follow-up work through its existing orchestration system.

AgentBoard is not itself required to spawn or orchestrate agents. It provides shared project intelligence that coordinators can consume. Detecting overlapping changes requires adequate task and agent attribution; do not fabricate this from a shared working tree.

## 9. MVP: first days of January

Build a narrow vertical slice, not the entire vision.

- Standalone project initialization and dashboard launch.
- Provider-neutral event schema and at least one simple reporting interface.
- Git baseline and working-tree change collection.
- Project overview and event timeline.
- Function-level analysis for a limited supported language set, plus manifest/test-file change detection.
- Decision ledger with evidence and human review status.
- Reported token metrics where available; explicit missing-data states elsewhere.
- A documented generic integration usable by at least two different coding assistants without private session parsers.
- Coordinator query interface if time permits; prioritize the universal contract over a full MCP implementation.
- README, quickstart, demo dataset, automated tests and a reproducible demonstration.

### Acceptance criteria

1. A developer can initialize an existing Git repository and launch the dashboard with a small number of commands.
2. The dashboard remains useful without any provider-specific adapter.
3. Two different agent workflows can report events using the same public contract.
4. A demo task explicitly requesting SGD, followed by an AdamW change, can produce an evidence-linked review item (via a narrowly scoped rule or explicit assessment, not a claim of general semantic detection).
5. Missing telemetry is clearly identified; fabricated token counts or inferred hidden reasoning never appear.
6. Findings link to the relevant diff or event; a human can record a review decision.
7. The system can be used to observe its own development.

### Suggested implementation sequence

Day 1: validate integrations and competitor landscape; choose stack; build event contract, storage and project/Git collection.

Day 2: dashboard, timeline, repository impact and generic reporting quickstart.

Day 3: decision ledger, initial deterministic analyzers, review actions and coordinator query prototype.

Day 4: real-world testing with multiple assistants, documentation, demo and release. Cut optional features rather than compromising the core experience.

## 10. Non-goals for v0.1

No mandatory cloud hosting, billing, accounts, enterprise fleet management, automatic code modification, universal language support, custom inference engine, comprehensive provider-specific log ingestion or claims of guaranteed AI-slop detection. Do not build an agent orchestrator or a full IDE.

## 11. Privacy and security

Repository contents, prompts, diffs and agent telemetry may contain secrets. Default to local storage and loopback-only serving; do not transmit data externally without explicit configuration. Provide redaction and retention controls as feasible. Treat agent reports and repository text as untrusted data, not executable instructions. Avoid executing repository code merely to analyze it. Require explicit permission for test execution or external actions. Protect write endpoints and avoid exposing the local service to the network by default.

## 12. Competitive context and positioning

Investigate Entire (Git-native agent collaboration), Qodo (agent/code review), coding-agent dashboards and OpenTelemetry-based observability. TensorBoard and W&B are developer-experience references, not direct competitors. Earlier brainstorming surfaced possible overlapping projects, but their current features and availability need independent verification before making public competitive claims.

Do not claim to be the first agent observability tool. Differentiate through provider-neutral instrumentation, visual engineering supervision, deterministic evidence, decision review and a shared human/coordinator interface.

## 13. Open decisions for the coding environment

- Final name, license, language and UI stack.
- Packaging and distribution: single executable, package manager or another simple installation path.
- Minimal universal reporting transport and how project instructions discover it.
- Whether MCP is included in the first release or follows the CLI/HTTP interface.
- Git snapshot strategy, worktree support and concurrent attribution.
- Initial supported languages and analyzer precision.
- How to define explicit task requirements and decision boundaries without burdening developers.
- Token accounting capabilities of actual integrations.
- Data retention, redaction and optional remote access.

## 14. Instructions for the next coding agent

Use this document as a design brief, not permission to implement every idea immediately. First inspect the target repository and propose a small architecture and implementation plan. Validate the universal integration experience with concrete examples. Explicitly document consequential choices and alternatives; ask before changing agreed requirements. Avoid unnecessary dependencies, excessive abstractions, speculative fallback logic and redundant tests. Keep implementation evidence and decisions visible. Build the minimum end-to-end slice, then iterate with the developer.

## 15. Separate project backlog

SpeechScope (speech serving observability) is the next independent project and a potential foundation for a longer-term speech-native inference runtime. A home compute cluster using the Mac, Windows desktop and old ASUS ROG is a future infrastructure experiment. B1 hardware is deferred until funded. The optimization-focused YouTube series and audio tokenizer explanations are content projects, not requirements for AgentBoard. Model Surgery remains exploratory.

---

**North star:** You delegated the implementation. Don't delegate the engineering judgment.
