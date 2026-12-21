"""TFS LaserControl adapter, against a fake `Laser.PythonControl`.

The fake records every LaserControl call and runs on a fake clock, so no
LaserControl, AutoScript or waiting is needed. The hardware classes at the end
read the live LaserControl install and move nothing.
"""

from types import SimpleNamespace

import pytest

from pytribeam.external_oem.adapters import tfs_laser
from pytribeam.external_oem.core import types as oem_types
from pytribeam.external_oem.core.constants import OemConstants
from pytribeam.external_oem.core.errors import DetectorError

OEM = oem_types.ExternalDeviceOEM
STATE = oem_types.RetractableDeviceState
EBSD = oem_types.ExternalTechnique.EBSD
EDS = oem_types.ExternalTechnique.EDS

#: The adapter reads nothing from the settings or the microscope.
SETTINGS = None
MICROSCOPE = object()


class FakeLaserControl:
    """`Laser.PythonControl` stand-in with a fake clock.

    `inserts_needed` sets how many EBSD insert calls the camera takes to report
    inserted (Oxford cameras take two). `map_s` is how long a map runs.
    `idle_after_polls` sets how many EBSD map-status reads stay active.
    """

    def __init__(self):
        self.calls = []
        self.now_s = 1000.0
        self.camera = {EBSD: "Retracted", EDS: "Retracted"}
        self.mapping = {EBSD: "Idle", EDS: "Idle"}
        self.inserts_needed = 1
        self.map_s = 60.0
        self.idle_after_polls = 0
        self.connection_message = "Connection test successful.\n"
        self.status_error = None
        self.expected_min = 1.5

    # clock -----------------------------------------------------------
    def time(self):
        return self.now_s

    def sleep(self, seconds):
        self.calls.append(("sleep", seconds))
        self.now_s += seconds

    # LaserControl ----------------------------------------------------
    def TestConnection(self):
        self.calls.append(("TestConnection",))
        print(self.connection_message, end="")

    def _status(self, technique):
        self.calls.append((f"{technique.value}_CameraStatus",))
        if self.status_error is not None:
            raise self.status_error
        return self.camera[technique]

    def EBSD_CameraStatus(self):
        return self._status(EBSD)

    def EDS_CameraStatus(self):
        return self._status(EDS)

    def EBSD_MappingStatus(self):
        if self.idle_after_polls > 0:
            self.idle_after_polls -= 1
            return "Active"
        return self.mapping[EBSD]

    def EDS_MappingStatus(self):
        return self.mapping[EDS]

    def EBSD_InsertCamera(self):
        self.calls.append(("EBSD_InsertCamera",))
        self.inserts_needed -= 1
        if self.inserts_needed < 1:
            self.camera[EBSD] = "Inserted"

    def EDS_InsertCamera(self):
        self.calls.append(("EDS_InsertCamera",))
        self.camera[EDS] = "Inserted"

    def EBSD_RetractCamera(self):
        self.calls.append(("EBSD_RetractCamera",))
        self.camera[EBSD] = "Retracted"

    def EDS_RetractCamera(self):
        self.calls.append(("EDS_RetractCamera",))
        self.camera[EDS] = "Retracted"

    def EBSD_GetMapExpectedDuration(self):
        return self.expected_min

    def EDS_GetMapExpectedDuration(self):
        return self.expected_min

    def EBSD_StartMap(self):
        self.calls.append(("EBSD_StartMap",))
        self.now_s += self.map_s

    def EDS_StartMap(self):
        self.calls.append(("EDS_StartMap",))
        self.now_s += self.map_s

    def moves(self):
        moving = ("InsertCamera", "RetractCamera")
        return [call[0] for call in self.calls if call[0].endswith(moving)]


@pytest.fixture
def laser(monkeypatch):
    fake = FakeLaserControl()
    monkeypatch.setattr(tfs_laser, "laser_control", fake)
    monkeypatch.setattr(
        tfs_laser, "time", SimpleNamespace(time=fake.time, sleep=fake.sleep)
    )
    return fake


