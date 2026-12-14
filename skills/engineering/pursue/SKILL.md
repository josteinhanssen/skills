---
name: pursue
description: Drive a goal the user sets, usually at the end of a grilling or an investigation, to the environment it names without the user. The session writes the tickets it lacks, puts each in the deliver or quick lane, builds them through deliver's batches and quick batches, merges in rounds, promotes on the user's answer, and gathers open questions for check-ins. Use when the user says "act as orchestrator (or supervisor) and get X done", "get all of this deployed to test", "get this production ready", "pursue <goal>", or, in a goal session, asks for status or to go through the open questions.
hooks:
  Stop:
    - hooks:
        - type: command
          command: 'f="${CLAUDE_SKILL_DIR}/scripts/stop-hook.py"; [ -f "$f" ] && python3 "$f"; exit 0'
---

# Pursue

`/pursue <goal>`, or the user's own sentence ("act as orchestrator and get Amedia production ready"), makes this session a **goal session**. Read `reference/goal.md` in full before doing anything else, then follow it. It runs deliver's `reference/run.md` for deliver-lane batches, so the deliver skill must be installed next to this one (`../deliver`).

| Command | Playbook | Produces |
|---|---|---|
| `<goal>` (the default) | `reference/goal.md` | the goal written down, the missing tickets filed, every ticket built, reviewed, merged in rounds and running in the goal's environment; open questions gathered for check-ins; a final report |
| `status`, or any message in a goal session that isn't an answer or an instruction | `reference/goal.md`, Check-ins | a status of up to 15 lines, then the open questions one at a time |
| `setup` | `reference/setup.md` | the workspace's goal roles, the profile's Goals section, the allow rule for merge authority, the review bot's CLI, the Stop hook check, and the goal view when the user wants it |

## Words

The full glossary is `CONTEXT.md` in the skills repository. The ones this skill adds:

- **Goal**: an outcome the user sets, written down at the start as tickets, the furthest environment they must run in, and any checks that must pass there. A readiness goal becomes a gap list and a checklist first.
- **Goal issue**: the tracker issue that holds a goal's statement and done test; its tickets are its children.
- **Lane**: deliver (a batch with a final review) or quick (a quick batch the review bot reviews). Set per ticket at intake with its reason; quick moves to deliver, never back.
- **Quick ticket**: no risk tag, about 100 production lines or less, no change to an API contract, schema, migration, auth path or shared code, and no decision the grilling didn't make.
- **Open question**: a decision or action only the user can make that blocks part of the goal, written down with context, options and a recommendation. Each of deliver's stops is one.
- **Parked**: a ticket or batch waiting on an open question. Work goes on around it.
- **Completely blocked**: nothing left that can move until the user answers or acts. The only state in which the session ends its turn to wait for them.
- **Check-in**: the user coming into the session: a short status, then the open questions one at a time.
- **Goal view**: an optional pane beside the chat (`view/`, a Claude Code mod) that shows the goal as it moves and answers a question with a press, sent as the user's message.
- **Merge authority**: the user's permission to vote on and complete pull requests into the integration branch. On unless they say otherwise; only a message that names it ends it.
- **Merge round**: every ready batch pull request completed back to back, backend first, so they share one deploy.
- **Stacked batch**: a batch branched from an earlier batch's reviewed head before that batch merges.
- **Daily pace**: the share of the weekly usage limit the goal may spend per working day.
- **Heartbeat**: the session's own prompt every 30 minutes that wakes it when idle.
- **Promotion**: a pull request that moves the integration branch onto a later environment's branch. Always an open question first.

## Principles

- **Never wait when something can move.** A question parks only what it blocks. The session ends its turn for the user only when it is completely blocked, and then says so once with a push notification.
- **The user's words are the authority.** The goal statement, merge authority, pauses and answers are recorded in the user's words (`goal.py`, `notes.md`), and every brief that acts on them carries them. An answer to one question never revokes another standing instruction.
- **Review where it matters.** Deliver-lane tickets get Opus implementers with risk checks and the final review. Quick tickets get Sonnet implementers and the review bot. A quick ticket that turns out not to be quick moves lanes. With the machine's second-model switch on, Codex does the final review, the confirm pass and the stand-in's reviews, Claude reviews whenever Codex can't, and a Codex review may start at the daily cap (ADR 0011).
- **Spend shared pipelines on purpose.** One pull request per repository per batch, the review bot's findings fixed before the pull request opens, merges in rounds, and a revert when a deploy breaks the shared environment.
- **Share the machine.** No more tickets build at once, across every goal on the machine, than it has heavy-job slots (`goal.py capacity` counts them against deliver's `scripts/slot.py count`), and every build and test run waits for a slot, so goals and other runs on the same machine queue instead of running it out of memory (ADR 0006, ADR 0007).
- **State lives in files.** `.deliver/goals/<slug>/` holds the goal, its brief, the notes, the questions and one root per batch. A compacted or restarted session resumes from them. After Claude Code compacts this session, read `reference/goal.md` again and follow its **After a compaction** before the next step: the summary is not the goal's state. The workspace compacts at 300k on purpose, because every wake re-reads the whole context (ADR 0012).
- **Subagents that only read run on Sonnet.** When you spawn a subagent yourself with the Agent tool to research, search, or check an environment and report back, pass `model: sonnet`. A draft the user or a ticket will rely on, a diagnosis, and anything that writes code stay on this session's model. Role agents in workflows keep the models `workflow.py` gives them.
- **Stay alive by design.** The Stop hook in this skill's frontmatter catches a turn that ends too early, and the heartbeat catches the rest: a hung or stopped workflow, a usage limit, a new working day.

ADR 0005 in the skills repository records why the skill looks like this.
