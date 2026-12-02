"""Profile-scoped ``ZULIP_*`` reads.

``get_scoped_secret`` is the catalog credential route. A multiplexed secondary
profile does not fall through to ``os.environ`` (that may be another profile's
value). With no scope, it reads the process env, so a single-profile ``.env``
still works.
"""

from __future__ import annotations


def zulip_secret(name: str, default: str = "") -> str:
    from gateway.platforms._shared import get_scoped_secret

    value = get_scoped_secret(name, default)
    return default if value is None else str(value)
