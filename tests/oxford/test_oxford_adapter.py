"""Oxford AZtec adapter, end to end against the in-process AZtec simulator.

No AZtec, .NET or Windows needed: `oxford.simulator` mimics the plugin API,
including detector motion, cooling, profiles, acquisitions and faults.
"""

# Default python modules
import time
import uuid
from pathlib import Path

# Third-party modules
import pytest

# Local scripts
from pytribeam.external_oem.adapters import oxford as oxford_adapter
from pytribeam.external_oem.core import types as oem_types
from pytribeam.external_oem.core.errors import ConfigurationError, DetectorError
from pytribeam.external_oem.oxford import enums as E
from pytribeam.external_oem.oxford.enums import (
    AcquisitionType,
    InsertionActivity,
    InsertionPositionState,
)
from pytribeam.external_oem.oxford.models import (
    AcquisitionResult,
    EdInsertionState,
    ExportResult,
    ScanFiles,
    ScanResult,
)
from pytribeam.external_oem.oxford.session import AztecSession
from pytribeam.external_oem.oxford.simulator import Simulator
from tests.external_oem import records
from tests.oxford.helpers import (
    DATA_FOLDER,
    EBSD_PROFILE,
    EDS_PROFILE,
    PROJECT_FILE,
    SETTINGS,
    all_disconnected,
    ebsd_settings,
    eds_settings,
    slashes,
)

pytestmark = pytest.mark.detached

EBSD = records.EBSD
EDS = records.EDS
MICROSCOPE = records.MICROSCOPE
STATE = records.STATE


def motion_commands(monkeypatch, axis):
    """Record every target commanded on a simulated detector axis."""
    commands = []
    command = axis.command

    def record(target):
        commands.append(target)
        return command(target)

    monkeypatch.setattr(axis, "command", record)
    return commands


class TestFullFlow:
    """What the dispatcher does for one slice, in order."""

    def test_ebsd_with_concurrent_eds(self, sim):
        step = ebsd_settings(enable_eds=True)

        assert oxford_adapter.test_connection(SETTINGS, EBSD)
        assert oxford_adapter.get_ebsd_camera_state(SETTINGS) == STATE.RETRACTED
        assert oxford_adapter.preflight_ebsd(SETTINGS, [step])
        assert oxford_adapter.set_ebsd_parameters(SETTINGS, step)
        assert sim.loaded_profile == EBSD_PROFILE

        assert oxford_adapter.insert_ebsd_camera(MICROSCOPE, SETTINGS)
        assert oxford_adapter.insert_eds_detector(MICROSCOPE, SETTINGS)
        assert oxford_adapter.get_ebsd_camera_state(SETTINGS) == STATE.INSERTED
        assert oxford_adapter.get_eds_detector_state(SETTINGS) == STATE.INSERTED

        assert oxford_adapter.map_ebsd(SETTINGS, step, 7)

        assert oxford_adapter.retract_ebsd_camera(MICROSCOPE, SETTINGS)
        assert oxford_adapter.retract_eds_detector(MICROSCOPE, SETTINGS)
        assert oxford_adapter.get_ebsd_camera_state(SETTINGS) == STATE.RETRACTED
        assert oxford_adapter.get_eds_detector_state(SETTINGS) == STATE.RETRACTED

        # Motion safety is pyTriBeam's job (test_oxford_external_devices.py);
        # the adapter imports no CCD or collision code (test_standalone_imports).
        assert all_disconnected(sim)

    def test_eds(self, sim):
        step = eds_settings()

        assert oxford_adapter.preflight_eds(SETTINGS, [step])
        assert oxford_adapter.set_eds_parameters(SETTINGS, step)
        assert sim.loaded_profile == EDS_PROFILE
        assert oxford_adapter.insert_eds_detector(MICROSCOPE, SETTINGS)
        assert oxford_adapter.map_eds(SETTINGS, step, 1)
        assert oxford_adapter.retract_eds_detector(MICROSCOPE, SETTINGS)
        assert all_disconnected(sim)


