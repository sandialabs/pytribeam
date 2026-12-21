"""
Read-only validation of the Oxford AZtec adapter against live AZtec.

Connects to AZtec (real, or in AZtec's simulation mode), reads the detector
states, confirms the configured profiles exist, and runs the preflight checks.
Profiles are *not* loaded, because loading replaces AZtec's current settings.
Nothing moves and nothing is acquired. Imports no AutoScript, so it runs from
any PC that can reach the AZtec plugin service. Detector motion is in
``test_oxford_motion_hardware.py``.

Opt in (in ``.env`` or the shell)::

    PYTRIBEAM_TEST_OEM=oxford
    PYTRIBEAM_OXFORD_HOST=<AZtec host>          (often 127.0.0.1)
    PYTRIBEAM_OXFORD_EBSD_PROFILE=<AZtec profile name>
    PYTRIBEAM_OXFORD_EDS_PROFILE=<AZtec profile name>
    optional: PYTRIBEAM_OXFORD_PORT (default 22201), AZTEC_PLUGIN_DIR,
      PYTRIBEAM_OXFORD_PROJECT_FOLDER (default C:/pytribeam_projects),
      PYTRIBEAM_OXFORD_PROJECT_NAME (default pytribeam_hardware_test)

    pytest tests/oxford/test_oxford_adapter_hardware.py -v
"""

import os

import pytest

from pytribeam.external_oem.adapters import oxford as oxford_adapter
from pytribeam.external_oem.core import types as oem_types
from tests.external_oem import records

pytestmark = pytest.mark.oxford_hardware


@pytest.fixture(scope="module")
def settings(aztec_settings):
    return aztec_settings


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


# ----------------------------------------------------------------------
# Read-only
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "technique", list(oem_types.ExternalTechnique), ids=lambda t: t.value.lower()
)
def test_connection(settings, technique):
    assert oxford_adapter.test_connection(settings, technique)


@pytest.mark.parametrize(
    "read",
    [oxford_adapter.get_ebsd_camera_state, oxford_adapter.get_eds_detector_state],
)
def test_states_are_translated(settings, read):
    state = read(settings)

    assert isinstance(state, records.STATE)
    print(f"{read.__name__}: {state}")


def profile(technique: str) -> str:
    """The AZtec profile a test step names, from the environment."""
    return _env(f"PYTRIBEAM_OXFORD_{technique.upper()}_PROFILE")


@pytest.mark.parametrize("technique", ["ebsd", "eds"])
def test_configured_profile_exists(settings, technique):
    """Checked without loading: loading replaces AZtec's current settings."""
    name = profile(technique)
    if not name:
        pytest.skip(f"PYTRIBEAM_OXFORD_{technique.upper()}_PROFILE is not set")
    with oxford_adapter._session(settings) as session:
        available = [profile.name for profile in session.acquisition.profiles()]

    assert name in available, f"{name!r} not among {available}"


def test_preflight(settings):
    """AZtec idle and EDS cold. Nothing moves and no profile is loaded."""
    if not (profile("ebsd") and profile("eds")):
        pytest.skip("both profile variables are needed for preflight")
    ebsd_step = records.EBSDSettings(
        image=None,
        enable_eds=True,
        oxford=oem_types.OxfordStepSettings(profile=profile("ebsd")),
    )
    eds_step = records.EDSSettings(
        image=None,
        oxford=oem_types.OxfordStepSettings(profile=profile("eds")),
    )

    assert oxford_adapter.preflight_ebsd(settings, [ebsd_step])
    assert oxford_adapter.preflight_eds(settings, [eds_step])
