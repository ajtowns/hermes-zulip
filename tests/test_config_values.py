"""The config_* readers: env first, then YAML extra, then the default."""

from __future__ import annotations

import pytest

from credentials import config_flag, config_number, config_text, zulip_tls

ENV = "ZULIP_TEST_SETTING"


@pytest.fixture(autouse=True)
def _no_env(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)


@pytest.mark.parametrize("value, expected", [
    (False, False), (True, True), (0, False), ("no", False), ("OFF", False),
    ("yes", True), ("ture", True), ("", True), (None, True),
])
def test_flag_from_yaml(value, expected):
    assert config_flag({"k": value}, "k", ENV, True) is expected


def test_flag_env_beats_yaml(monkeypatch):
    monkeypatch.setenv(ENV, "false")
    assert config_flag({"k": True}, "k", ENV, True) is False


@pytest.mark.parametrize("value, expected", [
    (0, 0), ("0", 0), (7, 7), ("-3", 0), ("abc", 5), (None, 5), (500, 100),
])
def test_number_from_yaml(value, expected):
    assert config_number({"k": value}, "k", ENV, 5, min=0, max=100) == expected


def test_text_strips_and_defaults(monkeypatch):
    assert config_text({"k": "  x  "}, "k", ENV) == "x"
    assert config_text({}, "k", ENV, "d") == "d"
    monkeypatch.setenv(ENV, "from-env")
    assert config_text({"k": "from-yaml"}, "k", ENV) == "from-env"


def test_tls(monkeypatch):
    monkeypatch.delenv("ZULIP_CERT_BUNDLE", raising=False)
    monkeypatch.delenv("ZULIP_ALLOW_INSECURE", raising=False)
    assert zulip_tls({}) == ("", False)
    assert zulip_tls({"cert_bundle": "/ca.pem", "allow_insecure": "no"}) == ("/ca.pem", False)
    monkeypatch.setenv("ZULIP_ALLOW_INSECURE", "1")
    assert zulip_tls({"allow_insecure": False}) == ("", True)
