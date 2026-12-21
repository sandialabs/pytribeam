#!/usr/bin/python3
"""
Unit tests for the EDAX workflow glue: EDS detector motion, setup and maps.

The workflow imports no AutoScript. Moving the EDS detector over the IPAPI
replaces LaserControl's insert_EDS; the collision check and the live chamber
CCD around the move are now pyTriBeam's (`pytribeam.external_devices`), so
these pin down what stays here: refusing while a map runs, refusing to insert a
detector whose position cannot be read, and maps that never move a detector.

The IPAPI is the fake service, so no microscope and no AutoScript are needed.
"""

# Default python modules
from types import SimpleNamespace

# Third-party modules
import pytest

# Local scripts
from helpers import FakeIpapi
import pytribeam.external_oem.core.types as oem_types
import pytribeam.external_oem.edax.workflow as edax_workflow
from pytribeam.external_oem.edax.client import EdaxClient
from pytribeam.external_oem.edax.errors import EdaxStateError
from pytribeam.external_oem.edax.types import EdaxCommand

pytestmark = pytest.mark.detached

INSERT = EdaxCommand.EDS_INSERT_DETECTOR.value
RETRACT = EdaxCommand.EDS_RETRACT_DETECTOR.value

SETTINGS = SimpleNamespace(
    EDAX_settings=SimpleNamespace(
        save_directory="D:/EDAX Data/exp1",
        project_name="exp1",
        connection=SimpleNamespace(host="edax-pc", port=8301),
    ),
    max_slice_number=200,
    slice_thickness_um=1.5,
)


@pytest.fixture
def rig(monkeypatch):
    """Wire the glue to a fake IPAPI and record each command sent, in order.

    Returns a namespace whose ``script`` sets the fake service's payloads.
    """
    rig = SimpleNamespace(service=None, events=[])

    def script(**payloads):
        rig.service = FakeIpapi(payloads=payloads)
        original = rig.service.sendall

        def spy(data):
            rig.events.append(data.decode("ascii").split(" ", 1)[0])
            original(data)

        rig.service.sendall = spy

    rig.script = script
    monkeypatch.setattr(
        edax_workflow,
        "EdaxClient",
        lambda settings, quiet=False: EdaxClient(
            settings._replace(pause_s=0.0, timeout_s=0.5),
            sock=rig.service,
            quiet=True,
        ),
    )
    return rig


# ----------------------------------------------------------------------
# Insertion
# ----------------------------------------------------------------------
def test_insert_moves_the_detector(rig, no_sleep):
    # Read by the glue, re-read by the controller before moving, then polled.
    rig.script(
        get_eds_detector_status=["0", "0", "1"],
        get_map_status="Ready",
    )

    assert edax_workflow.insert_eds_detector(SETTINGS)
    assert INSERT in rig.events


def test_insert_is_a_no_op_when_already_inserted(rig):
    rig.script(get_eds_detector_status="1")

    assert edax_workflow.insert_eds_detector(SETTINGS)
    assert INSERT not in rig.events


def test_insert_refuses_an_unreadable_position(rig):
    """A move that cannot be confirmed is not attempted."""
    rig.script(get_eds_detector_status="100")

    with pytest.raises(EdaxStateError, match="cannot report"):
        edax_workflow.insert_eds_detector(SETTINGS)
    assert INSERT not in rig.events


def test_insert_refuses_while_a_map_is_running(rig):
    """Carried over from LaserControl's insert_EDS."""
    rig.script(get_eds_detector_status="0", get_map_status="MappingActive")

    with pytest.raises(EdaxStateError, match="running"):
        edax_workflow.insert_eds_detector(SETTINGS)
    assert INSERT not in rig.events


# ----------------------------------------------------------------------
# Retraction
# ----------------------------------------------------------------------
def test_retract_moves_the_detector(rig, no_sleep):
    rig.script(get_eds_detector_status=["1", "1", "0"])

    assert edax_workflow.retract_eds_detector(SETTINGS)
    assert RETRACT in rig.events


def test_retract_proceeds_when_the_position_is_unreadable(rig, no_sleep):
    """Retraction is the safe direction, so an unknown position does not block it."""
    rig.script(get_eds_detector_status=["100", "100", "0"])

    assert edax_workflow.retract_eds_detector(SETTINGS)
    assert RETRACT in rig.events


def test_retract_is_a_no_op_when_already_retracted(rig):
    rig.script(get_eds_detector_status="0")

    assert edax_workflow.retract_eds_detector(SETTINGS)
    assert RETRACT not in rig.events


def test_a_failed_retraction_raises(rig, no_sleep):
    rig.script(
        get_eds_detector_status="1",
        do_retract_eds_detector="Execution Failed",
    )

    with pytest.raises(Exception):
        edax_workflow.retract_eds_detector(SETTINGS)


# ----------------------------------------------------------------------
# EBSD map
# ----------------------------------------------------------------------
def test_ebsd_map_leaves_the_camera_in_and_measures_no_saturation(rig, monkeypatch):
    """pyTriBeam retracts under the CCD; saturation needs the beam (see TODO)."""
    rig.script()
    seen = {}

    def run_ebsd_map(ebsd, plan, **kwargs):
        seen.update(plan=plan, kwargs=kwargs)
        return "result"

    monkeypatch.setattr(edax_workflow.mapping, "run_ebsd_map", run_ebsd_map)
    step_settings = SimpleNamespace(
        scan_box=None, grid_type=1, save_patterns=True, enable_eds=False
    )

    assert edax_workflow.map_ebsd(SETTINGS, step_settings, 3) == "result"
    assert seen["plan"].retract_after is False
    assert seen["plan"].tag == edax_workflow.mapping.slice_tag(3)
    assert seen["kwargs"] == {}  # no motion guard, no saturation measurement


# ----------------------------------------------------------------------
# Position, setup, and mapping
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    "payload, expected",
    [
        ("1", oem_types.RetractableDeviceState.INSERTED),
        ("0", oem_types.RetractableDeviceState.RETRACTED),
        ("100", oem_types.RetractableDeviceState.INDERTERMINATE),
    ],
)
def test_detector_state_maps_to_the_generic_states(rig, payload, expected):
    """The workflow raises only on ERROR, so an unknown position must not be one."""
    rig.script(get_eds_detector_status=payload)
    assert edax_workflow.eds_detector_state(SETTINGS) is expected


def test_preflight_points_eds_at_the_experiment_folder(rig):
    rig.script(get_system_isappstarted="True", get_system_detector_status="Ready")

    assert edax_workflow.preflight_eds(SETTINGS)
    assert rig.service.arguments_for(EdaxCommand.EDS_SET_SYSTEM_REMOTEACCESSTYPE) == [
        '"1"'
    ]
    assert "exp1" in rig.service.arguments_for(EdaxCommand.EDS_SET_FOLDERPATH)[0]


def test_map_uses_the_eds_tag_for_the_slice(rig, no_sleep):
    rig.script(
        get_system_detector_status="Ready",
        get_map_duration="0",
        get_map_status="MappingComplete",
        # The size, frames, and dwell the EDS duration is predicted from.
        get_map_params_numpoints="64",
        get_map_params_numframes="1",
        get_map_params_presetdwell="0",
    )

    result = edax_workflow.map_eds(SETTINGS, step_settings=None, slice_number=12)

    assert result.tag == "Slice_0012_EDS"
    assert rig.service.arguments_for(EdaxCommand.EDS_COLLECTION_START) == [
        '"Slice_0012_EDS"'
    ]
