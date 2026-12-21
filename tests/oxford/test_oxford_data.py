"""Tests for DataManager: projects, specimens, data tree, exports.

Uses the in-process simulator; no AZtec or AutoScript needed.
Remote paths sit under ``D:\\pytribeam_not_on_this_pc``, which exists on no PC,
so AZtec-side writes and verification are skipped on Windows too.
"""

import os

import pytest


from pytribeam.external_oem.oxford.enums import AcquisitionType, DataType
from pytribeam.external_oem.oxford.errors import DataError, ScanExportError
from pytribeam.external_oem.oxford.models import AcquisitionConfig
from pytribeam.external_oem.oxford.session import AztecSession
from pytribeam.external_oem.oxford.simulator import Simulator

pytestmark = pytest.mark.detached

_POLL = 0.01
_TIMEOUT = 2.0


def _fast_sim(**kwargs):
    return Simulator(
        acquisition_seconds=0.05,
        progress_steps=2,
        event_delay_s=0.001,
        ebsd_speed_mm_s=100000.0,
        eds_move_s=0.01,
        eds_cool_s=0.01,
        **kwargs,
    )


def _insert_ebsd(az):
    az.ebsd.insert(poll_interval=_POLL, timeout=_TIMEOUT)


def _run_ebsd(az):
    return az.acquisition.run(
        AcquisitionConfig(AcquisitionType.EBSD_MAP), timeout=_TIMEOUT
    )


