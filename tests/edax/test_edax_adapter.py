"""EDAX IPAPI adapter: EBSD camera motion over the IPAPI, state translation,
parameters, and forwarding to edax.workflow. Never touches LaserControl."""

# Default python modules
import ast
import inspect

# Third-party modules
import pytest

# Local scripts
from pytribeam.external_oem.adapters import edax as edax_adapter
from pytribeam.external_oem.core import types as oem_types
from pytribeam.external_oem.edax.errors import EdaxStateError
from pytribeam.external_oem.edax.types import (
    EdaxCameraStatus,
    EdaxDetectorStatus,
    EdaxEdsMapParams,
    EdaxEdsResolution,
    EdaxMappingStatus,
)
from tests.edax import adapter_fakes
from tests.edax.adapter_fakes import SETTINGS, commands, edax_map_result
from tests.external_oem import records

pytestmark = pytest.mark.detached

ipapi = adapter_fakes.ipapi

EBSD = records.EBSD
EDS = records.EDS
MICROSCOPE = records.MICROSCOPE
STATE = records.STATE


def ebsd_settings(**fields):
    return records.ebsd_settings(**fields)


def eds_settings(**fields):
    return records.eds_settings(**fields)


class TestCameraState:
    def test_every_edax_camera_status_is_translated(self):
        assert set(edax_adapter.CAMERA_STATE) == set(EdaxCameraStatus)
        assert all(
            isinstance(value, records.STATE)
            for value in edax_adapter.CAMERA_STATE.values()
        )

    @pytest.mark.parametrize(
        "status, expected",
        [
            (EdaxCameraStatus.SLIDE_IN, STATE.INSERTED),
            (EdaxCameraStatus.SLIDE_OUT, STATE.RETRACTED),
            (EdaxCameraStatus.SLIDE_MOVING_IN, STATE.BUSY),
            (EdaxCameraStatus.SLIDE_TOUCH_SENSE, STATE.ERROR),
            (EdaxCameraStatus.UNKNOWN, STATE.INDERTERMINATE),
        ],
    )
    def test_reads_the_camera_over_the_ipapi(self, ipapi, status, expected):
        ipapi.camera = status

        assert edax_adapter.get_ebsd_camera_state(SETTINGS) == expected
        assert ipapi.calls == [("connect", "edax-pc", 8301)]
        assert ipapi.open_clients == 0

    def test_eds_state_comes_from_the_workflow(self, ipapi):
        assert edax_adapter.get_eds_detector_state(SETTINGS) == STATE.RETRACTED


class TestCameraMotion:
    def test_insert_moves_the_camera_over_the_ipapi(self, ipapi):
        assert edax_adapter.insert_ebsd_camera(MICROSCOPE, SETTINGS)

        # The adapter only moves; pyTriBeam guards it
        # (test_edax_external_devices.py).
        assert ("insert_camera", []) in ipapi.calls
        assert ipapi.open_clients == 0

    def test_insert_is_a_no_op_when_already_in(self, ipapi):
        ipapi.camera = EdaxCameraStatus.SLIDE_IN

        assert edax_adapter.insert_ebsd_camera(MICROSCOPE, SETTINGS)
        assert "insert_camera" not in commands(ipapi)

    @pytest.mark.parametrize(
        "status",
        [
            EdaxCameraStatus.UNKNOWN,
            EdaxCameraStatus.SLIDE_MID,
            EdaxCameraStatus.SLIDE_ERROR,
        ],
    )
    def test_insert_refuses_unless_the_slide_is_out(self, ipapi, status):
        ipapi.camera = status

        with pytest.raises(EdaxStateError, match=status.value):
            edax_adapter.insert_ebsd_camera(MICROSCOPE, SETTINGS)
        assert "insert_camera" not in commands(ipapi)

    def test_insert_refuses_during_a_map(self, ipapi):
        ipapi.map_status = EdaxMappingStatus.MAPPING_ACTIVE

        with pytest.raises(EdaxStateError, match="running"):
            edax_adapter.insert_ebsd_camera(MICROSCOPE, SETTINGS)
        assert "insert_camera" not in commands(ipapi)

    @pytest.mark.parametrize(
        "status", [EdaxCameraStatus.SLIDE_IN, EdaxCameraStatus.UNKNOWN]
    )
    def test_retract_proceeds_from_any_state(self, ipapi, status):
        ipapi.camera = status

        assert edax_adapter.retract_ebsd_camera(MICROSCOPE, SETTINGS)
        assert ("retract_camera", []) in ipapi.calls

    def test_retract_is_a_no_op_when_out(self, ipapi):
        assert edax_adapter.retract_ebsd_camera(MICROSCOPE, SETTINGS)
        assert "retract_camera" not in commands(ipapi)

    def test_eds_motion_goes_to_the_workflow(self, ipapi):
        """No microscope reaches EDAX: the CCD and collision check are pyTriBeam's."""
        assert edax_adapter.insert_eds_detector(MICROSCOPE, SETTINGS)
        assert edax_adapter.retract_eds_detector(MICROSCOPE, SETTINGS)
        assert ipapi.calls == [
            ("insert_eds_detector", (SETTINGS,)),
            ("retract_eds_detector", (SETTINGS,)),
        ]


