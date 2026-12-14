# skills

Reusable Claude Code skills. Install with the skills.sh CLI:

```bash
npx skills add josteinhanssen/skills
```

Skills live under `skills/<category>/<name>/SKILL.md`, the layout the installer expects, and are linked into `~/.claude/skills/`. The words the skills use are defined in the glossaries that [CONTEXT-MAP.md](CONTEXT-MAP.md) lists; decisions about their design are in [docs/adr/](docs/adr/).

| Skill | Purpose |
|---|---|
| `engineering/code-review` | Review a branch, uncommitted work or a colleague's pull request on two axes, the repository's standards and the spec it came from. The second model reviews both when it can, Claude when it can't, and a spot check compares the two. A fork of Matt Pocock's skill |
| `engineering/deliver` | Take the ADR and tickets from a grilling session to the integration branch and its dev deploy with sub-agents: Opus builds and checks its own risks, one strong review per batch |
| `engineering/pursue` | Drive a goal the user sets ("get all of this deployed to test", "get this integration production ready") to its environment without the user: write the missing tickets, build them through deliver batches and quick batches, merge in rounds, and gather open questions for check-ins |
| `personal/assist` | A long-running session on the devbox that keeps the user's agenda (to-dos, events, waiting-ons, heads-ups, notes, links) from what they tell it and from Slack, Linear, Outlook mail, their published calendars and their other Claude sessions, reminds them, briefs them each working morning, and says what to do now, in a pane beside it and a band in every session; `/jot` adds to it from any session |

## code-review: the fork

`skills/engineering/code-review/` is a fork of Matt Pocock's `code-review` ([mattpocock/skills](https://github.com/mattpocock/skills), commit `793bb19`), under the MIT licence in its own `LICENSE`. It keeps his two axes, Standards and Spec, his smell baseline and his rule that the two reports are never merged. ADR 0011 adds three things:

- **The second model reviews both axes** through deliver's `codex.py review --role-file`, which gives Codex each axis's instructions from `axes/`. Codex reads a worktree at the head: a snapshot commit of the user's checkout, uncommitted work included, or a pull request's head. It reads in its read-only sandbox. ADR 0011 rejected a read-only reviewer for deliver, whose reviewers prove findings by running them, but these two axes read the code and the spec and run nothing. Claude reviews an axis when the second model can't, with the same instructions, and each report names its model.
- **A spot check** runs Claude on a change the second model reviewed and reports which findings each model raised alone. It changes nothing.
- **A colleague's pull request**, by number, URL or branch, on GitHub or Azure DevOps, forks included. The user's checkout stays as it is, and the skill posts nothing to the pull request unless the user asks.

Install it like the other skills here, by copy, over the copy that `npx skills add mattpocock/skills` put at `~/.agents/skills/code-review/`, and delete its `code-review` entry from `~/.agents/.skill-lock.json`:

```bash
rsync -a skills/engineering/code-review/ ~/.agents/skills/code-review/
```

Without that entry, `npx skills update` leaves the fork alone. `npx skills add mattpocock/skills --skill code-review` would still overwrite it.

## assist: design

The user starts `/assist` in a session on the devbox, and it becomes the assistant session, which runs for weeks. It keeps the user's agenda: to-dos, events, waiting-ons, heads-ups, notes and links, with reminders set on to-dos and events. It fills the agenda from what the user tells it and from its sources (every Slack channel, Linear, Outlook mail, the user's published calendars, and the other Claude sessions on the devbox). It shows what to do now in a pane beside the session and a band in every devbox session, gives a morning brief each working day, and pushes only reminders and what can't wait. ADRs [0008](docs/adr/0008-assistant-session.md) and [0009](docs/adr/0009-calendars-from-published-links.md) record the decisions; the words are in the assistant's [glossary](skills/personal/CONTEXT.md).

It was built in three stages: the agenda script, the playbook (the heartbeat, sweeps, reminders and the brief), and the view (the pane, the band and `/jot`), after a prototype of the pane kept on the `prototype/assist-pane` branch.

### The session

`/assist setup` writes the settings, checks which connectors the session has, and finds the user's Slack ids. `/assist` claims the agenda, turns Remote Control on so pushes reach the phone, and makes the heartbeat. From then on the session acts on its heartbeat and on what the user tells it ([reference/assistant.md](skills/personal/assist/reference/assistant.md)).

