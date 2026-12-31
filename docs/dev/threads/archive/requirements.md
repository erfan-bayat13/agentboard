# Requirements: cited versions and creation (T01, T05)

State: done, merged into judge-fixes
Updated: 2026-12-31 18:23 UTC
Owner and session: Claude Code subagent, requirements
Branch or worktree: worktree-agent-aedc7fac8e039cca2
Editing: `intent.py`, `proof.py`, `overview.py`, `server.py` (`intent` only), `shared.js`, `pages/decisions.js`, `pages/pages.css`, `overview/overview.js`, `review/review.js` (citations and requirement page), `contract.md`

## Current handoff

- Goal: show the requirement version that was cited (T01), and let the user create a requirement in the dashboard (T05).
- T01: `intent.cite` finds exactly the cited version or says why there is none. `citation` in `shared.js` does the same for the pages, so keep both in step. The Decisions page had the same fallback to the current text, and is fixed.
- T01: a verdict says "what you agreed" only if every citation resolves. Without a citation it says "the request", otherwise "an unclear requirement".
- T05: the Decisions page lists current text, earlier versions with dates and open proposals. "Add a requirement" writes a proposal. Accepting stays a separate click on the requirement page.
- API: `/project` has `next_requirement`. `POST /intent` takes `new: true`, which answers 409 if the ID was ever proposed, and refuses text over 1,600 characters.
- Remaining work: none known.
- Next concrete action: coordinator reviews and merges.

## Checks

- All 16 test modules pass, run one at a time. The new `ProofTest` cases fail with the earlier `proof.py`.
- Headless Chrome on a temporary repository, 1360 and 360 px wide: create, accept, cite `@1`, amend, accept, cite `@2`. The old run still shows "Keep SGD". Blank text, 2,000 characters, markup and a 409 with the text kept were also tried.

## Uncertain

- The lock that keeps the ID check and the write together covers one server. Two servers on one store, or an agent proposing at the same moment, can still put two proposals under one ID. Nothing is overwritten, and both are shown.
- A run that cited a version before it was accepted shows it as agreed once the user accepts it.
- `progress` reports can cite requirements, but the proof line only reads decisions and assessments, as before.
- No screen reader was tried.

## Checkpoints

- 2026-12-31 18:23 UTC: built, checked and committed.
