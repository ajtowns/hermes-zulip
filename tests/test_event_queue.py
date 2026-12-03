"""The adapter's own event-queue loop (``ZulipAdapter._run_event_queue``)."""

from __future__ import annotations

import importlib.util
import sys
import threading
from pathlib import Path

import pytest


def _load_adapter():
    """Import the plugin as a package so adapter.py's relative imports work."""
    name = "zulip_plugin_eventq"
    if name not in sys.modules:
        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location(
            name, root / "__init__.py", submodule_search_locations=[str(root)]
        )
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    return sys.modules[f"{name}.adapter"]


adapter_mod = _load_adapter()


class ReadTimeout(Exception):
    """Stands in for requests.exceptions.ReadTimeout (matched by name)."""


class Unauthorized(Exception):
    http_status = 401


def _ok(*events):
    return {"result": "success", "events": list(events)}


def _msg(event_id, message_id):
    return {"id": event_id, "type": "message", "op": "add", "message": {"id": message_id}}


BAD_QUEUE = {"result": "error", "code": "BAD_EVENT_QUEUE_ID", "msg": "Bad event queue id: q1"}


class FakeClient:
    """Scripted register/poll. A script entry is a dict to return, an
    exception to raise, or a callable taking the request and returning one."""

    def __init__(self, script, calls):
        self.script = list(script)
        self.calls = calls
        self.queues = 0

    def register(self, event_types=None, narrow=None, **kwargs):
        self.queues += 1
        self.calls.append(("register", f"q{self.queues}"))
        return {"result": "success", "queue_id": f"q{self.queues}", "last_event_id": -1}

    def call_endpoint(self, url=None, method="POST", request=None, **kwargs):
        assert url == "events" and method == "GET"
        self.calls.append(("poll", request["queue_id"], request["last_event_id"]))
        step = self.script.pop(0)
        if callable(step):
            step = step(request)
        if isinstance(step, BaseException):
            raise step
        return step


def _make_adapter(calls, *, catchup=False):
    a = object.__new__(adapter_mod.ZulipAdapter)
    a._event_generation = 1
    a._closing = False
    a._catchup_enabled = catchup
    a._shutdown_event = threading.Event()
    a._consecutive_failures = 0
    a._client = None
    a.dispatched = []
    a.fatal = []
    a._on_zulip_event = lambda event: a.dispatched.append(event["id"])
    a._run_missed_message_catchup = lambda generation=None: calls.append(("catchup",))
    a._set_fatal_error = lambda code, msg, retryable: a.fatal.append(code)
    return a


def _retire(a, result=None):
    """A script step that does what connect()/disconnect() do, then returns."""
    def step(request):
        a._event_generation += 1
        return result if result is not None else _ok({"id": 99, "type": "heartbeat"})
    return step


def _run(a, client, timeout=5.0):
    t = threading.Thread(target=a._run_event_queue, args=(client,), daemon=True)
    t.start()
    t.join(timeout)
    assert not t.is_alive(), "event loop did not exit"


def test_dispatches_events_and_advances_last_event_id():
    calls = []
    a = _make_adapter(calls)
    client = FakeClient([_ok(_msg(0, 10), _msg(1, 11)), _retire(a)], calls)
    _run(a, client)
    assert a.dispatched == [0, 1]
    assert calls == [("register", "q1"), ("poll", "q1", -1), ("poll", "q1", 1)]


def test_catchup_runs_after_register_and_again_after_bad_queue():
    calls = []
    a = _make_adapter(calls, catchup=True)
    client = FakeClient([BAD_QUEUE, _retire(a)], calls)
    _run(a, client)
    assert calls == [
        ("register", "q1"), ("catchup",), ("poll", "q1", -1),
        ("register", "q2"), ("catchup",), ("poll", "q2", -1),
    ]


def test_old_style_bad_queue_message_also_reregisters():
    calls = []
    a = _make_adapter(calls)
    client = FakeClient([{"result": "error", "msg": "Bad event queue id: q1"}, _retire(a)], calls)
    _run(a, client)
    assert [c for c in calls if c[0] == "register"] == [("register", "q1"), ("register", "q2")]


