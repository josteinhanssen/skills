# Prototype: the assist pane (throwaway)

This folder is a prototype, kept on the `prototype/assist-pane` branch only. It never merges into main.

**The question.** What should the pane beside the assistant session look like, and how dense should it be?

**How it was built.** A mod that draws the agenda from a fixture of `agenda.py view` (Wed 2 Dec 2026, 10:40, names made up) in three layouts, switched by a bar at the top. Presses change only the pane's own state and say which `agenda.py` command they would run.

- **A, Sections**: every section as a dense list, one row per item, with the actions revealed on hover.
- **B, Focus**: one item at a time in a Now card with its actions and keys, the rest of today as a timeline, and the other sections folded.
- **C, Inbox**: tabs (needs you, today, waiting, heads-ups, later, kept), a source filter and a card per item.

**Verdict (3 Dec 2026).** B on top of A. The real pane opens with B's Now card and the rest of today, then A's dense sections below. C's tabs hide too much for a pane you glance at.

To run it: copy the folder into a mods folder (or start `claude --plugin-dir <this folder>`) and run `/assist-pane-prototype`.
