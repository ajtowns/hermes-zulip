"""Collect the repo root as a directory, not a test package.

The root ``__init__.py`` uses relative imports. Pytest 8 imports that file
while collecting, which fails. A hook in a root ``conftest.py`` is not
visible to the session that creates the root collector, so this registers
a plugin instead.
"""

from __future__ import annotations

from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]


class _RepoRootIsNotATestPackage:
    @pytest.hookimpl(tryfirst=True)
    def pytest_collect_directory(self, path, parent):
        if Path(path).resolve() == _ROOT:
            return pytest.Dir.from_parent(parent, path=path)
        return None


def pytest_configure(config):
    if not config.pluginmanager.has_plugin("zulip-repo-root"):
        config.pluginmanager.register(_RepoRootIsNotATestPackage(), "zulip-repo-root")
    _load_as_package()


def _load_as_package() -> None:
    """Let ``import topic_edit`` see the same module the plugin package loads.

    Tests put the repo on ``PYTHONPATH`` and import modules by filename. A
    top-level ``from .topic_sessions import`` then has no parent package.
    Register a package without executing ``__init__.py`` (that imports the
    adapter) and bind the filename imports to those package modules.
    """
    import importlib
    import sys
    import types

    name = "zulip_plugin"
    pkg = sys.modules.get(name)
    if pkg is None:
        pkg = types.ModuleType(name)
        pkg.__path__ = [str(_ROOT)]
        pkg.__package__ = name
        sys.modules[name] = pkg
    for module_name in ("topic_sessions", "topic_edit"):
        if module_name in sys.modules and getattr(sys.modules[module_name], "__package__", None) == name:
            continue
        sys.modules.pop(module_name, None)
        loaded = importlib.import_module(f"{name}.{module_name}")
        sys.modules[module_name] = loaded
