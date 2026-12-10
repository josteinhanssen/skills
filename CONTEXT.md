# Deliver

The `deliver` skill takes the ADR and tickets a grilling session produced and runs them to dev: build, review, merge, deploy. The `pursue` skill builds on it: a goal session takes an outcome the user sets, writes the tickets it lacks, and drives them to the environment the goal names without the user. These are the words their playbooks, agents and reports use.

## Work

**Ticket**:
A Linear issue that is the whole build input for one implementer: one repository, sized for one sitting, with acceptance criteria, blocking edges, risk tags and a link to the ADR, or to the goal issue when there is no ADR.
_Avoid_: spec, slice, work item

**Risk tag**:
A label on a ticket (auth, concurrency, migration, data loss) that obliges the implementer to write a test for that risk and answer its risk check, and the final review to read that area in full.
_Avoid_: risk flag, sensitive area

**Risk checks**:
The implementer's answers, in its commit message, to the questions its ticket's risk tags raise and to the three it always answers (inputs, existing paths, reuse); the correctness reviewer checks each one against the code.
_Avoid_: self-review, checklist

**In scope**:
Work the outcome needs (the ADR's in a run, the goal's in a goal session), or that sits in code the original tickets change or call directly. Added tickets don't widen it. Everything else is out of scope, however close it sits.
_Avoid_: in the batch, related, adjacent

**In-passing fix**:
An in-scope defect outside its ticket's own work that the implementer fixes on its ticket branch, test first, and lists in its commit for the final review to read.
_Avoid_: drive-by fix, out-of-scope note

**Added ticket**:
A ticket the run creates itself for in-scope work too big for an in-passing fix or the fix round, written from what the agent that found it reported, linked to the ADR or goal issue, put through intake like the others and built in a later batch.
_Avoid_: follow-up, spin-off

**Follow-up**:
A ticket in the tracker's backlog for work that is out of scope, or that only a person can do or decide; no run or goal session builds it, and one that needs a person is assigned to the user.
_Avoid_: TODO, tech-debt ticket

**Carry list**:
The batch's list of what it has to act on that no diff shows: items a handoff, the grilling or an earlier batch left for this work, and what implementers found but didn't fix. Each item names a ticket or `outside`, and before delivery it is resolved, made a finding, made an added ticket, filed as a follow-up or dropped.
_Avoid_: backlog, notes, TODO list

**Batch**:
The tickets delivered together through one batch branch per repository: a deliver batch, with one final review, or a quick batch.
_Avoid_: wave, release

**Quick batch**:
A batch of quick tickets only. The host's review bot reviews its pull requests, or a stand-in reviewer where there is none; it has no final review, and it may be open beside a deliver batch.
_Avoid_: quick track, light batch

**Stacked batch**:
A batch that branches from an earlier batch's reviewed head, once that batch's fix round is done, instead of waiting for it to merge. When the earlier batch merges, the stacked one takes the integration branch into its own.
_Avoid_: dependent batch, chained batch

**Heavy-job slot**:
One of a fixed number of places on the machine for a build, test run, typecheck, dependency install or dev server, worked out from installed memory and shared by every session and workspace on it. A command waits until it holds the slots it needs.
_Avoid_: lock, semaphore, worker

**Run**:
One `/deliver` invocation, from intake until the last queued ticket is delivered or the weekly cap stops it; it may deliver several batches, and tickets it doesn't reach wait for a later run.
_Avoid_: session, deliver session

**Delivered**:
Merged to the integration branch and running in the environment that branch deploys to, when it deploys anywhere.
_Avoid_: done, shipped, merged

## Goals

**Goal**:
An outcome the user sets for one session, which the orchestrator writes down at the start as a set of tickets, the furthest environment they must run in, and any checks that must pass there. The goal is reached when all three hold. A readiness goal ("production ready") becomes a gap list and a checklist first.
_Avoid_: objective, mission

