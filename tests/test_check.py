"""Tests for `pytribeam.check`: fit a run's h5 log against the geometry.

The tests write small h5 files with the same dataset layout that
`log.autofocus` and `log.alignment` write, then check the fitted slopes against
analytic values. They do not import AutoScript, so they run in the detached tier.
"""

import math

import h5py
import numpy as np
import pytest

import pytribeam.check as check

T_UM = 0.05  # slice thickness
PIXEL_UM = 0.5  # pixel size


def _autofocus_file(path, *, k, step="02_sem", slices=range(1, 21)):
    dtype = np.dtype([("Slice", "<u4"), ("WD", "<f8"), ("Beam Advance", "<f8")])
    rows = [
        (n, 4.0 + k * (n - 1) * T_UM * 1e-3, (n - 1) * T_UM) for n in slices
    ]  # WD in mm, advance in um
    with h5py.File(path, "w") as file:
        file.create_dataset(f"{step}/Autofocus", data=np.array(rows, dtype=dtype))
    return path


def _alignment_file(path, *, slope, step="02_sem", slices=range(1, 21), x_slope=0.0):
    dtype = np.dtype([("Slice", "<u4"), ("Residual X", "<f8"), ("Residual Y", "<f8")])
    rows = [
        (
            n,
            x_slope * (n - 1) * T_UM / PIXEL_UM,
            slope * (n - 1) * T_UM / PIXEL_UM,
        )
        for n in slices
    ]  # residuals in px
    with h5py.File(path, "w") as file:
        file.create_dataset(f"{step}/Alignment", data=np.array(rows, dtype=dtype))
    return path


def test_dataset_names_match_the_log_writer():
    # The two names are copied into check.py because constants.py needs
    # AutoScript. This detached test pins the literal values. The simulated
    # test `test_check_module_dataset_names_match_constants` in test_log.py
    # compares them with Constants.
    assert check.AUTOFOCUS_DATASET_NAME == "Autofocus"
    assert check.ALIGNMENT_DATASET_NAME == "Alignment"


def test_autofocus_slope_recovers_k_and_matches_the_geometry(tmp_path):
    # Y- cut, zero pre-tilt, T = 52 deg: alpha = 38 deg. One point of the
    # material moves cos 38 = sin 52 = 0.788011 along the beam per unit advance.
    k = math.sin(math.radians(52.0))
    path = _autofocus_file(tmp_path / "log.h5", k=k)
    got = check.autofocus_slope_check(
        log_filepath=path,
        step_number=2,
        step_name="sem",
        sectioning_axis="Y-",
        pre_tilt_deg=0.0,
        stage_tilt_deg=52.0,
        rotation_side_sign=1,
    )
    assert got.expected == pytest.approx(0.7880108, abs=1e-6)
    assert got.slope == pytest.approx(k, abs=1e-9)
    assert got.points == 20
    assert got.max_abs_residual == pytest.approx(0.0, abs=1e-9)


def test_autofocus_slope_reports_a_mismatch_with_the_geometry(tmp_path):
    # Logged slope 0.5 against a predicted 0.788: the ratio shows the gap.
    path = _autofocus_file(tmp_path / "log.h5", k=0.5)
    got = check.autofocus_slope_check(
        log_filepath=path,
        step_number=2,
        step_name="sem",
        sectioning_axis="Y-",
        pre_tilt_deg=0.0,
        stage_tilt_deg=52.0,
        rotation_side_sign=1,
    )
    assert got.slope == pytest.approx(0.5, abs=1e-9)
    assert abs(got.slope) / got.expected == pytest.approx(0.6345, abs=1e-3)


def _align(path, **overrides):
    values = dict(
        log_filepath=path,
        step_number=2,
        step_name="sem",
        slice_thickness_um=T_UM,
        pixel_size_um=PIXEL_UM,
        sectioning_axis="Y-",
        pre_tilt_deg=0.0,
        stage_tilt_deg=20.0,
        rotation_side_sign=1,
    )
    values.update(overrides)
    return check.alignment_slope_check(**values)