class TestMotion:
    def test_already_inserted_does_not_move(self, sim, monkeypatch):
        oxford_adapter.insert_eds_detector(MICROSCOPE, SETTINGS)
        commands = motion_commands(monkeypatch, sim.eds.insertion)

        assert oxford_adapter.insert_eds_detector(MICROSCOPE, SETTINGS)
        assert commands == []

    def test_touch_during_insert_raises_and_stops(self, sim):
        sim.ebsd.touch_at_mm = 50.0

        with pytest.raises(DetectorError):
            oxford_adapter.insert_ebsd_camera(MICROSCOPE, SETTINGS)
        assert all_disconnected(sim)

    def test_faulted_camera_reads_error_and_is_not_inserted(self, sim):
        sim.ebsd.fault = True

        assert oxford_adapter.get_ebsd_camera_state(SETTINGS) == STATE.ERROR
        with pytest.raises(DetectorError, match="will not be inserted"):
            oxford_adapter.insert_ebsd_camera(MICROSCOPE, SETTINGS)
        assert oxford_adapter.get_ebsd_camera_state(SETTINGS) == STATE.ERROR

    def test_insert_refused_while_acquiring(self, sim, monkeypatch):
        monkeypatch.setattr(
            oxford_adapter, "_require_idle", _raise(DetectorError("already running"))
        )

        with pytest.raises(DetectorError, match="already running"):
            oxford_adapter.insert_ebsd_camera(MICROSCOPE, SETTINGS)
        assert oxford_adapter.get_ebsd_camera_state(SETTINGS) == STATE.RETRACTED


def _raise(error):
    def fail(*args, **kwargs):
        raise error

    return fail


class TestStateTranslation:
    @pytest.mark.parametrize(
        "position, activity, expected",
        [
            (InsertionPositionState.IN, InsertionActivity.NOT_MOVING, STATE.INSERTED),
            (InsertionPositionState.OUT, InsertionActivity.NOT_MOVING, STATE.RETRACTED),
            (
                InsertionPositionState.AUTO_RETRACTED,
                InsertionActivity.NOT_MOVING,
                STATE.RETRACTED,
            ),
            (InsertionPositionState.OUT, InsertionActivity.MOVING_IN, STATE.BUSY),
            (InsertionPositionState.FAULT, InsertionActivity.MOVING_IN, STATE.ERROR),
            (
                InsertionPositionState.INTERMEDIATE,
                InsertionActivity.NOT_MOVING,
                STATE.INDERTERMINATE,
            ),
            (
                InsertionPositionState.UNKNOWN,
                InsertionActivity.UNKNOWN,
                STATE.INDERTERMINATE,
            ),
        ],
    )
    def test_device_state(self, position, activity, expected):
        state = EdInsertionState(
            activity=activity,
            state=position,
            can_drive_in=True,
            can_drive_out=True,
            can_stop=True,
        )
        assert oxford_adapter.device_state(state) == expected


