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
A day from Monday to Friday that is neither a public holiday in the user's holiday calendar nor a day off, one they marked or their calendar shows them out of office.
_Avoid_: business day, weekday

## Items

**To-do**:
Something the user has to do, either done or not. It may have a due time and a reminder, and one that came from a source links back to where it came from.
_Avoid_: task, action item

**Event**:
Something at a fixed time that the user attends, from their calendar or entered by them. It isn't done or undone; it passes.
_Avoid_: meeting, appointment, planned item

**Reminder**:
A time set on a to-do or an event at which the assistant tells the user about it. It is never an item of its own.
_Avoid_: alarm, nudge

**Waiting on**:
Something another person owes the user, such as an answer they asked for or a review of their pull request. The user doesn't act on it; it is kept so it isn't lost.
_Avoid_: delegated, pending, follow-up (a deliver term)

**Heads-up**:
Something that touches the user's current work but asks nothing of them. One from a source drops off after three working days; any heads-up goes when the user dismisses it.
_Avoid_: FYI, notification, alert

**Note**:
A thought the user jots down, with no time and no done state. The assistant counts notes as part of the user's current work.
_Avoid_: scratchpad (a Claude Code folder), memo

**Link**:
A reference the user wants close at hand, with no time attached.
_Avoid_: bookmark, resource

## Sources

**Source**:
A place the assistant reads for what needs the user: Slack, Linear, Outlook mail, Outlook calendar, and the user's other Claude sessions on the devbox.
_Avoid_: feed, integration, channel (a Slack word)

**Current work**:
What the assistant counts as the user's work right now: Linear issues assigned to them and in progress, the goals of their running goal sessions, the repositories of their active sessions, their notes, and topics they asked it to watch. A message is relevant when it touches the current work.
_Avoid_: focus, context

**Sweep**:
One pass over the sources for what is new since the last pass, made by a fresh, small agent whose result the assistant applies to the agenda.
_Avoid_: poll, scan, sync

**Morning brief**:
The assistant's account, at the start of each working day, of what the day holds and what came in since the last working day ended.
_Avoid_: digest, daily summary, standup
