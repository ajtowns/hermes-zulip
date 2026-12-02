"""Decision logic for topic rename, move, and resolve. No network."""

from __future__ import annotations

import json

from topic_edit import (
    RESOLVED_PREFIX,
    SESSION_NOTE,
    colliding_topic,
    derived_resolve_name,
    is_home_topic,
    patch_request,
    zulip_list_topics,
    zulip_move_message,
    zulip_rename_topic,
    zulip_resolve_topic,
)


TOPICS = [
    {"name": "Foo", "max_id": 10},
    {"name": "✔ 2026-11-12 other", "max_id": 20},
    {"name": "general chat", "max_id": 30},
]


def test_collision_is_case_insensitive_and_ignores_the_source():
    assert colliding_topic(TOPICS, "xxx", "foo") == "Foo"
    assert colliding_topic(TOPICS, "Foo", "foo") is None
    assert colliding_topic(TOPICS, "Foo", "bar") is None


def test_resolve_prefix_is_exact_and_idempotent():
    assert derived_resolve_name("2026-11-12 notes", True) == f"{RESOLVED_PREFIX}2026-11-12 notes"
    assert derived_resolve_name(f"{RESOLVED_PREFIX}2026-11-12 notes", True) == (
        f"{RESOLVED_PREFIX}2026-11-12 notes"
    )
    assert derived_resolve_name(f"{RESOLVED_PREFIX}2026-11-12 notes", False) == "2026-11-12 notes"
    assert derived_resolve_name("2026-11-12 notes", False) == "2026-11-12 notes"
    # A checkmark without the space is not the resolved prefix.
    assert derived_resolve_name("✔notes", True) == f"{RESOLVED_PREFIX}✔notes"


def test_home_match_is_stream_and_topic_not_topic_alone():
    homes = ["4:general chat", "Nous:standup"]
    assert is_home_topic(4, "Grok", "General Chat", homes)
    assert not is_home_topic(5, "Grok", "general chat", homes)
    assert is_home_topic(9, "nous", "standup", homes)
    assert not is_home_topic(9, "nous", "other", homes)
    assert not is_home_topic(9, "nous", "standup", ["nous"])


def test_patch_request_hides_the_api_defaults():
    body = patch_request(43, "2026-12-03 notes", propagate_mode="change_all")
    assert body == {
        "message_id": 43,
        "topic": "2026-12-03 notes",
        "propagate_mode": "change_all",
        "send_notification_to_old_thread": "false",
        "send_notification_to_new_thread": "false",
    }
    assert "stream_id" not in body
    assert "content" not in body
    one = patch_request(43, "elsewhere", propagate_mode="change_one")
    assert one["propagate_mode"] == "change_one"
    assert "stream_id" not in one


class _Client:
    def __init__(self, topics=None, message=None):
        self.topics = topics if topics is not None else list(TOPICS)
        self.message = message or {
            "id": 7,
            "type": "stream",
            "subject": "old name",
        }
        self.patches = []
        self.counts = []

    def get_stream_id(self, stream):
        return {"result": "success", "stream_id": 4}

    def call_endpoint(self, url, method, request=None):
        assert method == "GET"
        assert url == "users/me/4/topics"
        assert request is not None
        assert request["allow_empty_topic_name"] == "true"
        return {"result": "success", "topics": self.topics}

    def update_message(self, request):
        self.patches.append(request)
        return {"result": "success", "msg": ""}

    def get_raw_message(self, message_id):
        if int(message_id) != int(self.message["id"]):
            return {"result": "error", "msg": "not found"}
        return {"result": "success", "message": self.message}

    def get_messages(self, filters):
        self.counts.append(filters)
        if filters.get("anchor") == 7:
            return {"result": "success", "messages": [self.message]}
        return {
            "result": "success",
            "messages": [{"id": 1}, {"id": 2}],
            "found_oldest": True,
        }


HERE = ("Grok", "xxx", 4)


def test_rename_refuses_overlap_and_does_not_patch():
    client = _Client()
    payload = json.loads(zulip_rename_topic(
        "foo", stream="Grok", topic="xxx", client=client, homes=[], conversation=HERE,
    ))
    assert "merge" in payload["error"]
    assert client.patches == []


