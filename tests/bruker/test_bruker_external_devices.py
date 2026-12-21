"""pyTriBeam's guards around the Bruker adapter, against fake ESPRIT.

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
from pytribeam.external_oem.adapters import bruker as bruker_adapter  # noqa: E402
from pytribeam.external_oem.core.errors import DetectorError  # noqa: E402
from tests.bruker.adapter_fakes import (  # noqa: E402
    INSERTED_MM,
    calls,
    esprit_install,
    settings_for,
)
from tests.external_oem import records  # noqa: E402

pytestmark = pytest.mark.simulated

MICROSCOPE = records.MICROSCOPE
OEM = records.OEM


@pytest.fixture
def esprit(monkeypatch, chamber):
    """The adapter fakes, recording the chamber CCD events at each move."""
    bruker_adapter._SESSIONS.clear()
    state = esprit_install(monkeypatch)
    state.chamber = chamber
    yield state
    bruker_adapter._SESSIONS.clear()


class TestEdsDetector:
    def test_through_the_dispatcher_moves_are_guarded(self, esprit):
        settings = settings_for()

        assert external_devices.insert_eds_detector(
            microscope=MICROSCOPE, general_settings=settings
        )
        assert external_devices.retract_eds_detector(
            microscope=MICROSCOPE, general_settings=settings
        )

        assert calls(esprit, "move_eds") == [
            ("move_eds", "acquire", ["ccd_on"]),
            ("move_eds", "park", ["ccd_on", "ccd_off", "ccd_on"]),
        ]
        assert [d for d, _ in esprit.chamber.checked] == [tbt.DetectorType.EDS]

    def test_dispatcher_refuses_a_possible_collision(self, esprit):
        esprit.chamber.collide = True

        with pytest.raises(DetectorError, match="collide"):
            external_devices.insert_eds_detector(
                microscope=MICROSCOPE, general_settings=settings_for()
            )
        assert calls(esprit, "move_eds") == []


class TestEbsdCamera:
    def test_through_the_dispatcher_moves_are_guarded(self, esprit):
        settings = settings_for()

        external_devices.insert_ebsd_camera(
            microscope=MICROSCOPE, general_settings=settings
        )

        assert calls(esprit, "move_ebsd") == [("move_ebsd", INSERTED_MM, ["ccd_on"])]
        assert [d for d, _ in esprit.chamber.checked] == [tbt.DetectorType.EBSD]

    def test_stage_guard_sees_an_inserted_camera(self, esprit):
        settings = records.general_settings(
            OEM.BRUKER, OEM.NONE, Bruker_settings=settings_for().Bruker_settings
        )
        esprit.ebsd_mm = INSERTED_MM

        with pytest.raises(DetectorError, match="EBSD is INSERTED"):
            external_devices.check_safe_for_stage_motion(settings)
