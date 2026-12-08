#!/usr/bin/env python3
"""The assistant's agenda: how the assistant session, its sweeps and its views read and change it.

Every command prints JSON. A refused request prints the reason on stderr, exits 2 and changes nothing. `tick`
exits 10 when it leaves the session something to do.

    agenda.py add todo "Renew the certificate" --due 2026-12-04 --remind 2026-12-04T09:00
    agenda.py add todo "Reply to Kari" --source slack --ref C1/1700000000.0001 --link https://...
    agenda.py view                     the sections, notes, links, next event, sources and log
    agenda.py read DIR                 a sweep's reader, in a claude of its own on the devbox (see reader.py)
    agenda.py apply result.json        a sweep's result, whole or not at all (see sweep.py)
    agenda.py due                      reminders whose time has come
    agenda.py clock                    working day, working hours, quiet, and whether the brief is due
    agenda.py tick                     the heartbeat: what the session does now (see tick.py)
    agenda.py calendars                read the calendars now and say how each went (see calendars.py)

Paths: ASSIST_STATE_DIR (default ~/.local/state/assist) holds the agenda, ASSIST_CONFIG (default
~/.config/assist/config.json) the settings, ASSIST_SESSIONS_DIR (default ~/.claude/sessions) the CLI's session
files, ASSIST_GOAL_WORKSPACES (default ~/.cache/deliver/slots/goal-workspaces) pursue's list of goal workspaces,
and ASSIST_PROJECTS_DIR (default ~/.claude/projects) the transcripts. ASSIST_NOW fixes the clock, ASSIST_CLAUDE names
the `claude` a reader runs, and ASSIST_READER_SECONDS says how long it may take, for tests.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import calendars
import clock
import current_work
import items
import journal
import owner
import reader
import settings
import spend
import store
import sweep
import sweep_input
import tick
import upkeep
import view
from errors import Refusal
from items import SourceRef
from times import now as current_time


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        config = settings.load()
        result = args.run(args, config, current_time(config.timezone))
    except Refusal as refusal:
        print(f"agenda: {refusal}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 10 if getattr(args, "exit_10_with_work", False) and result else 0


def _changing():
    return store.opened(store.state_dir(), write=True)


def _reading():
    return store.opened(store.state_dir(), write=False)


def _fields(args: argparse.Namespace) -> dict:
    return {key: getattr(args, key) for key in items.FIELDS}


def _working(agenda: dict, config: settings.Settings):
    return clock.working_days(agenda, config, store.state_dir())


def _session(args: argparse.Namespace) -> str | None:
    return getattr(args, "session", None) or os.environ.get("CLAUDE_CODE_SESSION_ID")


def _add(args, config, now):
    refs = (SourceRef.of(args.source, args.ref, args.link),) if args.source or args.ref or args.link else ()
    if args.jotted and refs:
        raise Refusal("a jot is the user's own, from no source")
    if args.jotted and args.kind not in ("todo", "waiting"):
        raise Refusal("only a to-do or waiting-on is jotted to be read for a time")
    with _changing() as agenda:
        added = items.add(agenda, now, config.timezone, args.kind, args.title, refs, **_fields(args))
        if args.jotted:
            agenda["jots"].append(added["id"])
        return added


def _edit(args, config, now):
    with _changing() as agenda:
        return items.edit(agenda, now, config.timezone, args.id, args.title, **_fields(args))


def _attach(args, config, now):
    ref = SourceRef.of(args.source, args.ref, args.link)
    with _changing() as agenda:
        return items.attach(agenda, now, args.id, ref)


def _on_item(change):
    """A command that changes one item by its id."""
    def run(args, config, now):
        with _changing() as agenda:
            return change(agenda, now, args.id)
    return run


def _snooze(args, config, now):
    with _changing() as agenda:
        return items.snooze(agenda, now, config.timezone, args.id, args.until)


def _apply(args, config, now):
    try:
        text = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
        doc = json.loads(text)
    except (OSError, json.JSONDecodeError) as error:
        raise Refusal(f"can't read the sweep's result: {error}") from None
    folder = sweep_input.folder_of(args.file, store.state_dir())
    doc = sweep.as_asked(doc, folder.get("given"))
    with _changing() as agenda:
        result = sweep.apply(agenda, now, config.timezone, doc, folder.get("given"))
        journal.note(agenda, sweep.journaled(agenda, now, doc, marked=result["marked"], **folder))
        return result


def _view(args, config, now):
    with _reading() as agenda:
        span = clock.span(now, config, _working(agenda, config))
        own = view.events_between(agenda, config.timezone, span["from"], span["to"])
        span["events"] = calendars.grid_events(agenda, own, config.timezone, span["from"], span["to"])
        work, home_of = current_work.for_pane(agenda)
        pane = {"span": span, "work": work,
                "spend": spend.recorded_today(agenda, now, config.timezone, config.cap_percent)}
        return view.build(agenda, now, config.timezone, owner.status(agenda), pane, home_of)


def _due(args, config, now):
    with _reading() as agenda:
        return upkeep.due(agenda, now, config.timezone)


def _prune(args, config, now):
    with _changing() as agenda:
        return upkeep.prune(agenda, now, config.timezone, _working(agenda, config))


def _claim(args, config, now):
    with _changing() as agenda:
        return owner.claim(agenda, now, _session(args), args.force)


def _beat(args, config, now):
    with _changing() as agenda:
        return owner.beat(agenda, now, _session(args))


def _clock(args, config, now):
    with _reading() as agenda:
        return clock.clock(agenda, now, config, _working(agenda, config))


def _briefed(args, config, now):
    with _changing() as agenda:
        return clock.briefed(agenda, now)


def _off(args, config, now):
    with _changing() as agenda:
        return clock.set_off(agenda, config.timezone, args.first, args.last, args.clear)


def _tick(args, config, now):
    calendars.refresh(config, store.state_dir(), now)  # before the lock, so presses don't wait on the fetches
    with _changing() as agenda:
        return tick.tick(agenda, now, config, store.state_dir(), _session(args))


def _calendars(args, config, now):
    if not config.calendars:
        raise Refusal("there are no calendars in the settings; reference/setup.md, step 3, says how to add them")
    return calendars.summary(calendars.refresh(config, store.state_dir(), now, force=True))


def _heartbeat(args, config, now):
    with _changing() as agenda:
        return tick.record_heartbeat(agenda, now, config, _session(args), args.kind, args.cron_id, args.at)


def _usage(args, config, now):
    with _changing() as agenda:
        assistant = owner.current(agenda) or _session(args)
        return spend.record(agenda, now, config.timezone, args.weekly, args.resets, assistant, config.cap_percent)


def _sweep_input(args, config, now):
    with _reading() as agenda:
        return sweep_input.prepare(agenda, now, config, _working(agenda, config), args.sources, store.state_dir())


def _read(args, config, now):
    reading = reader.Reading.of(args.dir, store.state_dir())
    with _changing() as agenda:  # recorded before it runs, so a run that is stopped still counts in the spend
        spend.reader_started(agenda, now, reading.session)
    return reader.run(reading)  # outside the lock: presses don't wait on the reader


def _topic(change):
    def run(args, config, now):
        with _changing() as agenda:
            return change(agenda, args.topic)
    return run


def _config(args, config, now):
    return {"path": str(settings.path()), "exists": settings.path().exists(), "settings": config.effective}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(required=True, metavar="command")

    def command(name: str, run, help_text: str) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=help_text, description=help_text)
        sub.set_defaults(run=run)
        return sub

    def item_fields(sub: argparse.ArgumentParser, clearing: bool) -> None:
        for key, field in items.FIELDS.items():
            sub.add_argument(f"--{key}", help=field.help + (f" ({items.CLEAR} clears it)" if clearing else ""))

    def source_ref(sub: argparse.ArgumentParser, required: bool) -> None:
        sub.add_argument("--source", required=required, help=f"where it was seen: {', '.join(items.SOURCES)}")
        sub.add_argument("--ref", required=required, help="the source's own id for it, such as a Slack message's ts")
        sub.add_argument("--link", help="a link to it in the source")

    add = command("add", _add, "add an item, or find the one that already holds its source ref")
    add.add_argument("kind", choices=items.KINDS)
    add.add_argument("title")
    item_fields(add, clearing=False)
    source_ref(add, required=False)
    add.add_argument("--jotted", action="store_true",
                     help="the user jotted it with the view's /jot: the next tick hands it to the assistant to read "
                          "for a time")

    edit = command("edit", _edit, "change an item")
    edit.add_argument("id")
    edit.add_argument("--title")
    item_fields(edit, clearing=True)

    attach = command("attach", _attach, "record that an item was also seen in another source")
    attach.add_argument("id")
    source_ref(attach, required=True)

    for name, change, help_text in (("done", items.done, "mark a to-do or waiting-on done"),
                                    ("dismiss", items.dismiss, "dismiss an item the user doesn't need"),
                                    ("reopen", items.reopen, "open a closed item again"),
                                    ("delete", items.delete, "delete an item, such as a note or link"),
                                    ("reminded", items.reminded, "record that an item's reminder went out")):
        command(name, _on_item(change), help_text).add_argument("id")

    snooze = command("snooze", _snooze, f"hide an item until a date or time; {items.CLEAR} wakes it")
    snooze.add_argument("id")
    snooze.add_argument("until")

    apply = command("apply", _apply, "apply a sweep's result, a JSON file or - for stdin")
    apply.add_argument("file")

    command("view", _view, "the agenda for the views and the session")
    command("due", _due, "reminders whose time has come")
    command("prune", _prune, "expire old heads-ups from sources and delete what has been closed for 30 days")

    claim = command("claim", _claim, "make this session the assistant")
    claim.add_argument("--force", action="store_true", help="take over from a session that still runs")
    beat = command("beat", _beat, "record that the assistant is alive")
    for sub in (claim, beat):
        sub.add_argument("--session", help="the session's id; defaults to CLAUDE_CODE_SESSION_ID")

    command("clock", _clock, "working day, working hours, quiet, and whether the morning brief is due")
    command("tick", _tick, "the heartbeat: what the assistant session does now; exits 10 when that is anything") \
        .set_defaults(exit_10_with_work=True)
    command("calendars", _calendars, "read the calendars now, for the next tick to take, and say how each went")
    heartbeat = command("heartbeat", _heartbeat, "record the cron job that is the assistant's heartbeat")
    heartbeat.add_argument("kind", choices=("recurring", "once", "none"))
    heartbeat.add_argument("--cron-id", help="the id CronCreate returned")
    heartbeat.add_argument("--at", help="when a one-shot heartbeat fires")
    usage = command("usage", _usage, "record the account's weekly usage and report what the assistant spends")
    usage.add_argument("--weekly", type=float, required=True, help="the percent of the weekly limit used")
    usage.add_argument("--resets", required=True, help="when the weekly limit resets")
    sweep_input = command("sweep-input", _sweep_input,
                          "make a folder for a sweep of these sources and write its input there")
    sweep_input.add_argument("sources", nargs="*", help=", ".join(items.AGENT_SOURCES))
    command("read", _read, "run a sweep's reader on the devbox, in a claude of its own, and say how it went") \
        .add_argument("dir", help="the folder `sweep-input` made")
    command("briefed", _briefed, "record that today's morning brief was given")

    off = command("off", _off, "mark the user's days off, from the first to the last day given")
    off.add_argument("first")
    off.add_argument("last", nargs="?")
    off.add_argument("--clear", action="store_true", help="clear the days instead")

    for name, change in (("watch", current_work.watch), ("unwatch", current_work.unwatch)):
        command(name, _topic(change), f"{name} a topic of the user's current work").add_argument("topic")

    command("config", _config, "the settings in effect and where they come from")
    return parser


if __name__ == "__main__":
    sys.exit(main())
