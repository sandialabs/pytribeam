"""pyTriBeam's guards around the EDAX adapter, against a fake IPAPI.

`pytribeam.external_devices` checks for collisions before every insert and
shows the chamber CCD around every move. It imports AutoScript, so this file
is `simulated`; the `chamber` fixture (tests/conftest.py) fakes the CCD and
the collision check, so no microscope is needed.
"""

# Third-party modules
import pytest

pytest.importorskip("autoscript_sdb_microscope_client")

# Local scripts
import pytribeam.external_devices as external_devices  # noqa: E402
import pytribeam.types as tbt  # noqa: E402
from pytribeam.external_oem.core.errors import DetectorError  # noqa: E402
from tests.edax import adapter_fakes  # noqa: E402
from tests.edax.adapter_fakes import SETTINGS  # noqa: E402
from tests.external_oem import records  # noqa: E402

pytestmark = pytest.mark.simulated


@pytest.fixture
def ipapi(monkeypatch, chamber):
    """The adapter fakes, recording the chamber CCD events at each move."""
    state = adapter_fakes.ipapi_install(monkeypatch)
    state.chamber = chamber
    return state


def guarded(function):
    """Call an `external_devices` motion function for the EDAX settings."""
    return function(microscope=records.MICROSCOPE, general_settings=SETTINGS)


class TestGuardedMotion:
    def test_through_external_devices_insert_is_guarded(self, ipapi):
        assert guarded(external_devices.insert_ebsd_camera)

        assert [d for d, _ in ipapi.chamber.checked] == [tbt.DetectorType.EBSD]
        assert ("insert_camera", ["ccd_on"]) in ipapi.calls
        assert ipapi.chamber.events == ["ccd_on", "ccd_off"]

    def test_external_devices_refuses_a_possible_collision(self, ipapi):
        ipapi.chamber.collide = True

        with pytest.raises(DetectorError, match="collide"):
            guarded(external_devices.insert_ebsd_camera)
        assert ipapi.calls == []

    def test_eds_moves_through_external_devices_are_guarded(self, ipapi):
        assert guarded(external_devices.insert_eds_detector)
        assert guarded(external_devices.retract_eds_detector)

        assert [d for d, _ in ipapi.chamber.checked] == [tbt.DetectorType.EDS]
        assert ipapi.chamber.events == ["ccd_on", "ccd_off"] * 2
