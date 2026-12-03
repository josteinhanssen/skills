# Prototype: the assist pane in three columns (throwaway)

This folder is a prototype, kept on the `prototype/assist-pane-columns` branch only. It never merges into main.

**The question.** Does the pane agreed on 3 Dec 2026 look right in the desktop app? It has three columns: When (the clock, a month, a day), Do (what needs the user) and Know (current work and the rest). The decisions behind it are in [ADR 0009](../../../../docs/adr/0009-calendars-from-published-links.md) and the glossary's Pane.

**How it was built.** A mod draws the view's test data moved to today, plus three made-up calendars, current work and spend. A switch draws the user's own `agenda.py view` instead, read only. A press only says what the real pane would do.

**Verdict (3 Dec 2026).** Build the three columns as drawn. What the rounds settled:

- **Row actions go under each item**, with a faint divider between items. At the end of the line they leave the right column no room.
- **A Button draws its children in its own style on desktop**, so a colour or background on Text inside a Button is lost. Each action is a muted coloured icon (✓ done, ◷ snooze, ✕ dismiss, › details) beside a dim plain Button. The Button takes the action's colour while the pointer is anywhere on the row (a hover `scope` per row). The month grid's colours sit on the day's Box, and the calendar's dot is a Text beside the day's Button.
- **A Button has no size.** The icon is caption size, and "Snooze 1 h" became "◷ 1 h".
- **A goal's or session's to-do links the words that name it** ("Goal prod-release", or the session's name) to the session's claude.ai page. That page opens the session in the desktop app. The goal's `owner` in its goal.json is the session id; the CLI's file for that session gives its sidebar name and `bridgeSessionId`. A pane can't open another session through the app's window tool, which opens only sessions its caller started.
- **Flexible boxes need `minWidth={0}`** or a title never truncates and pushes into the next column. Columns clip what still overflows, and source labels are capped.
- **The panel fill `#8080801a`** reads well in dark mode.
- **The pane scrolls as one.** A Box has no vertical scroll, so the When column scrolls away with the lists.
- **A clicked day lists the to-dos due that day with no time**, which the grid's dot marks.
- **Recent says its times in words**, not ISO.

To run it: copy the folder into a mods folder (or start `claude --plugin-dir <this folder>`) and run `/assist-prototype`.
