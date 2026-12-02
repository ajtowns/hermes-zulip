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
