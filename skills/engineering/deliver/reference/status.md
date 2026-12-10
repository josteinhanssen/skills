# deliver status

Reads `.deliver/state.json` and prints the batch. No agent is spawned and no file is written.

Run `scripts/state.py show` and present:

- The batch: slug, ADR, phase, owner, and the weekly readings at start, cap and end.
- What each role runs on: `scripts/workflow.py settings --slug <slug>`, which also says which model reviews now while the second model's switch is on. When the batch recorded `reviewedBy`, the model that did each review, and Codex's weekly readings.
- Per repository: integration branch, batch branch, reviewed head, batch PR, deploy runs.
- Per ticket: repository, phase, production lines against the estimate, in-passing lines, head, and whether its latest workflow is still running (`scripts/workflow.py agents <run id>`, the last of its `runs`).
- Added tickets and follow-up tickets filed, with the follow-ups assigned to the user (`needsYou`) listed first.
- The last rows of `.deliver/costs.md`.

If the state file is missing, say so and point at `/deliver setup`; do not create one.
