# The morning brief

The tick says `brief` once on each working day, from the brief's time on, with `since`: the end of the last working day's hours. The brief tells the user what the day holds and what came in since `since`. A `brief` the user asks for at another time is the same, except that step 5 is left out.

1. Apply the sweep the same tick asked for first, so the brief includes what came in overnight.
2. Read plan usage from this machine's own `claude`: `python3 <deliver's base directory>/scripts/usage.py --json`, where deliver is installed beside this skill (`<this skill's base directory>/../deliver`). Never use the desktop app's `get_usage` tool: it answers only while the user's Mac does (ADR 0010). Record the reading: `AGENDA usage --weekly <weekly> --resets <resetsAt>`. It reports what the assistant spent yesterday and today, and from the second record on, what that is as a share of the weekly limit. When it exits 4 (no reading) or the reading is `stale` (an older one standing in), skip the record: its percent is from `readAt`, and the spend would be priced up to now.
3. `AGENDA view`.
4. Write the brief in the session, at most 20 lines, with each item's id in brackets so the user can answer "done 12":
   - **Today**: the day's events with their times, then to-dos due today, with any that are overdue first and marked so.
   - **Needs you**: sessions waiting, goal questions, then other asks. Mark the ones created since `since` as new.
   - **Waiting on**: those due today or overdue.
   - **Heads-ups**: those created since `since`, newest first, at most five.
   - **Assistant**: one line with any source that fails and yesterday's spend: "1.2% of the weekly limit yesterday (cap 3%)", or "spend not priced yet" until `usdPerPercent` is set, or "spend not read" when step 2 was skipped.

   Leave out a heading with nothing under it. On a day with nothing, say so in one line.
5. `AGENDA briefed`. The brief doesn't push: it waits in the session, which the user reads on their phone through Remote Control.
