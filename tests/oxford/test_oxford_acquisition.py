"""Tests for AcquisitionController: run, failure, timeout, listeners, map-id fallback.

Uses the in-process simulator; no AZtec or AutoScript needed.
"""

import pytest


from pytribeam.external_oem.oxford.enums import AcquisitionState, AcquisitionType
from pytribeam.external_oem.oxford.errors import (
    AcquisitionBusyError,
    AcquisitionError,
    AcquisitionTimeoutError,
)
from pytribeam.external_oem.oxford.models import AcquisitionConfig
from pytribeam.external_oem.oxford.session import AztecSession
from pytribeam.external_oem.oxford.simulator import Simulator

pytestmark = pytest.mark.detached

_POLL = 0.01
_TIMEOUT = 2.0


def _fast_sim(**kwargs):
    return Simulator(
        acquisition_seconds=0.05,
        progress_steps=2,
        event_delay_s=0.001,
        ebsd_speed_mm_s=100000.0,
        eds_move_s=0.01,
        eds_cool_s=0.01,
        **kwargs,
    )


def _connect_insert_ebsd(az):
    az.ebsd.insert(poll_interval=_POLL, timeout=_TIMEOUT)


def _connect_insert_eds(az):
    az.eds.insert(poll_interval=_POLL, timeout=_TIMEOUT)