def names(calls):
    return [call[0] for call in calls if call[0] != "sleep"]


@pytest.mark.detached
class TestState:
    def test_reads_each_detector(self, laser):
        laser.camera[EDS] = "Inserted"

        assert tfs_laser.get_ebsd_camera_state(SETTINGS) == STATE.RETRACTED
        assert tfs_laser.get_eds_detector_state(SETTINGS) == STATE.INSERTED

    @pytest.mark.parametrize("reply", ["", "Bogus"])
    def test_unknown_reply_is_a_detector_error(self, laser, reply):
        # PythonControl returns '' when the UI answers with a non-200 status.
        laser.camera[EBSD] = reply

        with pytest.raises(DetectorError, match=f"camera status {reply!r}"):
            tfs_laser.get_ebsd_camera_state(SETTINGS)

    def test_unknown_mapping_reply_is_a_detector_error(self, laser):
        laser.mapping[EDS] = ""

        with pytest.raises(DetectorError, match="mapping status ''"):
            tfs_laser.preflight_eds(SETTINGS, [])

    def test_laser_control_closed_is_a_detector_error(self, laser):
        laser.status_error = RuntimeError("pipe closed")

        with pytest.raises(DetectorError, match="Laser Control"):
            tfs_laser.get_ebsd_camera_state(SETTINGS)


@pytest.mark.detached
class TestInsert:
    def test_oxford_camera_takes_two_insert_calls(self, laser):
        laser.inserts_needed = 2

        assert tfs_laser.insert_ebsd_camera(MICROSCOPE, SETTINGS)
        assert names(laser.calls).count("EBSD_InsertCamera") == 2
        assert ("sleep", OemConstants.laser_control_insert_poll_s) in laser.calls

    def test_already_inserted_does_not_move(self, laser):
        laser.camera[EBSD] = "Inserted"

        assert tfs_laser.insert_ebsd_camera(MICROSCOPE, SETTINGS)
        assert "EBSD_InsertCamera" not in names(laser.calls)

    def test_timeout_warns_then_refuses(self, laser):
        laser.inserts_needed = 10_000

        with pytest.warns(UserWarning, match="EBSD insert timeout"):
            with pytest.raises(DetectorError, match="not inserted"):
                tfs_laser.insert_ebsd_camera(MICROSCOPE, SETTINGS)
        # 180 s / 4 s per poll = 45 polls, each after one insert call.
        assert names(laser.calls).count("EBSD_InsertCamera") == 45

    def test_eds_inserts_once(self, laser):
        assert tfs_laser.insert_eds_detector(MICROSCOPE, SETTINGS)
        assert names(laser.calls).count("EDS_InsertCamera") == 1

    @pytest.mark.parametrize(
        "call",
        [
            lambda: tfs_laser.insert_ebsd_camera(MICROSCOPE, SETTINGS),
            lambda: tfs_laser.insert_eds_detector(MICROSCOPE, SETTINGS),
        ],
        ids=["ebsd", "eds"],
    )
    def test_refused_while_mapping(self, laser, call):
        laser.mapping = {EBSD: "Active", EDS: "Active"}

        with pytest.raises(DetectorError, match="mapping is 'Active'"):
            call()
        assert laser.moves() == []

    def test_refused_in_error_state(self, laser):
        laser.camera[EDS] = "Error"

        with pytest.raises(DetectorError, match="error state"):
            tfs_laser.insert_eds_detector(MICROSCOPE, SETTINGS)
        assert laser.moves() == []

    def test_dropped_http_link_is_a_detector_error(self, laser, monkeypatch):
        # requests raises RequestException, an OSError, when the UI closes.
        def closed():
            raise OSError("connection refused")

        monkeypatch.setattr(laser, "EDS_InsertCamera", closed)

        with pytest.raises(DetectorError, match="Laser Control"):
            tfs_laser.insert_eds_detector(MICROSCOPE, SETTINGS)

    def test_unrelated_errors_are_not_masked(self, laser, monkeypatch):
        def broken():
            raise KeyError("bug")

        monkeypatch.setattr(laser, "EDS_InsertCamera", broken)

        with pytest.raises(KeyError):
            tfs_laser.insert_eds_detector(MICROSCOPE, SETTINGS)


