---
status: accepted
---

# Sessions on the devbox reach Slack, Linear and plan usage from the devbox, never through the Mac

The user starts sessions from Claude Desktop on their Mac, and the sessions run on the devbox over SSH. The app passes each such session its connectors (Slack, Linear, Notion, Figma, Claude Docs) and its own tools, and the Mac approves every call to them through a PreToolUse hook. While the Mac sleeps, each call waits about 35 seconds and fails with "PreToolUse hook did not respond before its timeout (host client may be unreachable)". Goal sessions run around the clock. At night their Slack and Linear calls failed, and a goal that couldn't read plan usage started nothing until morning, which once cost about 12 hours.

A night test on 11 December 2026 ran at 03:07 and 04:43 with the Mac asleep. Both times, the Slack plugin's MCP server on the devbox answered in about 5 seconds, and the Linear and Slack connectors passed in from the app failed after 35 seconds. MCP servers that the devbox runs itself don't go through the Mac's hook.

## Decisions

- **Slack and Linear come from MCP servers on the devbox.** These are the official Slack and Linear plugins (`plugin:slack:slack`, `plugin:linear:linear`), and the user signs in to each once on the devbox. Their tools have the same names as the connectors' tools (`save_issue`, `slack_read_thread`). Deliver looks a tracker tool up by its own name when the profile's full name isn't found, so it switches to them without a change.
- **The app's Slack and Linear connectors are hidden from devbox sessions, day and night.** `permissions.deny` in the devbox's `~/.claude/settings.json` names each connector's server id, which takes its tools out of every session on the machine, including running ones. That leaves one route, which behaves the same at 3 am as at noon. With both routes in view, a session could pick the Mac's after a compaction, and that is the call that stalls.
- **Plan usage comes from the devbox's own `claude`** (PR #31). `deliver/scripts/usage.py` reads the weekly window from a `claude -p` with a clean environment. A reading up to two hours old stands in when there is no new one. After that, a goal starts nothing new and raises an open question.
- **Any other Mac-bound tool is an open question while the user is away, never a wait.** These are the app's other connectors (Notion, Figma, Claude Docs), Chrome, computer use, the built-in browser, desktop scheduled tasks and the app's session tools. The app's own task-list and wrap-up tools fail the same way, and a goal session carries on without them.
- **The assistant follows.** Its morning brief reads usage with `usage.py`, and its pane's Context and its drafts use the devbox's servers. Its sweep reader already runs as a devbox `claude -p` with the devbox's own login (PR #29).

## Considered options

- **A devbox `claude -p` for every Slack and Linear call**, as the assistant's reader does. It works while the Mac sleeps, but every read becomes a subprocess with its own brief, and the orchestrator no longer reads the tracker itself. It stays where it already runs: the assistant's sweep.
- **The devbox's servers first, with the Mac's as a fallback.** Two Slack servers stay in view, and the fallback is the call that stalls.
- **Turning the connectors off per session in the app.** That setting is itself Mac-bound, and every new session starts with the connectors on again.
- **Waiting for the Mac.** That is how the 12 hours were lost.

## Consequences

- Notion, Figma and Claude Docs still come through the Mac. They serve interactive work. A goal that needs one at night raises an open question.
- A deny rule names the connector id of the user's current Claude account. Another account's connectors have other ids, and setup's check finds them.
- The plugins' sign-ins live on the devbox. When one expires, its tools fail in every session there, and the user signs in again on the devbox.
- A deny rule takes effect in running sessions at once, but a newly installed plugin reaches a session only when the session restarts. A connector is hidden only once the sessions it would leave without that service have the plugin.
- The workspaces' delivery profiles name the Linear plugin's server as the tracker's.
