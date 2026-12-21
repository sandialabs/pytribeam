"""Tests for AztecSession: connect/disconnect, context manager, properties.

No AZtec or AutoScript needed; runs the in-process simulator.
"""

import pytest


from pytribeam.external_oem.oxford.enums import AcquisitionType
from pytribeam.external_oem.oxford.errors import AztecConnectionError, NotConnectedError
from pytribeam.external_oem.oxford.session import AztecSession
from pytribeam.external_oem.oxford.simulator import Simulator

pytestmark = pytest.mark.detached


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


class TestConnectDisconnect:
    def test_context_manager_connects_and_disconnects(self):
        sim = _fast_sim()
        az = AztecSession.simulated(sim)
        assert not az.is_connected
        with az:
            assert az.is_connected
        assert not az.is_connected

    def test_connect_returns_session(self):
        sim = _fast_sim()
        az = AztecSession.simulated(sim)
        returned = az.connect()
        assert returned is az
        az.disconnect()

    def test_double_connect_is_safe(self):
        sim = _fast_sim()
        az = AztecSession.simulated(sim)
        az.connect()
        az.connect()  # should not raise or create a second session
        assert az.is_connected
        az.disconnect()

    def test_double_disconnect_is_safe(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            pass
        az.disconnect()  # already disconnected; must not raise

    def test_refuse_connections_raises_aztec_connection_error(self):
        sim = _fast_sim()
        sim.refuse_connections = True
        with pytest.raises(AztecConnectionError):
            AztecSession.simulated(sim).connect()

    def test_controllers_before_connect_raise_not_connected(self):
        sim = _fast_sim()
        az = AztecSession.simulated(sim)
        with pytest.raises(NotConnectedError):
            _ = az.detectors

    def test_acquisition_before_connect_raises(self):
        sim = _fast_sim()
        az = AztecSession.simulated(sim)
        with pytest.raises(NotConnectedError):
            _ = az.acquisition

    def test_disconnect_during_running_acquisition_does_not_raise(self):
        sim = _fast_sim()
        sim.acquisition_seconds = 60.0  # long
        with AztecSession.simulated(sim) as az:
            az.ebsd.insert(poll_interval=0.01, timeout=1.0)
            az.acquisition.start()
            # Exit context (disconnect) while acquisition is running


class TestVersionsAndStatus:
    def test_versions_non_empty_after_connect(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            assert az.client_version
            assert az.server_version

    def test_versions_none_before_connect(self):
        sim = _fast_sim()
        az = AztecSession.simulated(sim)
        # _require() fails → property returns None
        assert az.client_version is None
        assert az.server_version is None

    def test_ping_returns_true_when_connected(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            assert az.ping()

    def test_ping_returns_false_when_not_connected(self):
        sim = _fast_sim()
        az = AztecSession.simulated(sim)
        assert not az.ping()

    def test_status_connected_is_healthy(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            st = az.status()
            assert st.connected
            assert st.healthy
            assert st.address

    def test_status_includes_detector_names(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            st = az.status()
            names = [d.info.name for d in st.detectors]
            assert names  # at least one detector found

    def test_technique_readiness_ebsd_before_insert_is_not_ready(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            r = az.technique_readiness(AcquisitionType.EBSD_MAP)
            assert r.ready is False

    def test_technique_readiness_ebsd_after_insert_is_ready(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            az.ebsd.insert(poll_interval=0.01, timeout=1.0)
            r = az.technique_readiness(AcquisitionType.EBSD_MAP)
            assert r.ready is True

    def test_address_contains_host_and_port(self):
        sim = _fast_sim()
        az = AztecSession.simulated(sim)
        assert ":" in az.address


class TestAztecIsLocal:
    def test_simulated_api_is_not_local(self):
        sim = _fast_sim()
        # SimulatedApi.uses_network = False, so aztec_is_local is always False.
        with AztecSession.simulated(sim) as az:
            assert not az.aztec_is_local


class TestReleaseAcquisition:
    def test_release_then_access_acquisition_creates_new_client(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            ctl1 = az.acquisition
            az.release_acquisition()
            assert ctl1._released
            ctl2 = az.acquisition
            assert ctl2 is not ctl1

    def test_release_acquisition_before_acquire_does_nothing(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            # No acquisition client yet; release should not raise.
            az.release_acquisition()
