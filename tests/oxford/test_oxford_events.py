"""Tests for _events helpers: EventWaiter, wait_interruptibly, subscribe, safe, translate.

No AZtec or AutoScript needed.  SimEvent from the simulator is used as the
proxy for .NET events (both implement ``__iadd__`` / ``__isub__``).
"""

import threading
import time

import pytest


from pytribeam.external_oem.oxford._events import (
    EventWaiter,
    safe,
    subscribe,
    translate,
    wait_interruptibly,
)
from pytribeam.external_oem.oxford.errors import AztecError, DetectorError
from pytribeam.external_oem.oxford.simulator import SimEvent

pytestmark = pytest.mark.detached


class _FakeApi:
    """Minimal API stand-in for translate()."""

    @staticmethod
    def message(e):
        return str(e)


# ---------------------------------------------------------------------------
# SimEvent
# ---------------------------------------------------------------------------


class TestSimEvent:
    """The simulator's SimEvent is exercised here because subscribe() and
    EventWaiter depend on its ``__iadd__``/``__isub__`` protocol."""

    def test_fire_calls_all_handlers(self):
        ev = SimEvent()
        calls = []
        ev += lambda s, a: calls.append(a)
        ev += lambda s, a: calls.append(a * 2)
        ev.fire("sender", 10)
        assert calls == [10, 20]

    def test_remove_handler_stops_calls(self):
        ev = SimEvent()
        calls = []
        h = lambda s, a: calls.append(a)  # noqa: E731
        ev += h
        ev -= h
        ev.fire("sender", 1)
        assert calls == []

    def test_handler_count_tracks_additions_and_removals(self):
        ev = SimEvent()
        h1 = lambda s, a: None  # noqa: E731
        h2 = lambda s, a: None  # noqa: E731
        ev += h1
        ev += h2
        assert ev.handler_count == 2
        ev -= h1
        assert ev.handler_count == 1

    def test_fire_from_background_thread(self):
        ev = SimEvent()
        received = []
        ev += lambda s, a: received.append(a)

        def later():
            time.sleep(0.02)
            ev.fire("s", "async")

        threading.Thread(target=later, daemon=True).start()
        time.sleep(0.05)
        assert received == ["async"]


# ---------------------------------------------------------------------------
# subscribe
# ---------------------------------------------------------------------------


class TestSubscribe:
    def test_subscribe_and_fire(self):
        ev = SimEvent()

        class Obj:
            MyEvent = ev

        calls = []
        subscribe(Obj, "MyEvent", lambda s, a: calls.append(a))
        ev.fire("s", 42)
        assert calls == [42]

    def test_unsub_removes_handler(self):
        ev = SimEvent()

        class Obj:
            E = ev

        calls = []
        unsub = subscribe(Obj, "E", lambda s, a: calls.append(a))
        unsub()
        ev.fire("s", 99)
        assert calls == []

    def test_unsub_called_twice_is_safe(self):
        ev = SimEvent()

        class Obj:
            E = ev

        unsub = subscribe(Obj, "E", lambda s, a: None)
        unsub()
        unsub()  # second call must not raise


# ---------------------------------------------------------------------------
# safe
# ---------------------------------------------------------------------------


class TestSafe:
    def test_swallows_exception(self):
        def bad(s, a):
            raise RuntimeError("boom")

        wrapped = safe(bad, "test_handler")
        wrapped("sender", "args")  # must not raise

    def test_passes_args_to_handler(self):
        received = []

        def handler(s, a):
            received.append((s, a))

        wrapped = safe(handler, "test")
        wrapped("sender", "value")
        assert received == [("sender", "value")]

    def test_name_attribute_set(self):
        def my_handler(s, a):
            pass

        wrapped = safe(my_handler, "my_handler")
        assert "my_handler" in wrapped.__name__


# ---------------------------------------------------------------------------
# wait_interruptibly
# ---------------------------------------------------------------------------