class TestPreflight:
    def test_ebsd(self, ipapi):
        assert edax_adapter.preflight_ebsd(SETTINGS, [ebsd_settings()])
        assert commands(ipapi) == ["preflight"]

    def test_ebsd_with_concurrent_eds_checks_the_eds_detector(self, ipapi):
        ipapi.eds_status = EdaxDetectorStatus.NOT_READY

        with pytest.raises(EdaxStateError, match="notready"):
            edax_adapter.preflight_ebsd(SETTINGS, [ebsd_settings(enable_eds=True)])

    def test_eds(self, ipapi):
        assert edax_adapter.preflight_eds(SETTINGS, [eds_settings()])
        assert commands(ipapi) == ["preflight_eds", "connect"]

    def test_eds_detector_not_ready(self, ipapi):
        ipapi.eds_status = EdaxDetectorStatus.NOT_READY

        with pytest.raises(EdaxStateError, match="cooled"):
            edax_adapter.preflight_eds(SETTINGS, [])

    @pytest.mark.parametrize("technique", [EBSD, EDS])
    def test_connection(self, ipapi, technique):
        assert edax_adapter.test_connection(SETTINGS, technique)
        assert ipapi.calls == [("check_connection", ("edax-pc", 8301))]


class TestParametersAndMaps:
    def test_ebsd_parameters_are_applied_over_the_ipapi(self, ipapi):
        box = records.EBSDScanBox(
            x_start_um=1.0,
            y_start_um=2.0,
            x_size_um=30.0,
            y_size_um=20.0,
            step_size_um=0.5,
        )
        step = ebsd_settings(enable_eds=True, scan_box=box)

        assert edax_adapter.set_ebsd_parameters(SETTINGS, step)

        ((name, params),) = [c for c in ipapi.calls if c[0] == "apply_map_parameters"]
        assert params == edax_adapter.ebsd_map_params(step)
        assert params.step_size_um == 0.5
        assert params.save_spectra is True

    def test_eds_parameters_leave_apex_settings(self, ipapi):
        assert edax_adapter.set_eds_parameters(SETTINGS, eds_settings())
        assert ipapi.calls == []

    def test_ebsd_map_returns_the_average_ci(self, ipapi):
        step = ebsd_settings()

        result = edax_adapter.map_ebsd(SETTINGS, step, 4)

        assert ipapi.calls == [("map_ebsd", (SETTINGS, step, 4))]
        assert result == oem_types.MapResult(
            name="slice_0004",
            metrics={oem_types.AVERAGE_CI: 0.42},
            duration_s=62.5,
            predicted_duration_s=60.0,
        )

    def test_eds_map(self, ipapi):
        step = eds_settings()

        result = edax_adapter.map_eds(SETTINGS, step, 4)

        assert ipapi.calls == [("map_eds", (SETTINGS, step, 4))]
        assert result.metrics == {}

    def test_eds_step_parameters(self, ipapi):
        step = records.EDSSettings(
            image=None,
            edax=oem_types.EdaxEDSStepSettings(
                resolution="512x400", num_frames=2, dwell_us=50.0
            ),
        )

        assert edax_adapter.set_eds_parameters(SETTINGS, step)

        ((name, params),) = [c for c in ipapi.calls if c[0] == "apply_eds_parameters"]
        assert params == EdaxEdsMapParams(
            resolution=EdaxEdsResolution.PRESET_512X400,
            num_frames=2,
            preset_dwell_us=50.0,
        )

    def test_unset_eds_values_are_not_sent(self, ipapi):
        step = records.EDSSettings(
            image=None, edax=oem_types.EdaxEDSStepSettings(num_frames=3)
        )

        params = edax_adapter.eds_map_params(step)

        assert params == EdaxEdsMapParams(num_frames=3)

    def test_eds_map_uses_the_step_parameters(self, ipapi, monkeypatch):
        seen = {}
        monkeypatch.setattr(
            edax_adapter.edax_workflow,
            "map_eds",
            lambda *args, params=None: (
                seen.update(params=params) or edax_map_result(metrics={})
            ),
        )
        step = records.EDSSettings(
            image=None, edax=oem_types.EdaxEDSStepSettings(resolution="64x50")
        )

        edax_adapter.map_eds(SETTINGS, step, 4)

        assert seen["params"].resolution is EdaxEdsResolution.PRESET_64X50


def test_never_uses_laser_control():
    """Native EDAX is completely separate from LaserControl."""
    tree = ast.parse(inspect.getsource(edax_adapter))
    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    } | {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }
    assert "pytribeam.laser" not in imported
    source = inspect.getsource(edax_adapter)
    for laser_control in ("insert_EBSD", "retract_EBSD", "connect_EBSD", "insert_EDS"):
        assert laser_control not in source
