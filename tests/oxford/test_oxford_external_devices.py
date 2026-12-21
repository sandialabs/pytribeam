"""pyTriBeam's guards around the Oxford adapter, against the AZtec simulator.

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
from pytribeam.external_oem.adapters import oxford as oxford_adapter  # noqa: E402
from pytribeam.external_oem.core.errors import DetectorError  # noqa: E402
from tests.external_oem import records  # noqa: E402
from tests.oxford.helpers import SETTINGS, all_disconnected  # noqa: E402

pytestmark = pytest.mark.simulated

STATE = records.STATE


def guarded(function):
    """Call an `external_devices` motion function for the Oxford settings."""
    return function(microscope=records.MICROSCOPE, general_settings=SETTINGS)


class TestThroughExternalDevices:
    """pyTriBeam guards the adapter's moves: collision check and CCD."""

    def test_insert_and_retract_are_guarded(self, sim, chamber):
        assert guarded(external_devices.insert_ebsd_camera)
        assert guarded(external_devices.retract_ebsd_camera)

        assert chamber.events == ["ccd_on", "ccd_off"] * 2
        assert [detector for detector, _ in chamber.checked] == [tbt.DetectorType.EBSD]

    def test_a_possible_collision_never_reaches_the_adapter(self, sim, chamber):
        chamber.collide = True

        with pytest.raises(DetectorError, match="collide"):
            guarded(external_devices.insert_ebsd_camera)
        assert oxford_adapter.get_ebsd_camera_state(SETTINGS) == STATE.RETRACTED
        assert chamber.events == []

    def test_touch_during_insert_still_closes_the_ccd(self, sim, chamber):
        sim.ebsd.touch_at_mm = 50.0

        with pytest.raises(DetectorError):
            guarded(external_devices.insert_ebsd_camera)
        assert chamber.events == ["ccd_on", "ccd_off"]
        assert all_disconnected(sim)

    def test_stage_guard_sees_an_inserted_camera(self, sim, chamber):
        guarded(external_devices.insert_ebsd_camera)

        with pytest.raises(DetectorError, match="EBSD is INSERTED"):
            external_devices.check_safe_for_stage_motion(SETTINGS)
        guarded(external_devices.retract_ebsd_camera)
        assert external_devices.check_safe_for_stage_motion(SETTINGS)

    def test_eds_insert_checks_the_eds_detector(self, sim, chamber):
        assert guarded(external_devices.insert_eds_detector)
        assert guarded(external_devices.retract_eds_detector)

        assert chamber.events == ["ccd_on", "ccd_off"] * 2
        assert [detector for detector, _ in chamber.checked] == [tbt.DetectorType.EDS]
