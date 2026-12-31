# Review work in an existing Git repository

From the AgentBoard checkout, set the path and capture a baseline before editing. The scope and skill flags are optional. Paths are relative to the repository root.

```sh
repo=/path/to/project
run=$(uv run agentboard -C "$repo" start "Stabilize training while keeping SGD" --scope train.py --skill debugging)
echo "$run"
uv run agentboard -C "$repo" serve
```

Open the URL printed by the server. Keep that terminal open. Work in your usual editor or agent. The board remains useful with Git evidence alone.

## Optional reports

In a second terminal at the AgentBoard checkout, set the same project path and run ID. These examples illustrate reports from a worker and a coordinator. Only submit events that actually occurred.

```sh
repo=/path/to/project
run=replace-with-run-id
uv run agentboard -C "$repo" report "$run" skill debugging --agent worker
uv run agentboard -C "$repo" report "$run" usage "Diagnosis" --agent worker --tokens 1200 --id "$run-diagnosis-1"
uv run agentboard -C "$repo" report "$run" assessment "Optimizer changed despite the SGD constraint" --agent coordinator --file train.py
```

Usage events add token deltas. Reuse an event ID when retrying the same report. An agent label identifies the reporter and does not establish who edited a file.

## Threads, milestones and other project reports

`agentboard event <type>` sends one report about the project. It works for a person or for a coding agent from any provider. Nothing here is required, and no coordinator is needed.

```text
agentboard -C REPO event TYPE --agent NAME [--id ID] [--json OBJECT | --json -]
                              [--summary TEXT] [--run RUN] [--thread THREAD]
                              [--state STATE] [--role ROLE] [--file PATH]...
```

- `--agent` is the label of whoever reports.
- Put the other fields of the event in one JSON object. `--json -` reads it from standard input, which avoids shell quoting. A field may appear in the JSON or as an option, not in both.
- `--file` names a file relative to the repository root. Repeat it for several files.
- The command prints the event ID. Set `--id` yourself if you may have to retry. The same ID with the same content is stored once. The same ID with different content is refused.
- `agentboard event --help` lists every type with its fields.
- Accepting requirements, reviewing and selecting critical code happen only in the dashboard. An agent can propose a requirement, never accept one.

### Example: a second reporter continues a thread

The first worker opens a thread and reports a run in it.

```sh
repo=/path/to/project
ab() { uv run agentboard -C "$repo" "$@"; }

ab event workstream --agent worker-a --json '{"workstream": "training", "title": "Training"}'
ab event milestone --agent worker-a --state active --json - <<'END'
{"milestone": "train-12h", "workstream": "training", "title": "12 h stable run"}
END
ab event thread --agent worker-a --thread stabilize-training --state active \
  --json '{"title": "Stabilize training", "workstreams": ["training"]}'

run=$(ab start "Fix training instability" --thread stabilize-training)
ab event decision --agent worker-a --run "$run" --file train.py --summary "Lowered the learning rate"
ab event usage --agent worker-a --run "$run" --id "$run-usage-1" --json '{"tokens": 1200, "phase": "implementation"}'
ab event experiment --agent worker-a --thread stabilize-training --state running \
  --json '{"experiment": "exp-07", "title": "12-hour training run", "launched_from": "run:'"$run"'", "started_at": "2026-12-30T18:45:00Z"}'
ab event thread --agent worker-a --thread stabilize-training --state review \
  --json '{"next_action": "Check exp-07 when it ends"}'
ab finish "$run"
```

Later another worker, perhaps from another provider, reads the project and continues. The thread ID is all it needs.

```sh
ab project

run=$(ab start "Check the long run" --thread stabilize-training)
ab event thread --agent worker-z --run "$run" --thread stabilize-training --state active
ab event progress --agent worker-z --run "$run" --summary "checking loss"
ab event experiment --agent worker-z --state succeeded --json '{"experiment": "exp-07", "result": "Final loss 0.31"}'
ab event thread --agent worker-z --thread stabilize-training --state waiting \
  --json '{"question": "Is a loss of 0.31 good enough?"}'
```

The thread keeps both workers, both runs and all reports. Its question appears under "Needs you" in the dashboard. A finished run accepts no more reports, so results that arrive later name the thread or experiment without `--run`.

Report an event time only if you know it, as `"occurred_at": "2026-12-31T06:45:00Z"` in the JSON. AgentBoard records the time of receipt itself.

To try the dashboard with sample data, run `uv run agentboard demo`, or add `--case solo` for a project without any reports.

## Finish

Refresh the dashboard to inspect current changes. When the work is done, freeze the comparison and inspect the JSON report.

```sh
uv run agentboard -C "$repo" finish "$run"
uv run agentboard -C "$repo" show "$run"
```

You can still save reviews after finishing. A revision request records feedback locally. It does not send instructions to an agent.

## Measure instead of report

These commands need no language model and no coordinator.

```sh
agentboard setup                    # connect this project to your agents, see below
agentboard test -- pytest           # runs your command and stores its exit code
agentboard test --junit report.xml --coverage coverage.json -- \
  pytest --junitxml=report.xml --cov --cov-report=json
```

`agentboard test` returns the exit code of your command. Counts and coverage need the reports that the test tool writes during that run.

**Skills.** `agentboard hook` reads the JSON of an agent's tool hook. It stores which skill was read and the first time an edit tool changes each file in a task. Files changed by shell commands or scripts are not seen. The Skills page lists them with an unknown order. The hook stores no prompt, command or file content, and does nothing in a repository that does not use AgentBoard. `agentboard setup` turns it on for Claude Code.

Codex has a `PostToolUse` hook too. Use `agentboard hook --agent codex` there.

**What is left.** Claude Code passes its plan limits to a [status line command](https://code.claude.com/docs/en/statusline). `agentboard setup` sets `agentboard statusline` as that command, unless you have your own. The Usage page then shows the remaining allowance and when it resets. Other tools can send a `meter` event.

## Connect a project

Run this once in a project. It shows every change and asks before it writes.

```sh
agentboard setup
```

| File | Change |
| --- | --- |
| `AGENTS.md` | Adds a marked block that tells agents how to report |
| `CLAUDE.md` | Imports `AGENTS.md`, if it does not already |
| `.claude/settings.json` | Adds the skill hook and the status line. Your other settings stay |

`agentboard setup --undo` removes all of it. Recorded history stays. `agentboard init` only prints the instructions, for agents that read neither file. If AgentBoard is not installed as a command, say how to start it, for example `--command "uv run agentboard"`.