- **The heartbeat** is a session cron job that runs `agenda.py tick`. It recurs every sweep period while the user works. Outside working hours it is one job at the next working morning, and each reminder in between gets a one-shot job of its own (a wake), so a weekend costs a few turns rather than hundreds. The tick reads the devbox's sessions and goals, and the user's calendars, itself and says what is left: reminders to push, sessions newly waiting on the user, sources to sweep, the morning brief, and cron jobs to make. With nothing to do it exits 0 and the turn ends without a message.
- **A sweep** runs in two fresh agents that share a folder in the state directory: a Haiku reader collects what is new in each source since the last sweep, and a Sonnet judge decides what becomes an item ([reference/sweep.md](skills/personal/assist/reference/sweep.md)). The judge also sees each new or renamed calendar event once, and each repeating series once, and marks it routine or names the open item or current work it relates to; the pane draws routine events quieter and links a related event and its item both ways. The session applies their result with `agenda.py apply` and sees only counts, so its context stays small. The folder keeps message excerpts and is deleted after two days.
- **Notes to self.** What the user writes to themselves in Slack becomes an item, with a reminder or a URL when the words give one.
- **The morning brief** comes after the first sweep of each working day: today, what needs the user, waiting-ons due, new heads-ups, and the assistant's spend ([reference/brief.md](skills/personal/assist/reference/brief.md)).
- **Spend.** The plan reports usage for the whole account, in whole percent. At each brief the session records the weekly percent; the tokens in every transcript on the machine between two records, priced at API rates, say what one percent costs, and the assistant's own transcripts say what it spent. Past the daily cap, sources are swept hourly. Usage on other machines makes the estimate err high.
- **Calendars** are links the user publishes as ICS (work Outlook at "titles and locations", another Microsoft 365 tenant, iCloud), each in the `calendars` setting with a label. The tick fetches them about once a sweep period, before it locks the agenda, and keeps the last copy each link served for when a fetch fails. It expands repeats with its own code (`ics.py`, `repeats.py`) and merges the calendars by event into `calendars.json` beside the agenda: titles and times from the first of last month to the end of next month, which `calendars.window()` reads, and which `agenda.py view` merges into the pane's month grid with the agenda's own events, each event once with its calendars' labels. Events in the next 14 days become items, an item the calendar closed opens again when its event comes back, and only the work calendar's all-day out-of-office days become days off. A calendar that fails a second reading in a row is told once, by its label. A link is a secret: it stays in the settings file, and `config` shows only its host ([0009](docs/adr/0009-calendars-from-published-links.md)).
- **Outlook mail** comes through the Microsoft 365 connector, which a Global Administrator of the tenant must approve once, even for reading. Until then `mail` stays out of the `sources` setting and the assistant runs on Slack, Linear, the devbox and the calendars.

### The view

The view is a Claude Code mod in `view/`, installed by adding that folder to `CLAUDE_CODE_PLUGIN_DIRS` on the devbox (`/assist setup` offers it; [reference/setup.md](skills/personal/assist/reference/setup.md), step 5).

