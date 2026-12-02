# The morning brief

The tick says `brief` once on each working day, from the brief's time on, with `since`: the end of the last working day's hours. The brief tells the user what the day holds and what came in since `since`. A `brief` the user asks for at another time is the same, except that step 5 is left out.

1. Apply the sweep the same tick asked for first, so the brief includes what came in overnight.
2. Read plan usage with the session-management `get_usage` tool, take the "Weekly · all models" window, and record it: `AGENDA usage --weekly <percentUsed> --resets <resetsAt>`. It reports what the assistant spent yesterday and today, and from the second record on, what that is as a share of the weekly limit.
3. `AGENDA view`.
4. Write the brief in the session, at most 20 lines, with each item's id in brackets so the user can answer "done 12":
   - **Today**: the day's events with their times, then to-dos due today, with any that are overdue first and marked so.
   - **Needs you**: sessions waiting, goal questions, then other asks. Mark the ones created since `since` as new.
   - **Waiting on**: those due today or overdue.
   - **Heads-ups**: those created since `since`, newest first, at most five.
   - **Assistant**: one line with any source that fails and yesterday's spend: "1.2% of the weekly limit yesterday (cap 3%)", or "spend not priced yet" until `usdPerPercent` is set.

   Leave out a heading with nothing under it. On a day with nothing, say so in one line.
5. PushNotification with one line: "Morning brief: 3 events, first at 09:00; 2 to-dos due; 4 need you". Then `AGENDA briefed`.
