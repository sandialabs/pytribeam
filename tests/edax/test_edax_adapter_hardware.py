#!/usr/bin/python3
"""
Hardware validation for the EDAX adapter of the external OEM dispatcher.

Read-only, like ``test_edax_ipapi_hardware.py``: it connects and reads the EBSD
camera and EDS detector states, translated to pyTriBeam's device states.
Nothing moves and no map starts. Opt in as for the IPAPI tier::

    set PYTRIBEAM_TEST_OEM=edax
    rem only when the IPAPI is not on this PC (default localhost):
    set PYTRIBEAM_EDAX_HOST=<ipapi host>
    pytest tests/edax/test_edax_adapter_hardware.py -v

Imports no AutoScript, so it runs from any PC that can reach the IPAPI.
"""

import pytest

from pytribeam.external_oem.adapters import edax as edax_adapter
from pytribeam.external_oem.core import types as oem_types
from tests.conftest import edax_host, edax_port
from tests.external_oem import records

# Needs only the IPAPI service, not the TriBeam.
pytestmark = pytest.mark.edax_hardware


@pytest.fixture(scope="module")
def settings():
    edax = oem_types.EDAXConfig(
        save_directory="unused",
        project_name="unused",
        connection=records.MicroscopeConnection(host=edax_host(), port=edax_port()),
    )
    return records.general_settings(
        records.OEM.EDAX, records.OEM.EDAX, EDAX_settings=edax
    )


@pytest.mark.parametrize(
    "technique", list(oem_types.ExternalTechnique), ids=lambda t: t.value.lower()
)
def test_connection(settings, technique):
    assert edax_adapter.test_connection(settings, technique)


@pytest.mark.parametrize(
    "read", [edax_adapter.get_ebsd_camera_state, edax_adapter.get_eds_detector_state]
)
def test_states_are_translated(settings, read):
    state = read(settings)

    assert isinstance(state, records.STATE)
    print(f"{read.__name__}: {state}")
