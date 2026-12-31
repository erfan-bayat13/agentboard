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

The dashboard compares working files against a run's start snapshot. It shows diffs, changed functions in Python, C, C++ and CUDA, what else may be affected, scope warnings and reports from one or more agents. A coordinator can flag a conflict with the original task. AgentBoard does not infer general requirement violations from code. Tokens, skills and tests depend on reports. Use Refresh to update an active run.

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

AgentBoard runs in infrastructure you control. The prototype listens on loopback and sends no telemetry to AgentBoard or model providers. Real runs persist in `agentboard.sqlite` inside the repository's shared Git directory. All linked worktrees of a repository use the same file, and history the first prototype saved in a linked worktree is copied in automatically. Your coding agent has its own data handling settings.

### What is stored, and how to limit it

Each run stores the text of tracked files and non-ignored untracked files, once at its start and once when it finishes. Nothing expires by itself. **Treat the database as sensitive.**

**Files that look like secrets.** The text of `.env` and `.env.*`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, SSH keys such as `id_rsa`, `.netrc`, `.npmrc`, `.pypirc`, `credentials*.json`, `secrets.*` and similar names is never stored. AgentBoard keeps the path, the file mode and a keyed hash, so you still see that the file changed. Templates such as `.env.example` are stored normally. The key is in the same database, so someone who can read the database can still test guesses for a short secret.

**Files tools write.** Untracked caches such as `__pycache__`, `.pytest_cache` and `.DS_Store` never count as changes, even without a `.gitignore`.

**Files you choose.** Put a `.agentboardignore` in the repository root to leave files out of snapshots entirely. The dashboard and the commands say how many files are left out.

| Pattern | Leaves out |
| --- | --- |
| `notes.md` or `*.csv` | Files and folders with that name, anywhere |
| `data/` | Folders with that name, anywhere |
| `/data` or `docs/private` | This path from the repository root |
| `docs/**/draft.md` | `**` stands for any number of folders |

`*` and `?` do not match `/`. Lines starting with `#` are comments. `!`, `[ ]` and `\` are not supported and stop with an error, so nothing is stored by mistake. A new pattern does not remove what is already stored.

**Removing stored text.** Only this command removes anything.

```sh
agentboard clean                         # preview: what is stored and what would be lost
agentboard clean --yes                   # remove source text of runs finished over 30 days ago
agentboard clean --older-than 7 --yes    # the same for another number of days
agentboard clean --secrets --yes         # also remove secret-like files from all runs
```

This loses the diffs, line counts, changed function names and automatic findings of those runs. Tasks, file names, hashes, decisions, tests and reviews stay. Use `--secrets` once if you used AgentBoard before it recognized secret-like files. The command rebuilds the database file, so the text does not stay in its free space. It cannot reach backups, file system snapshots or deleted disk blocks.

**Limits.** AgentBoard does not look for secrets inside other files. A password in `config.py`, a task description or a report is stored as it is. A secret-like name is only a guess. If a secret was stored, replace the secret.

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

[CI](.github/workflows/ci.yml) runs both on Python 3.11 and 3.14, then installs the wheel in a new environment and runs [tests/smoke_wheel.py](tests/smoke_wheel.py) with it.

The Python runtime uses the standard library. The dashboard needs no frontend build step.

### Switching assistants or working in parallel

Start in the same checkout. [AGENTS.md](AGENTS.md) defines the shared workflow and [CLAUDE.md](CLAUDE.md) imports it. [STATUS.md](STATUS.md) summarizes the project. Each [current thread](docs/dev/threads/) has its own report so parallel agents can update different files.

Before switching, ask the outgoing assistant to checkpoint its thread. A portable resume prompt for any assistant is “Read AGENTS.md and STATUS.md, check all current threads and the working tree, then resume the thread named …”. For another checkout, transfer the code and notes together through your normal Git workflow. Private chats and uncommitted changes do not follow a branch automatically.

## License

[MIT](LICENSE). The bundled font has its own license next to it.