@pytest.mark.detached
class TestRetract:
    def test_ebsd_waits_for_the_map_to_end(self, laser):
        laser.camera[EBSD] = "Inserted"
        laser.idle_after_polls = 3  # the first-read message plus two polls

        assert tfs_laser.retract_ebsd_camera(MICROSCOPE, SETTINGS)
        sleeps = [call[1] for call in laser.calls if call[0] == "sleep"]
        poll_s = OemConstants.laser_control_map_poll_s
        confirm_s = OemConstants.laser_control_map_confirm_poll_s
        settle_s = OemConstants.laser_control_retract_settle_s
        # Two active polls at 10 s, then 3 idle confirmations at 3 s, then settle.
        assert sleeps == [poll_s, poll_s, confirm_s, confirm_s, confirm_s, settle_s]
        assert laser.camera[EBSD] == "Retracted"

    def test_ebsd_map_timeout_warns_then_retracts(self, laser):
        laser.camera[EBSD] = "Inserted"
        laser.idle_after_polls = 10_000

        with pytest.warns(UserWarning, match="EBSD mapping timeout"):
            assert tfs_laser.retract_ebsd_camera(MICROSCOPE, SETTINGS)
        assert "EBSD_RetractCamera" in names(laser.calls)

    def test_already_retracted_does_not_move(self, laser):
        assert tfs_laser.retract_ebsd_camera(MICROSCOPE, SETTINGS)
        assert tfs_laser.retract_eds_detector(MICROSCOPE, SETTINGS)
        assert laser.moves() == []

    def test_eds_retracts_and_verifies(self, laser, monkeypatch):
        laser.camera[EDS] = "Inserted"
        monkeypatch.setattr(laser, "EDS_RetractCamera", lambda: None)  # stuck

        with pytest.raises(DetectorError, match="retraction failed"):
            tfs_laser.retract_eds_detector(MICROSCOPE, SETTINGS)

    def test_error_state_is_refused(self, laser):
        laser.camera[EBSD] = "Error"

        with pytest.raises(DetectorError, match="error state"):
            tfs_laser.retract_ebsd_camera(MICROSCOPE, SETTINGS)


@pytest.mark.detached
class TestMaps:
    def test_maps_return_their_duration(self, laser):
        # LaserControl gives the expected duration in minutes: 1.5 min = 90 s.
        assert tfs_laser.map_ebsd(SETTINGS, None, 1) == oem_types.MapResult(
            name="EBSD slice 1", duration_s=60.0, predicted_duration_s=90.0
        )
        # EDS adds the 1 s settle after the map returns.
        assert tfs_laser.map_eds(SETTINGS, None, 2) == oem_types.MapResult(
            name="EDS slice 2", duration_s=61.0, predicted_duration_s=90.0
        )
        assert names(laser.calls) == ["EBSD_StartMap", "EDS_StartMap"]

    def test_maps_never_move_a_detector(self, laser):
        tfs_laser.map_ebsd(SETTINGS, None, 1)
        tfs_laser.map_eds(SETTINGS, None, 1)
        assert laser.moves() == []

    def test_a_too_fast_map_is_a_detector_error(self, laser):
        laser.map_s = OemConstants.min_map_time_s - 2.0  # EDS adds 1 s

        with pytest.raises(DetectorError, match="minimum of 30 s"):
            tfs_laser.map_eds(SETTINGS, None, 1)

    @pytest.mark.parametrize(
        "call",
        [
            lambda: tfs_laser.map_ebsd(SETTINGS, None, 1),
            lambda: tfs_laser.map_eds(SETTINGS, None, 1),
        ],
        ids=["ebsd", "eds"],
    )
    def test_no_expected_duration_refuses_before_starting(self, laser, call):
        # PythonControl's StartMap returns at once, without mapping, on 0.0.
        laser.expected_min = 0.0

        with pytest.raises(DetectorError, match="expected .* map duration"):
            call()
        assert names(laser.calls) == []

    def test_parameters_cannot_be_set_and_are_accepted(self, laser):
        assert tfs_laser.set_ebsd_parameters(SETTINGS, None)
        assert tfs_laser.set_eds_parameters(SETTINGS, None)
        assert laser.calls == []


