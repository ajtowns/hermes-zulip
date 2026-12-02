"""Packaging contracts that do not need a Hermes checkout."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_plugin_yaml_names_the_catalog_key_and_tools():
    text = (ROOT / "plugin.yaml").read_text()
    assert text.startswith("name: zulip\n")
    assert "kind: platform" in text
    for tool in (
        "zulip_search_messages",
        "zulip_send_topic_message",
        "zulip_download_attachment",
        "zulip_list_topics",
        "zulip_rename_topic",
        "zulip_move_message",
        "zulip_resolve_topic",
    ):
        assert tool in text


def test_register_wires_topic_edit_tools():
    text = (ROOT / "adapter.py").read_text()
    assert "register_zulip_topic_edit_tools(ctx)" in text
    assert 'name="zulip"' in text
    assert "check_fn=zulip_sdk_importable" in text
    assert "pip install 'hermes-agent[zulip]'" not in text
