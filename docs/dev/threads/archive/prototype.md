# Local prototype and repository layout

State: done · 2026-12-31 · Codex

The [quickstart](../../../../README.md) and [terminal example](../../../../examples/terminal.md) describe the working slice. Run `uv run agentboard demo` to see the SGD / AdamW example. The conflict is an explicit coordinator report. Git comparison independently flags an out-of-scope manifest.

The package in `src/agentboard/` covers CLI reporting, working-tree snapshots, SQLite storage, loopback serving and a browser dashboard. Review, Files and Timeline are run-level views. Project progress, skill invocation verification and semantic test analysis remain future work.

Prior verification on 2026-12-31 included five passing unit tests, a distribution build and a simulated HTTP check of packaged assets. A pre-reorganization browser check confirmed review persistence on reload. Recheck against the current tree before relying on these results.
