"""Fetching a calendar from its link, for the holiday calendar and the user's calendars, and saying why a fetch
failed in words that hold no part of the link: a calendar's link is a secret."""
from __future__ import annotations

import hashlib
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

TIMEOUT = 20
MOST_BYTES = 20 * 1024 * 1024
USER_AGENT = "assist-calendar-reader/1.0"


class TooLarge(ValueError):
    pass


def fetch(link: str, timeout: float = TIMEOUT) -> str:
    request = urllib.request.Request(link, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = response.read(MOST_BYTES + 1)
    if len(data) > MOST_BYTES:
        raise TooLarge()
    return data.decode("utf-8", errors="replace")


def why(error: Exception, link: str) -> str:
    """Why fetching a link failed, without the link."""
    if isinstance(error, urllib.error.HTTPError):
        text = f"the server answered {error.code}"
    elif isinstance(error, urllib.error.URLError):
        text = "it timed out" if isinstance(error.reason, TimeoutError) else _reason(error.reason)
    elif isinstance(error, TimeoutError):
        text = "it timed out"
    elif isinstance(error, TooLarge):
        text = f"what the link serves is over {MOST_BYTES // 1024 // 1024} MB"
    elif isinstance(error, OSError):
        text = _reason(error)
    else:
        text = f"it can't be read ({type(error).__name__})"
    parts = urlsplit(link)
    for secret in (link, parts.netloc, parts.path, parts.query):
        if len(secret) > 1:
            text = text.replace(secret, "…")
    return text


def copy_path(directory: Path, prefix: str, link: str) -> Path:
    """Where the last copy a link served is kept: named by a digest of the link, never by the link."""
    return directory / f"{prefix}{digest(link)}.ics"


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _reason(reason: object) -> str:
    return reason.strerror if isinstance(reason, OSError) and reason.strerror else "the server can't be reached"
