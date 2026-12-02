"""The one error the agenda raises on purpose."""
from __future__ import annotations


class Refusal(Exception):
    """A request the agenda turns down. The message says why; the command exits 2 and changes nothing."""