@pytest.mark.detached
class TestConnection:
    @pytest.mark.parametrize(
        "technique, probe",
        [(EBSD, "EBSD_CameraStatus"), (EDS, "EDS_CameraStatus")],
    )
    def test_checks_laser_control_then_the_technique(self, laser, technique, probe):
        assert tfs_laser.test_connection(SETTINGS, technique)
        assert names(laser.calls) == ["TestConnection", probe]

    def test_wrong_reply_is_not_connected(self, laser):
        laser.connection_message = "Connection test failed.\n"

        assert tfs_laser.test_connection(SETTINGS, EBSD) is False

    def test_technique_unreachable_is_a_detector_error(self, laser):
        laser.status_error = ConnectionError("not open")

        with pytest.raises(DetectorError, match="Laser Control"):
            tfs_laser.test_connection(SETTINGS, EDS)


@pytest.mark.detached
class TestPreflight:
    def test_idle_mapping_passes_and_notes_parameters(self, laser, capsys):
        assert tfs_laser.preflight_ebsd(SETTINGS, [])
        assert "cannot set EBSD parameters" in capsys.readouterr().out

    def test_busy_mapping_is_refused(self, laser):
        laser.mapping[EDS] = "Active"

        with pytest.raises(DetectorError, match="EDS mapping is 'Active'"):
            tfs_laser.preflight_eds(SETTINGS, [])


@pytest.mark.detached
class TestWithoutLaserControl:
    def test_every_call_is_a_detector_error(self, monkeypatch):
        monkeypatch.setattr(tfs_laser, "laser_control", None)

        assert tfs_laser.test_connection(SETTINGS, EBSD) is False
        for call in (
            lambda: tfs_laser.preflight_ebsd(SETTINGS, []),
            lambda: tfs_laser.get_eds_detector_state(SETTINGS),
            lambda: tfs_laser.insert_ebsd_camera(MICROSCOPE, SETTINGS),
            lambda: tfs_laser.retract_eds_detector(MICROSCOPE, SETTINGS),
            lambda: tfs_laser.map_ebsd(SETTINGS, None, 1),
        ):
            with pytest.raises(DetectorError, match="LaserControl is not available"):
                call()


# ---------------------------------------------------------------
# Hardware: read-only checks through a live LaserControl install
# ---------------------------------------------------------------


class _LaserControlHardware:
    """Read-only: connection and detector state. Nothing moves."""

    @pytest.mark.parametrize("technique", [EBSD, EDS], ids=["ebsd", "eds"])
    def test_connection(self, technique):
        assert tfs_laser.test_connection(SETTINGS, technique)

    def test_states_are_readable(self):
        for state in (
            tfs_laser.get_ebsd_camera_state(SETTINGS),
            tfs_laser.get_eds_detector_state(SETTINGS),
        ):
            assert isinstance(state, STATE)
            assert state != STATE.ERROR


# Markers are applied per class so conftest's per-vendor gating sees them.
@pytest.mark.hardware
@pytest.mark.laser_hardware
@pytest.mark.edax_hardware
class TestLaserControlHardwareEdax(_LaserControlHardware):
    pass


@pytest.mark.hardware
@pytest.mark.laser_hardware
@pytest.mark.oxford_hardware
class TestLaserControlHardwareOxford(_LaserControlHardware):
    pass
