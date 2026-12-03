"""Which topic a session is in, stored next to the plugin.

One row is the key, the anchor message id, the stream id, the topic name,
and the sender. The key does not change. A reply reads the stored topic
name and does not ask Zulip. The anchor message id changes when we reply,
and when that message is moved. The topic name changes when the topic is
renamed, or when the anchor message is moved.
"""

from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path
from typing import Any, Optional

ANCHOR_EMOJI_NAME = "anchor"
ANCHOR_EMOJI_CODE = "2693"

_lock = threading.Lock()


def session_key(stream_id: int, minted: str) -> str:
    """A chat id the stream parser does not treat as a topic name."""
    return f"s:{int(stream_id)}:{minted}"


def parse_session_key(chat_id: str) -> Optional[tuple[int, str]]:
    parts = chat_id.split(":", 2)
    if len(parts) != 3 or parts[0] != "s" or not parts[1].isdigit() or not parts[2]:
        return None
    return int(parts[1]), parts[2]


def path_for(home: Path | str) -> Path:
    """The table in one Hermes home's plugin data.

    The gateway serves several profiles from one process, so the home must be
    named. ``get_hermes_home()`` is the launch home outside a turn and the
    profile home inside one; a caller that is not the turn uses the home it
    recorded when it was built.
    """
    from hermes_constants import mkdir_under_hermes_home

    return mkdir_under_hermes_home(Path(home) / "plugin-data" / "zulip") / "topic_sessions.json"


def default_path() -> Path:
    """This call's Hermes home, which is the profile home while a turn is scoped."""
    from hermes_constants import get_hermes_home

    return path_for(get_hermes_home())


def _read(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return []
    rows = data.get("rows") if isinstance(data, dict) else None
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"rows": rows}, indent=2) + "\n")
    tmp.replace(path)


def _same_topic(row: dict[str, Any], stream_id: int, topic: str) -> bool:
    return row.get("stream_id") == int(stream_id) and str(row.get("topic") or "").casefold() == topic.casefold()


def _same_sender(row: dict[str, Any], sender: str) -> bool:
    return str(row.get("sender") or "").casefold() == sender.casefold()


def find_topic(path: Path, stream_id: int, topic: str, sender: str) -> Optional[dict[str, Any]]:
    with _lock:
        for row in _read(path):
            if _same_topic(row, stream_id, topic) and _same_sender(row, sender):
                return dict(row)
    return None


def find_key(path: Path, key: str) -> Optional[dict[str, Any]]:
    with _lock:
        for row in _read(path):
            if row.get("key") == key:
                return dict(row)
    return None


def topic_chat_id(stream_id: int, topic: str) -> str:
    """The chat id an existing session already has. The topic name is history, not the destination."""
    return f"{int(stream_id)}:{topic}"


def create(
    path: Path,
    stream_id: int,
    topic: str,
    sender: str,
    anchor_message_id: int,
    key: Optional[str] = None,
) -> dict[str, Any]:
    row = {
        "key": key or session_key(stream_id, uuid.uuid4().hex[:12]),
        "anchor_message_id": int(anchor_message_id),
        "stream_id": int(stream_id),
        "topic": topic,
        "sender": sender,
    }
    with _lock:
        rows = _read(path)
        rows.append(row)
        _write(path, rows)
    return dict(row)


def set_topic(path: Path, key: str, topic: str) -> bool:
    with _lock:
        rows = _read(path)
        for row in rows:
            if row.get("key") == key:
                row["topic"] = topic
                _write(path, rows)
                return True
    return False


def set_anchor(path: Path, key: str, message_id: int) -> bool:
    with _lock:
        rows = _read(path)
        for row in rows:
            if row.get("key") == key:
                row["anchor_message_id"] = int(message_id)
                _write(path, rows)
                return True
    return False


def rename_topic(path: Path, stream_id: int, old_topic: str, new_topic: str) -> int:
    """Point every session in this topic at the new name. The key stays."""
    changed = 0
    with _lock:
        rows = _read(path)
        for row in rows:
            if _same_topic(row, stream_id, old_topic):
                row["topic"] = new_topic
                changed += 1
        if changed:
            _write(path, rows)
    return changed


def follow_anchor(path: Path, message_id: int, new_topic: str) -> Optional[dict[str, Any]]:
    """If *message_id* is an anchor, that session follows it. Other messages do not."""
    with _lock:
        rows = _read(path)
        for row in rows:
            if int(row.get("anchor_message_id") or 0) == int(message_id):
                row["topic"] = new_topic
                _write(path, rows)
                return dict(row)
    return None


def claim_topic(
    path: Path, stream_id: int, topic: str, sender: str, message_ids: set[int]
) -> Optional[dict[str, Any]]:
    """A topic we have not stored. If this sender's anchor is among its messages, the topic was renamed."""
    with _lock:
        rows = _read(path)
        for row in rows:
            if row.get("stream_id") != int(stream_id) or not _same_sender(row, sender):
                continue
            if int(row.get("anchor_message_id") or 0) not in message_ids:
                continue
            row["topic"] = topic
            _write(path, rows)
            return dict(row)
    return None


def relocate_target(path: Path, key: str, posted_topic: str) -> Optional[str]:
    """Where a just-posted message belongs, when a rename landed after we chose its topic."""
    row = find_key(path, key)
    if row is None:
        return None
    topic = str(row.get("topic") or "")
    return topic if topic and topic != posted_topic else None


def resolve_inbound(
    path: Path,
    stream_id: int,
    topic: str,
    sender: str,
    message_id: int,
    topic_message_ids: Optional[set[int]] = None,
) -> str:
    """The chat id for this message. A known topic is a local hit. An unknown topic claims a moved anchor, or starts a session."""
    row = find_topic(path, stream_id, topic, sender)
    if row is not None:
        return str(row["key"])
    if topic_message_ids:
        claimed = claim_topic(path, stream_id, topic, sender, topic_message_ids)
        if claimed is not None:
            return str(claimed["key"])
    # The key an existing session already has is "{stream_id}:{topic}". Reuse it
    # unless a row already has that key and a different topic: that session left
    # in a rename, and a new arrival here must not take it.
    adopted = topic_chat_id(stream_id, topic)
    existing = find_key(path, adopted)
    if existing is None or str(existing.get("topic") or "").casefold() == topic.casefold():
        return str(create(path, stream_id, topic, sender, message_id, key=adopted)["key"])
    return str(create(path, stream_id, topic, sender, message_id)["key"])
