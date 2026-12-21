"""
Hardware validation for the Bruker ESPRIT adapter (EDS).

Read-only (``bruker_hardware``): connects (reusing one session, as the
adapter does in an experiment), reads the EDS detector position, and runs EDS
preflight (spectrometer ready, output folders writable). Runs against ESPRIT
hardware or the ESPRIT simulator; calls the simulator does not support are
skipped. Imports no AutoScript. Detector motion is in
``test_bruker_motion_hardware.py``.

Opt in::

    set PYTRIBEAM_TEST_OEM=bruker            (or PYTRIBEAM_BRUKER_TEST_ENV=...)
    rem optional: PYTRIBEAM_BRUKER_DLL_DIR (default C:\\Program Files\\Bruker\\Esprit API)
    pytest tests/bruker/test_bruker_adapter_hardware.py -v

EBSD is not covered: the EBSD controller is a scaffold, and its camera
positions must be measured on the instrument first.
"""

from pathlib import Path

import pytest

from pytribeam.external_oem.adapters import bruker as bruker_adapter
from pytribeam.external_oem.core import types as oem_types
from pytribeam.external_oem.core.errors import APICallError
from tests.bruker.helpers import skip_if_runtime_unavailable
from tests.external_oem import records

pytestmark = pytest.mark.bruker_hardware


@pytest.fixture(scope="module")
def settings(esprit_adapter_settings):
    return esprit_adapter_settings


def _call(function, *args):
    """Call the adapter, skipping calls the ESPRIT runtime cannot serve."""
    try:
        return function(*args)
    except APICallError as error:
        skip_if_runtime_unavailable(error, f"{function.__name__} unavailable")


# ----------------------------------------------------------------------
# Read-only
# ----------------------------------------------------------------------


def test_connection_reuses_one_session(settings):
    assert _call(
        bruker_adapter.test_connection, settings, oem_types.ExternalTechnique.EDS
    )
    assert _call(
        bruker_adapter.test_connection, settings, oem_types.ExternalTechnique.EDS
    )
    assert len(bruker_adapter._SESSIONS) == 1


def test_eds_state_is_translated(settings):
    state = _call(bruker_adapter.get_eds_detector_state, settings)

    assert isinstance(state, records.STATE)
    print(f"EDS detector: {state}")


def eds_step(settings):
    return records.EDSSettings(
        image=None,
        bruker=oem_types.BrukerEDSStepSettings(
            output_path=Path(settings.exp_dir) / "esprit",
            map=oem_types.BrukerMapSettings(width_px=64, height_px=48, dwell_us=100),
            run_name="adapter_hw",
        ),
    )


def test_eds_preflight(settings):
    assert _call(bruker_adapter.preflight_eds, settings, [eds_step(settings)])
