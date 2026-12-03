---
status: accepted
---

# The assistant reads the user's calendars from published ICS links in its heartbeat, and expands repeats with its own code

Amends [0008](0008-assistant-session.md).

0008 planned to read the Outlook calendar through the Microsoft 365 connector in the sweeps. The connector needs a Global Administrator's consent, which the user's tenant hasn't given. The tenant does let a user publish their own calendar as an ICS link. The user keeps three calendars: work (Outlook), a family business (another Microsoft 365 tenant) and personal (iCloud), and each of them can publish one. The words are defined in the assistant's [glossary](../../skills/personal/CONTEXT.md).

## Decisions

- **Calendars are published links.** Each calendar the assistant reads is an ICS link in its config, with a short label. Anyone who has a link reads that calendar, so a link lives in the config file only: never in the repository, a prompt or a model's context. The work calendar is published at "titles and locations".
- **The heartbeat reads them, with no model.** The tick fetches each link, as it reads the devbox's sessions and goals. Reading a calendar takes no judgment, so the calendar leaves the sweep agents' brief.
- **Many calendars, merged into one.** An event in two calendars, by its UID, is one event that keeps both labels.
- **Only the work calendar makes days off.** Its all-day out-of-office days are the user's days off, replaced for the span read, as 0008 has it. Events in the other calendars show in the pane, the band and the brief, but a family business holiday doesn't stop the sweeps.
- **Two horizons.** Events in the next 14 days become agenda items, as 0008 planned. The heartbeat's merged copy covers the span the pane's month grid steps over, from the first of last month to the end of next month, so the grid has whole months without filling the agenda and the journal with every stand-up.
- **The judge sees each new or changed event once.** The heartbeat hands it to the sweep's judge with the current work and the open items; a recurring series goes once. A change is a new title: a moved event is the same event. The judge says whether the event relates to an open item or the current work, and whether it is a routine event. The pane links related ones both ways and draws routine ones quieter. Judging adds no to-dos and sets no reminders.
- **Repeats are expanded by our own code.** A standard-library expander covers the rules Outlook and iCloud emit, over the window the grid shows: daily, weekly, monthly and yearly repeats with an interval, weekdays, a count or an end date, skipped dates, moved occurrences, and Windows time-zone names. Its tests run against calendars written by hand in Outlook's and iCloud's shapes; it is checked once against the user's real calendars, and nothing from them is committed.

## Considered options

- **The Microsoft 365 connector**, as 0008 planned. It waits on admin consent, reaches only Microsoft calendars, and reads through a model in every sweep.
- **Sweep agents fetch the links.** That spends tokens on a fetch that needs no judgment, and puts the link in a model's context.
- **The `icalendar` and `recurring-ical-events` packages.** They handle every edge case, but they would be the repository's first dependency outside the standard library, which 0008 refused for `holidays`. The six-week window and the few rules a calendar app emits keep our own expander small.
- **The "all details" level.** It would give the pane a Join button and the judge each meeting's agenda, but whoever gets the link would read every meeting's body. To be reconsidered if the review finds the judge missing related meetings.

## Consequences

- If the work calendar's feed carries no out-of-office status, days off come only from the user's own marks.
- Outlook mail still waits on the connector's consent.
- Events are judged in a sweep, so a setup that sweeps no source, or an event that comes and goes outside working hours, is never judged.
- How soon a change shows depends on how often Outlook and iCloud refresh what a link serves, as well as on the sweep period.
