"""The topic table: a reply trusts the stored name, and a rename updates the row."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

import pytest

from topic_sessions import (
    claim_topic,
    create,
    find_key,
    find_topic,
    follow_anchor,
    parse_session_key,
    path_for,
    relocate_target,
    rename_topic,
    resolve_inbound,
    session_key,
    set_anchor,
)


def _need(row: Optional[dict[str, Any]]) -> dict[str, Any]:
    assert row is not None
    return row


def test_first_contact_keeps_the_existing_key(tmp_path: Path):
    path = tmp_path / "topic_sessions.json"
    key = resolve_inbound(path, 5, "alpha", "aj@example.com", 10, {10, 11})
    assert key == "5:alpha"
    assert _need(find_key(path, key))["anchor_message_id"] == 10


def test_a_topic_the_anchor_left_starts_a_new_session(tmp_path: Path):
    path = tmp_path / "topic_sessions.json"
    row = create(path, 5, "alpha", "aj@example.com", 10, key="5:alpha")
    assert _need(follow_anchor(path, 10, "elsewhere"))["key"] == row["key"]
    key = resolve_inbound(path, 5, "alpha", "aj@example.com", 40, {40})
    assert key != row["key"]
    assert parse_session_key(key) == (5, key.split(":", 2)[2])
    assert _need(find_topic(path, 5, "elsewhere", "aj@example.com"))["key"] == row["key"]


def test_another_sender_in_the_same_topic_keeps_the_topic_key(tmp_path: Path):
    path = tmp_path / "topic_sessions.json"
    create(path, 5, "alpha", "aj@example.com", 10, key="5:alpha")
    key = resolve_inbound(path, 5, "alpha", "other@example.com", 12, {10, 12})
    assert key == "5:alpha"


def test_the_table_is_per_profile_home(tmp_path: Path):
    """The gateway serves several profiles from one process, so the home is named."""
    pytest.importorskip("hermes_constants")
    from hermes_constants import reset_hermes_home_override, set_hermes_home_override

    from topic_sessions import default_path

    default = path_for(tmp_path / "home")
    profile = path_for(tmp_path / "home" / "profiles" / "grok")
    assert default != profile
    assert default.parent.name == "zulip" and default.parent.parent.name == "plugin-data"

    before = default_path()
    token = set_hermes_home_override(str(tmp_path / "home" / "profiles" / "grok"))
    try:
        assert default_path() == profile
        assert default_path() != before
    finally:
        reset_hermes_home_override(token)
    assert default_path() == before


def test_a_message_posted_to_the_old_name_is_moved_to_the_stored_one(tmp_path: Path):
    path = tmp_path / "topic_sessions.json"
    create(path, 5, "alpha", "aj@example.com", 10, key="5:alpha")
    rename_topic(path, 5, "alpha", "✔ alpha")
    assert relocate_target(path, "5:alpha", "alpha") == "✔ alpha"
    assert relocate_target(path, "5:alpha", "✔ alpha") is None
    assert relocate_target(path, "5:missing", "alpha") is None


def test_session_key_is_not_a_topic_chat_id():
    key = session_key(5, "abc")
    assert key == "s:5:abc"
    assert parse_session_key(key) == (5, "abc")
    assert parse_session_key("5:some topic") is None
    assert parse_session_key("s:nope:abc") is None


def test_known_topic_is_a_local_hit(tmp_path: Path):
    path = tmp_path / "topic_sessions.json"
    row = create(path, 5, "alpha", "aj@example.com", 10)
    assert resolve_inbound(path, 5, "alpha", "aj@example.com", 11) == row["key"]
    assert resolve_inbound(path, 5, "Alpha", "AJ@example.com", 12) == row["key"]
    stored = json.loads(path.read_text())["rows"]
    assert len(stored) == 1


def test_unknown_topic_with_our_anchor_keeps_the_key(tmp_path: Path):
    path = tmp_path / "topic_sessions.json"
    row = create(path, 5, "alpha", "aj@example.com", 10)
    key = resolve_inbound(path, 5, "✔ alpha", "aj@example.com", 20, {10, 20})
    assert key == row["key"]
    assert _need(find_topic(path, 5, "✔ alpha", "aj@example.com"))["key"] == row["key"]
    assert find_topic(path, 5, "alpha", "aj@example.com") is None


def test_unknown_topic_without_the_anchor_starts_a_session(tmp_path: Path):
    path = tmp_path / "topic_sessions.json"
    create(path, 5, "alpha", "aj@example.com", 10)
    key = resolve_inbound(path, 5, "beta", "aj@example.com", 30, {30, 31})
    assert key != _need(find_topic(path, 5, "alpha", "aj@example.com"))["key"]
    assert _need(find_key(path, key))["anchor_message_id"] == 30
    assert _need(find_key(path, key))["topic"] == "beta"


def test_another_sender_does_not_take_the_session(tmp_path: Path):
    path = tmp_path / "topic_sessions.json"
    create(path, 5, "alpha", "aj@example.com", 10)
    key = resolve_inbound(path, 5, "✔ alpha", "other@example.com", 20, {10, 20})
    assert _need(find_key(path, key))["sender"] == "other@example.com"
    assert _need(find_topic(path, 5, "alpha", "aj@example.com"))["anchor_message_id"] == 10


def test_rename_updates_the_name_and_keeps_the_key(tmp_path: Path):
    path = tmp_path / "topic_sessions.json"
    row = create(path, 5, "alpha", "aj@example.com", 10)
    other = create(path, 5, "alpha", "other@example.com", 11)
    assert rename_topic(path, 5, "alpha", "✔ alpha") == 2
    assert _need(find_key(path, row["key"]))["topic"] == "✔ alpha"
    assert _need(find_key(path, other["key"]))["key"] == other["key"]
    assert _need(find_key(path, other["key"]))["topic"] == "✔ alpha"


def test_moving_the_anchor_moves_that_session_only(tmp_path: Path):
    path = tmp_path / "topic_sessions.json"
    row = create(path, 5, "alpha", "aj@example.com", 10)
    create(path, 5, "alpha", "other@example.com", 11)
    assert _need(follow_anchor(path, 10, "elsewhere"))["key"] == row["key"]
    assert _need(find_key(path, row["key"]))["topic"] == "elsewhere"
    assert _need(find_topic(path, 5, "alpha", "other@example.com"))["anchor_message_id"] == 11
    assert follow_anchor(path, 99, "nope") is None


def test_a_reply_replaces_the_anchor_id_not_the_key(tmp_path: Path):
    path = tmp_path / "topic_sessions.json"
    row = create(path, 5, "alpha", "aj@example.com", 10)
    assert set_anchor(path, row["key"], 40)
    stored = _need(find_key(path, row["key"]))
    assert stored["anchor_message_id"] == 40
    assert stored["key"] == row["key"]
    assert claim_topic(path, 5, "✔ alpha", "aj@example.com", {10}) is None
    assert _need(claim_topic(path, 5, "✔ alpha", "aj@example.com", {40}))["key"] == row["key"]