def test_retired_reader_exits_after_blocked_poll_and_drops_its_events():
    calls = []
    a = _make_adapter(calls)
    polling = threading.Event()
    release = threading.Event()

    def blocked_poll(request):
        polling.set()
        assert release.wait(5.0)
        return _ok(_msg(5, 50))

    client = FakeClient([blocked_poll], calls)
    t = threading.Thread(target=a._run_event_queue, args=(client,), daemon=True)
    t.start()
    assert polling.wait(5.0)
    a._event_generation += 1  # what connect()/disconnect() do
    release.set()
    t.join(5.0)
    assert not t.is_alive()
    assert a.dispatched == []
    assert client.script == []  # it did not poll again


def test_poll_timeout_repolls_the_same_queue_without_backoff():
    calls = []
    a = _make_adapter(calls)
    client = FakeClient([ReadTimeout("read timed out"), _retire(a)], calls)
    _run(a, client)
    assert calls == [("register", "q1"), ("poll", "q1", -1), ("poll", "q1", -1)]
    assert a._consecutive_failures == 0


def test_error_result_backs_off_and_shutdown_ends_the_wait():
    calls = []
    a = _make_adapter(calls)
    a._shutdown_event.set()  # backoff wait returns at once, as on disconnect
    client = FakeClient([{"result": "http-error", "msg": "server restarting"}], calls)
    _run(a, client)
    assert a._consecutive_failures == 1
    assert calls == [("register", "q1"), ("poll", "q1", -1)]


def test_non_retryable_error_is_fatal():
    calls = []
    a = _make_adapter(calls)
    client = FakeClient([Unauthorized("nope")], calls)
    _run(a, client)
    assert a.fatal == ["ZULIP_EVENT_QUEUE_FATAL"]


def test_register_failure_backs_off():
    calls = []
    a = _make_adapter(calls)
    a._shutdown_event.set()

    class RefusingClient(FakeClient):
        def register(self, event_types=None, narrow=None, **kwargs):
            self.calls.append(("register", "refused"))
            return {"result": "error", "msg": "rate limited", "code": "RATE_LIMIT_HIT"}

    _run(a, RefusingClient([], calls))
    assert calls == [("register", "refused")]
    assert a._consecutive_failures == 1


@pytest.mark.parametrize("result, expected", [
    ({"result": "error", "code": "BAD_EVENT_QUEUE_ID", "msg": "x"}, True),
    ({"result": "error", "msg": "Bad event queue id: abc"}, True),
    ({"result": "error", "msg": "Something else"}, False),
    ({"result": "http-error"}, False),
])
def test_is_bad_queue(result, expected):
    assert adapter_mod._is_bad_queue(result) is expected


def test_disconnect_does_not_wait_for_a_blocked_poll():
    """disconnect() returns at once; the reader exits when its poll returns."""
    import asyncio
    import time

    calls = []
    a = _make_adapter(calls)
    polling = threading.Event()
    release = threading.Event()

    def blocked_poll(request):
        polling.set()
        assert release.wait(5.0)
        return _ok(_msg(7, 70))

    client = FakeClient([blocked_poll], calls)
    client.session = None  # _close_zulip_http_session looks for one
    a._client = client
    a._model_picker_state = {}
    a._event_futures = []
    a._seen_events = {}
    a._stream_id_cache, a._stream_name_cache, a._user_id_cache = {}, {}, {}
    a._loop = None
    a._release_platform_lock = lambda: None
    a._mark_disconnected = lambda: None

    async def no_tasks():
        return None

    a.cancel_background_tasks = no_tasks

    t = threading.Thread(target=a._run_event_queue, args=(client,), daemon=True)
    a._event_thread = t
    t.start()
    assert polling.wait(5.0)

    started = time.monotonic()
    asyncio.run(a.disconnect())
    assert time.monotonic() - started < 1.0
    assert t.is_alive()  # still in its poll

    release.set()
    t.join(5.0)
    assert not t.is_alive()
    assert a.dispatched == []

