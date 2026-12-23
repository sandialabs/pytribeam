"""Tests for EBSD and EDS detector motion, state and fault handling.

Uses the in-process simulator; no AZtec or AutoScript needed.
"""

import threading
import time
from types import SimpleNamespace

import pytest


from pytribeam.external_oem.oxford import detectors
from pytribeam.external_oem.oxford.enums import (
    DeviceType,
    InsertionPositionState,
    OperatingMode,
    OperatingState,
)
from pytribeam.external_oem.oxford.errors import (
    ConnectionLostError,
    DetectorError,
    DetectorNotFoundError,
    DetectorTimeoutError,
    InterlockError,
)
from pytribeam.external_oem.oxford.session import AztecSession
from pytribeam.external_oem.oxford.simulator import Simulator

pytestmark = pytest.mark.detached


def _count_drive_ins(monkeypatch, az):
    """List that gets a 1 for every DriveIn the EBSD camera receives."""
    control = az.ebsd._sub("InsertionControl", "insertion control")
    calls = []
    real = control.DriveIn

    def counted():
        calls.append(1)
        return real()

    monkeypatch.setattr(control, "DriveIn", counted)
    return calls


class _StaleInsertionControl:
    """The plugin's cached insertion control, with its last callback lost.

    Once the camera is fully in, `State` keeps returning the update before it:
    stopped at INTERMEDIATE just short of IN, as seen on macOS (2026-12-23).
    """

    def __init__(self, real, *, stale_mm):
        self._real = real
        self._stale_mm = stale_mm
        self.DriveIn = real.DriveIn
        self.DriveOut = real.DriveOut
        self.Stop = real.Stop

    @property
    def State(self):
        state = self._real.State
        if state.State != InsertionPositionState.IN:
            return state
        stale = SimpleNamespace(**vars(state))
        stale.Position = self._stale_mm
        stale.State = InsertionPositionState.INTERMEDIATE
        stale.CanDriveIn = True
        return stale


_POLL = 0.01
_TIMEOUT = 1.0


def _fast_sim(**kwargs):
    options = dict(
        acquisition_seconds=0.05,
        progress_steps=2,
        event_delay_s=0.001,
        ebsd_speed_mm_s=100000.0,
        eds_move_s=0.01,
        eds_cool_s=0.01,
    )
    options.update(kwargs)
    return Simulator(**options)


