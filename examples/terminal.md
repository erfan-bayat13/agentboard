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

## Finish

Refresh the dashboard to inspect current changes. When the work is done, freeze the comparison and inspect the JSON report.

```sh
uv run agentboard -C "$repo" finish "$run"
uv run agentboard -C "$repo" show "$run"
```

You can still save reviews after finishing. A revision request records feedback locally. It does not send instructions to an agent.
