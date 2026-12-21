"""
Oxford detector motion through pyTriBeam's guards, on the microscope PC.

Inserts and retracts the EBSD camera and the EDS detector through
`pytribeam.external_devices`: the collision check, then the move under the
live chamber CCD. Needs the TriBeam (``hardware``), live AZtec
(``oxford_hardware``), AutoScript, and its own opt-in, because it moves
detectors::

    PYTRIBEAM_TEST_OEM=oxford
    PYTRIBEAM_OXFORD_HOST=<AZtec host>
    PYTRIBEAM_ALLOW_DETECTOR_MOTION=1
    pytest tests/oxford/test_oxford_motion_hardware.py -v

Before running: sample at the EBSD position, nothing else inserted, and
someone watching the chamber CCD.
"""

# Default python modules
import os

# Third-party modules
import pytest

pytest.importorskip("autoscript_sdb_microscope_client")

# Local scripts
import pytribeam.external_devices as external_devices  # noqa: E402
import pytribeam.external_oem.dispatch as dispatch  # noqa: E402
from tests.external_oem import records  # noqa: E402

MOTION_ENV_VAR = "PYTRIBEAM_ALLOW_DETECTOR_MOTION"

pytestmark = [
    pytest.mark.hardware,
    pytest.mark.oxford_hardware,
    pytest.mark.skipif(
        os.environ.get(MOTION_ENV_VAR, "").strip().lower() not in {"1", "true", "yes"},
        reason=f"{MOTION_ENV_VAR} is not set; these tests move detectors",
    ),
]


@pytest.mark.parametrize(
    "insert, retract, read",
    [
        (
            external_devices.insert_ebsd_camera,
            external_devices.retract_ebsd_camera,
            dispatch.get_ebsd_camera_state,
        ),
        (
            external_devices.insert_eds_detector,
            external_devices.retract_eds_detector,
            dispatch.get_eds_detector_state,
        ),
    ],
    ids=["ebsd", "eds"],
)
def test_insert_and_retract(microscope, aztec_settings, insert, retract, read):
    """Through pyTriBeam's guards: collision check, then the move under the CCD."""
    STATE = records.STATE
    settings = aztec_settings
    assert read(settings) == STATE.RETRACTED, "start with the detector retracted"
    try:
        assert insert(microscope=microscope, general_settings=settings)
        assert read(settings) == STATE.INSERTED
    finally:
        assert retract(microscope=microscope, general_settings=settings)
    assert read(settings) == STATE.RETRACTED
