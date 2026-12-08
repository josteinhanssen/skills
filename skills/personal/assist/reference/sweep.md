# A sweep

The tick names the sources whose sweep is due: Slack, Linear and Outlook mail. It reads the devbox's sessions and goals and the user's calendars itself. Slack is read through search, which covers every channel the user can see; reading each channel would cost a call per channel on every sweep. Two fresh agents do the work, so the session's context holds none of it: a Haiku reader that collects what is new, and a Sonnet judge that decides what becomes an item. They work in a folder that `agenda.py` makes for the sweep, and the session applies the result in one step. The reader is a `claude -p` of its own on the devbox, with the devbox's login and connectors: the session's connectors come through the desktop app on the user's Mac and fail while it is offline (ADR 0008). The judge only reads the folder, so it is an agent of the session.

1. `AGENDA sweep-input <sources>`. It prints `dir`, the sweep's folder, with `input.json` in it, and `events`, how many calendar events wait for the judge.
2. `AGENDA read DIR`, with the Bash call's timeout at 600000; it stops the reader after 8 minutes. It runs the reader with its brief, `reference/reader.md`, and prints the reader's one-line `reply`, or `error` when it failed, `wrote`, whether it wrote `result.json`, and `candidates`, how many it found.
3. When `wrote` is false, skip the judge and take step 4's failure path with `error` as the reason; the events wait for the next sweep. Otherwise, when `candidates` or `events` is above 0, launch the judge: the Agent tool with `model: "sonnet"`, description "assist sweep: judge", and the judge's brief below with `DIR` filled in. Wait for its reply of up to four lines.
4. `AGENDA apply DIR/result.json`. When it refuses, send the refusal to the judge (SendMessage to its agent id) to fix the file, and apply again. When it refuses a second time, or the reader wrote no `result.json`, mark the sources failed: write `{"swept": {"<source>": {"ok": false, "error": "<the reason, one line>"}}}` to `DIR/failed.json` and run `AGENDA apply DIR/failed.json`, so the journal still gets what the reader found. When `apply`'s `failed` shows a source at 2, tell the user in one line that it has failed twice in a row, and why.
5. Write each `urgent:` line of the judge's reply in the session and push it. Sweeps run only in working hours, so these aren't quiet.
6. Items the judge added may carry reminders, such as a note the user sent themselves. Run `AGENDA tick` once more and act on what it prints as the Heartbeat says, leaving out `sweep` and `brief`, which this turn is already doing.

The folder keeps message excerpts, so nothing from it goes into the session, the agenda or a reply beyond an item's one-line title. `sweep-input` deletes folders older than two days. `apply` copies into the journal what a review needs from the folder first: the folder's name, when the sweep started, where each source started reading and how it went, and each candidate's ref, time, `why` and the item that holds it, never its text.

## The judge's brief

> You judge what the assist skill's sweep found. Read `DIR/input.json` (the user's current work is `work`, their open items are `open`), `DIR/candidates.json` and `DIR/result.json`. Decide for each candidate whether it becomes an item, add those to `result.json`, and write the file back whole as JSON. Leave the rest of it as the reader wrote it.
>
> A candidate becomes:
> - a **todo** when it asks the user to do, decide or answer something. The title says what to do ("Reply to Kari about the allowlist"), not what the message says. Add `due` when it names a time.
> - a **waiting** when the user asked someone for something that is still owed. The title names who and what.
> - an **event** when it sets a time the user attends, with `start` and `end`.
> - a **heads-up** when it asks nothing of the user but is addressed to them, or touches their current work: a decision, a change, an outage or a deadline in an area of `work` or `linear`. A heads-up from a message addressed to the user says who and where: "Kari mentioned you in #platform about the release notes".
> - nothing otherwise. Most topic candidates are nothing: chatter, a bot, a thread the user is already in with nothing new for them.
>
> Every message a person addresses to the user is an item, so the user sees each one: a `mention` or `dm` candidate a person wrote, and a `linear` candidate where someone mentions the user. It is a todo when it asks something of them and a heads-up otherwise, thanks and a mention in passing among them. A bot's message that relays one, such as Linear's Slack message about a comment, is the same item as the mention it relays, and several candidates from one conversation in this sweep make one item. The item holds each of their refs: the others go in its `also` as `{"source", "ref", "link"}`, so the journal shows that every one of them reached the agenda.
>
> A `self-dm` candidate is the user writing to the assistant, so each one becomes an item. Its kind comes from its words: "call Kari tomorrow at 10" is a todo with `remind` set to that time, "idea: …" or a thought is a note, and a URL to keep is a link with `url` set to it. Read times against the candidate's `at` in the input's `timezone`.
>
> - A candidate about something an open item already covers (the same thread, issue or conversation) goes in `attach` as `{"id": "<the item's id>", "source", "ref", "link"}`, not in `add`.
> - A candidate that shows an open item is done goes in `close` with the reason.
> - A title is one line of at most 120 characters, in English, with names and terms as the message has them. An item never holds the message's text.
> - Every added item has the candidate's `source`, `ref` and `link`. Beyond those and the title, a todo may have `due` and `remind`, an event `start`, `end` and `remind`, a waiting `due`, a link `url`; a heads-up and a note have nothing more. `agenda.py apply` refuses the whole file for one field a kind doesn't take.
>
> When `input.json` has `events`, mark every one in `result.json`'s `events` as `{"id", "routine"}`, plus `related` or `work` when it relates to something. These are the user's calendar events, at most 30 a sweep, each judged once and each repeating series (`repeats`) once; one you leave out is taken as neither routine nor related.
>
> - `routine` is true for an event that comes back as part of the week with nothing particular to it, such as a stand-up, a weekly team call, a regular 1:1, lunch or a focus block, and false for one with a purpose of its own.
> - `related` is the `id` of an item in `relatable` the event is about or is the place to deal with: an event with the person a todo is about, or on the subject of a heads-up or note. Leave it out unless the titles make the link clear.
> - `work` is the slug, name, identifier or topic of the part of `work` the event is about, spelled as `work` has it, when no item fits.
>
> An event becomes no item and gets no reminder; the marks only change how the user's calendar shows it.
>
> Reply with at most four lines: the counts added, attached, closed and events marked, then one line `urgent: <title>` for each new todo that needs the user within two hours or that its sender marks urgent.