class TestWaitInterruptibly:
    def test_returns_true_when_event_already_set(self):
        ev = threading.Event()
        ev.set()
        assert wait_interruptibly(ev, timeout=1.0)

    def test_returns_false_on_timeout(self):
        ev = threading.Event()
        result = wait_interruptibly(ev, timeout=0.05, slice_s=0.02)
        assert not result

    def test_wakes_before_timeout_when_set(self):
        ev = threading.Event()

        def setter():
            time.sleep(0.03)
            ev.set()

        threading.Thread(target=setter, daemon=True).start()
        result = wait_interruptibly(ev, timeout=1.0, slice_s=0.1)
        assert result

    def test_none_timeout_returns_true_if_set(self):
        ev = threading.Event()
        ev.set()
        # None timeout = wait forever; already set so returns immediately.
        assert wait_interruptibly(ev, timeout=None)


# ---------------------------------------------------------------------------
# EventWaiter
# ---------------------------------------------------------------------------


class TestEventWaiter:
    def test_happy_path_event_fires_before_wait(self):
        ev = SimEvent()

        class Obj:
            MyEvt = ev

        with EventWaiter(Obj, "MyEvt") as w:
            ev.fire("sender", "result")
            args = w.wait(timeout=1.0)
        assert args == "result"

    def test_timeout_raises_timeout_error(self):
        ev = SimEvent()

        class Obj:
            E = ev

        with EventWaiter(Obj, "E") as w:
            with pytest.raises(TimeoutError):
                w.wait(timeout=0.05)

    def test_predicate_filters_unwanted_firings(self):
        ev = SimEvent()

        class Obj:
            E = ev

        with EventWaiter(Obj, "E", predicate=lambda a: a == "wanted") as w:
            ev.fire("s", "not_wanted")
            ev.fire("s", "wanted")
            args = w.wait(timeout=1.0)
        assert args == "wanted"

    def test_unsubscribes_on_context_exit(self):
        ev = SimEvent()

        class Obj:
            E = ev

        with EventWaiter(Obj, "E") as w:
            ev.fire("s", "v")
            w.wait(timeout=1.0)
        # After __exit__, the handler must have been removed.
        assert ev.handler_count == 0

    def test_delayed_fire_from_background_thread(self):
        """Event fires from a background thread after wait() is called."""
        ev = SimEvent()

        class Obj:
            E = ev

        def later():
            time.sleep(0.03)
            ev.fire("s", "delayed")

        with EventWaiter(Obj, "E") as w:
            threading.Thread(target=later, daemon=True).start()
            args = w.wait(timeout=1.0)
        assert args == "delayed"

    def test_duplicate_fire_does_not_reset_result(self):
        """Only the first matching fire is captured; duplicates are ignored."""
        ev = SimEvent()

        class Obj:
            E = ev

        with EventWaiter(Obj, "E") as w:
            ev.fire("s", "first")
            ev.fire("s", "second")
            args = w.wait(timeout=1.0)
        assert args == "first"


# ---------------------------------------------------------------------------
# translate
# ---------------------------------------------------------------------------


class TestTranslate:
    def test_no_exception_passes_through(self):
        api = _FakeApi()
        with translate(api, AztecError, "nothing"):
            pass  # must not raise

    def test_aztec_error_passes_through_unchanged(self):
        api = _FakeApi()

        class MyErr(AztecError):
            pass

        with pytest.raises(MyErr):
            with translate(api, AztecError, "some operation"):
                raise MyErr("already an aztec error")

    def test_subclass_of_aztec_error_passes_through_unchanged(self):
        api = _FakeApi()
        with pytest.raises(DetectorError):
            with translate(api, AztecError, "sub"):
                raise DetectorError("sub-class passes through")

    def test_other_exception_wrapped_in_target_class(self):
        api = _FakeApi()

        class TargetErr(AztecError):
            pass

        with pytest.raises(TargetErr, match="wrapped"):
            with translate(api, TargetErr, "wrapped"):
                raise ValueError("original message")

    def test_wrapped_exception_has_original_as_cause(self):
        api = _FakeApi()

        class TargetErr(AztecError):
            pass

        try:
            with translate(api, TargetErr, "op"):
                raise ValueError("root cause")
        except TargetErr as exc:
            assert exc.__cause__ is not None
        else:
            pytest.fail("expected TargetErr")
