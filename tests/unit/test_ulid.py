import re

from agent_kanban.ulid import new_ulid

ULID_RE = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")


def test_new_ulid_is_26_char_crockford():
    value = new_ulid()
    assert ULID_RE.match(value), value


def test_new_ulids_are_unique_and_monotonic():
    a = new_ulid()
    b = new_ulid()
    assert a != b
    assert a < b  # Monotonic per python-ulid default factory
