"""Generate ULIDs for task IDs.

Wraps `python-ulid` so the rest of the codebase doesn't depend on its API.
"""

from __future__ import annotations

from ulid import ULID


def new_ulid() -> str:
    """Return a fresh ULID as a 26-char Crockford Base32 string."""
    return str(ULID())