def test_alignment_slope_recovers_the_image_plane_factor(tmp_path):
    # Y- cut, zero pre-tilt, T = 20 deg: |cos 20| = 0.93969 per um of advance.
    cos20 = math.cos(math.radians(20.0))
    path = _alignment_file(tmp_path / "log.h5", slope=cos20)
    got = _align(path)
    assert got.expected == pytest.approx(0.9396926, abs=1e-6)
    assert got.slope == pytest.approx(cos20, abs=1e-9)


def test_alignment_slope_keeps_the_sign_of_the_image_direction(tmp_path):
    path = _alignment_file(tmp_path / "log.h5", slope=-0.94)
    got = _align(path)
    assert got.slope == pytest.approx(-0.94, abs=1e-9)
    assert got.expected > 0  # the prediction is a magnitude


def test_alignment_x_axis_reads_the_x_column(tmp_path):
    path = _alignment_file(tmp_path / "log.h5", slope=0.94, x_slope=0.01)
    assert _align(path, axis="x").slope == pytest.approx(0.01, abs=1e-9)
    assert _align(path, axis="y").slope == pytest.approx(0.94, abs=1e-9)


def test_alignment_advance_uses_slice_minus_one(tmp_path):
    # Slice 1 has zero advance. A constant shift of x changes only the intercept,
    # so the intercept is what guards the (slice - 1) rule. Residuals here are
    # 0.3 um + 0.9 * advance, so the fit at zero advance must read 0.3 um.
    dtype = np.dtype([("Slice", "<u4"), ("Residual X", "<f8"), ("Residual Y", "<f8")])
    rows = [(n, 0.0, (0.3 + 0.9 * (n - 1) * T_UM) / PIXEL_UM) for n in range(1, 21)]
    path = tmp_path / "log.h5"
    with h5py.File(path, "w") as file:
        file.create_dataset("02_sem/Alignment", data=np.array(rows, dtype=dtype))
    got = _align(path)
    assert got.slope == pytest.approx(0.9, abs=1e-9)
    assert got.intercept == pytest.approx(0.3, abs=1e-9)


def test_missing_dataset_names_the_location(tmp_path):
    path = _autofocus_file(tmp_path / "log.h5", k=0.5, step="03_other")
    with pytest.raises(ValueError, match="02_sem/Autofocus"):
        check.autofocus_slope_check(
            log_filepath=path,
            step_number=2,
            step_name="sem",
            sectioning_axis="Y-",
            pre_tilt_deg=0.0,
            stage_tilt_deg=52.0,
            rotation_side_sign=1,
        )


def test_alignment_rejects_a_bad_axis(tmp_path):
    path = _alignment_file(tmp_path / "log.h5", slope=0.9)
    with pytest.raises(ValueError, match="axis"):
        _align(path, axis="z")


def test_main_prints_the_autofocus_report(tmp_path, capsys):
    k = math.sin(math.radians(52.0))
    path = _autofocus_file(tmp_path / "log.h5", k=k)
    check.main(
        [
            "autofocus", str(path), "--step", "2", "--name", "sem",
            "--axis-cut", "Y-", "--pre-tilt-deg", "0", "--tilt-deg", "52",
            "--side", "fsl_mill",
        ]
    )  # fmt: skip
    out = capsys.readouterr().out
    assert "measured slope : +0.7880" in out
    assert "predicted      : 0.7880" in out
    assert "|measured| / predicted = 1.000" in out


def test_main_alignment_needs_its_extra_flags(tmp_path):
    path = _alignment_file(tmp_path / "log.h5", slope=0.9)
    with pytest.raises(SystemExit, match="--thickness-um"):
        check.main(
            [
                "alignment", str(path), "--step", "2", "--name", "sem",
                "--axis-cut", "Y-", "--pre-tilt-deg", "0", "--tilt-deg", "20",
                "--side", "fsl_mill",
            ]
        )  # fmt: skip


def test_main_alignment_prints_the_sign_note(tmp_path, capsys):
    path = _alignment_file(tmp_path / "log.h5", slope=-0.94)
    check.main(
        [
            "alignment", str(path), "--step", "2", "--name", "sem",
            "--axis-cut", "Y-", "--pre-tilt-deg", "0", "--tilt-deg", "20",
            "--side", "fsl_mill", "--thickness-um", "0.05", "--hfw-mm", "0.2", "--width-px", "400",
        ]
    )  # fmt: skip
    out = capsys.readouterr().out
    assert "measured slope : -0.9400" in out
    assert "image direction" in out
