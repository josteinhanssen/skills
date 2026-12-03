---
status: accepted
---

# An assistant session keeps the user's agenda in a file on the devbox and reads its sources in fresh sweeps

The `assist` skill turns a long-running session on the devbox into an **assistant session**. It keeps the user's **agenda**: to-dos, events, waiting-ons, heads-ups, notes and links, with reminders set on to-dos and events. It fills the agenda from what the user tells it and from its **sources**: every Slack channel, Linear, Outlook mail and calendar, and the user's other Claude sessions on the devbox. It shows the agenda in mods, gives a morning brief each working day, and pushes only reminders and what can't wait. The words are defined in the assistant's [glossary](../../skills/personal/CONTEXT.md).

## Why

- The user works across Slack, Linear, Outlook and several Claude sessions at once, goal sessions among them that wait on the user for days, and wants one place that says what to do now.
- Pursue already worked out how a session stays alive for weeks: a heartbeat that renews itself, and state in a file that a mod reads. The assistant reuses that instead of a hosted service. It needs no Stop hook like pursue's: it ends every turn and waits for its heartbeat or the user.

## Decisions

- **The agenda is a file.** `~/.local/state/assist/agenda.json` is owned by `agenda.py`. The session, the sweeps' results and the mod's presses all change it through that script, under a lock. One assistant session runs at a time, and a new one takes the agenda over from the file, so losing a session loses nothing.
- **Sweeps are fresh agents.** Every 15 minutes in working hours two agents read what is new in each source since the last sweep and return items that `agenda.py apply` applies in one step. Haiku filters, and Sonnet judges what becomes an item: every message someone addresses to the user, and what touches their current work. The session's context holds the conversation, not the sources, and it runs on Sonnet. Deliver v2 showed that cost is context size times calls.
- **Read and draft.** The assistant reads its sources and drafts Slack replies. It sends nothing in the user's name unless the user asks for that one action. It never answers another session for the user: a message it sends arrives labelled as its own, and pursue takes rulings and merge authority only from the user. An item for a session that waits links to it.
- **Mods, not an artifact.** A pane beside the assistant session shows the agenda. A band in every devbox session, from a mod loaded at user level, shows counts, the next event, and whether the assistant is down. `/jot` adds an item from any session. Simple presses (done, snooze, dismiss) write through `agenda.py` with no model turn; presses that need judgment go to the session as the user's words.
- **An item keeps a line, not the message.** An item from a source holds a one-line summary and a link. A source ref belongs to one item for as long as the agenda keeps it: a sweep that sees the ref again updates an open item's times, such as a meeting that moved, and leaves a closed item closed, so a dismissed heads-up doesn't come back. Items the user entered never close by themselves, heads-ups among them; items from a source close when the source shows them done. Closed items and expired heads-ups are deleted after 30 days.
- **A journal for review.** `journal.jsonl` beside the agenda keeps 90 days of item changes and applied sweeps, each sweep with what became of every candidate the reader found. It holds refs, ids and titles, like the agenda, so agents can later check what the assistant caught and how soon without the sweep folders, which go after two days because they hold message text.
- **Budget.** At most 3% of the weekly limit per working day; past it, sweeps drop to once an hour. Outside working hours nothing runs but reminders: the heartbeat becomes one job at the next working morning, and each reminder in between gets a job of its own.
- **Working days are configurable.** A config file holds the holiday calendar. Norway's rules are built in and the default; other users give an ICS file or URL. Days off come from the user's own marks and from out-of-office days in their calendar, kept apart: a sweep replaces the calendar's days for the span it read, so a cancelled day off goes away. The scripts use only the standard library.

## Considered options

- **An artifact with a live database as the agenda.** Pinned on claude.ai, it would show and edit on every device. Rejected for now: the session isn't told of edits made on the page, so it would see them only a sweep later, and a script with tests is easier to trust than a remote store. A read-only copy for the phone can come later.
- **One session that reads its sources itself.** Its context would fill within a day or two, compaction would drop items, and each turn would cost more.
- **Scheduled tasks that start a fresh session per sweep.** The user wants one session to talk to, and desktop scheduled tasks run on the Mac and can't be created from a devbox session.
- **Passing the user's answers on to goal sessions.** Pursue would have to accept answers it didn't get from the user, which weakens the guard [0005](0005-goal-sessions.md) puts on rulings and merge authority.
- **A Slack copy of each reminder**, as a scheduled message to the user. Slack would deliver it whatever happens to the devbox, but every reminder would arrive twice.
- **The `holidays` package.** It covers about 150 countries, but it would be the repository's first dependency outside the standard library.
- **An outside watchdog** that restarts a dead assistant session. Deferred, as in 0005; the band says when the assistant is down.

## Consequences

- The Microsoft 365 connector only searches mail and calendar, so an email draft is text in the session for the user to paste. Connecting it needs a Global Administrator of the tenant to consent once, even for reading, and the Claude organization's owner to enable it. Until then the `sources` setting leaves mail and calendar out and the assistant runs on Slack, Linear and the devbox.
- The plan reports usage for the whole account, in whole percent, so the assistant's share is estimated. At each morning brief the session records the weekly percent; the tokens in every transcript on the machine between two records, priced at API rates, say what a percent costs, and the assistant's own transcripts say what it spent. Usage on other machines makes a percent look cheaper, so the estimate errs high.
- A session on the devbox sees only the devbox's sessions. Whether one waits for the user comes from the CLI's per-process files in `~/.claude/sessions/`, which outlive their processes, so the assistant checks that the process is alive. Goal sessions are found through the workspace list pursue keeps in `~/.cache/deliver/slots/goal-workspaces`.
- Reminders fire from one-shot session crons, which die with the session. A reminder that fell due while the session was down fires when it comes back, marked late. No press sets a reminder. A to-do or waiting-on jotted with `/jot` is marked in the agenda, under the agenda's own lock, and the next tick hands it to the assistant session, which reads its words for a time, sets it and runs the heartbeat again so the reminder gets its wake. The view wakes the assistant so that tick comes now: in the assistant session with the wake prompt, and from another session with a message the engine marks as the view plugin's. That message carries no words of the user's, and the playbook acts on it only when it is the wake prompt. A jot made while no assistant runs waits in the agenda for the next one. Waking an item from a snooze or undoing a close can leave a reminder that hasn't gone out; the view then wakes the assistant the same way.
- A push reaches the phone only with Remote Control on, so the assistant turns it on for its own session.
- The band reads the agenda every 30 seconds in every session while an assistant holds it, one `agenda.py view` each time.
- An item holds no text from its source, so the session's context stays small. When the user wants more, the card's Context reads the item's Linear issue or Slack thread through the session's connectors at that moment, with no model turn, and draws it in the pane only.
- The skill is built in three stages: the agenda script, the playbook, then the mod after a prototype of the pane. The prototype drew three layouts; the pane puts the first item that needs the user and the rest of today on top of the full lists, and the prototype is kept on the `prototype/assist-pane` branch. The first week of use measures what a sweep costs, and the cap is set again from that.
