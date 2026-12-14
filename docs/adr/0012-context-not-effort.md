---
status: accepted
---

# Usage comes down by cutting context, not effort: deliver workspaces compact at 300k

Amends [0004](0004-fix-in-scope-file-the-rest.md), which raised the workspaces' compaction window to 500k. The user's goal sessions keep reaching the daily cap (`goal.py cap`: 20% of the weekly limit per working day, read from the shared account), and then stop starting tickets. The user asked whether implementers should move from xhigh to high effort to save usage. They already ran on high.

A measurement of the devbox's transcripts from 9 to 14 December 2026 (`scripts/week.py`) found 782M opus-equivalent tokens, while the account's weekly reading stood at 72%. Every goal session runs on the devbox; the reading also counts anything run on the Mac.

| Where | Share | Runs on | Output share |
|---|---|---|---|
| Goal sessions | 28.7% | Opus, xhigh | 9% |
| Implementers | 22.4% | Opus, high | 14% |
| Fixers | 16.9% | Opus, high | 13% |
| Interactive sessions | 10.4% | Opus, xhigh | 15% |
| Ad-hoc subagents | 10.2% | the session's Opus, xhigh | 14% |
| Claude final reviewers | 6.5% | Opus, xhigh (none after 10 December) | 13–19% |

Effort mostly changes output tokens, thinking included, and output was 9–15% of what each of the large groups spent; the reviewers' share was up to 19% and the goal planner's 24%. The rest is re-reading context: cache reads are 54% of an implementer's cost and 79% of a goal session's. A goal session pays its whole context on every wake: workflow and background-task notifications were 54% of its cost, the user's messages 18%, heartbeats 14%. Its median prompt was 275k tokens over 6,409 calls, under a 500k window. Per ticket in the batches since 1 December, orchestration cost 1.83M against the implementer's 2.17M.

## Decisions

- **Efforts stay as they are.** Implementers and fixers on high, the reviewers and the goal planner on xhigh, the sessions on xhigh. Implementers at medium would save at most 1–2% of the week, from the role whose checking keeps defects away from the fixer.
- **Each deliver workspace compacts at 300k.** `.claude/settings.local.json` sets `autoCompactWindow: 300000`. Claude Code compacts about 33k below the window, so a goal session compacts near 267k and starts again at about 90k: the summary plus the instructions, skills and files Claude Code re-attaches. The 500k reason in 0004, a Claude final reviewer reading a whole batch, mostly lapsed when reviews moved to Codex ([0011](0011-reviews-on-a-second-model.md)). The user setting stays at 500k, so sessions in other projects keep it.
- **A compacted goal session reads its state before its next step.** Claude Code re-attaches an invoked skill's text after compaction, so pursue's `SKILL.md` sends the session to `reference/goal.md`'s **After a compaction**: `goal.py status` and the notes, then each batch in flight checked as the heartbeat checks it. Nothing that is still running is relaunched, since compaction ends no workflow. The summary is not the goal's state.
- **Goal sessions run read-and-report subagents on Sonnet.** Research, searches and checks on an environment pass `model: sonnet` to the Agent tool. Drafts the user or a ticket relies on, diagnosis, and anything that writes code stay on the session's model.
- **The fixer still fixes Nits, and the heartbeat stays at 30 minutes.** Nits were 57 of Codex's 346 fixable findings, and the fixer fixes them while it holds the batch's context. A smaller context makes every heartbeat cheaper anyway.
- **`week.py` measures it.** On 2026-12-23 it runs for the week from 16 December and for the week from 9 December. Success is a goal session median prompt under 150k and orchestration per delivered ticket, as `week.py` prints it, down at least 30% from the earlier week. It holds only if no Blocking finding reaches dev, no batch needs a second fix round, and no goal session mistake traces to a compaction, such as work relaunched twice or an open question lost.

## A test settled the window's scope

In a throwaway workspace, two workflow agents read files one per turn:

- With the workspace at 100k, both compacted near 73k, including the one whose agent file set `autoCompactWindow: 400000`. A workflow agent ignores that frontmatter field, as it ignores `model` and `effort` ([0003](0003-agents-run-in-workflows.md)).
- With the workspace at 400k and the session launched with `--autocompact 100000`, the plain agent again compacted near 73k. A workflow agent takes its session's window.

So a goal session and its workflow agents always share one window, and the desktop app that starts goal sessions passes no launch flag anyway.

## Considered options

- **Implementers on medium.** Rejected: about 1–2% of the week. The calls a lighter implementer skips are its checking, and that cost comes back at the fixer, which already fixes about three times the findings since Codex reviews.
- **Implementers on Sonnet.** About 11% of the week, and the largest quality risk on the table. Rejected: the quick lane already runs Sonnet for small tickets.
- **Goal sessions at about 200k, their agents at 500k.** The first choice. Impossible, per the test above.
- **The whole workspace at 200k.** Rejected: 30 of 77 implementers and 23 of 62 fixers that week would have compacted mid-work, against 9 and 8 at 300k.
- **Goal sessions on high effort.** About 1% of the week. Rejected with the other effort cuts.
- **The fixer skips Nits, or the heartbeat goes hourly.** About 1–2% each. Rejected for now: the first costs quality the user wants, and the second waits on the smaller context.

## Consequences

- Interactive sessions in a deliver workspace compact at 300k too. Only the user setting can differ, and it does.
- A Claude reviewer standing in for Codex compacts on a batch past about 267k, as two did in 0004's trial. The run report still records the correctness reviewer's peak, and the cost row names which model reviewed.
- A running session may keep the window it started with, so the rollout restarts the goal sessions.
- Earlier cost rows aren't comparable on orchestration. `week.py` gives this machine's split for any window, beside `cost.py`'s per-batch rows. Both read transcripts through one function, which compares window bounds as instants and places a repeated message at its first copy's time, so adjacent weeks never count a call twice.