**Goal session**:
A session running `pursue`. Its orchestrator drives one goal across days and talks to the user only at check-ins and when it is completely blocked.
_Avoid_: supervisor, goal run

**Check-in**:
A time the user comes into a goal session. The orchestrator gives a short status, then puts the open questions to the user one at a time, the one that unblocks the most work first.
_Avoid_: standup, sync

**Goal view**:
An optional pane beside a goal session's chat that shows the goal's state and open questions as they change. The user can answer a question there with a press, which reaches the orchestrator as the user's own answer. The goal session works the same without it.
_Avoid_: dashboard, status panel

**Goal issue**:
The tracker issue that holds a goal's statement and its done test; the goal's tickets are its children.
_Avoid_: epic, parent ticket

**Lane**:
The path a goal's ticket takes: the deliver lane, through a batch and its final review, or the quick lane. The orchestrator picks it at intake and records why. A quick ticket that turns out bigger or riskier moves to the deliver lane; nothing moves back.
_Avoid_: track, mode, tier

**Quick ticket**:
A small ticket with no risk tag that changes no API contract, schema, migration, auth path or shared code, and needs no decision the grilling didn't make: copy, styling, docs, config values, tests.
_Avoid_: trivial ticket, direct ticket

**Open question**:
A decision or an action only the user can make (a product ruling, a click in a pipeline's settings) that blocks part of a goal. The orchestrator writes it down with its context, the options and a recommendation, parks the work it blocks, carries on with the rest, and puts the questions to the user one at a time when they check in. Each of a run's stops is an open question in a goal session.
_Avoid_: blocker, stop

**Parked**:
Of a ticket or batch: waiting on an open question. The orchestrator works around parked work and never guesses an answer to unpark it.
_Avoid_: on hold, paused (a batch phase)

**Completely blocked**:
A goal session with nothing left that can move until the user answers or acts. It is the only state in which the session ends its turn to wait for the user; waiting for the next working day's budget is not one.
_Avoid_: stuck, stopped

**Merge authority**:
The user's permission for the orchestrator to vote on and complete pull requests into the integration branch. A goal session has it unless the user says otherwise; only a message that names it ends it, never an answer to some other question.
_Avoid_: merge consent, approval

**Paused goal**:
A goal the user paused with a message that names it. Nothing new starts and nothing wakes it, but check-ins still work. Interrupting a turn doesn't pause a goal.
_Avoid_: stopped goal, paused (a batch phase)

**Heartbeat**:
A prompt the goal session schedules for itself every 30 minutes, which wakes it when idle to check its state and carry on: relaunching hung or stopped work, resuming after a usage limit or a new working day.
_Avoid_: nudger, watchdog, keep-alive

**Merge round**:
The orchestrator completing every ready batch pull request of its goal back to back, backend first, so they share one deploy. A pull request that is ready waits for the next round.
_Avoid_: release train, merge window

**Daily pace**:
The share of the weekly usage limit a goal may spend per working day. It sets each day's cap; at the cap, running work finishes, nothing new starts except reviews by the second model, and the goal waits for the next working day.
_Avoid_: weekly cap (a run's), budget

**Mac-bound tool**:
A tool that a session on the devbox can call only while the desktop app on the user's Mac answers: the connectors the app passes in, the app's own tools and the browser tools. Slack, Linear and the usage reading are never Mac-bound for a goal session. A goal session never waits on a Mac-bound tool: work that needs one while the user is away becomes an open question.
_Avoid_: Mac connector, host tool

**Promotion**:
A pull request that moves the integration branch onto a later environment's branch, such as `main` onto `test`. In a goal session the orchestrator prepares it and makes it an open question; it never promotes on its own.
_Avoid_: release, deploy to test

## Branches

**Integration branch**:
The branch a project's batches merge into, named in the project's profile; it may be the project's development branch or a long-lived branch for one body of work.
_Avoid_: main, trunk, base branch

**Batch branch**:
The branch, one per repository, that collects a batch's tickets before the batch goes to the integration branch.
_Avoid_: intermediate branch, feature branch

## Checks

**Rung**:
One level of a repository's test ladder, which the profile names with its command and slots: targeted (one test file or class), affected (the affected tests), unit (the whole unit suite) and full (every check a batch must pass, browser and database tests included, partly in the host's pipelines where the profile says so).
_Avoid_: test level, full test run

**Affected tests**:
The tests that exercise the files a ticket changed, found from the code rather than picked by hand. An implementer runs them and the typechecks at the end of its ticket, in place of the unit rung.
_Avoid_: relevant tests, related tests

**Merge check**:
The unit rung and the typechecks run on the batch branch's head each time a ticket merges into it: the one whole-suite run a ticket gets, on the code that lands.
_Avoid_: post-merge test, gate

**Backfill**:
A command waiting for heavy-job slots that takes free ones out of turn, because its earlier runs say it will finish before the command first in line could start.
_Avoid_: queue jumping, priority

## Review

**Final review**:
The review of a whole batch on its batch branch by the correctness reviewer and the quality reviewer, followed by at most one fix round.
_Avoid_: gate, PR review

**Finding**:
An in-scope defect the final review has verified, with a severity; the fixer fixes it whether or not the batch wrote that code. An out-of-scope defect is a follow-up, not a finding.
_Avoid_: flag, issue

**Second model**:
The model that reviews: a model family other than Claude's, reached through the user's own subscription to it. Claude writes and fixes; the second model does the final review, the confirm pass, the stand-in's reviews and the reviews the user asks for. When the second model can't review (its limit is reached, its sign-in has expired, or there is no subscription yet), Claude reviews in its place.
_Avoid_: outside model, cross-model review, Codex (the tool, not the role)

**Spot check**:
A review by Claude of work the second model has already reviewed, a batch or a change `/code-review` reviewed, run when the user asks for one, to compare what each model finds. It reports to the user and changes nothing.
_Avoid_: shadow review, second opinion

## Roles

**Orchestrator**:
The session the user started, which runs the whole run or goal, owns its state files and is the only role that talks to the user.
_Avoid_: lead, coordinator

**Implementer**:
The agent that builds one ticket and answers its risk checks.
_Avoid_: builder, worker

**Correctness reviewer**:
The final-review agent that judges whether the batch does what its tickets and ADR say, without bugs.
_Avoid_: spec reviewer

**Quality reviewer**:
The final-review agent that judges the batch against a fixed quality bar of its own, whether or not the repository documents standards; "the existing code does it this way" is never a defence.
_Avoid_: standards reviewer, style reviewer

**Fixer**:
The agent that applies the final review's findings on the batch branch in the one fix round.
_Avoid_: implementer

**Continuation**:
A fresh agent of the same role that carries on an earlier agent's work from its worktree or fix branch, with the earlier brief and either one thing to do or the rest of the work; it takes the place of resuming an agent, which a workflow doesn't allow.
_Avoid_: resume, respawn, follow-up (a follow-up is a ticket)

**Quick implementer**:
The Sonnet agent that builds one quick ticket of a quick batch, and stops with NOT QUICK as soon as the ticket turns out to need the deliver lane.
_Avoid_: light implementer, junior implementer

**Stand-in reviewer**:
The agent that reviews a batch head in place of the host's review bot, when the bot skipped that head or the workspace has none; for a quick batch it is the only reader besides the tests.
_Avoid_: backup reviewer, CodeRabbit substitute

**Goal planner**:
The agent that turns a readiness goal into a gap list, a checklist that becomes the goal's done test, ticket drafts with a lane each, and open questions.
_Avoid_: spec planner (deliver-v1's), planner

**Tracker clerk**:
The Haiku agent that makes the tracker writes the orchestrator hands it as a list, so the whole issues a tracker echoes back stay out of the orchestrator's context.
_Avoid_: tracker agent, Linear agent