class TestProjects:
    def test_projects_lists_at_least_one_on_fresh_simulator(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            projects = az.data.projects()
            assert len(projects) >= 1
            assert all(p.name for p in projects)

    def test_create_project_appears_in_project_list(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            before = {p.id for p in az.data.projects()}
            info = az.data.create_project(
                "MyProject", folder=r"D:\pytribeam_not_on_this_pc\AZtec"
            )
            assert info is not None
            assert info.name == "MyProject"
            after = {p.id for p in az.data.projects()}
            assert info.id in after - before

    def test_create_project_stores_file_name(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            info = az.data.create_project(
                "Proj1", folder=r"D:\pytribeam_not_on_this_pc\Projects"
            )
            assert info.file_name is not None
            assert "Proj1" in info.file_name

    def test_open_project_known_file_succeeds(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            info = az.data.create_project(
                "P2", folder=r"D:\pytribeam_not_on_this_pc\AZtec"
            )
            assert info.file_name is not None
            info2 = az.data.open_project(info.file_name)
            assert info2 is not None

    def test_close_project_removes_it_from_list(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            info = az.data.create_project(
                "P3", folder=r"D:\pytribeam_not_on_this_pc\AZtec"
            )
            az.data.close_project(info)
            ids = {p.id for p in az.data.projects()}
            assert info.id not in ids

    def test_specimens_under_new_project(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            info = az.data.create_project(
                "P4", folder=r"D:\pytribeam_not_on_this_pc\AZtec"
            )
            specs = az.data.specimens(info)
            assert len(specs) >= 1

    def test_create_specimen_under_project(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            proj = az.data.create_project(
                "P5", folder=r"D:\pytribeam_not_on_this_pc\AZtec"
            )
            spec = az.data.create_specimen(proj, "Sample A")
            assert spec is not None
            assert spec.name == "Sample A"
            assert spec.project_id == proj.id


class TestDataTree:
    def test_items_returns_sites(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            sites = az.data.items(DataType.SITE)
            assert len(sites) >= 1

    def test_items_filtered_by_project_parent(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            projects = az.data.items(DataType.PROJECT)
            assert projects
            proj = projects[0]
            children = az.data.items(DataType.SPECIMEN, parent=proj)
            assert len(children) >= 1

    def test_create_site_adds_to_tree(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            before = len(az.data.items(DataType.SITE))
            site = az.data.create_site("MySite")
            assert site is not None
            assert site.label == "MySite"
            after = len(az.data.items(DataType.SITE))
            assert after == before + 1

    def test_find_parent_project_for_map(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            _insert_ebsd(az)
            result = _run_ebsd(az)
            parent = az.data.find_parent(result.ebsd_map_id, DataType.PROJECT)
            assert parent is not None

    def test_describe_tree_returns_string_with_project_type(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            tree = az.data.describe_tree()
            assert isinstance(tree, str)
            assert "PROJECT" in tree


class TestExportH5OINA:
    def test_export_h5oina_completes_on_remote_path(self):
        """Remote (Windows) path: simulator fires ExportFinished but writes
        nothing locally.  verify='auto' skips the check (folder not visible)."""
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            _insert_ebsd(az)
            result = _run_ebsd(az)
            er = az.data.export_h5oina(
                result.ebsd_map_id,
                r"D:\pytribeam_not_on_this_pc\AZtec\exports\map.h5oina",
                verify=False,
            )
            assert er.ok

    def test_export_h5oina_writes_local_file(self, tmp_path):
        sim = _fast_sim()
        sim.write_export_files = True
        with AztecSession.simulated(sim) as az:
            _insert_ebsd(az)
            result = _run_ebsd(az)
            path = str(tmp_path / "map.h5oina")
            er = az.data.export_h5oina(result.ebsd_map_id, path, verify=False)
            assert er.ok
            assert os.path.isfile(path)

    def test_failed_export_raises_data_error(self):
        sim = _fast_sim()
        sim.fail_next_export = "disk full"
        with AztecSession.simulated(sim) as az:
            _insert_ebsd(az)
            result = _run_ebsd(az)
            with pytest.raises(DataError):
                az.data.export_h5oina(
                    result.ebsd_map_id,
                    r"D:\pytribeam_not_on_this_pc\exports\map.h5oina",
                    verify=False,
                )

    def test_export_to_project_remote_path_patterns_none(self):
        """When the project folder is a Windows path (not visible from Linux),
        patterns_present must stay None — the check cannot run."""
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            az.data.create_project(
                "MyProj", folder=r"D:\pytribeam_not_on_this_pc\AZtec"
            )
            _insert_ebsd(az)
            result = _run_ebsd(az)
            files = az.data.export_to_project(
                result.ebsd_map_id,
                require_patterns=False,
                timeout=_TIMEOUT,
            )
            assert files.patterns_present is None
            assert files.map_id == result.ebsd_map_id
            assert files.scan.endswith(".h5oina")
            assert files.patterns is not None and files.patterns.endswith(".ebsp")

    def test_export_to_project_require_patterns_raises_when_missing(self, tmp_path):
        """When the project folder is local, the wrapper checks for the .ebsp.
        With ``require_patterns=True`` and no .ebsp written, it raises DataError."""
        sim = _fast_sim()
        sim.write_export_files = True  # creates the project/data directory
        sim.save_patterns = False  # acquisition does NOT write .ebsp
        folder = str(tmp_path)
        with AztecSession.simulated(sim) as az:
            az.data.create_project("LocalProj", folder=folder)
            _insert_ebsd(az)
            result = _run_ebsd(az)
            with pytest.raises(DataError, match="[Pp]attern"):
                az.data.export_to_project(
                    result.ebsd_map_id,
                    require_patterns=True,
                    timeout=_TIMEOUT,
                )

    def test_export_acquisition_h5oina_returns_key_path_dict(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            _insert_ebsd(az)
            result = _run_ebsd(az)
            exported = az.data.export_acquisition_h5oina(
                result, r"D:\pytribeam_not_on_this_pc\AZtec\exports", verify=False
            )
            assert "ebsd_map" in exported
            assert exported["ebsd_map"].endswith(".h5oina")


class TestScan:
    def test_scan_returns_scan_result_with_files(self):
        """End-to-end: acquire and export through AztecSession.scan.
        Uses a Windows-style project path so AZtec-side writes and
        verify are skipped (folder not visible from Linux)."""
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            info = az.data.create_project(
                "ScanProj", folder=r"D:\pytribeam_not_on_this_pc\AZtec"
            )
            _insert_ebsd(az)
            config = AcquisitionConfig(AcquisitionType.EBSD_MAP, project_id=info.id)
            scan_result = az.scan(
                "my_map",
                config,
                require_patterns=False,
                timeout=_TIMEOUT,
                export_timeout=_TIMEOUT,
            )
            assert scan_result.acquisition.ok
            assert len(scan_result.files) >= 1
            assert scan_result.ebsd is not None

    def test_scan_raises_scan_export_error_when_export_fails(self):
        sim = _fast_sim()
        with AztecSession.simulated(sim) as az:
            az.data.create_project("P", folder=r"D:\pytribeam_not_on_this_pc\AZtec")
            _insert_ebsd(az)
            sim.fail_next_export = "disk full"
            config = AcquisitionConfig(AcquisitionType.EBSD_MAP)
            with pytest.raises(ScanExportError):
                az.scan(
                    "my_map",
                    config,
                    require_patterns=False,
                    timeout=_TIMEOUT,
                    export_timeout=_TIMEOUT,
                )


class TestDataHelpers:
    def test_image_extension_png(self):
        from pytribeam.external_oem.oxford.data import image_extension

        assert image_extension(b"\x89PNG\r\n\x1a\n" + b"\x00" * 10) == ".png"

    def test_image_extension_unknown(self):
        from pytribeam.external_oem.oxford.data import image_extension

        assert image_extension(b"not an image") == ".bin"

    def test_windows_safe_replaces_forbidden_chars(self):
        from pytribeam.external_oem.oxford.data import windows_safe

        result = windows_safe('map<1>:"test"')
        assert "<" not in result
        assert ">" not in result
        assert ":" not in result
        assert '"' not in result

    def test_windows_safe_keeps_alphanumeric(self):
        from pytribeam.external_oem.oxford.data import windows_safe

        assert windows_safe("slice_0001") == "slice_0001"
