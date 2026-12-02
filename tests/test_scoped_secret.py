"""Scoped credential reads against a hermes-agent checkout.

    PYTHONPATH=~/hermes-hack python3 tests/test_scoped_secret.py
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_HACK = Path(os.environ.get("HERMES_AGENT_REPO", Path.home() / "hermes-hack"))
sys.path.insert(0, str(_ROOT))
if (_HACK / "gateway" / "platforms" / "_shared.py").is_file():
    sys.path.insert(0, str(_HACK))


def _core_available() -> bool:
    return (_HACK / "agent" / "secret_scope.py").is_file()


@unittest.skipUnless(_core_available(), "hermes-agent checkout not found")
class ScopedSecretTests(unittest.TestCase):
    def test_scoped_value_beats_process_env(self):
        from agent.secret_scope import (
            reset_multiplex_context,
            reset_secret_scope,
            set_multiplex_context,
            set_secret_scope,
        )
        from credentials import zulip_secret

        os.environ["ZULIP_API_KEY"] = "from-process-env"
        token = set_secret_scope({"ZULIP_API_KEY": "from-profile-scope"})
        mux = set_multiplex_context(True)
        try:
            self.assertEqual(zulip_secret("ZULIP_API_KEY", ""), "from-profile-scope")
        finally:
            reset_multiplex_context(mux)
            reset_secret_scope(token)
            os.environ.pop("ZULIP_API_KEY", None)

    def test_scoped_miss_does_not_borrow_process_env_when_multiplexing(self):
        from agent.secret_scope import (
            reset_multiplex_context,
            reset_secret_scope,
            set_multiplex_context,
            set_secret_scope,
        )
        from credentials import zulip_secret

        os.environ["ZULIP_API_KEY"] = "from-process-env"
        token = set_secret_scope({})
        mux = set_multiplex_context(True)
        try:
            self.assertEqual(zulip_secret("ZULIP_API_KEY", ""), "")
        finally:
            reset_multiplex_context(mux)
            reset_secret_scope(token)
            os.environ.pop("ZULIP_API_KEY", None)

    def test_unscoped_read_uses_process_env(self):
        from credentials import zulip_secret

        os.environ["ZULIP_SITE_URL"] = "https://example.zulipchat.com"
        try:
            self.assertEqual(
                zulip_secret("ZULIP_SITE_URL", "").rstrip("/"),
                "https://example.zulipchat.com",
            )
        finally:
            os.environ.pop("ZULIP_SITE_URL", None)

    def test_yaml_bridge_does_not_write_process_env_for_a_secondary_profile(self):
        import importlib.util

        from agent.secret_scope import (
            reset_multiplex_context,
            reset_secret_scope,
            set_multiplex_context,
            set_secret_scope,
        )

        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location(
            "zulip_plugin",
            root / "__init__.py",
            submodule_search_locations=[str(root)],
        )
        mod = importlib.util.module_from_spec(spec)
        sys.modules["zulip_plugin"] = mod
        spec.loader.exec_module(mod)
        adapter = sys.modules["zulip_plugin.adapter"]

        os.environ.pop("ZULIP_API_KEY", None)
        os.environ.pop("ZULIP_SITE_URL", None)
        token = set_secret_scope({})
        mux = set_multiplex_context(True)
        try:
            extra = adapter._apply_yaml_config(
                {},
                {"api_key": "secondary-key", "site_url": "https://secondary.example"},
            )
            self.assertIsNone(os.environ.get("ZULIP_API_KEY"))
            self.assertIsNone(os.environ.get("ZULIP_SITE_URL"))
            self.assertEqual(extra["site_url"], "https://secondary.example")
            self.assertEqual(extra["api_key"], "secondary-key")
            reset_secret_scope(token)
            token = set_secret_scope({"ZULIP_API_KEY": "scoped-key", "ZULIP_HOME_CHANNEL": "99:Hermes"})
            seed = adapter._env_enablement()
            self.assertNotIn("site_url", seed or {})
            self.assertNotIn("bot_email", seed or {})
        finally:
            reset_multiplex_context(mux)
            reset_secret_scope(token)


if __name__ == "__main__":
    unittest.main()
