"""Bruker ESPRIT adapter, against fake ESPRIT controllers.

The fakes stand in for the ctypes-backed controllers, so these run anywhere.
Real ESPRIT runs are covered by tests/bruker (simulator and hardware tiers).
"""

# Default python modules
from types import SimpleNamespace

# Third-party modules
import pytest

# Local scripts
from pytribeam.external_oem.adapters import bruker as bruker_adapter
from pytribeam.external_oem.bruker.types import (
    BrukerEDSProfileMapSettings,
)
from pytribeam.external_oem.core.errors import (
    ConfigurationError,
    DetectorError,
)
from pytribeam.external_oem.core import types as oem_types
from tests.bruker import adapter_fakes
from tests.bruker.adapter_fakes import (
    INSERTED_MM,
    RETRACTED_MM,
    calls,
    ebsd_step,
    eds_step,
    settings_for,
)
from tests.external_oem import records

pytestmark = pytest.mark.detached

esprit = adapter_fakes.esprit

EBSD = records.EBSD
EDS = records.EDS
MICROSCOPE = records.MICROSCOPE
OEM = records.OEM
STATE = records.STATE


class TestFixedDefaults:
    """Only what varies is configured; the rest matches the custom-step version."""

    def test_session(self):
        session = bruker_adapter.session_settings(
            oem_types.BrukerConfig(
                dll_dir="C:/Esprit",
                mode=oem_types.BrukerConnectionMode.TCP,
                host="esprit-pc",
                port=5328,
            )
        )

        assert (session.mode, session.host, session.port) == ("tcp", "esprit-pc", 5328)
        assert (session.server, session.user, session.password) == (
            "Lokaler Server",
            "edx",
            "edx",
        )
        assert session.close_on_exit is False

    def test_eds_settings(self, tmp_path):
        config = oem_types.BrukerConfig(dll_dir="C:/Esprit", detector_index=2)

        settings = bruker_adapter.eds_workflow_settings(
            config, eds_step(tmp_path).bruker, slice_number=7
        )

        assert isinstance(settings.map, BrukerEDSProfileMapSettings)
        assert (settings.map.width_px, settings.map.height_px) == (8, 6)
        assert settings.map.pixel_time_us == 100
        assert settings.map.spu_device == 2
        assert settings.map.name == "0007"
        assert [e.atomic_number for e in settings.map.elements] == [6]
        assert settings.output.run_name == "eds_step"
        assert settings.output.slice_number == 7
        assert settings.readback.enabled is False

    @pytest.mark.parametrize("move", [True, False])
    def test_move_detector_drives_every_motion_flag(self, tmp_path, move):
        config = oem_types.BrukerConfig(dll_dir="C:/Esprit", move_detector=move)

        detector = bruker_adapter.eds_workflow_settings(
            config, eds_step(tmp_path).bruker
        ).detector

        assert (
            detector.verify_park_before,
            detector.move_to_acquire_before,
            detector.park_after,
        ) == (move, move, move)

    def test_map_time_limit_grows_with_the_map(self):
        small = oem_types.BrukerMapSettings(64, 48, 100)
        large = oem_types.BrukerMapSettings(2048, 1536, 1000)

        assert bruker_adapter.map_wait_s(small, 600.0) == 600.0
        assert bruker_adapter.map_wait_s(large, 600.0) == pytest.approx(
            3 * 2048 * 1536 * 1000e-6
        )


class TestSessions:
    def test_one_session_is_reused(self, esprit):
        settings = settings_for()

        bruker_adapter.test_connection(settings, EDS)
        bruker_adapter.get_eds_detector_state(settings)
        bruker_adapter.test_connection(settings, EBSD)

        assert len(esprit.sessions) == 1
        assert not esprit.sessions[0].closed

    def test_a_dropped_session_is_replaced(self, esprit):
        settings = settings_for()
        bruker_adapter.test_connection(settings, EDS)
        esprit.sessions[0].alive = False

        assert bruker_adapter.test_connection(settings, EDS)
        assert len(esprit.sessions) == 2

    def test_close_sessions(self, esprit):
        bruker_adapter.test_connection(settings_for(), EBSD)

        bruker_adapter.close_sessions()

        assert esprit.sessions[0].closed
        assert bruker_adapter._SESSIONS == {}

    def test_wrapper_errors_become_detector_errors(self, esprit, monkeypatch):
        def no_dll(settings):
            raise FileNotFoundError("Bruker.API.Esprit64.dll")

        monkeypatch.setattr(bruker_adapter, "session_factory", no_dll)

        with pytest.raises(DetectorError, match="Esprit64.dll"):
            bruker_adapter.test_connection(settings_for(), EDS)


