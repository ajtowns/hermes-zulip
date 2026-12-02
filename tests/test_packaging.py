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
    ):
        assert tool in text


def test_register_uses_the_platform_name_config_already_has():
    text = (ROOT / "adapter.py").read_text()
    assert 'name="zulip"' in text
    assert "check_fn=zulip_sdk_importable" in text
    assert "pip install 'hermes-agent[zulip]'" not in text
