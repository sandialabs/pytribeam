"""Shared fakes for the Bruker adapter tests (AutoScript-free)."""

# Default python modules
from types import SimpleNamespace

# Third-party modules
import pytest

# Local scripts
from pytribeam.external_oem.adapters import bruker as bruker_adapter
from pytribeam.external_oem.bruker.types import (
    BrukerDetectorPositionState,
    BrukerImageConfiguration,
    BrukerMapOutputs,
    BrukerSpectrometerStatus,
)
from pytribeam.external_oem.core.errors import APICallError
from pytribeam.external_oem.core import types as oem_types
from tests.external_oem import records

OEM = records.OEM

MAP = oem_types.BrukerMapSettings(width_px=8, height_px=6, dwell_us=100)


INSERTED_MM, RETRACTED_MM = 20.0, 0.0


def settings_for(**config):
    """General settings for a Bruker system with the given instrument config.

    Detector motion is on and the EBSD camera positions are set, unless a test
    overrides them.
    """
    values = {
        "move_detector": True,
        "ebsd_inserted_position_mm": INSERTED_MM,
        "ebsd_retracted_position_mm": RETRACTED_MM,
        **config,
    }
    return records.general_settings(
        OEM.BRUKER,
        OEM.BRUKER,
        Bruker_settings=oem_types.BrukerConfig(
            dll_dir="C:/Program Files/Bruker/Esprit API", **values
        ),
    )


def eds_step(tmp_path, bruker=True):
    return records.EDSSettings(
        image=None,
        bruker=oem_types.BrukerEDSStepSettings(
            output_path=tmp_path / "esprit_eds", map=MAP, run_name="eds_step"
        )
        if bruker
        else None,
    )


def ebsd_step(tmp_path, enable_eds=False, bruker=True):
    return records.EBSDSettings(
        image=None,
        enable_eds=enable_eds,
        bruker=oem_types.BrukerEBSDStepSettings(
            output_path=tmp_path / "esprit_ebsd",
            profile_name="default",
            map=MAP,
            save_patterns=True,
            run_name="ebsd_step",
        )
        if bruker
        else None,
    )


def esprit_install(monkeypatch):
    """Fake ESPRIT: sessions, detector positions, maps.

    Each move records the chamber CCD events at the time it ran. The default
    ``state.chamber`` records nothing; `test_bruker_external_devices.py` swaps
    in the `chamber` fixture to check moves happen inside the CCD view.
    """
    state = SimpleNamespace(
        calls=[],
        sessions=[],
        eds_position="park",
        ebsd_mm=RETRACTED_MM,
        spectrometer_ready=True,
        image_size=None,  # None: accept the request
        profiles="default;fast",
        save_bcf=True,
        chamber=SimpleNamespace(events=[], checked=[]),
    )

    class FakeSession:
        def __init__(self, settings):
            self.settings = settings
            self.alive = True
            self.closed = False
            state.sessions.append(self)

        def check_connection(self):
            if not self.alive:
                raise APICallError("CheckConnection", -1)

        def close(self):
            self.closed = True

    def record(name, *args):
        state.calls.append((name,) + args)

    class Motion:
        def __init__(self, session):
            pass

        def get_eds_detector_position(self, index):
            code = {"park": 1, "acquire": 2}.get(state.eds_position, 9)
            return BrukerDetectorPositionState(index, code, state.eds_position)

        def move_eds_detector(self, settings):
            record("move_eds", settings.target_position, list(state.chamber.events))
            state.eds_position = settings.target_position

    class Spectrometer:
        def __init__(self, session):
            pass

        def get_spectrometer_status(self, spu=1):
            record("spectrometer", spu)
            return BrukerSpectrometerStatus(1, (), 0, state.spectrometer_ready)

    class ImageConfig:
        def __init__(self, session):
            pass

        def set_image_configuration(self, width, height, pixel_time):
            record("set_image", width, height, pixel_time)
            w, h = state.image_size or (width, height)
            return BrukerImageConfiguration(w, h, 1, True, False)

    class Eds:
        def __init__(self, session):
            pass

        def create_hymap_profile(self, settings):
            record("create_profile", [e.atomic_number for e in settings.elements])
            return "<profile/>"

        def acquire_map_with_profile(self, settings, poll_interval_s, max_wait_s):
            record("acquire", settings, max_wait_s)
            if state.save_bcf:
                with open(settings.output_bcf_path, "wb") as f:
                    f.write(b"bcf")
            return BrukerMapOutputs(
                settings.output_bcf_path, settings.output_image_path
            )

    class Ebsd:
        def __init__(self, session):
            pass

        def get_detector_position_mm(self):
            return state.ebsd_mm

        def move_detector_position_tolerant(self, settings):
            record("move_ebsd", settings.target_position_mm, list(state.chamber.events))
            state.ebsd_mm = settings.target_position_mm
            return SimpleNamespace(
                within_tolerance=True, final_position_mm=state.ebsd_mm
            )

        def export_status(self):
            fields = bruker_adapter._EBSD_REQUIRED_EXPORTS
            return SimpleNamespace(**{name: True for name in fields})

        def get_profiles_raw(self):
            return state.profiles

        def configure_scan_area(self, scan_area):
            record("configure_scan_area", scan_area)

        def select_profile(self, name):
            record("select_profile", name)

        def run_profile_acquisition(self, settings):
            record("ebsd_acquisition", settings)

    for name, fake in {
        "session_factory": FakeSession,
        "BrukerDetectorMotionController": Motion,
        "BrukerSpectrometerController": Spectrometer,
        "BrukerImageConfigController": ImageConfig,
        "BrukerEDSController": Eds,
        "BrukerEBSDController": Ebsd,
    }.items():
        monkeypatch.setattr(bruker_adapter, name, fake)
    return state


@pytest.fixture
def esprit(monkeypatch):
    """The fakes of `esprit_install`, for one test, with no cached session."""
    bruker_adapter._SESSIONS.clear()
    yield esprit_install(monkeypatch)
    bruker_adapter._SESSIONS.clear()


def calls(state, name):
    return [call for call in state.calls if call[0] == name]
