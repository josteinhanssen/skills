"""The goals pursue drives in the user's goal sessions, from its files.

Pursue lists the workspaces that hold goals in ASSIST_GOAL_WORKSPACES (default ~/.cache/deliver/slots/goal-workspaces)
and keeps each goal in <workspace>/.deliver/goals/<slug>/goal.json, with its phase, statement and questions.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

STATEMENT_LIMIT = 300


@dataclass(frozen=True)
class Question:
    id: str
    title: str
    asked: str


@dataclass(frozen=True)
class Goal:
    slug: str
    statement: str
    done: bool
    questions: tuple[Question, ...]  # the open ones
    owner: str | None = None  # the id of the session that drives the goal


def workspaces_file() -> Path:
    return Path(os.environ.get("ASSIST_GOAL_WORKSPACES")
                or Path.home() / ".cache" / "deliver" / "slots" / "goal-workspaces")


def read_goals() -> tuple[list[Goal], list[str]]:
    """The goals in pursue's workspaces, and what couldn't be read. No workspace list means no goals, and a listed
    workspace that has gone holds none: pursue never takes a workspace off its list, and a deleted one doesn't come
    back. A goal file that can't be read is an error, so its questions aren't taken for answered."""
    file = workspaces_file()
    if not file.exists():
        return [], []
    try:
        workspaces = [Path(line.strip()) for line in file.read_text(encoding="utf-8").splitlines() if line.strip()]
    except OSError as error:
        return [], [f"{file}: {error}"]
    goals, errors = [], []
    for workspace in workspaces:
        for goal_file in sorted(workspace.glob(".deliver/goals/*/goal.json")):
            try:
                goals.append(_goal(json.loads(goal_file.read_text(encoding="utf-8"))))
            except (OSError, ValueError, TypeError, AttributeError, KeyError) as error:
                errors.append(f"{goal_file}: {error}")
    return goals, errors


def _goal(record: dict) -> Goal:
    open_questions = tuple(Question(qid, str(q["title"]), str(q.get("askedAt", "")))
                           for qid, q in record.get("questions", {}).items() if q.get("status") == "open")
    owner = record.get("owner")
    return Goal(slug=str(record["slug"]), statement=str(record.get("statement") or "")[:STATEMENT_LIMIT],
                done=record.get("phase") == "done", questions=open_questions,
                owner=owner if isinstance(owner, str) and owner else None)