class TestEbsdInsertion:
    def test_insert_moves_to_in_position(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            st = az.ebsd.insert(poll_interval=_POLL, timeout=_TIMEOUT)
            assert st.state == InsertionPositionState.IN
            assert az.ebsd.is_inserted
            assert not az.ebsd.is_retracted

    def test_two_stage_insert_sends_a_second_drive_in(self, monkeypatch):
        """Reported: the camera stopped at INTERMEDIATE after a fast first move,
        pyTriBeam took that as a failed insert and retracted, and AZtec hung.
        The camera needs a second DriveIn for the slow move in."""
        monkeypatch.setattr(detectors, "STALL_GRACE_S", 0.05)
        sim = _fast_sim()
        sim.ebsd.stage_mm = 120.0
        with AztecSession.simulated(sim) as az:
            drive_ins = _count_drive_ins(monkeypatch, az)
            st = az.ebsd.insert(poll_interval=_POLL, timeout=_TIMEOUT)

            assert st.state == InsertionPositionState.IN
            assert st.position_mm == pytest.approx(sim.ebsd.in_mm)
            assert drive_ins == [1, 1]

    def test_insert_stops_after_two_drive_ins(self, monkeypatch):
        """A camera still short of IN after the second DriveIn is an error;
        the insert does not keep pushing it."""
        monkeypatch.setattr(detectors, "STALL_GRACE_S", 0.05)
        sim = _fast_sim()
        sim.ebsd.stage_mm = 120.0
        with AztecSession.simulated(sim) as az:
            drive_ins = _count_drive_ins(monkeypatch, az)
            monkeypatch.setattr(sim.ebsd, "in_mm", 170.0)  # IN is never reached
            with pytest.raises(DetectorError, match="after 2 drive-in"):
                az.ebsd.insert(poll_interval=_POLL, timeout=_TIMEOUT)

            assert drive_ins == [1, 1]

    def test_insert_raises_at_once_when_aztec_link_drops(self, monkeypatch):
        """Reported: AZtec crashed 12 s into the slow insert stage; the plugin's
        cached state stopped changing, so the insert waited 93 s for its 120 s
        timeout, then Stop failed on the faulted channel. A dropped link must
        raise within a few polls and must not send Stop."""
        sim = _fast_sim(ebsd_speed_mm_s=20.0)  # 180 mm in 9 s
        with AztecSession.simulated(sim) as az:
            control = az.ebsd._sub("InsertionControl", "insertion control")
            stops = []
            monkeypatch.setattr(control, "Stop", lambda: stops.append(1))
            threading.Timer(0.2, setattr, (sim, "link_down", True)).start()
            t0 = time.monotonic()
            with pytest.raises(ConnectionLostError, match="connection to AZtec"):
                az.ebsd.insert(poll_interval=_POLL, timeout=5.0)
            elapsed_s = time.monotonic() - t0

            assert elapsed_s < 1.0  # 0.2 s to the drop, then one 0.01 s poll
            assert stops == []

    def test_timeout_does_not_wait_on_a_stop_that_never_returns(self, monkeypatch):
        """Reported on macOS: after the insert timeout, Stop waited 600 s for a
        reply that never came, and Ctrl+C did nothing. The timeout must raise
        after STOP_WAIT_S, not after Stop returns."""
        monkeypatch.setattr(detectors, "STOP_WAIT_S", 0.1)
        sim = _fast_sim(ebsd_speed_mm_s=20.0)  # 180 mm in 9 s
        release = threading.Event()
        with AztecSession.simulated(sim) as az:
            control = az.ebsd._sub("InsertionControl", "insertion control")
            monkeypatch.setattr(control, "Stop", lambda: release.wait(5.0))
            t0 = time.monotonic()
            try:
                with pytest.raises(DetectorTimeoutError):
                    az.ebsd.insert(poll_interval=_POLL, timeout=0.2)
                elapsed_s = time.monotonic() - t0
            finally:
                release.set()

            assert elapsed_s < 1.0  # 0.2 s timeout + 0.1 s stop wait

    def test_insert_asks_aztec_before_trusting_a_stopped_cache(self, monkeypatch):
        """Reported on macOS: the cached state stopped at INTERMEDIATE, 249.3 mm,
        while AZtec had the camera IN at 250 mm. pyTriBeam sent a second DriveIn
        and then failed. The stop must be checked against AZtec directly."""
        monkeypatch.setattr(detectors, "STALL_GRACE_S", 0.05)
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            real = az.ebsd._sub("InsertionControl", "insertion control")
            stale = _StaleInsertionControl(real, stale_mm=sim.ebsd.in_mm - 0.7)
            monkeypatch.setattr(
                az.ebsd, "_ctrl", SimpleNamespace(InsertionControl=stale)
            )
            drive_ins = _count_drive_ins(monkeypatch, az)

            st = az.ebsd.insert(poll_interval=_POLL, timeout=_TIMEOUT)

            assert st.state == InsertionPositionState.IN
            assert st.position_mm == pytest.approx(sim.ebsd.in_mm)
            assert drive_ins == [1]

    def test_retract_moves_to_out_position(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            az.ebsd.insert(poll_interval=_POLL, timeout=_TIMEOUT)
            st = az.ebsd.retract(poll_interval=_POLL, timeout=_TIMEOUT)
            assert st.state == InsertionPositionState.OUT
            assert az.ebsd.is_retracted

    def test_insert_already_inserted_is_no_op(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            az.ebsd.insert(poll_interval=_POLL, timeout=_TIMEOUT)
            # Second insert: returns immediately with IN state.
            st = az.ebsd.insert(poll_interval=_POLL, timeout=_TIMEOUT)
            assert st.state == InsertionPositionState.IN

    def test_retract_already_retracted_is_no_op(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            # Starts retracted; retract is a no-op.
            st = az.ebsd.retract(poll_interval=_POLL, timeout=_TIMEOUT)
            assert st.state == InsertionPositionState.OUT

    def test_fault_raises_detector_error_on_insert(self):
        sim = _fast_sim()
        sim.ebsd.fault = True
        with AztecSession.simulated(sim) as az:
            with pytest.raises(DetectorError):
                az.ebsd.insert(poll_interval=_POLL, timeout=_TIMEOUT)

    def test_touch_sensor_aborts_insert_and_sets_touching(self):
        sim = _fast_sim()
        sim.ebsd.touch_at_mm = 50.0  # will touch at 50 mm during insertion
        with AztecSession.simulated(sim) as az:
            with pytest.raises(DetectorError, match="touch"):
                az.ebsd.insert(poll_interval=_POLL, timeout=_TIMEOUT)
        assert sim.ebsd.touching

    def test_interlock_blocks_insert(self):
        sim = _fast_sim()

        def interlock(detector, action):
            if action == "insert":
                return False
            return True

        with AztecSession.simulated(sim, interlock=interlock) as az:
            with pytest.raises(InterlockError):
                az.ebsd.insert(poll_interval=_POLL, timeout=_TIMEOUT)

    def test_interlock_raising_exception_wraps_as_interlock_error(self):
        sim = _fast_sim()

        def interlock(detector, action):
            raise ValueError("cannot insert now")

        with AztecSession.simulated(sim, interlock=interlock) as az:
            with pytest.raises(InterlockError, match="cannot insert now"):
                az.ebsd.insert(poll_interval=_POLL, timeout=_TIMEOUT)

    def test_retract_never_calls_interlock(self):
        sim = _fast_sim()

        def interlock(detector, action):
            raise InterlockError("interlock always fires")

        with AztecSession.simulated(sim, interlock=interlock) as az:
            # Already retracted; retract is no-op and must not call interlock.
            st = az.ebsd.retract(poll_interval=_POLL, timeout=_TIMEOUT)
            assert st.state == InsertionPositionState.OUT

    def test_position_mm_at_fully_inserted(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            az.ebsd.insert(poll_interval=_POLL, timeout=_TIMEOUT)
            assert abs(az.ebsd.position_mm - sim.ebsd.in_mm) < 0.5

    def test_move_to_intermediate_position(self):
        sim = _fast_sim()
        target_mm = 90.0
        with AztecSession.simulated(sim) as az:
            st = az.ebsd.move_to(target_mm, poll_interval=_POLL, timeout=_TIMEOUT)
            assert abs(st.position_mm - target_mm) <= 0.1


class TestEbsdTiltAndProximity:
    def test_has_tilt_control(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            assert az.ebsd.has_tilt_control

    def test_tilt_to_moves_to_target(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            st = az.ebsd.tilt_to(5.0, poll_interval=_POLL, timeout=_TIMEOUT)
            assert abs(st.position_mm - 5.0) <= 0.1

    def test_has_proximity_control(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            assert az.ebsd.has_proximity_control

    def test_proximity_sensor_enabled_by_default(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            assert az.ebsd.proximity_sensor_enabled()


class TestEbsdStatus:
    def test_insertion_state_before_insert(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            st = az.ebsd.insertion_state()
            assert st.state == InsertionPositionState.OUT
            assert not st.is_touching
            assert st.has_touch_sensor

    def test_status_has_no_error(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            status = az.ebsd.status()
            assert status.error is None
            assert status.insertion is not None


class TestEdsInsertion:
    def test_insert_and_retract(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            st = az.eds.insert(poll_interval=_POLL, timeout=_TIMEOUT)
            assert st.state == InsertionPositionState.IN
            assert az.eds.is_inserted
            st2 = az.eds.retract(poll_interval=_POLL, timeout=_TIMEOUT)
            assert st2.state == InsertionPositionState.OUT
            assert az.eds.is_retracted

    def test_fault_raises_on_insert(self):
        sim = _fast_sim()
        sim.eds.fault = True
        with AztecSession.simulated(sim) as az:
            with pytest.raises(DetectorError):
                az.eds.insert(poll_interval=_POLL, timeout=_TIMEOUT)


class TestEdsThermal:
    def test_starts_cold(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            ts = az.eds.thermal_state()
            assert ts.operating_state == OperatingState.COLD

    def test_cooling_when_cold_at_in_future(self):
        sim = _fast_sim()
        sim.eds._cold_at = time.monotonic() + 3600.0
        with AztecSession.simulated(sim) as az:
            ts = az.eds.thermal_state()
            assert ts.operating_state == OperatingState.COOLING

    def test_enter_standby_changes_state(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            az.eds.enter_standby()
            ts = az.eds.thermal_state()
            assert ts.operating_state == OperatingState.STANDBY
            assert ts.operating_mode == OperatingMode.STANDBY

    def test_enter_automatic_then_wait_for_cold(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            az.eds.enter_standby()
            az.eds.enter_automatic()
            ts = az.eds.wait_for_operating_state(
                states=(OperatingState.COLD,),
                timeout=1.0,
                poll_interval=0.01,
            )
            assert ts.operating_state == OperatingState.COLD


class TestDetectorManager:
    def test_list_detectors_returns_ebsd_and_eds(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            infos = az.detectors.list()
            types = {i.device_type for i in infos}
            assert DeviceType.EBSD in types
            assert DeviceType.ED in types

    def test_no_eds_raises_not_found(self):
        sim = _fast_sim(with_eds=False)
        with AztecSession.simulated(sim) as az:
            with pytest.raises(DetectorNotFoundError):
                _ = az.eds

    def test_statuses_includes_all_detectors(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            statuses = az.detectors.statuses()
            assert len(statuses) == 2
            assert all(s.error is None for s in statuses)

    def test_retract_all(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            az.ebsd.insert(poll_interval=_POLL, timeout=_TIMEOUT)
            az.eds.insert(poll_interval=_POLL, timeout=_TIMEOUT)
            errors = az.detectors.retract_all(timeout=_TIMEOUT)
            assert errors == []
            assert az.ebsd.is_retracted
            assert az.eds.is_retracted

    def test_retract_on_disconnect_retracts_before_leaving(self):
        sim = _fast_sim()
        az = AztecSession.simulated(sim, retract_on_disconnect=True)
        with az:
            az.ebsd.insert(poll_interval=_POLL, timeout=_TIMEOUT)
        # After disconnect, the hardware position should be at 0.0 (retracted).
        assert sim.ebsd.insertion.position() < sim.ebsd.in_mm
