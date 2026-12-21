"""Tests for h5oina inspection: is_hdf5, wait_for_stable_file, inspect_h5oina.

Uses write_fake_h5oina to create synthetic files; no AZtec or AutoScript needed.
h5py and numpy are required (both are installed in the sandbox).
"""

import os
import threading
import time

import pytest


from pytribeam.external_oem.oxford.h5oina import (
    is_hdf5,
    inspect_h5oina,
    wait_for_stable_file,
    find_ebsp_files,
    compare_h5oina,
)
from pytribeam.external_oem.oxford.simulator import write_fake_h5oina

pytestmark = pytest.mark.detached


class TestIsHdf5:
    def test_valid_hdf5_returns_true(self, tmp_path):
        p = str(tmp_path / "test.h5oina")
        write_fake_h5oina(p)
        assert is_hdf5(p)

    def test_text_file_returns_false(self, tmp_path):
        p = str(tmp_path / "not.h5oina")
        with open(p, "w") as f:
            f.write("not an hdf5 file\n")
        assert not is_hdf5(p)

    def test_nonexistent_file_returns_false(self, tmp_path):
        p = str(tmp_path / "missing.h5oina")
        assert not is_hdf5(p)

    def test_empty_file_returns_false(self, tmp_path):
        p = str(tmp_path / "empty.h5oina")
        open(p, "w").close()
        assert not is_hdf5(p)


class TestWaitForStableFile:
    def test_stable_file_returns_true(self, tmp_path):
        p = str(tmp_path / "stable.h5oina")
        write_fake_h5oina(p)
        result = wait_for_stable_file(p, timeout=5.0, settle_s=0.05, poll_s=0.02)
        assert result

    def test_missing_file_times_out(self, tmp_path):
        p = str(tmp_path / "missing.h5oina")
        result = wait_for_stable_file(p, timeout=0.1, settle_s=0.05, poll_s=0.02)
        assert not result

    def test_growing_file_waits_for_settle(self, tmp_path):
        p = str(tmp_path / "growing.bin")
        with open(p, "wb") as f:
            f.write(b"x" * 100)

        def grow():
            time.sleep(0.04)
            with open(p, "ab") as f:
                f.write(b"x" * 100)

        t = threading.Thread(target=grow, daemon=True)
        t.start()
        # settle_s=0.1 means size must be stable for 0.1 s.
        result = wait_for_stable_file(p, timeout=2.0, settle_s=0.1, poll_s=0.02)
        t.join()
        assert result


class TestInspectH5OINA:
    def test_nonexistent_file_has_problem(self, tmp_path):
        p = str(tmp_path / "none.h5oina")
        s = inspect_h5oina(p)
        assert not s.looks_loadable
        assert s.problems
        assert "does not exist" in s.problems[0]

    def test_text_file_not_hdf5(self, tmp_path):
        p = str(tmp_path / "bad.h5oina")
        with open(p, "w") as f:
            f.write("not hdf5\n")
        s = inspect_h5oina(p)
        assert not s.is_hdf5
        assert not s.looks_loadable

    def test_valid_ebsd_file_looks_loadable(self, tmp_path):
        p = str(tmp_path / "ebsd.h5oina")
        write_fake_h5oina(p, techniques=("EBSD",), x_cells=8, y_cells=6)
        s = inspect_h5oina(p)
        assert s.is_hdf5
        assert s.looks_loadable
        assert s.has_ebsd
        assert not s.problems

    def test_root_metadata_extracted(self, tmp_path):
        p = str(tmp_path / "meta.h5oina")
        write_fake_h5oina(p, format_version="5.0")
        s = inspect_h5oina(p)
        assert s.format_version == "5.0"
        assert s.manufacturer is not None
        assert s.software_version is not None

    def test_indexed_fraction_one_when_fully_indexed(self, tmp_path):
        p = str(tmp_path / "indexed.h5oina")
        write_fake_h5oina(p, techniques=("EBSD",), indexed=True)
        s = inspect_h5oina(p)
        assert s.ebsd_indexed_fraction == 1.0

    def test_unindexed_data_gives_zero_fraction_and_warning(self, tmp_path):
        p = str(tmp_path / "unindexed.h5oina")
        write_fake_h5oina(p, techniques=("EBSD",), indexed=False)
        s = inspect_h5oina(p)
        assert s.ebsd_indexed_fraction == 0.0
        assert any("all Phase == 0" in w or "Phase" in w for w in s.warnings)

    def test_eds_only_file_warns_no_ebsd(self, tmp_path):
        p = str(tmp_path / "eds.h5oina")
        write_fake_h5oina(p, techniques=("EDS",))
        s = inspect_h5oina(p)
        assert s.looks_loadable
        assert not s.has_ebsd
        assert any("EBSD" in w for w in s.warnings)

    def test_file_with_patterns(self, tmp_path):
        p = str(tmp_path / "patterns.h5oina")
        write_fake_h5oina(
            p, techniques=("EBSD",), x_cells=4, y_cells=4, patterns=(8, 8)
        )
        s = inspect_h5oina(p)
        assert s.has_patterns
        assert s.looks_loadable

    def test_header_values_extracted(self, tmp_path):
        p = str(tmp_path / "hdr.h5oina")
        write_fake_h5oina(p, techniques=("EBSD",), x_cells=16, y_cells=12)
        s = inspect_h5oina(p)
        x_keys = [k for k in s.header_values if "X Cells" in k]
        y_keys = [k for k in s.header_values if "Y Cells" in k]
        assert x_keys
        assert y_keys

    def test_ebsd_and_eds_techniques_in_slices(self, tmp_path):
        p = str(tmp_path / "both.h5oina")
        write_fake_h5oina(p, techniques=("EBSD", "EDS"))
        s = inspect_h5oina(p)
        assert "EBSD" in s.slices.get("1", [])
        assert "EDS" in s.slices.get("1", [])

    def test_summary_report_is_string_containing_path(self, tmp_path):
        p = str(tmp_path / "rep.h5oina")
        write_fake_h5oina(p)
        s = inspect_h5oina(p)
        report = s.report()
        assert isinstance(report, str)
        assert str(p) in report

    def test_size_bytes_reported(self, tmp_path):
        p = str(tmp_path / "sized.h5oina")
        write_fake_h5oina(p)
        s = inspect_h5oina(p)
        assert s.size_bytes > 0
        assert s.size_bytes == os.path.getsize(p)


class TestCompareH5OINA:
    def test_same_file_has_no_diffs(self, tmp_path):
        p = str(tmp_path / "a.h5oina")
        write_fake_h5oina(p)
        diffs = compare_h5oina(p, p)
        assert diffs == []

    def test_different_techniques_reported(self, tmp_path):
        a = str(tmp_path / "a.h5oina")
        b = str(tmp_path / "b.h5oina")
        write_fake_h5oina(a, techniques=("EBSD",))
        write_fake_h5oina(b, techniques=("EBSD", "EDS"))
        diffs = compare_h5oina(a, b)
        # Expect diffs because a lacks EDS datasets present in b.
        assert diffs


class TestFindEbspFiles:
    def test_finds_ebsp_under_folder(self, tmp_path):
        (tmp_path / "data").mkdir()
        fake_ebsp = tmp_path / "data" / "abc.ebsp"
        fake_ebsp.write_bytes(b"\x00" * 64)
        results = find_ebsp_files(str(tmp_path))
        assert len(results) == 1
        assert results[0][0] == str(fake_ebsp)

    def test_no_ebsp_returns_empty(self, tmp_path):
        results = find_ebsp_files(str(tmp_path))
        assert results == []
