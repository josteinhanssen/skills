# assist setup

Writes the assistant's settings and checks what it can read. Run it before the first `/assist`, and again when a connector is added or removed. `AGENDA config` prints the settings file's path, whether it exists, and the settings in effect.

## 1. The settings

Find the machine's timezone first (`timedatectl show -p Timezone`, or `/etc/timezone`). Then ask the rest in one round of numbered questions, each with its default as the recommendation:

- **Working hours**: 07:30 to 18:00. Sweeps run and pushes other than reminders go out only inside them, on working days.
- **The morning brief**: 07:45. It must fall inside working hours, since it follows the day's first sweep.
- **Holidays**: Norway's public holidays are built in and the default. For another country, the user gives an ICS file or URL of its public holidays; `"holidays": {"country": "NO", "ics": "<file or URL>"}` uses both.
- **Sweep period**: 15 minutes. It divides the hour: 5, 6, 10, 12, 15, 20, 30 or 60.
- **Daily cap**: 3% of the weekly usage limit per working day. Past it, sweeps run once an hour.

Write the file with the settings that differ from the defaults, plus `sources` (step 2) and `slack` (step 3). The file is JSON:

```json
{"sources": ["slack", "linear"], "slack": {"userId": "U01ABCDEF", "selfDm": "D01ABCDEF"}}
```

## 2. The connectors

A source is swept only when it is in `sources` and the session has its connector. Look for each connector's tools with ToolSearch:

| Source | Connector | Tools |
|---|---|---|
| `slack` | Slack | `slack_search_public_and_private`, `slack_read_channel`, `slack_read_thread`, `slack_send_message_draft` |
| `linear` | Linear | `list_issues`, `get_notifications`, `list_comments` |
| `mail`, `calendar` | Microsoft 365 | its mail search and calendar tools |

Put each source whose connector is there in `sources`. For one that is missing, tell the user to connect it on claude.ai (Settings, Connectors) and start a new assistant session afterwards; a session loads its connectors when it starts.

Microsoft 365 needs two things only others can do, once:
- the Claude organization's owner enables the connector for the organization;
- a Global Administrator of the Microsoft tenant grants consent for it, even for reading. The administrator can do it without a Claude account; Anthropic's guide, [Set up the Microsoft 365 connector](https://support.claude.com/en/articles/12542951-set-up-the-microsoft-365-connector), has the steps.

Until both are done, `mail` and `calendar` stay out of `sources`, and the assistant runs on Slack, Linear and the devbox.

## 3. The user's Slack ids

The Slack sweep needs the user's member id, to find mentions, and the channel of their direct messages to themselves, where they write notes to the assistant.

1. Ask the user to send the word `assist` to themselves in Slack.
2. Search for it with `slack_search_public_and_private`. The result's author is the user's member id (it starts with `U`), and its channel is the self-DM (it starts with `D`).
3. Write both to `slack` in the settings.

## 4. Check

`AGENDA config` and `AGENDA clock` run without a refusal and show the settings the user chose. Tell the user, in a few lines, what the assistant will read and when it sweeps and briefs. Say that it runs best in the desktop app's Code tab on the devbox, on Sonnet, and that pushes reach their phone only while Remote Control is on for the assistant session; `/assist` asks about both.
