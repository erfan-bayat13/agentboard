# AgentBoard

A local-first dashboard for reviewing agent-assisted engineering work. Compare what you asked for with what changed, inspect the evidence, and record a review.

## Try the prototype

With Git, Python 3.11+ and uv, run the following from this checkout.

```sh
uv run agentboard demo
```

Open the loopback URL printed in your terminal. The demo creates a temporary Git repository with several agents, their decisions, measured tests, skills and usage. Stop it with Ctrl+C. The demo and its reviews are temporary. You can also use `python3 main.py demo` without uv.

## Use it in your project

With uv, Git and Python 3.11+, install it from GitHub, then connect a project once.

```sh
uv tool install git+https://github.com/erfan-bayat13/agentboard
cd /path/to/your/project
agentboard setup
```

Setup shows every change and asks before it writes. `agentboard setup --undo` removes it again. Later, open the board with `agentboard serve`.

[Try the CLI with an existing repository](examples/terminal.md).

## What works today

The dashboard compares working files against a run's start snapshot. It shows diffs, changed Python functions, scope warnings and reports from one or more agents. A coordinator can flag a conflict with the original task. AgentBoard does not infer general requirement violations from code. Tokens, skills and tests depend on reports. Use Refresh to update an active run.

For each task the board shows how far it is checked: what changed, what was tested and what you decided. A check does not mean that the code is right. A passing test says what it is known to reach, which needs a coverage report (`agentboard test --coverage`).

You can write your own rules in an optional `.agentboard.toml` in the repository root. Decisions then shows for each run whether a rule was followed, may not have been, or cannot be judged.

```toml
[[rules]]
text = "Read the CUDA guide before editing a kernel"
when = "src/**/*.cu"
skill = "cuda-review"

[[rules]]
text = "Change or run the tests with every code change"
when = "src/**"
tests = "tests/**"
```

`*` matches within one name and `**` any number of folders. The [contract](docs/dev/contract.md) describes how each result is decided.

AgentBoard runs in infrastructure you control. The prototype listens on loopback and sends no telemetry to AgentBoard or model providers. Real runs persist in `agentboard.sqlite` inside the repository's shared Git directory. All linked worktrees of a repository use the same file, and history the first prototype saved in a linked worktree is copied in automatically. Snapshots can include source text and secrets from tracked files and non-ignored untracked files. There is no automatic expiration. Treat the database as sensitive. Your coding agent has its own data handling settings.

## Repository layout

| Path | Responsibility |
| --- | --- |
| [src/agentboard/](src/agentboard/) | Python package with CLI, run storage, repository comparison, demo and HTTP server |
| [src/agentboard/dashboard/](src/agentboard/dashboard/) | Browser interface and local assets |
| [tests/](tests/) | Automated tests for the package and CLI |
| [examples/](examples/) | Workflows to try from a terminal or IDE |
| [docs/](docs/) | [Product direction](docs/product.md) and [original engineering brief](docs/AgentBoard-project-spec.md) |
| [pyproject.toml](pyproject.toml) | Package metadata, build backend and CLI entry point |

## Development

```sh
uv run python -m unittest -v
uv build
```

The Python runtime uses the standard library. The dashboard needs no frontend build step.

### Switching assistants or working in parallel

Start in the same checkout. [AGENTS.md](AGENTS.md) defines the shared workflow and [CLAUDE.md](CLAUDE.md) imports it. [STATUS.md](STATUS.md) summarizes the project. Each [current thread](docs/dev/threads/) has its own report so parallel agents can update different files.

Before switching, ask the outgoing assistant to checkpoint its thread. A portable resume prompt for any assistant is “Read AGENTS.md and STATUS.md, check all current threads and the working tree, then resume the thread named …”. For another checkout, transfer the code and notes together through your normal Git workflow. Private chats and uncommitted changes do not follow a branch automatically.

## License

[MIT](LICENSE). The bundled font has its own license next to it.
