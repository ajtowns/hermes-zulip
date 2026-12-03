"""Profile-scoped ``ZULIP_*`` reads.
"""

from __future__ import annotations

from gateway.platforms._shared import extra_or_secret, get_scoped_secret

def zulip_secret(name: str, default: str = "") -> str:
    value = get_scoped_secret(name, default)
    return default if value is None else str(value)

def config_text(extra: dict | None, key: str, env: str, default: str = "") -> str:
    """Env, then YAML extra, then default. ``extra_or_secret`` may return a bool."""
    return str(extra_or_secret(extra, key, env, default) or "").strip()

def config_number(extra: dict | None, key: str, env: str, default: int = 0, min = None, max = None) -> int:
    """Env, then YAML extra, then default. Constrained to within min/max."""
    r = extra_or_secret(extra, key, env, None)
    try:
        r = int(r)
    except (TypeError, ValueError):
        return default

    if max is not None and max < r:
        r = max
    if min is not None and r < min:
        r = min
    return r

_TRUE = {"true", "1", "yes", "on"}
_FALSE = {"false", "0", "no", "off"}

def config_flag(extra: dict | None, key: str, env: str, default: bool) -> bool:
    """Env, then YAML extra, then default. ``extra_or_secret`` may return a bool."""
    r = extra_or_secret(extra, key, env, None)
    if isinstance(r, bool):
        return r
    elif r is not None:
        t = str(r).strip().lower()
        if t in _TRUE:
            return True
        if t in _FALSE:
            return False
    # fall through
    return default

def zulip_tls(extra: dict | None = None) -> tuple[str, bool]:
    """``(cert_bundle, allow_insecure)`` from config settings"""
    return (
        config_text(extra, "cert_bundle", "ZULIP_CERT_BUNDLE"),
        config_flag(extra, "allow_insecure", "ZULIP_ALLOW_INSECURE", False),
    )

def client_tls_kwargs(cert_bundle: str, insecure: bool) -> dict:
    """Keyword args for ``zulip.Client``.

    Always pass ``insecure``: when it is omitted the SDK reads
    ``ZULIP_ALLOW_INSECURE`` from the process env itself, which ignores the
    profile scope and rejects anything but "true"/"false" (so "0" or "no",
    which we accept, would stop the client being built).
    """
    kwargs: dict = {"insecure": bool(insecure)}
    if cert_bundle:
        kwargs["cert_bundle"] = cert_bundle
    return kwargs


def httpx_verify(cert_bundle: str, insecure: bool):
    """``verify=`` for httpx.

    The bundle is added to the system CAs rather than replacing them: a realm
    that stores uploads in S3 hands out signed URLs on a public host.
    """
    if insecure:
        return False
    if cert_bundle:
        import ssl

        context = ssl.create_default_context()
        context.load_verify_locations(cafile=cert_bundle)
        return context
    return True