- **The pane** opens beside the assistant session by itself, and `/assist-view` opens it in any session. Wide, it has three columns. When has the time, the next event, a month with a dot on each day that holds something, and the day picked in it (today around a line for now). Do has a card with the first item that needs the user (overdue, sessions waiting, today's to-dos, asks) and those lists. Know has the current work (goals, Linear issues in progress, sessions at work), the other lists, the sources, today's spend and the last changes. Each row has its actions under it, its source's name links to the item there, and a goal's or session's to-do links to that session's page. A press says what it did, with Undo, for a minute. The card's Context reads the item's Linear issue or Slack thread live through the session's connectors and shows it in the card only.
- **The band** above the prompt of every session says whether the assistant runs, the next event, and what needs the user.
- **`/jot <words>`** adds a to-do from any session, or a note, link, waiting-on or heads-up with `note:`, `link:`, `waiting:` or `heads-up:` first. A to-do or waiting-on is marked in the agenda, the assistant's next beat reads the words for a time and sets it, and the view wakes the assistant so that beat comes now. While no assistant runs, the jot waits in the agenda for the next one.

Done, dismiss, delete, snooze, wake and undo run `agenda.py` with no model turn; when waking an item or undoing a close leaves a reminder that hasn't gone out, the view wakes the assistant. A draft goes to the assistant session as the user's words, and only its own pane offers one. The assistant acts on a message from another session only when the engine marks it as the view plugin's and it is the wake prompt. The view reads `agenda.py view` every 30 seconds while an assistant holds the agenda. Its tests run with `claude plugin test skills/personal/assist/view`, on a fixture `make_fixture.py` builds through the CLI.

### The agenda

`scripts/agenda.py` owns the agenda, a JSON file in `~/.local/state/assist/` that only the user can read. The session, the sweeps' results and the mod's presses all change it through the script, under a lock. Every command prints JSON; a refused request says why on stderr, exits 2 and changes nothing.

| Command | What it does |
|---|---|
| `add <kind> <title>` | adds a to-do, event, waiting-on, heads-up, note or link, with `--due`, `--remind`, `--start`/`--end`, `--url`, `--text`, and `--source`/`--ref`/`--link` for one from a source. One from a source keeps its title and link, not the message's text. A source ref belongs to one item, so adding it again finds that item |
| `edit`, `attach`, `done`, `dismiss`, `snooze`, `reopen`, `delete` | change an item; `attach` records another source for it, and `snooze <id> none` wakes it |
| `apply <file or ->` | a sweep's result: items to add, each with any other sources it was seen in, sources to attach, source refs that show items done, the calendar's days off for a span, and how far each source was read. A ref already held updates an open item's times and leaves a closed one closed. Malformed, the result is refused whole; an item the user deleted meanwhile is skipped. It never closes an item the user entered |
| `view` | the open items in sections (overdue, today, sessions, asks, waiting, heads-ups, upcoming), the next event, snoozed items, notes, links, watched topics, the sources and the failing ones, the log, and whether the assistant is up |
| `due`, `reminded` | reminders whose time has come, marked late when they're over ten minutes past their time or their snooze, and recording that one went out |
| `prune` | expires heads-ups from sources after three working days and deletes what has been closed for 30 days |
| `claim`, `beat` | one assistant session at a time; another takes the agenda over once the first one's process is gone, or with `--force` |
| `clock`, `briefed`, `off` | working day, working hours, quiet for pushes, whether the morning brief is due and when the last working day ended; recording the brief; the user's days off |
| `watch`, `unwatch` | topics that count as the user's current work |
| `tick` | the heartbeat: reads the devbox's sessions and goals and the calendars, prunes once a day, and says what the session does now; exits 10 when that is anything |
| `calendars` | reads every calendar now and says, by label, whether it was read, how many events it holds, and the days off it found; the next tick takes the reading in |
| `heartbeat recurring\|once\|none` | records the cron job that is the heartbeat; `none` records that the session deleted its heartbeat and wakes |
| `sweep-input <sources>` | makes a sweep's folder and writes its input: how far each source was read, the user's Slack ids, their current work (topics, notes, goals, the devbox's sessions), and the open items from those sources |
| `usage --weekly --resets` | records the account's weekly usage, prices a percent from the last record, and reports the assistant's spend yesterday and today |
| `config` | the settings in effect |

The settings are in `~/.config/assist/config.json`: timezone, working hours, the brief's time (inside working hours), the sweep period (a divisor of the hour), the daily cap, the sources sweeps read, the user's Slack ids, the calendars' links, and the holiday calendar. Norway's holidays are built in and the default; anyone else gives their country's public holiday calendar as an ICS file or URL (`"holidays": {"ics": "<file or URL>"}`). Its repeats are expanded as the user's calendars' are, and a holiday calendar with an event or rule this can't read is refused rather than guessed at. A URL's copy is kept a week and used when a fetch fails. The scripts use only the standard library. Run the tests with `for t in *_test.py; do python3 $t; done` in `scripts/`.

## pursue: design

At the end of a grilling the user says what they want done, for example "act as orchestrator and get Amedia production ready", or types `/pursue <goal>`. The session becomes a goal session. It writes the goal down as tickets, the furthest environment they must run in, and checks that must pass there, all held in a goal issue. It writes the tickets that are missing and puts each in a lane, then drives them there over days. It talks to the user only at check-ins, and when nothing at all can move without them. ADR [0005](docs/adr/0005-goal-sessions.md) records the decisions.

Before this skill, two MemoryPage sessions ran this way by hand. One ran six deliver batches and a quick track across four compactions, on the user's "act as a supervisor and get all of this fixed … only stop if you really need me". Each worked the method out again from deliver's playbook and the user's prose.

### The flow

1. **The goal.** The session writes down the statement in the user's words, the environment, the checks, and the merge authority. A readiness goal gets an Opus planner first, which drafts a gap list, a checklist (the done test), tickets and open questions.
2. **Lanes.** A ticket is quick when it has no risk tag, is about 100 production lines or less, touches no contract, schema, migration, auth path or shared code, and needs no new decision. Every other ticket takes the deliver lane.
3. **Batches.** Deliver-lane batches run deliver's `run.md` from a root of their own, with Opus implementers, risk checks and the final review. Quick batches use Sonnet implementers and no final review. Up to two batches build at once in separate areas, with no more tickets building than the machine has heavy-job slots (deliver's Memory, below). A batch that needs an earlier one stacks on its reviewed head.
4. **The review bot first.** Before a batch pull request opens, the CodeRabbit CLI reviews the branch, and a fixer handles what it found, so CodeRabbit's threads on the pull request don't cost an extra CI run. A Sonnet stand-in reviews a quick batch when CodeRabbit is rate-limited.
5. **Merge rounds.** Ready pull requests land together, at least two hours apart and backend first, so they share one deploy. The session votes and completes under the user's merge authority. A deploy that fails twice gets its merge reverted.
6. **Promotion.** It's prepared, then put to the user as a question: the test environment is shared, and a promotion carries everyone's `main`.
7. **Open questions.** Every one of deliver's stops becomes a question that parks only what it blocks. At a check-in the user gets a status of up to 15 lines, then the questions one at a time, each with context and a recommendation.
8. **Staying alive.** A Stop hook in the skill's frontmatter catches a turn that ends too early. A heartbeat every 30 minutes, a session cron job, relaunches hung or stopped work, and resumes after a usage limit or the daily pace's wait. The pace defaults to 20% of the weekly limit per working day.
9. **The goal view (optional).** A Claude Code mod in `pursue/view/` draws a pane beside the chat, in Claude Desktop's right sidebar: the goal, the open question with a button per option and the recommended one marked, the batches, the next merge round, usage against the cap, and recent events. It reads `goal.py view` every 15 seconds while the goal is live and again after each goal or deliver script, so the pane is current between check-ins. A press sends the answer as a prompt in the user's name rather than writing it into `goal.json`, so the orchestrator applies it the same way as an answer typed in the chat: ticket comments, briefs, `brief.md`. The mod runs where the session runs, so for Claude Desktop on a Mac with sessions on a devbox it goes on the devbox. `/pursue setup` offers it.

### Commands

| Command | What it does |
|---|---|
| `/pursue <goal>`, or the user's own sentence | the whole goal, resumable from `.deliver/goals/<slug>/` |
| `status` in a goal session | the status and the open questions, one at a time |
| `/pursue setup` | the goal roles, the profile's Goals section, the allow rule for merge authority, the review bot's CLI, and the goal view on the user's yes |
| `/pursue-view`, with the goal view loaded | opens the goal view again |

## deliver: design

The session that ran the grilling and wrote the ADR and the tickets runs `/deliver <ADR or tickets>`. From then on it only stops when it needs the user. It checks each ticket against a bar and fixes the tickets in the tracker. It builds them one or two at a time onto a batch branch, reviews the batch once in depth, merges it into the integration branch, and watches the deploy.

### Why it looks like this

The previous version (tag `deliver-v1`) planned a batch, then wrote a spec per PR that settled every judgment before a small-model implementer typed it. On the ATE-488 batch (2026-09-24/25) that merged nine PRs with no defects found after merge, but it cost about 33M weighted tokens per merged PR and ran into the user's 5-hour and weekly limits. Sub-agent cost by role:

| Role | Agents | Weighted | Share of sub-agents |
|---|---|---|---|
| Spec planner | 14 | 284.8M | 70% |
| Implementer | 10 | 50.7M | 12% |
| Gate review and confirm passes | 17 | 27.0M | 7% |
| Batch planner and plan review | 2 | 16.2M | 4% |
| PR review, both axes | 31 | 16.5M | 4% |
| Other (grilling exploration, UI critique) | 11 | 13.2M | 3% |

The spec planners wrote each change in full, pinned it by hash, measured mutation probes and replayed it, and then the implementer did the same work again. PR review, the part that most looked like a cost worth cutting, was 4%. What made everything expensive was context size times calls. Planners carried 534k tokens of context on every call, and the orchestrator 509k across 526 calls. Weighted tokens here are input 1×, cache read 0.1×, cache write 2×, output 5×.

So the grilling is the plan. The decisions a spec used to make, the implementer now makes and records; review moves from per PR to per batch; and every agent's context stays small. ADR [0001](docs/adr/0001-deliver-builds-from-tickets.md) records the trade: the pre-code gate did find real defects (a measured deadlock, a token-policy hole), and those now have to come from risk-tag tests or the final review. ADR [0002](docs/adr/0002-implementers-check-their-own-risks.md) replaced the per-ticket Haiku reviewer with risk checks the implementer answers itself. ADR [0003](docs/adr/0003-agents-run-in-workflows.md) runs every agent in a workflow, so the batch shows in the background tasks as it runs. ADR [0004](docs/adr/0004-fix-in-scope-file-the-rest.md) has agents fix in-scope defects while they hold the context, so follow-ups stop feeding the next run.

### The flow

1. **Budget.** The orchestrator reads plan usage from the machine's own `claude` (`scripts/usage.py`), so a run on the devbox can read it while the user's Mac sleeps. It proposes a weekly cap, and the user agrees once.
2. **Intake.** Every ticket gets checked against the bar (behavioural acceptance criteria, blocking edges, one repository, risk tags, out of scope, an ADR link, about 400 production lines) and fixed in the tracker. Tickets group into batches of up to 6 tickets or about 2,500 production lines. A carry list starts with what the batch must act on that no diff will show.
3. **Per ticket.** A fresh implementer builds from the batch head, answers the risk checks for its tags plus inputs, existing paths and reuse, and commits with `Decisions:`, `Risk checks:` and `In passing:`, the in-scope defects it fixed on the way (about 200 production lines per ticket at most). `merge-ticket.sh` merges the ticket into the batch branch and prints its actual size. What it found and didn't fix goes on the carry list, with a full draft for in-scope work too big to fix.
4. **Final review.** The integration branch is merged in and the full tests run, database-backed ones included. A correctness reviewer and a quality reviewer read the whole batch in parallel, starting from the risk checks and the carry list. Every in-scope defect is a finding, whoever wrote the code. In-scope work too big for the fix round becomes an added ticket for a later batch of the same run; only out-of-scope work and what needs a person become follow-ups.
5. **Fix round.** One fixer, one round, fixing every finding of up to about 200 lines. It reports any ticket Decision a fix replaced, and the PR description and the tickets' done comments carry those. The orchestrator reads the delta. A confirm pass runs after a Blocking finding, or when the fixer's work outside the batch's code passes about 150 lines or touches a risk area.
6. **Deliver.** One batch PR per repository with the profile's strategy (merge commit or squash), CI, the vote, a check that the merged tree is the reviewed tree, the deploy watched to success, and a close that runs once: tickets done, worktrees and databases removed, and a cost row.

The session stops for the user only for a product or scope question, anything past the integration branch or touching secrets or shared databases, a finding that would change the ADR, a CI run or deploy that fails after its one fix attempt, and the weekly cap.

### Roles

| Role | Model | Scope | Tools |
|---|---|---|---|
| Orchestrator | the user's session | the whole run | everything; reads the tracker |
| Implementer | Opus 5.5, high | one ticket and its risk checks | files, shell, skills |
| Correctness reviewer | Opus 5.5, xhigh | the whole batch | read, shell, write in its own scratch worktree; returns its findings |
| Quality reviewer | Opus 5.5, xhigh | the whole batch, against its own fixed bar | read, shell; returns its findings |
| Fixer | Opus 5.5, high | the one fix round, or one CI or deploy failure | files, shell, skills |
| Tracker clerk | Haiku 5.5, medium | a numbered list of tracker writes | the tracker's tools; no files or shell |
| Review wrapper | Haiku 5.5, low | one review on the second model, while its switch is on | told to run only `codex.py review` and return what it prints |

The models and efforts above are the defaults, set in each role agent's frontmatter. The profile's Agents table changes them for a workspace, and `--model <role>=<model>` and `--effort <role>=<effort>` change them for one run. `scripts/workflow.py settings` shows what each role runs on and where each value came from, and the cost row of a batch that ran a role off its default names that role. No role but the tracker clerk gets MCP servers, and none spawns another agent. Each runs in a workflow the orchestrator launches for its step (`deliver <slug> · ATE-543`, `deliver <slug> · final review`), which shows its agents, with their models, in the background tasks. A workflow agent can't be resumed, so going back to one means a continuation: a fresh agent of the same role with the earlier brief, its worktree as it stands, and either one thing to do or the rest of the work. The clerk exists so that the whole issues a tracker echoes back after each write land in a throwaway Haiku context instead of the orchestrator's. The quality reviewer's bar covers reuse, size, module depth, named smells and error handling that hides failures. It applies whether or not a repository documents standards, and "the existing code does it this way" is never a defence.

Setup copies the role agents into each workspace, so a skill update doesn't reach them on its own. Every run starts with `scripts/agents.py check`, which compares them with the installed templates, and `update` rewrites the ones that differ and keeps each one's Profile section. Three MemoryPage batches ran the ADR 0004 playbook with the agents from before it, and none of their implementers fixed anything in passing.

### Slack, Linear and usage from the devbox

ADR [0010](docs/adr/0010-slack-linear-and-usage-from-the-devbox.md) keeps sessions on the devbox working while the user's Mac sleeps. The desktop app passes a devbox session its connectors, and every call to them goes through the Mac, so at night they fail after 35 seconds. A night test showed MCP servers that run on the devbox answering normally.

- **Slack and Linear** come from the official plugins' servers on the devbox (`plugin:slack:slack`, `plugin:linear:linear`), signed in once there. The app's Slack and Linear connectors are hidden from devbox sessions with deny rules in `~/.claude/settings.json` (deliver's setup, Slack and Linear on the devbox). The tools keep their names, so deliver finds the tracker's by name.
- **Plan usage** comes from the devbox's own `claude` (`scripts/usage.py`), in goal sessions, deliver runs and the assistant's morning brief.
- **Anything else that needs the Mac** becomes an open question in a goal session while the user is away, never a wait.

### Reviews on a second model

ADR [0011](docs/adr/0011-reviews-on-a-second-model.md) moves every review to Codex, on the user's ChatGPT subscription, while Claude orchestrates, implements and fixes. Reviews were about a sixth of a week's Claude limit, and a reviewer from the writer's own model family shares its blind spots. It is built switched off: until the user signs in and turns the machine's switch on, every review runs on Claude as above.

- **One switch per machine.** `scripts/codex.py on` and `off` keep it in `~/.config/deliver/second-model.json`, for every workspace and session on the machine. `on` refuses until the CLI is installed and every sign-in is warmed up and, with one sign-in, until the parallel test has passed (setup's The second model). `codex.py status` shows which model reviews now, and why.
- **A wrapper keeps the workflow view.** `workflow.py render` puts the final review's reviewers, the confirm pass and the stand-in on Codex when the switch is on and Codex can review. Each runs as a Haiku agent labelled `<label> · <model>` that starts `codex.py review` and returns Codex's findings. The wrapper is no installed agent: its prompt comes from `templates/second-model/`, so no workspace needs a new agent file, and a session that started before the switch went on can run it.
- **Codex gets the role's brief.** `codex.py` runs `codex exec` with the installed role agent's instructions, Profile section included, the orchestrator's brief, and an output schema, then renders Codex's JSON into the role's findings format under a `Reviewed by:` line. Codex works in worktrees of its own at the reviewed head, inside its run's directory, in its workspace-write sandbox, and runs builds and tests through the heavy-job slots. The review runs under a supervisor of its own, so the wrapper only waits on it, nine minutes per call, and a continuation picks up the same run. `codex.py` also saves the report, and the orchestrator saves the findings from that file, not from the wrapper's copy.
- **Claude reviews when Codex can't.** A usage limit, an expired sign-in or a failed run makes the wrapper return one `SECOND MODEL UNAVAILABLE` line, and the Claude reviewer of that role reviews in the same workflow without asking. A usage limit is remembered until the window that ran out resets, and an expired sign-in until the user signs in again on that home, so later reviews go straight to Claude. An expired sign-in is a line under Needs you in a run, and an open question in a goal session. At a goal's daily cap a Codex review still starts, but a Claude review in its place waits for the next working day.
- **Findings carry their model.** `save-report.py --reviewed-by` adds the model's line to a Claude reviewer's findings, and Codex's carry their own. `findings.py` tallies the fixer's verdicts per model (fixed, disputed, too big), which a batch's cost row records with Codex's own weekly reading. A spot check, when the user asks, runs Claude's reviewers on a Codex-reviewed batch and reports the difference without touching the batch.

### Context, not effort

ADR [0012](docs/adr/0012-context-not-effort.md) answers "would lower effort save usage?" with a measurement. From 9 to 14 December 2026, on the devbox, goal sessions spent 28.7% of the week, implementers 22.4%, fixers 16.9%, interactive sessions 10.4% and ad-hoc subagents 10.2%. Output, the part effort changes, was 9–15% of each. Re-reading context was most of the rest: a goal session's median prompt was 275k, and it paid that on every wake.

- **Efforts stay.** Implementers at medium would save 1–2% of the week from the role whose checking keeps work away from the fixer.
- **Workspaces compact at 300k.** A workflow agent takes its session's window, whatever its frontmatter says, so a goal session and its agents share one. A compacted goal session reads its state before its next step and relaunches nothing still running.
- **Read-and-report subagents run on Sonnet** in goal sessions; drafts, diagnosis and code stay on the session's model.
- **`scripts/week.py`** prints this machine's split by session kind and agent role for any window, the weekly one by default, and the orchestration per delivered ticket. Sessions on another machine count in the weekly reading but not in the split. The check on 2026-12-23 compares the week from 16 December with the week before.

### Cost controls

- `autoCompactWindow: 300000` in each deliver workspace's `.claude/settings.local.json` (ADR 0012). Re-reading context is most of every role's cost, and a goal session pays its whole context on every wake. Workflow agents take their session's window, so the workspace shares one. It was 500000 from ADR 0004 until reviews moved to Codex.
- Efforts stay where they are. Output, which is what effort changes, was 9–15% of what each large role spent; `scripts/week.py` shows the split for any window.
- Agents are fresh per ticket or per batch and report in under 300 words, except the final reviewers, whose report is their findings (under 900); the orchestrator never reads a transcript, and `save-report.py` copies the findings from the reviewers' transcripts so the orchestrator doesn't retype them.
- An explicit `tools` list per agent keeps MCP tool definitions out of every call. The tracker clerk is the exception: it inherits the session's tools with the local ones disallowed, and runs on Haiku.
- One or two tickets at a time, each from the batch head: no rebases, grants or locks.
- `autoContinueAtUsageLimit: true` lets a batch wait out a 5-hour limit; the weekly cap stops it.
- `scripts/cost.py` appends one row per batch to `.deliver/costs.md`: weighted tokens per ticket, an Opus-equivalent figure that prices Haiku and Sonnet turns at their share of Opus, the weekly percentage per ticket (a reading that counts every session on the account), follow-ups per ticket, Codex's weekly percentage per ticket, and the findings per model with the fixer's verdicts. Its Slug cell names the model that did each review while the second model's switch is on. Its `--markdown` output gives each row's peak context and the correctness reviewer's. The target is 12M weighted per ticket or less over the first three batches.

### Memory

Every build, test run, typecheck, dependency install and dev server runs through `scripts/slot.py`, directly or through `run-quiet.sh`, and waits for one of the machine's heavy-job slots (ADR [0006](docs/adr/0006-heavy-jobs-wait-for-a-slot.md)). Every session and workspace on the machine shares them.

- The count comes from installed memory: 75% of it, less 8 GiB for the sessions, Docker and the desktop, in slots of 4 GiB. That's 3 slots on the 30 GiB devbox, 6 with its second stick, and 1 on a 16 GB Mac. `slot.py count` prints it, and `DELIVER_SLOTS` sets it instead.
- A command takes one slot, the profile's Slots for its rung, or more when its last runs peaked higher, or when two of its rung's last five did. `slot.py status` shows who holds each slot, who waits, and the last runs with their peak memory.
- The goals on a machine together build no more tickets at once than there are slots (`goal.py capacity`). A plain run builds a second ticket only when there is more than one.
- The first in line takes its slots all at once, and a short rung run behind it may **backfill**: take free slots out of turn when its earlier runs say it ends before the first in line could start. No command starts while the load average is at the core count.

It came from 2026-11-30, when seven agents from a goal and a deliver run tested at once on the devbox. Four Vitest runs in turn reached 12 to 13 GB, and the box stopped answering for half an hour.

### Where tests run

ADR [0007](docs/adr/0007-tests-run-where-they-cost-least.md) spends the slots on runs that find something new:

- An implementer runs its targeted rung while it builds and, at the end, its **affected rung**: the tests that exercise the files it changed (`scripts/affected.py`), or the unit rung when it changed shared code. Quick implementers and fixers do the same.
- The **merge check** runs the whole unit rung on every merged head, so each ticket gets one whole-suite run, on the code that lands.
- A batch's full rung runs in the host's validation pipelines where the profile names them, beside the final review and the local bot review; only what the pipelines don't cover runs on the machine.
- Agents run rungs by name (`run-quiet.sh --rung <repository> <rung>`), so a rung's runs share one label and its history.

On 2026-11-30 three goals' heavy commands waited 1,932 minutes for a slot and ran for 281. Whole-suite runs took three quarters of the slot time, and targeted runs, the TDD loop, waited ten minutes each.

### Commands

| Command | What it does |
|---|---|
| `/deliver <ADR \| tickets> [--into <branch>] [--model <role>=<model>] [--effort <role>=<effort>]` | the whole run, resumable from `.deliver/state.json` |
| `/deliver status` | prints the batch from the state file, no model work |
| `/deliver setup` | writes or migrates the project profile, installs the role agents, checks the two settings |

### Trials

**1. `ate-488-b1` (Memerix backend, 2026-09-25).** Three small tickets (ATE-514, ATE-516 and ATE-500's backend half, about 110–150 production lines each) went through one batch PR to dev: 6.01M weighted tokens, 2.00M per ticket. The target is 12M; the old flow's last full batch cost 41.6M per ticket. Weekly usage went from 85% to 86%.

| Role | Agents | Weighted | Opus-eq | Share (opus-eq) |
|---|---|---|---|---|
| Implementer | 3 | 1.74M | 1.74M | 32% |
| Ticket reviewer (Haiku) | 3 | 0.76M | 0.19M | 3% |
| Final review, both axes | 2 | 0.92M | 0.92M | 17% |
| Fixer | 1 | 0.78M | 0.78M | 14% |
| Orchestrator | — | 1.82M | 1.82M | 33% |

What it taught the skill:

- The harness refuses a Write of a report-like file from a sub-agent ("Subagents should return findings as text"). It stopped both final reviewers' `findings-*.md` and let the ticket reviewers' `flags/*.md` through. Final reviewers now return their findings as their report, and the orchestrator saves them.
- The Haiku ticket reviewers flagged nothing on all three tickets, while the quality reviewer found four Should-fix issues. One of them, a duplicated test helper, was within the Haiku reviewer's checks. Its checks now also cover test helpers, a rule written in several places, and the profile's naming and API rules. The next batch decides whether it stays.
- The orchestrator made 80 calls, and its context grew from 79k to 253k tokens. Most of the growth was its own reasoning and tool inputs; the tracker's echoes of whole tickets were about 19k.
- Claude Code's permission check refuses the orchestrator's own vote on the batch PR as self-approval, whatever consent the state records. That is now a designed stop, with the by-hand completion named in the profile.
- The weekly cap now stops new tickets only, so merged tickets always reach delivery. Plan usage reads in whole percents, so the cost row takes the weekly delta per batch.
- The final reviewers moved from high to xhigh effort. They are the last check before dev and 17% of the cost; the implementers stay at high until a batch shows a need.
- Smaller fixes: the intake size bar counts production lines only, `verify-merge.py` recognises .NET `*.Tests` projects, `sweep.py` accepts a branch the host already deleted, and `cost.py` finds the session from the agent ids.

**2. `ate-488-b2` (Memerix backend, 2026-09-25 to 2026-09-28).** ATE-494's partner-order intake, split into six tickets (ATE-521 to ATE-526), went through one batch PR (PR 5919) to dev: 21.88M weighted tokens, 3.65M per ticket, 3.43M Opus-equivalent. Weekly usage per ticket is an estimate, about 0.6%: the end reading was taken after a weekend of other use. ATE-526's implementer alone used 4.19M on a 1,350-line diff.

| Role | Agents | Weighted | Opus-eq | Share (opus-eq) |
|---|---|---|---|---|
| Implementer | 6 | 10.74M | 10.74M | 52% |
| Ticket reviewer (Haiku) | 6 | 1.72M | 0.43M | 2% |
| Final review and confirm pass | 3 | 3.15M | 3.15M | 15% |
| Fixer | 1 | 2.06M | 2.06M | 10% |
| Orchestrator | — | 4.19M | 4.19M | 20% |

What it taught the skill:

- The Haiku ticket reviewer raised one flag in six tickets and twice wrote no flag file. The final review found four defects in diffs it had read, and a Blocking race whose other half was outside every diff. It is dropped (ADR 0002). Implementers answer risk checks, and the correctness reviewer checks the answers.
- Knowledge from outside the diff had nowhere to go: the handoff's follow-ups and the implementers' out-of-scope notes were carried by hand, and the final review named only part of them. The carry list holds them, and every item is ruled on before delivery.
- Two tickets built side by side collided in a shared test count. Implementers keep new tests to their own classes and rows, and each brief names the ticket building alongside.
- The SQL Server tests never ran: the full rung skipped 17 to 19 of them, and a brief said "only if you need SQL Server". The profile now names database-backed tests, a brief assigns a database outright for a concurrency or migration ticket, and the final full run uses a batch database.
- The batch PR was completed by hand as a squash again, which took the ticket commits and their Decisions off `main`. Memerix now squashes on purpose, and the PR description carries the Decisions or links to them.
- A second session resumed b2 while the first was still watching its deploy, and closed it. `state.py` now records the owning session and refuses writes from another until it claims the batch, and the close runs only once.
- Scripts: `sweep.py` run outside a repository exited 0 and now fails; `merge-ticket.sh` prints each ticket's actual size and flags overruns (b3's first tickets came in at 1.6 times their estimates); `sweep.py --worktree` removes a reviewer's worktree; `state.py show` prints the weekly readings by name. `cost.py` takes agent ids as a string, list or map.
- The orchestrator retyped about 900 words of findings three times, and spent turns on reports the harness re-sent hours later. `save-report.py` copies findings from the transcript, and a re-sent report gets one line. The tracker's echo of each ticket on every state change stayed, at about 2.5k tokens a move.
- The batch's end reading of weekly usage is now taken at green CI, before the user's merge and the deploy wait.

**3. `ate-488-b3` (Memerix backend, 2026-09-28).** ATE-501's partner webhook push, split into four tickets (ATE-535 to ATE-538), went through one batch PR (PR 5926) to dev: 10.67M weighted tokens, 2.67M per ticket, 2.49M Opus-equivalent. Weekly usage went from 91% to 92%. The final review found 0 Blocking, 9 Should-fix and 5 Nits, and one fixer fixed all 14 in one round. The playbook changes from b2 were written while this batch ran. The scripts were installed mid-run and the playbook after it.

| Role | Agents | Weighted | Opus-eq | Share (opus-eq) |
|---|---|---|---|---|
| Implementer | 4 | 3.17M | 3.17M | 32% |
| Ticket reviewer (Haiku) | 4 | 0.95M | 0.24M | 2% |
| Final review, both axes | 2 | 1.55M | 1.55M | 16% |
| Fixer | 1 | 1.89M | 1.89M | 19% |
| Orchestrator | — | 3.11M | 3.11M | 31% |

What it taught the skill:

- The Haiku reviewer's last batch: 4 flags on 4 tickets, all about documented 401 and 403 answers. It missed a send loop on the auth ticket that never failed, and three duplicated helpers. Given the same five named writers and race questions, it answered neither by name, while the Opus correctness reviewer answered all four with SQL Server measurements. ADR 0002 stands.
- The fix round replaced three ticket Decisions, and the ticket comments in the tracker, which the squash PR linked to, still described the old design. The fixer now reports `Decisions replaced:`, and the PR description and the done comments carry them.
- Tracker echoes were again the orchestrator's largest context cost: 83% after intake and one ticket, and two auto-compactions over the run. A Haiku tracker clerk now makes every tracker write.
- The test-database recipe failed three ways: `sqlpackage` wasn't on the agent's PATH, a failed import left a half-migrated database behind, and every import needed a migration marked as applied by hand. Setup now turns a multi-step recipe into one script that stops at its first failure, and checks every profile command in the agent's shell.
- `sweep.py --host azure-devops` without `--org` printed "PR ?", kept everything and exited 0. It now needs the host arguments, which the profile gives on a Sweep line, and it stops with exit 1 on an answer it can't read.
- b2's state held a made-up phase (`deploying`) and a confirm reviewer under the wrong key. `state.py` now refuses a phase outside the table and a key that looks like a misspelling.
- Estimates taken from per-file counts of existing code ran 1.0 to 1.6 times low; intake multiplies them by 1.4.
- Smaller: the orchestrator's notes held a copy of a profile line that changed mid-run, so notes now point at profile lines instead. The weekly readings are recorded after `init`, not into the previous batch. A Decision relayed between two running tickets goes on the carry list; b3's relayed Decision became a quality finding.

**4. `ate-488-b4` (Memerix backend and frontend, 2026-09-28 to 2026-09-29).** ATE-518 and ATE-496, split into four slices (ATE-543 to ATE-546), went through a backend batch PR (PR 5942) and a frontend one (PR 5943) to dev: 16.27M weighted tokens, 3.25M per ticket. It was the first batch with the frontend repository. It ran on the user's Team account, where weekly usage went from 0% to 19%, 3.8% a ticket, so its weekly figure doesn't compare with the personal plan's rows. The final review found 0 Blocking, 6 Should-fix and 13 Nits, and the fix round fixed all 19. The tracker couldn't be written from that account, so the batch queued its 38 tracker writes, and a clerk on the personal account sent them after the close.

| Role | Agents | Weighted | Opus-eq | Share (opus-eq) |
|---|---|---|---|---|
| Implementer | 5 | 6.99M | 6.99M | 43% |
| Final review, both axes | 2 | 3.18M | 3.18M | 20% |
| Fixer | 2 | 3.49M | 3.49M | 21% |
| Orchestrator | — | 2.61M | 2.61M | 16% |

What it taught the skill:

- On the Team account, Linear was a local MCP server that nobody had signed in to. The run went on with pasted tickets, provisional ids (`ATE-496-BE1`) and a queue file for the writes, and run.md now has that mode ("Tracker offline"). The clerk still hasn't run inside a batch.
- Agents now hand their report back through a `SubagentHandback` tool call, and `save-report.py` found neither reviewer's report. It reads those calls first now.
- The frontend path had three gaps. The frontend scratch worktree never ran `npm ci`. The Jest-only unit rung doesn't typecheck, so a type break between two frontend tickets built side by side would have reached the final review. Two full rungs running at once crashed a Jest worker. Step 3 now runs the setup rung in each scratch worktree, the merge checks add a typecheck when the unit rung doesn't compile, and full rungs run one repository at a time.
- One implementer's risk check called paths "serialised by the lock" that no test raced. The correctness reviewer measured two of them on SQL Server and found both broken. Risk-check answers now say "not tested" where the implementer reasoned from the code, and the correctness reviewer starts with those.
- The fixer died on the 5-hour limit (HTTP 429) instead of waiting, because `autoContinueAtUsageLimit` covers only the main session. A second fixer, briefed from `git log`, finished without redoing work. run.md now respawns an agent that dies on the limit after the reset, and that respawn doesn't use up its one respawn. The fixer also used `git stash`, whose stack every worktree of a repository shares. Agents no longer use it.
- `merge-ticket.sh` counted a moved block twice. ATE-518 read 393 production lines against an estimate of 150. Counted once, it is 318, and 75 of them are moved. The rest of the code it moved was rewritten on the way.
- The vote was refused as self-approval a third time. The Memerix profile now says batch PRs are completed by hand, so step 1 doesn't ask for merge consent and step 7.3 goes straight to the by-hand message.
- The orchestrator never compacted and peaked at 84% of 300k with no tracker echoes. Its own reads of run.md, the handoff, the profile and the plan took it to 55% before the first merge.

### History

`deliver-v1` (tag) is the plan, spec, run and close design with its seven trials, from the wave-N baseline through hygiene-2, and the lessons each one fed back into the skill. Read it with `git show deliver-v1:README.md`. The ATE-488 figures above are that design's last measurement.

### Repository layout

```
CONTEXT-MAP.md             the glossaries and how their contexts relate
CONTEXT.md                 the words deliver and pursue use
docs/adr/                  design decisions
skills/engineering/code-review/
  SKILL.md                 the two-axis review, on Codex or Claude, and the spot check
  axes/                    the Standards and Spec instructions both models get
  agents/openai.yaml       interface shim for the installer
  LICENSE                  the upstream skill's MIT licence
skills/engineering/deliver/
  SKILL.md                 commands, words, principles
  agents/openai.yaml       interface shim for the installer
  reference/               run, status and setup playbooks
  templates/               the profile, the four role agents, the tracker clerk, the three goal roles, and the second model's wrapper prompt, briefs and output schema
  workflows/               the workflow script every spawn point renders from
  scripts/                 state file, workflow renderer, agent check, ticket merge, merge verification, sweep, cost, the weekly usage split, report saver, quiet runner, heavy-job slots, usage reader, the second model's reviews and switch, the findings tally, and their tests
skills/engineering/pursue/
  SKILL.md                 commands, words, principles, and the Stop hook in its frontmatter
  agents/openai.yaml       interface shim for the installer
  reference/               the goal playbook and setup
  scripts/                 goal state (questions, cap, merge rounds, lock, heartbeat, event log, the view's document) and the Stop hook
  view/                    the goal view, an optional Claude Code mod: manifest, hooks module and its test, state contract
skills/personal/
  CONTEXT.md               the words the assistant uses
  assist/SKILL.md          commands, words, principles
  assist/agents/openai.yaml  interface shim for the installer
  assist/reference/        the assistant session, sweeps, the morning brief and setup
  assist/scripts/          the agenda: its command line, settings, the clock and working days, items, sweeps and their input, upkeep, ownership, current work, the heartbeat, the devbox's sessions and goals, spend, the view's document, and their tests
  assist/view/             the view, a Claude Code mod: manifest, hooks module (reading the agenda, drawing, wiring) and its test, the fixture and the script that makes it, state contract
```
