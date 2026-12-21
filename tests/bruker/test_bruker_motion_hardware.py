"""
Bruker EDS detector motion through pyTriBeam's guards, on the microscope PC.

Moves the EDS detector to acquire and back to park through
`pytribeam.external_devices`: the collision check, then the move under the
live chamber CCD. Needs the TriBeam (``hardware``), live ESPRIT hardware
(``bruker_hardware``), AutoScript, and the Bruker hardware opt-in::

    set PYTRIBEAM_TEST_OEM=bruker
    set PYTRIBEAM_BRUKER_TEST_ENV=hardware
    set PYTRIBEAM_RUN_BRUKER_HARDWARE=1
    pytest tests/bruker/test_bruker_motion_hardware.py -v
"""

import pytest

pytest.importorskip("autoscript_sdb_microscope_client")

import pytribeam.external_devices as external_devices  # noqa: E402
from pytribeam.external_oem.adapters import bruker as bruker_adapter  # noqa: E402
from tests.bruker.helpers import (  # noqa: E402
    BRUKER_HARDWARE_ENV_VAR,
    bruker_hardware_tests_enabled,
    require_declared_bruker_hardware_environment,
)
from tests.external_oem import records  # noqa: E402

pytestmark = [pytest.mark.hardware, pytest.mark.bruker_hardware]


def test_eds_insert_and_retract(microscope, esprit_adapter_settings):
    settings = esprit_adapter_settings
    require_declared_bruker_hardware_environment()
    if not bruker_hardware_tests_enabled():
        pytest.skip(f"{BRUKER_HARDWARE_ENV_VAR}=1 is needed to move the detector")
    STATE = records.STATE
    assert bruker_adapter.get_eds_detector_state(settings) == STATE.RETRACTED

    try:
        # Through pyTriBeam, which owns the collision check and CCD.
        assert external_devices.insert_eds_detector(
            microscope=microscope, general_settings=settings
        )
        assert bruker_adapter.get_eds_detector_state(settings) == STATE.INSERTED
    finally:
        assert external_devices.retract_eds_detector(
            microscope=microscope, general_settings=settings
        )
    assert bruker_adapter.get_eds_detector_state(settings) == STATE.RETRACTED