def test_rename_uses_newest_message_and_refuses_home():
    client = _Client(topics=[{"name": "xxx", "max_id": 57}, {"name": "Foo", "max_id": 10}])
    payload = json.loads(zulip_rename_topic(
        "2026-12-03 notes",
        client=client,
        homes=[],
        conversation=HERE,
    ))
    assert payload["message_id"] == 57
    assert payload["count"] == 2
    assert payload["session_note"] == SESSION_NOTE
    assert client.patches[0]["propagate_mode"] == "change_all"
    assert client.patches[0]["send_notification_to_new_thread"] == "false"

    home = _Client(topics=[{"name": "general chat", "max_id": 30}])
    refused = json.loads(zulip_rename_topic(
        "2026-12-03 elsewhere",
        stream="Grok",
        topic="general chat",
        client=home,
        homes=["4:general chat"],
        conversation=("Grok", "general chat", 4),
    ))
    assert "home topic" in refused["error"]
    assert home.patches == []


def test_case_only_rename_is_not_a_collision():
    client = _Client(topics=[{"name": "Foo", "max_id": 10}])
    payload = json.loads(zulip_rename_topic(
        "foo", stream="Grok", topic="Foo", client=client, homes=[], conversation=HERE,
    ))
    assert payload["success"] is True
    assert payload["new_topic"] == "foo"
    assert client.patches[0]["propagate_mode"] == "change_all"


def test_resolve_adds_and_strips_the_prefix():
    client = _Client(topics=[{"name": "2026-11-12 notes", "max_id": 8}])
    added = json.loads(zulip_resolve_topic(
        True,
        stream="Grok",
        topic="2026-11-12 notes",
        client=client,
        homes=[],
        conversation=HERE,
    ))
    assert added["new_topic"] == f"{RESOLVED_PREFIX}2026-11-12 notes"
    assert added["session_note"] == SESSION_NOTE
    assert client.patches[0]["topic"] == added["new_topic"]

    already = _Client(topics=[{"name": f"{RESOLVED_PREFIX}2026-11-12 notes", "max_id": 8}])
    noop = json.loads(zulip_resolve_topic(
        True,
        stream="Grok",
        topic=f"{RESOLVED_PREFIX}2026-11-12 notes",
        client=already,
        homes=[],
        conversation=HERE,
    ))
    assert noop["noop"] is True
    assert already.patches == []

    stripped = _Client(topics=[{"name": f"{RESOLVED_PREFIX}2026-11-12 notes", "max_id": 8}])
    off = json.loads(zulip_resolve_topic(
        "false",
        stream="Grok",
        topic=f"{RESOLVED_PREFIX}2026-11-12 notes",
        client=stripped,
        homes=[],
        conversation=HERE,
    ))
    assert off["new_topic"] == "2026-11-12 notes"


def test_resolve_refuses_empty_and_a_derived_collision():
    empty = json.loads(zulip_resolve_topic(
        True, stream="Grok", topic="(no topic)", client=_Client(), homes=[], conversation=HERE,
    ))
    assert "empty" in empty["error"]

    client = _Client(topics=[
        {"name": "notes", "max_id": 1},
        {"name": f"{RESOLVED_PREFIX}notes", "max_id": 2},
    ])
    clash = json.loads(zulip_resolve_topic(
        True, stream="Grok", topic="notes", client=client, homes=[], conversation=HERE,
    ))
    assert "merge" in clash["error"]
    assert client.patches == []


def test_move_one_message_allows_overlap_and_noops_same_topic():
    client = _Client()
    moved = json.loads(zulip_move_message(7, "Foo", client=client))
    assert moved["old_topic"] == "old name"
    assert moved["new_topic"] == "Foo"
    assert client.patches == [patch_request(7, "Foo", propagate_mode="change_one")]
    assert "stream_id" not in client.patches[0]

    same = _Client(message={"id": 7, "type": "stream", "subject": "Foo"})
    noop = json.loads(zulip_move_message(7, "foo", client=same))
    assert noop["noop"] is True
    assert same.patches == []


def test_move_rejects_a_direct_message():
    client = _Client(message={"id": 7, "type": "private", "subject": ""})
    payload = json.loads(zulip_move_message(7, "Foo", client=client))
    assert "not a channel message" in payload["error"]
    assert client.patches == []


def test_list_topics_returns_names_and_max_ids_only():
    client = _Client()
    payload = json.loads(zulip_list_topics(stream="Grok", client=client, conversation=HERE))
    assert payload["topics"] == [
        {"name": "Foo", "max_id": 10},
        {"name": "✔ 2026-11-12 other", "max_id": 20},
        {"name": "general chat", "max_id": 30},
    ]
    assert "content" not in json.dumps(payload["topics"])