def test_esprit_load_failure_is_a_detector_error(monkeypatch):
    """Off Windows, or with a wrong dll_dir, loading the DLL fails variously."""

    def no_dll(settings):
        raise AttributeError("module 'os' has no attribute 'add_dll_directory'")

    monkeypatch.setattr(bruker_adapter, "BrukerSession", no_dll)
    session = bruker_adapter.session_settings(settings_for().Bruker_settings)

    with pytest.raises(DetectorError, match="Could not load the Bruker ESPRIT API"):
        bruker_adapter._new_session(session)


class TestEdsDetector:
    @pytest.mark.parametrize(
        "position, expected",
        [
            ("park", STATE.RETRACTED),
            ("acquire", STATE.INSERTED),
            ("unknown", STATE.INDERTERMINATE),
        ],
    )
    def test_state(self, esprit, position, expected):
        esprit.eds_position = position

        assert bruker_adapter.get_eds_detector_state(settings_for()) == expected

    def test_insert_and_retract(self, esprit):
        settings = settings_for()

        assert bruker_adapter.insert_eds_detector(MICROSCOPE, settings)
        assert bruker_adapter.retract_eds_detector(MICROSCOPE, settings)

        # The adapter only moves; pyTriBeam guards it
        # (test_bruker_external_devices.py).
        assert calls(esprit, "move_eds") == [
            ("move_eds", "acquire", []),
            ("move_eds", "park", []),
        ]

    def test_insert_refuses_unless_parked(self, esprit):
        esprit.eds_position = "unknown"

        with pytest.raises(DetectorError, match="not parked"):
            bruker_adapter.insert_eds_detector(MICROSCOPE, settings_for())
        assert calls(esprit, "move_eds") == []

    def test_motion_is_off_unless_set(self, esprit):
        """A missing or unticked move_detector means the detector is not moved."""
        config = oem_types.BrukerConfig(dll_dir="C:/Esprit")
        settings = records.general_settings(
            OEM.NONE, OEM.BRUKER, Bruker_settings=config
        )

        assert config.move_detector is False
        assert bruker_adapter.insert_eds_detector(MICROSCOPE, settings)
        assert calls(esprit, "move_eds") == []

    def test_motion_disabled_for_the_simulator(self, esprit):
        settings = settings_for(move_detector=False)

        assert bruker_adapter.insert_eds_detector(MICROSCOPE, settings)
        assert bruker_adapter.retract_eds_detector(MICROSCOPE, settings)
        assert calls(esprit, "move_eds") == []


class TestEbsdCamera:
    """The camera is driven to its configured positions (not hardware-validated)."""

    @pytest.mark.parametrize(
        "position_mm, expected",
        [
            (INSERTED_MM, STATE.INSERTED),
            (INSERTED_MM - 0.05, STATE.INSERTED),
            (RETRACTED_MM + 0.05, STATE.RETRACTED),
            (10.0, STATE.INDERTERMINATE),
        ],
    )
    def test_state_from_position(self, esprit, position_mm, expected):
        esprit.ebsd_mm = position_mm

        assert bruker_adapter.get_ebsd_camera_state(settings_for()) == expected

    def test_insert_and_retract(self, esprit):
        settings = settings_for()

        assert bruker_adapter.insert_ebsd_camera(MICROSCOPE, settings)
        assert bruker_adapter.retract_ebsd_camera(MICROSCOPE, settings)

        assert [call[1] for call in calls(esprit, "move_ebsd")] == [
            INSERTED_MM,
            RETRACTED_MM,
        ]

    def test_insert_refuses_from_an_intermediate_position(self, esprit):
        esprit.ebsd_mm = 10.0

        with pytest.raises(DetectorError, match="neither inserted nor retracted"):
            bruker_adapter.insert_ebsd_camera(MICROSCOPE, settings_for())
        assert calls(esprit, "move_ebsd") == []

    def test_retract_from_an_intermediate_position(self, esprit):
        esprit.ebsd_mm = 10.0

        assert bruker_adapter.retract_ebsd_camera(MICROSCOPE, settings_for())
        assert [call[1] for call in calls(esprit, "move_ebsd")] == [RETRACTED_MM]

    @pytest.mark.parametrize(
        "call",
        [
            lambda s: bruker_adapter.get_ebsd_camera_state(s),
            lambda s: bruker_adapter.insert_ebsd_camera(MICROSCOPE, s),
            lambda s: bruker_adapter.retract_ebsd_camera(MICROSCOPE, s),
            lambda s: bruker_adapter.preflight_ebsd(s, []),
        ],
    )
    def test_positions_are_required(self, esprit, call):
        settings = settings_for(ebsd_inserted_position_mm=None)

        with pytest.raises(ConfigurationError, match="ebsd_inserted_position_mm"):
            call(settings)
        assert calls(esprit, "move_ebsd") == []