class TestPreflight:
    def test_eds_must_be_cold(self, sim):
        sim.eds._cold_at = time.monotonic() + 3600

        with pytest.raises(DetectorError, match="not COLD"):
            oxford_adapter.preflight_eds(SETTINGS, [eds_settings()])

    def test_concurrent_eds_must_be_cold(self, sim):
        sim.eds._cold_at = time.monotonic() + 3600

        assert oxford_adapter.preflight_ebsd(SETTINGS, [ebsd_settings()])
        with pytest.raises(DetectorError, match="not COLD"):
            oxford_adapter.preflight_ebsd(SETTINGS, [ebsd_settings(enable_eds=True)])

    def test_ebsd_notes_once_when_patterns_cannot_be_checked(self, sim, capsys):
        """SETTINGS' project folder is on the AZtec PC, not visible from here."""
        assert oxford_adapter.preflight_ebsd(SETTINGS, [ebsd_settings()])
        assert capsys.readouterr().out.count("cannot check that each EBSD map") == 1

    def test_no_note_when_the_project_folder_is_visible(self, sim, tmp_path, capsys):
        (tmp_path / "sample_A").mkdir()
        settings = SETTINGS._replace(
            Oxford_settings=SETTINGS.Oxford_settings._replace(project_folder=tmp_path)
        )

        assert oxford_adapter.preflight_ebsd(settings, [ebsd_settings()])
        assert "cannot check" not in capsys.readouterr().out

    def test_preflight_does_not_need_the_detector_inserted(self, sim):
        """AZtec only reports ready once inserted, so preflight can't require it."""
        assert oxford_adapter.preflight_ebsd(SETTINGS, [ebsd_settings()])

    @pytest.mark.parametrize(
        "preflight, step",
        [
            (oxford_adapter.preflight_ebsd, lambda: ebsd_settings(profile=None)),
            (oxford_adapter.preflight_eds, lambda: eds_settings(profile=None)),
        ],
    )
    def test_every_step_must_name_a_profile(self, sim, preflight, step):
        with pytest.raises(ConfigurationError, match="oxford_settings"):
            preflight(SETTINGS, [step()])

    def test_unreachable_aztec(self, sim):
        sim.refuse_connections = True

        with pytest.raises(DetectorError):
            oxford_adapter.test_connection(SETTINGS, EBSD)

    def test_missing_detector(self, monkeypatch):
        simulator = Simulator(with_eds=False)
        monkeypatch.setattr(
            oxford_adapter,
            "session_factory",
            lambda general_settings: AztecSession.simulated(simulator),
        )

        assert oxford_adapter.test_connection(SETTINGS, EBSD)
        with pytest.raises(DetectorError):
            oxford_adapter.test_connection(SETTINGS, EDS)


class TestParameters:
    def test_unknown_profile_lists_the_available_ones(self, sim):
        with pytest.raises(ConfigurationError, match=EDS_PROFILE):
            oxford_adapter.set_ebsd_parameters(
                SETTINGS, ebsd_settings(profile="no such profile")
            )
        assert sim.loaded_profile is None

    def test_each_step_loads_its_own_profile(self, sim):
        """Steps can differ: two EBSD steps with different profiles."""
        oxford_adapter.set_ebsd_parameters(SETTINGS, ebsd_settings(profile=EDS_PROFILE))
        assert sim.loaded_profile == EDS_PROFILE

        oxford_adapter.set_ebsd_parameters(SETTINGS, ebsd_settings())
        assert sim.loaded_profile == EBSD_PROFILE


