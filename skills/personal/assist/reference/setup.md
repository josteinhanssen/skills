# assist setup

Writes the assistant's settings and checks what it can read. Run it before the first `/assist`, again when a connector is added or removed, and when the user wants to change a setting. `AGENDA config` prints the settings file's path, whether it exists, and the settings in effect.

## 1. The settings

Find the machine's timezone first (`timedatectl show -p Timezone`, or `/etc/timezone`). Then ask the rest in one round of numbered questions, each with its default as the recommendation. Each question says what the setting does, as below, and not only its value:

- **Working hours**: 07:30 to 18:00. These are the assistant's hours, not the hours the user works: on working days it sweeps the sources, and pushes anything but reminders, only inside them. The default runs half an hour to two hours past a usual 08:00–16:00 day, so the brief is ready before the user starts and the late afternoon's messages are still read. If the user's day is different, suggest half an hour either side of it.
- **The morning brief**: 07:45. It must fall inside working hours, since it follows the day's first sweep.
- **Holidays**: Norway's public holidays are built in and the default. For another country, the user gives an ICS file or URL of its public holidays; `"holidays": {"country": "NO", "ics": "<file or URL>"}` uses both.
- **Sweep period**: 15 minutes. It divides the hour: 5, 6, 10, 12, 15, 20, 30 or 60.
- **Daily cap**: 3% of the weekly usage limit per working day. Past it, sweeps run once an hour.

Write the file with the settings that differ from the defaults, plus `sources` (step 2) and `slack` (step 4). The user adds `calendars` (step 3) themselves. The file is JSON:

```json
{"sources": ["slack", "linear"], "slack": {"userId": "U01ABCDEF", "selfDm": "D01ABCDEF"}}
```

## 2. The connectors

A source is swept only when it is in `sources` and its connector is connected on claude.ai. Two parts of the assistant read the sources, and neither goes through the user's Mac, so both keep working while it is offline (ADR 0010):

- A sweep's reader, a `claude -p` of its own on the devbox (`reference/sweep.md`), signs in with the devbox's own login and gets the claude.ai connectors through it.
- The session itself drafts and fills the pane's Context through the devbox's Slack and Linear plugin servers, set up once per machine in deliver's `reference/setup.md`, **Slack and Linear on the devbox**. It never uses the Slack and Linear connectors the desktop app passes in: they answer only while the Mac does.

The sources and where each part reads them:

| Source | Connector for the reader | This session's server | Tools |
|---|---|---|---|
| `slack` | Slack | `plugin:slack:slack` | `slack_search_public_and_private`, `slack_read_channel`, `slack_read_thread`, `slack_send_message_draft` |
| `linear` | Linear | `plugin:linear:linear` | `list_issues`, `get_issue`, `get_notifications`, `list_comments` |
| `mail` | Microsoft 365 | none yet | its mail search |

Check each part on its own:

- **The reader's sign-in and connectors.** `env -i HOME="$HOME" PATH="$PATH" claude auth status | python3 -c 'import json, sys; print(json.load(sys.stdin)["loggedIn"])'` prints `True`. When it doesn't, ask the user to run `claude` in a terminal on the devbox and `/login` with the same account. Then `cd "$(mktemp -d)" && env -i HOME="$HOME" PATH="$PATH" claude mcp list` lists the connectors that login gets, such as `claude.ai Linear`, and whether each is connected. Put each source whose connector is connected in `sources`. For one that is missing, tell the user to connect it on claude.ai (Settings, Connectors).
- **This session's servers.** Search this session's tools with ToolSearch for the Tools column, and look for the plugins' names (`mcp__plugin_slack_slack__…`, `mcp__plugin_linear_linear__…`). When one is missing, follow deliver's setup for it.

After a change to either, start a new assistant session: a session loads its servers when it starts. The first sweep shows whether the reader reached each source: one it can't reach fails, with the reason.

Microsoft 365 needs two things only others can do, once:
- the Claude organization's owner enables the connector for the organization;
- a Global Administrator of the Microsoft tenant grants consent for it, even for reading. The administrator can do it without a Claude account; Anthropic's guide, [Set up the Microsoft 365 connector](https://support.claude.com/en/articles/12542951-set-up-the-microsoft-365-connector), has the steps.

Until both are done, `mail` stays out of `sources`, and the assistant runs on Slack, Linear, the devbox and the calendars. The calendars never need the connector (step 3). Once it works, the connector's mail tools must be named in `READ_TOOLS` in `scripts/reader.py`: the reader may call only the tools named there, so until then mail fails to read.

## 3. The calendars

The heartbeat reads the user's calendars itself, with no model, from links each calendar publishes as ICS (ADR 0009). It merges them, so an event in two calendars is one event with both labels. Events in the next 14 days become agenda items, and the pane's month grid reads every event from the first of last month to the end of next month. Only the **work calendar**'s all-day out-of-office days become days off.

A published link is a secret: anyone who has it reads the calendar. So the user publishes each calendar and puts the links in the settings file themselves. Never ask for a link in the session, and never print, log or commit one; `AGENDA config` shows only a link's host.