class TestRunCompletion:
    def test_ebsd_run_completes_with_ok_result(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            _connect_insert_ebsd(az)
            result = az.acquisition.run(
                AcquisitionConfig(AcquisitionType.EBSD_MAP), timeout=_TIMEOUT
            )
            assert result.ok
            assert result.state == AcquisitionState.COMPLETED
            assert result.ebsd_map_id is not None

    def test_eds_run_completes_and_returns_map_id(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            _connect_insert_eds(az)
            result = az.acquisition.run(
                AcquisitionConfig(AcquisitionType.EDS_MAP), timeout=_TIMEOUT
            )
            assert result.ok
            assert result.eds_map_id is not None

    def test_named_run_stores_name_in_result(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            _connect_insert_ebsd(az)
            result = az.acquisition.run(
                AcquisitionConfig(AcquisitionType.EBSD_MAP),
                name="slice_0001",
                timeout=_TIMEOUT,
            )
            assert result.ok
            assert result.item_name is not None
            assert "slice_0001" in result.item_name

    def test_result_has_timing(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            _connect_insert_ebsd(az)
            result = az.acquisition.run(
                AcquisitionConfig(AcquisitionType.EBSD_MAP), timeout=_TIMEOUT
            )
            assert result.started_at is not None
            assert result.finished_at is not None
            assert result.duration_s is not None
            assert result.duration_s >= 0.0

    def test_is_running_during_acquisition(self):
        sim = _fast_sim()
        sim.acquisition_seconds = 60.0  # long acquisition
        with AztecSession.simulated(sim) as az:
            _connect_insert_ebsd(az)
            job = az.acquisition.start()
            assert az.acquisition.is_running
            assert az.acquisition.current_job is job
            # Clean up: stop it
            az.acquisition.stop(immediate=True)


class TestRunFailure:
    def test_failed_acquisition_raises_acquisition_error(self):
        sim = _fast_sim()
        sim.fail_next_acquisition = "beam blanked"
        with AztecSession.simulated(sim) as az:
            with pytest.raises(AcquisitionError, match="beam blanked"):
                az.acquisition.run(
                    AcquisitionConfig(AcquisitionType.EBSD_MAP), timeout=_TIMEOUT
                )

    def test_failed_acquisition_carries_result(self):
        sim = _fast_sim()
        sim.fail_next_acquisition = "some error"
        with AztecSession.simulated(sim) as az:
            try:
                az.acquisition.run(
                    AcquisitionConfig(AcquisitionType.EBSD_MAP), timeout=_TIMEOUT
                )
            except AcquisitionError as exc:
                assert exc.result is not None
                assert not exc.result.ok
            else:
                pytest.fail("expected AcquisitionError")

    def test_no_raise_when_raise_on_error_false(self):
        sim = _fast_sim()
        sim.fail_next_acquisition = "some error"
        with AztecSession.simulated(sim) as az:
            result = az.acquisition.run(
                AcquisitionConfig(AcquisitionType.EBSD_MAP),
                timeout=_TIMEOUT,
                raise_on_error=False,
            )
            assert not result.ok
            assert result.state == AcquisitionState.ERROR

    def test_detector_not_inserted_raises(self):
        sim = _fast_sim()
        # EBSD not inserted: readiness_problem reports "not inserted".
        with AztecSession.simulated(sim) as az:
            with pytest.raises(AcquisitionError):
                az.acquisition.run(
                    AcquisitionConfig(AcquisitionType.EBSD_MAP), timeout=_TIMEOUT
                )

    def test_second_start_while_running_raises_busy(self):
        sim = _fast_sim()
        sim.acquisition_seconds = 60.0
        with AztecSession.simulated(sim) as az:
            _connect_insert_ebsd(az)
            az.acquisition.start()
            with pytest.raises(AcquisitionBusyError):
                az.acquisition.start()
            az.acquisition.stop(immediate=True)


class TestRunTimeout:
    def test_timeout_raises_acquisition_timeout_error(self):
        sim = _fast_sim()
        sim.acquisition_seconds = 60.0  # long acquisition
        with AztecSession.simulated(sim) as az:
            _connect_insert_ebsd(az)
            with pytest.raises(AcquisitionTimeoutError):
                az.acquisition.run(
                    AcquisitionConfig(AcquisitionType.EBSD_MAP),
                    timeout=0.05,
                    stop_on_timeout=True,
                )


class TestListeners:
    def test_started_and_finished_listeners_fire(self):
        sim = _fast_sim()
        events = []
        with AztecSession.simulated(sim) as az:
            _connect_insert_ebsd(az)
            az.acquisition.add_listener("started", lambda job: events.append("started"))
            az.acquisition.add_listener(
                "finished", lambda job, result: events.append("finished")
            )
            az.acquisition.run(
                AcquisitionConfig(AcquisitionType.EBSD_MAP), timeout=_TIMEOUT
            )
        assert "started" in events
        assert "finished" in events

    def test_progress_listener_fires_with_valid_percent(self):
        sim = _fast_sim()
        progress = []
        with AztecSession.simulated(sim) as az:
            _connect_insert_ebsd(az)
            az.acquisition.add_listener(
                "progress", lambda job, prog: progress.append(prog.percent)
            )
            az.acquisition.run(
                AcquisitionConfig(AcquisitionType.EBSD_MAP), timeout=_TIMEOUT
            )
        assert progress
        assert all(0 <= p <= 100 for p in progress)

    def test_listener_remover_stops_further_callbacks(self):
        sim = _fast_sim()
        calls = []
        with AztecSession.simulated(sim) as az:
            _connect_insert_ebsd(az)
            remove = az.acquisition.add_listener("started", lambda job: calls.append(1))
            remove()
            az.acquisition.run(
                AcquisitionConfig(AcquisitionType.EBSD_MAP), timeout=_TIMEOUT
            )
        assert calls == []

    def test_add_listener_unknown_event_raises_value_error(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            with pytest.raises(ValueError, match="event must be one of"):
                az.acquisition.add_listener("no_such_event", lambda: None)


class TestMapIdFallback:
    def test_ids_recovered_from_data_tree_when_absent_from_status(self):
        """AZtec sometimes omits map ids from the status unless status images
        were requested.  The controller recovers them from the data tree."""
        sim = _fast_sim()
        sim.ids_only_with_status_images = True  # ids absent without images
        with AztecSession.simulated(sim) as az:
            _connect_insert_ebsd(az)
            result = az.acquisition.run(
                AcquisitionConfig(AcquisitionType.EBSD_MAP), timeout=_TIMEOUT
            )
            assert result.ebsd_map_id is not None
            assert result.ids_from_tree

    def test_ids_present_normally_do_not_set_ids_from_tree(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            _connect_insert_ebsd(az)
            result = az.acquisition.run(
                AcquisitionConfig(AcquisitionType.EBSD_MAP), timeout=_TIMEOUT
            )
            assert result.ebsd_map_id is not None
            assert not result.ids_from_tree


class TestRunSeries:
    def test_run_series_runs_multiple_acquisitions(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            _connect_insert_ebsd(az)
            # Remove the 1-second settle delay between acquisitions.
            az.acquisition.settle_time_s = 0.0
            configs = [
                AcquisitionConfig(AcquisitionType.EBSD_MAP),
                AcquisitionConfig(AcquisitionType.EBSD_MAP),
            ]
            results = az.acquisition.run_series(configs, timeout=_TIMEOUT)
            assert len(results) == 2
            assert all(r.ok for r in results)

    def test_run_series_mismatched_names_raises(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            _connect_insert_ebsd(az)
            with pytest.raises(ValueError):
                az.acquisition.run_series(
                    [AcquisitionConfig(AcquisitionType.EBSD_MAP)],
                    names=["a", "b"],  # one config, two names
                    timeout=_TIMEOUT,
                )


class TestEstimateTime:
    def test_estimate_time_returns_positive_number(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            t = az.acquisition.estimate_time(AcquisitionType.EBSD_MAP)
            assert t is not None
            assert t > 0.0
