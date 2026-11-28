#!/usr/bin/env python3
"""The goal session's Stop hook, which pursue's SKILL.md frontmatter registers.

Claude Code runs it at the end of every turn, with the Stop event's JSON on stdin. When the session
drives a goal that isn't done, and nothing of it is paused, completely blocked, waiting or running in
the background, it prints `{"decision": "block", "reason": ...}`, and Claude carries on with the
reason as its next instruction. Otherwise it prints nothing and the turn ends. It never blocks twice
in a row (`stop_hook_active`); the goal's heartbeat catches whatever a second stop leaves.

It records each run in the goal's `hook.lastSeenAt`, so the heartbeat can tell a hook that never
registered. Any error lets the turn end: a broken hook must not trap a session.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main() -> None:
    try:
        import goal  # noqa: E402  (the scripts directory, added above)
        hook = json.loads(sys.stdin.read() or "{}")
        reason = goal.stop_decision(hook)
    except (Exception, SystemExit) as error:  # noqa: BLE001
        print(f"pursue stop hook: {error}", file=sys.stderr)
        return
    if reason:
        print(json.dumps({"decision": "block", "reason": reason}))


if __name__ == "__main__":
    main()