Tell the user how to publish each calendar:

- **Outlook** (the work calendar, or another Microsoft 365 tenant's): Outlook on the web, Settings → Calendar → Shared calendars → Publish a calendar. Pick the calendar, choose **Can view titles and locations**, Publish, and copy the **ICS** link (not the HTML one).
- **iCloud**: Calendar on the Mac, the calendar's Share (Control-click it in the list, Share Calendar…), tick **Public Calendar**, and copy the link it shows. A `webcal://` link is read as `https://`.

Then they add one line per calendar to the settings file (`AGENDA config` prints its path), with a short label each and `"work": true` on the one whose out-of-office days are their days off:

```json
"calendars": [
  {"label": "work", "ics": "<the Outlook ICS link>", "work": true},
  {"label": "personal", "ics": "<the iCloud link>"}
]
```

When they say it's done, `AGENDA calendars` reads every calendar at once and prints, for each label, whether it was read and how many events it holds from the first of last month to the end of next month, and the days off it found. A calendar that fails says why, by its label. The next beat takes the reading into the agenda. A link that stops working fails twice before the session says so, and the last copy it served stands in meanwhile. How soon a change in the calendar shows depends on how often Outlook or iCloud refreshes what the link serves, as well as on the sweep period.

## 4. The user's Slack ids

The Slack sweep needs the user's member id, to find mentions, and the channel of their direct messages to themselves, where they write notes to the assistant.

1. Ask the user to send the word `assist` to themselves in Slack.
2. Search for it with `slack_search_public_and_private`. The result's author is the user's member id (it starts with `U`), and its channel is the self-DM (it starts with `D`).
3. Write both to `slack` in the settings.

## 5. The view

The view is a Claude Code mod in this skill's `view/` folder.

- **The pane**, beside the assistant session (the right sidebar in the desktop app), in three columns when it is wide. **When** has the time, the date and week, the event in progress or the next one, and a month: today filled, days off tinted, and a dot on each day with something in it, in its calendar's colour. Pressing a day lists it below the month; today's list runs around a line for now. **Do** has a card with the first item that needs the user, its buttons and arrows to the next, then the lists that need the user. **Know** has the current work (goals, the Linear issues assigned to the user and in progress, and the sessions at work), the other lists, the sources' state, what the assistant spent today and the last changes. Every row has its actions under it, and a goal's or session's to-do links its name to that session's page, which opens it in the app. A press says what it did, with Undo, for a minute. The card's **Context** reads its Linear issue (status, description, latest comments) or Slack thread through the session's own connectors and shows it in the card; nothing of it goes into the agenda or to the model. Narrower, the time is a strip over Do and Know with no month, and narrower still, everything is one column.
- **The band**, above the prompt of every session on the machine: whether the assistant runs, the next event, and what needs the user, with a button that opens the pane there.
- **`/jot <words>`**, in any session: adds a to-do, or a note, link, waiting-on or heads-up with `note:`, `link:`, `waiting:` or `heads-up:` first. A to-do or waiting-on is marked in the agenda for the assistant session, which reads the words for a time at its next beat, and the view wakes it so that beat comes now. While no assistant runs, the jot waits in the agenda for the next one (`reference/assistant.md`, The view). **`/assist-view`** opens the pane in any session.

It reads `agenda.py view` every 30 seconds while an assistant session holds the agenda, every 5 minutes before one does, and after each press. Done, dismiss, delete, snooze, wake and undo run `agenda.py` with no model turn; a draft goes to the assistant session as the user's words, and only its own pane offers one. When waking an item or undoing a close leaves a reminder that hasn't gone out, the view wakes the assistant session, so the reminder gets its wake. While the pane is drawn, it reads the Linear issues in progress through the session's Linear connector every 5 minutes.

Offer it once; it's the user's choice. With their yes, on the devbox, add the installed skill's `view` folder to `CLAUDE_CODE_PLUGIN_DIRS` in the `env` block of `~/.claude/settings.json`, merged into what is there (several folders are separated by `:`):

```json
"env": { "CLAUDE_CODE_PLUGIN_DIRS": "~/.claude/skills/pursue/view:~/.claude/skills/assist/view" }
```

Use the path the skill is installed at. The view runs the skill's own `scripts/agenda.py` with `python3`. Sessions started after the change load it. A terminal session watches the folder and reloads the view when a new version of the skill is installed; a session the desktop app hosts loads the new version when it next starts. On a machine with no agenda the band stays quiet.

## 6. Check

`AGENDA config` and `AGENDA clock` run without a refusal and show the settings the user chose, and `AGENDA calendars` reads each calendar the user added. Tell the user, in a few lines, what the assistant will read and when it sweeps and briefs. Say that it runs best in the desktop app's Code tab on the devbox, on Sonnet, and that pushes reach their phone only while Remote Control is on for the assistant session; `/assist` asks about both. With the view installed, `claude plugin validate <the view folder>` passes, and `/assist-view` in a new session opens the pane.