class TestMaps:
    def test_map_requires_aztec_readiness(self, sim):
        """With the camera retracted AZtec is not ready; the map says why."""
        with pytest.raises(DetectorError, match="not inserted"):
            oxford_adapter.map_ebsd(SETTINGS, ebsd_settings(), 1)

    def test_failed_acquisition_raises(self, sim):
        oxford_adapter.insert_eds_detector(MICROSCOPE, SETTINGS)
        sim.fail_next_acquisition = "beam blanked"

        with pytest.raises(DetectorError, match="beam blanked"):
            oxford_adapter.map_eds(SETTINGS, eds_settings(), 1)
        assert all_disconnected(sim)

    @pytest.mark.parametrize(
        "step, technique, expected",
        [
            (ebsd_settings(), "EBSD", AcquisitionType.EBSD_MAP),
            (
                ebsd_settings(enable_eds=True),
                "EBSD",
                AcquisitionType.EBSD_MAP | AcquisitionType.EDS_MAP,
            ),
            (eds_settings(), "EDS", AcquisitionType.EDS_MAP),
        ],
    )
    def test_acquisition_type(self, step, technique, expected):
        """Every map also acquires one electron image."""
        assert oxford_adapter._acquisition_type(step, technique=technique) == (
            AcquisitionType.ELECTRON_IMAGE | expected
        )

    def test_map_name(self):
        assert oxford_adapter.map_name("ebsd_1", 7) == "ebsd_1_slice_0007"

    def exported(self, sim):
        """(folder, file name) of every map AZtec exported."""
        return [
            (slashes(str(Path(slashes(path)).parent)), Path(slashes(path)).name)
            for path, _, _ in sim.exports
        ]

    def test_each_map_is_exported_into_the_project_next_to_its_patterns(self, sim):
        """Reported: only AZtec's internal .dat files were being written."""
        oxford_adapter.insert_eds_detector(MICROSCOPE, SETTINGS)
        step = eds_settings(run_name="eds_1")

        result = oxford_adapter.map_eds(SETTINGS, step, 7)

        ((folder, name),) = self.exported(sim)
        assert folder == DATA_FOLDER
        assert name.startswith("eds_1_slice_0007_") and name.endswith(".h5oina")
        # The result names the map and lists the export, as the AZtec PC sees it.
        assert result.name == "eds_1_slice_0007"
        assert [Path(slashes(path)).name for path in result.files] == [name]
        assert result.metrics == {}
        assert result.duration_s >= 0

    @staticmethod
    def scan_result(*, acquisition=None, patterns_present=None, export_message=None):
        """An `AztecSession.scan` result for one EBSD map, built by hand."""
        acquisition = acquisition or AcquisitionResult(
            state=E.AcquisitionState.COMPLETED, started_at=100.0, finished_at=130.5
        )
        files = ScanFiles(
            map_id=uuid.UUID(int=1),
            scan="D:/p/data/m.h5oina",
            patterns="D:/p/data/m.ebsp",
            patterns_present=patterns_present,
            export=ExportResult(state=E.ExportState.COMPLETED, message=export_message),
        )
        return ScanResult(description="m", acquisition=acquisition, files=[files])

    def test_result_from_a_remote_aztec_pc_has_no_file_checks(self):
        """From a PC that cannot see the AZtec data folder, `.ebsp` presence is
        unknown (None): no per-slice note, and nothing is read from the files."""
        result = oxford_adapter.map_result(name="m", result=self.scan_result())

        assert result == oem_types.MapResult(
            name="m",
            duration_s=30.5,
            files=("D:/p/data/m.h5oina", "D:/p/data/m.ebsp"),
        )

    def test_result_carries_every_aztec_message(self):
        acquisition = AcquisitionResult(
            state=E.AcquisitionState.COMPLETED,
            message="done",
            error="drift warning",
            ids_from_tree=True,
        )
        result = oxford_adapter.map_result(
            name="m",
            result=self.scan_result(
                acquisition=acquisition,
                patterns_present=False,
                export_message="1 field skipped",
            ),
        )

        assert result.duration_s is None
        assert len(result.messages) == 5
        assert result.messages[:2] == ("done", "acquisition error: drift warning")
        assert "recovered from the AZtec data tree" in result.messages[2]
        assert result.messages[3] == "EBSD export: 1 field skipped"
        assert "no .ebsp pattern file" in result.messages[4]

    def test_ebsd_with_concurrent_eds_exports_both_maps(self, sim):
        sim.ebsd_includes_eds = True
        oxford_adapter.insert_ebsd_camera(MICROSCOPE, SETTINGS)
        oxford_adapter.insert_eds_detector(MICROSCOPE, SETTINGS)
        step = ebsd_settings(enable_eds=True, run_name="ebsd_1")

        oxford_adapter.map_ebsd(SETTINGS, step, 2)

        exported = self.exported(sim)
        assert len(exported) == 2
        assert {folder for folder, _ in exported} == {DATA_FOLDER}
        assert all(name.startswith("ebsd_1_slice_0002_") for _, name in exported)

    def test_maps_go_into_the_experiment_project(self, sim):
        oxford_adapter.insert_eds_detector(MICROSCOPE, SETTINGS)
        oxford_adapter.map_eds(SETTINGS, eds_settings(), 1)

        projects = [p for p in sim.of_type(E.DataType.PROJECT) if p.file_name]
        ours = [p for p in projects if slashes(p.file_name) == PROJECT_FILE]
        assert len(ours) == 1
        map_items = [
            item for item in sim.of_type(E.DataType.ED_MAP) if _ancestor(item, ours[0])
        ]
        assert map_items

    def test_each_slice_gets_its_own_site(self, sim):
        """Reported: with one site for the run, each EDS export carried every
        electron image acquired so far and grew 6.3 MB per step."""
        oxford_adapter.insert_ebsd_camera(MICROSCOPE, SETTINGS)
        oxford_adapter.insert_eds_detector(MICROSCOPE, SETTINGS)
        for slice_number in (1, 2):
            oxford_adapter.map_ebsd(SETTINGS, ebsd_settings(), slice_number)
            oxford_adapter.map_eds(SETTINGS, eds_settings(), slice_number)

        maps = sim.of_type(E.DataType.EBSD_MAP) + sim.of_type(E.DataType.ED_MAP)
        sites = {}
        for item in maps:
            sites.setdefault(item.parent.Label, []).append(item.DataType)
        assert sorted(sites) == ["slice_0001", "slice_0002"]
        for types in sites.values():
            assert sorted(types) == sorted([E.DataType.EBSD_MAP, E.DataType.ED_MAP])

    def test_each_map_acquires_an_electron_image_into_the_slice_site(self, sim):
        """Reported: with per-slice sites, AZtec's own post-acquisition image
        stayed in the GUI's site, so the exports had no electron image."""
        oxford_adapter.insert_ebsd_camera(MICROSCOPE, SETTINGS)
        oxford_adapter.insert_eds_detector(MICROSCOPE, SETTINGS)
        oxford_adapter.map_ebsd(SETTINGS, ebsd_settings(enable_eds=True), 1)
        oxford_adapter.map_eds(SETTINGS, eds_settings(), 1)

        images = [
            item.parent.Label
            for item in sim.items
            if item.Label.endswith("(electron image)")
        ]
        assert images == ["slice_0001", "slice_0001"]

    def test_site_name(self):
        assert oxford_adapter.site_name(7) == "slice_0007"

    def test_the_project_is_created_once_and_reused(self, sim):
        """Validate, start, and every map reuse the same AZtec project."""
        oxford_adapter.preflight_eds(SETTINGS, [eds_settings()])
        oxford_adapter.preflight_eds(SETTINGS, [eds_settings()])
        oxford_adapter.insert_eds_detector(MICROSCOPE, SETTINGS)
        oxford_adapter.map_eds(SETTINGS, eds_settings(), 1)
        oxford_adapter.map_eds(SETTINGS, eds_settings(), 2)

        files = [
            slashes(p.file_name) for p in sim.of_type(E.DataType.PROJECT) if p.file_name
        ]
        assert files.count(PROJECT_FILE) == 1

    def test_status_images_are_requested_so_maps_can_be_exported(self, sim):
        """Real AZtec may leave the map ids empty without them."""
        sim.ids_only_with_status_images = True
        oxford_adapter.insert_eds_detector(MICROSCOPE, SETTINGS)

        assert oxford_adapter.map_eds(SETTINGS, eds_settings(), 1)
        assert len(sim.exports) == 1

    def test_a_failed_export_stops_the_experiment(self, sim):
        oxford_adapter.insert_eds_detector(MICROSCOPE, SETTINGS)
        sim.fail_next_export = "disk full"

        with pytest.raises(DetectorError, match="could not export.*still in the AZtec"):
            oxford_adapter.map_eds(SETTINGS, eds_settings(), 1)
        assert all_disconnected(sim)

    def test_preflight_creates_the_local_project_folder(
        self, sim, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(AztecSession, "aztec_is_local", property(lambda self: True))
        settings = SETTINGS._replace(
            Oxford_settings=SETTINGS.Oxford_settings._replace(
                project_folder=tmp_path / "projects"
            )
        )

        assert oxford_adapter.preflight_ebsd(settings, [ebsd_settings()])
        assert (tmp_path / "projects").is_dir()

    @pytest.mark.parametrize(
        "change", [{"project_folder": None}, {"project_name": None}]
    )
    def test_a_project_folder_and_name_are_required(self, sim, change):
        settings = SETTINGS._replace(
            Oxford_settings=SETTINGS.Oxford_settings._replace(**change)
        )

        with pytest.raises(ConfigurationError, match="project_folder.*project_name"):
            oxford_adapter.preflight_eds(settings, [eds_settings()])


def _ancestor(item, project) -> bool:
    node = item
    while node is not None:
        if node is project:
            return True
        node = node.parent
    return False
