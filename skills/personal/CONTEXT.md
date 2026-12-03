# Assistant

The `assist` skill turns a long-running session on the devbox into an assistant session, which keeps the user's agenda from what they tell it and from the sources it reads. These are the words its playbook, scripts and views use.

## The session

**Assistant session**:
A session running `assist`. It keeps the agenda, applies sweeps and gives the morning brief, and it is the session the user talks to about what they have to do. One runs at a time; a new one takes the agenda over from the last.
_Avoid_: PA, supervisor, chief of staff, watcher

**Agenda**:
Every open item the assistant keeps for the user, ordered by when it needs them.
_Avoid_: inbox, to-do list, dashboard

**Working day**:
A day from Monday to Friday that is neither a public holiday in the user's holiday calendar nor a day off, one they marked or their work calendar shows them out of office.
_Avoid_: business day, weekday

**Working hours**:
The part of each working day in which the assistant sweeps its sources and pushes what can't wait. They are the assistant's hours, set a little wider than the user's own day so the morning brief is ready when it starts.
_Avoid_: office hours, the user's hours

## Items

**To-do**:
Something the user has to do, either done or not. It may have a due time and a reminder, and one that came from a source links back to where it came from.
_Avoid_: task, action item

**Event**:
Something at a fixed time that the user attends, from one of their calendars or entered by them. It isn't done or undone; it passes.
_Avoid_: meeting, appointment, planned item

**Routine event**:
An event that comes back on a schedule and asks nothing new of the user, such as a stand-up, lunch or a focus block. Not every recurring event is routine.
_Avoid_: recurring meeting, low priority

**Reminder**:
A time set on a to-do or an event at which the assistant tells the user about it. It is never an item of its own.
_Avoid_: alarm, nudge

**Waiting on**:
Something another person owes the user, such as an answer they asked for or a review of their pull request. The user doesn't act on it; it is kept so it isn't lost.
_Avoid_: delegated, pending, follow-up (a deliver term)

**Heads-up**:
Something the user should know that asks nothing of them: a message someone addressed to them, or news that touches their current work. One from a source drops off after three working days; any heads-up goes when the user dismisses it.
_Avoid_: FYI, notification, alert

**Note**:
A thought the user writes down, with no time and no done state. The assistant counts notes as part of the user's current work.
_Avoid_: scratchpad (a Claude Code folder), memo

**Link**:
A reference the user wants close at hand, with no time attached.
_Avoid_: bookmark, resource

## Sources

**Source**:
A place the assistant reads for what needs the user: Slack, Linear, Outlook mail, the user's calendars, and the user's other Claude sessions on the devbox.
_Avoid_: feed, integration, channel (a Slack word)

**Calendar**:
One of the user's calendars that the assistant reads, such as their work, personal or family business calendar, each with a short label. Their events are merged into one, and an event in two calendars is one event. The holiday calendar isn't one.
_Avoid_: feed, ICS, subscription

**Work calendar**:
The calendar whose out-of-office days are the user's days off. Events in the other calendars show, but never make a day off.
_Avoid_: main calendar, primary calendar

**Current work**:
What the assistant counts as the user's work right now: Linear issues assigned to them and in progress, the goals of their running goal sessions, the repositories of their active sessions, their notes, and topics they asked it to watch. A message is relevant when it touches the current work.
_Avoid_: focus, context

**Sweep**:
One pass over the sources for what is new since the last pass. Fresh agents read Slack, Linear and Outlook mail and judge what they find, along with each new or changed event; the heartbeat reads the devbox's sessions and goals, and the user's calendars, itself. The assistant applies the result to the agenda in one step.
_Avoid_: poll, scan, sync

**Journal**:
The record a review of the assistant reads: every change to an item and every sweep, with what became of each message the sweep found, kept for 90 days. It holds references and titles, never what a message says.
_Avoid_: audit trail, history

**Morning brief**:
The assistant's account, at the start of each working day, of what the day holds and what came in since the last working day ended.
_Avoid_: digest, daily summary, standup

## Keeping time

**Heartbeat**:
The assistant session's own prompt that wakes it to remind, sweep and brief: every sweep period while the user works, and otherwise once, at the next working morning.
_Avoid_: poll, timer, loop

**Quiet hours**:
Any time outside working hours, and all of a day that isn't a working day. Only reminders push then.
_Avoid_: do not disturb, off hours

**Push**:
A notification the assistant sends to the user's desktop and phone, for a reminder or for what can't wait until they look.
_Avoid_: alert, ping, notification (a heads-up is no push)

**Daily cap**:
The share of the account's weekly usage limit the assistant may spend in a working day. Past it, it sweeps once an hour.
_Avoid_: budget, quota

## The view

**Pane**:
The agenda and the user's current work, drawn beside the assistant session with the time and a calendar, what needs the user first, and a button for each change they make most.
_Avoid_: dashboard, second brain, panel, sidebar

**Band**:
One row above the prompt of every session on the devbox: whether the assistant runs, the next event, and what needs the user.
_Avoid_: status bar, banner

**Jot**:
An item the user adds from any session in their own words. When the words name a time, the assistant sets it.
_Avoid_: quick add, capture
