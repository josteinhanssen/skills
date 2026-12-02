#!/usr/bin/env python3
"""The assistant's agenda: how the assistant session, its sweeps and its views read and change it.

Every command prints JSON. A refused request prints the reason on stderr, exits 2 and changes nothing.

    agenda.py add todo "Renew the certificate" --due 2026-12-04 --remind 2026-12-04T09:00
    agenda.py add todo "Reply to Kari" --source slack --ref C1/1700000000.0001 --link https://...
    agenda.py view                     the sections, notes, links, next event, sources and log
    agenda.py apply result.json        a sweep's result, whole or not at all (see sweep.py)
    agenda.py due                      reminders whose time has come
    agenda.py clock                    working day, working hours, quiet, and whether the brief is due

Paths: ASSIST_STATE_DIR (default ~/.local/state/assist) holds the agenda, ASSIST_CONFIG (default
~/.config/assist/config.json) the settings, ASSIST_SESSIONS_DIR (default ~/.claude/sessions) the CLI's session
files. ASSIST_NOW fixes the clock, for tests.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import days
import items
import owner
import settings
import store
import sweep
import upkeep
import view
import work
from errors import Refusal
from times import now as current_time

ITEM_FIELDS = ("due", "remind", "start", "end", "url", "text")


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        config = settings.load()
        result = args.run(args, config, current_time(config.timezone))
    except Refusal as refusal:
        print(f"agenda: {refusal}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


def _changing():
    return store.opened(store.state_dir(), write=True)


def _reading():
    return store.opened(store.state_dir(), write=False)


def _fields(args: argparse.Namespace) -> dict:
    return {key: getattr(args, key) for key in ITEM_FIELDS}


def _add(args, config, now):
    with _changing() as agenda:
        return items.add(agenda, now, config.timezone, args.kind, args.title, source=args.source, ref=args.ref,
                         link=args.link, **_fields(args))


def _edit(args, config, now):
    with _changing() as agenda:
        return items.edit(agenda, now, config.timezone, args.id, args.title, **_fields(args))


def _attach(args, config, now):
    with _changing() as agenda:
        return items.attach(agenda, now, args.id, args.source, args.ref, args.link)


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
    with _changing() as agenda:
        return sweep.apply(agenda, now, config.timezone, doc)


def _view(args, config, now):
    with _reading() as agenda:
        return view.build(agenda, now, config.timezone, owner.status(agenda))


def _due(args, config, now):
    with _reading() as agenda:
        return upkeep.due(agenda, now, config.timezone)


def _prune(args, config, now):
    with _changing() as agenda:
        return upkeep.prune(agenda, now, config.timezone, days.working_days(agenda, config, store.state_dir()))


def _claim(args, config, now):
    with _changing() as agenda:
        return owner.claim(agenda, now, args.session or os.environ.get("CLAUDE_CODE_SESSION_ID"), args.force)


def _beat(args, config, now):
    with _changing() as agenda:
        return owner.beat(agenda, now, args.session or os.environ.get("CLAUDE_CODE_SESSION_ID"))


def _clock(args, config, now):
    with _reading() as agenda:
        return days.clock(agenda, now, config, days.working_days(agenda, config, store.state_dir()))


def _briefed(args, config, now):
    with _changing() as agenda:
        return days.briefed(agenda, now)


def _off(args, config, now):
    with _changing() as agenda:
        return days.set_off(agenda, config.timezone, args.first, args.last, args.clear)


def _watch(args, config, now):
    with _changing() as agenda:
        return work.watch(agenda, args.topic)


def _unwatch(args, config, now):
    with _changing() as agenda:
        return work.unwatch(agenda, args.topic)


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
        clear = " (none clears it)" if clearing else ""
        sub.add_argument("--due", help=f"a to-do's or waiting-on's date or time{clear}")
        sub.add_argument("--remind", help=f"when to remind, a date and time{clear}")
        sub.add_argument("--start", help="an event's start: a date for all day, or a date and time")
        sub.add_argument("--end", help=f"an event's end; an all-day event's last day{clear}")
        sub.add_argument("--url", help="a link's URL")
        sub.add_argument("--text", help=f"more than the title holds{clear}")

    add = command("add", _add, "add an item, or find the open one with the same source ref")
    add.add_argument("kind", choices=items.KINDS)
    add.add_argument("title")
    item_fields(add, clearing=False)
    add.add_argument("--source", help=f"where it came from: {', '.join(items.SOURCES)}")
    add.add_argument("--ref", help="the source's own id for it, such as a Slack message's channel/ts")
    add.add_argument("--link", help="a link to it in the source")

    edit = command("edit", _edit, "change an item")
    edit.add_argument("id")
    edit.add_argument("--title")
    item_fields(edit, clearing=True)

    attach = command("attach", _attach, "record that an open item was also seen in another source")
    attach.add_argument("id")
    attach.add_argument("--source", required=True)
    attach.add_argument("--ref", required=True)
    attach.add_argument("--link")

    for name, change, help_text in (("done", items.done, "mark a to-do or waiting-on done"),
                                    ("dismiss", items.dismiss, "dismiss an item the user doesn't need"),
                                    ("reopen", items.reopen, "open a closed item again"),
                                    ("delete", items.delete, "delete an item, such as a note or link"),
                                    ("reminded", upkeep.reminded, "record that an item's reminder went out")):
        command(name, _on_item(change), help_text).add_argument("id")

    snooze = command("snooze", _snooze, "hide an item until a date or time")
    snooze.add_argument("id")
    snooze.add_argument("until")

    apply = command("apply", _apply, "apply a sweep's result, a JSON file or - for stdin")
    apply.add_argument("file")

    command("view", _view, "the agenda for the views and the session")
    command("due", _due, "reminders whose time has come")
    command("prune", _prune, "expire old heads-ups and delete what has been closed for 30 days")

    for name, run, help_text in (("claim", _claim, "make this session the assistant"),
                                 ("beat", _beat, "record that the assistant is alive")):
        sub = command(name, run, help_text)
        sub.add_argument("--session", help="the session's id; defaults to CLAUDE_CODE_SESSION_ID")
        if name == "claim":
            sub.add_argument("--force", action="store_true", help="take over from a session that still runs")

    command("clock", _clock, "working day, working hours, quiet, and whether the morning brief is due")
    command("briefed", _briefed, "record that today's morning brief was given")

    off = command("off", _off, "mark days off, from the first to the last day given")
    off.add_argument("first")
    off.add_argument("last", nargs="?")
    off.add_argument("--clear", action="store_true", help="clear the days instead")

    for name, run in (("watch", _watch), ("unwatch", _unwatch)):
        command(name, run, f"{name} a topic of the user's current work").add_argument("topic")

    command("config", _config, "the settings in effect and where they come from")
    return parser


if __name__ == "__main__":
    sys.exit(main())