class TestPreflightAndParameters:
    def test_eds_preflight(self, esprit, tmp_path):
        settings = settings_for(detector_index=2)

        assert bruker_adapter.preflight_eds(settings, [eds_step(tmp_path)])
        assert calls(esprit, "spectrometer") == [("spectrometer", 2)]
        assert (tmp_path / "esprit_eds").is_dir()

    def test_spectrometer_not_ready(self, esprit, tmp_path):
        esprit.spectrometer_ready = False

        with pytest.raises(DetectorError, match="not ready"):
            bruker_adapter.preflight_eds(settings_for(), [eds_step(tmp_path)])

    @pytest.mark.parametrize(
        "call",
        [
            lambda s, p: bruker_adapter.preflight_eds(s, [eds_step(p, bruker=False)]),
            lambda s, p: bruker_adapter.preflight_ebsd(s, [ebsd_step(p, bruker=False)]),
            lambda s, p: bruker_adapter.set_eds_parameters(
                s, eds_step(p, bruker=False)
            ),
            lambda s, p: bruker_adapter.map_eds(s, eds_step(p, bruker=False), 1),
        ],
    )
    def test_a_step_without_bruker_settings_is_refused(self, esprit, tmp_path, call):
        with pytest.raises(ConfigurationError, match="bruker_settings"):
            call(settings_for(), tmp_path)

    def test_ebsd_preflight_needs_the_exports(self, esprit, tmp_path, monkeypatch):
        missing = SimpleNamespace(
            **{name: True for name in bruker_adapter._EBSD_REQUIRED_EXPORTS}
        )
        missing.has_save_to_file = False
        monkeypatch.setattr(
            bruker_adapter.BrukerEBSDController, "export_status", lambda self: missing
        )

        with pytest.raises(DetectorError, match="has_save_to_file"):
            bruker_adapter.preflight_ebsd(settings_for(), [ebsd_step(tmp_path)])

    def test_eds_parameters(self, esprit, tmp_path):
        assert bruker_adapter.set_eds_parameters(settings_for(), eds_step(tmp_path))
        assert calls(esprit, "set_image") == [("set_image", 8, 6, 100)]
        assert calls(esprit, "create_profile") == [("create_profile", [6])]

    def test_eds_size_adjusted_by_esprit_is_refused(self, esprit, tmp_path):
        esprit.image_size = (16, 6)

        with pytest.raises(ConfigurationError, match="16x6"):
            bruker_adapter.set_eds_parameters(settings_for(), eds_step(tmp_path))

    def test_ebsd_parameters(self, esprit, tmp_path):
        assert bruker_adapter.set_ebsd_parameters(settings_for(), ebsd_step(tmp_path))
        ((_, area),) = calls(esprit, "configure_scan_area")
        assert (area.width_px, area.height_px, area.pixel_time_us) == (8, 6, 100)
        assert calls(esprit, "select_profile") == [("select_profile", "default")]

    def test_unknown_ebsd_profile(self, esprit, tmp_path):
        esprit.profiles = "fast;slow"

        with pytest.raises(ConfigurationError, match="'default'"):
            bruker_adapter.set_ebsd_parameters(settings_for(), ebsd_step(tmp_path))


class TestMaps:
    def test_eds_map_saves_bcf_and_overview(self, esprit, tmp_path):
        result = bruker_adapter.map_eds(settings_for(), eds_step(tmp_path), 3)

        ((_, map_settings, max_wait_s),) = calls(esprit, "acquire")
        assert result.files == (
            map_settings.output_bcf_path,
            map_settings.output_image_path,
        )
        assert result.messages == ()
        assert map_settings.output_bcf_path.endswith(".bcf")
        assert "Slice_0003" in map_settings.output_bcf_path
        assert map_settings.output_image_path.endswith(".bmp")
        assert max_wait_s == 600.0
        assert (tmp_path / "esprit_eds").exists()

    def test_a_missing_bcf_is_reported_not_raised(self, esprit, tmp_path):
        esprit.save_bcf = False

        result = bruker_adapter.map_eds(settings_for(), eds_step(tmp_path), 3)

        (message,) = result.messages
        assert "no .bcf file found" in message

    @pytest.mark.parametrize("concurrent_eds", [False, True])
    def test_ebsd_map(self, esprit, tmp_path, concurrent_eds):
        step = ebsd_step(tmp_path, enable_eds=concurrent_eds)

        result = bruker_adapter.map_ebsd(settings_for(), step, 5)

        ((_, acquisition),) = calls(esprit, "ebsd_acquisition")
        assert result.files == (acquisition.output_path,)
        assert "Slice_0005" in acquisition.output_path
        assert acquisition.with_edx is concurrent_eds
        assert acquisition.with_patterns is True
        assert acquisition.profile_name == "default"
        assert acquisition.timeout_s == 3600.0
