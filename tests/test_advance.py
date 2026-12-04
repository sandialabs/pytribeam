"""Tests for pytribeam.advance: the stage/beam split of the slice advance.

Expected values are analytic. Lengths are in microns. Float comparisons use an
absolute tolerance of 1e-12 um, far below any stage or beam resolution.
"""

from __future__ import annotations

import math

import pytest

import pytribeam.advance as adv
from pytribeam.advance import PatternAdvance, PatternAxis, StageUpdateMode

pytestmark = pytest.mark.detached

TOL_UM = 1e-12


def _split(n, t, mode, interval_um=None):
    return adv.split(
        slice_number=n, slice_thickness_um=t, mode=mode, interval_um=interval_um
    )


# --- split: every_slice -----------------------------------------------------


@pytest.mark.parametrize("n, t, total", [(1, 2.0, 0.0), (2, 2.0, 2.0), (7, 2.0, 12.0)])
def test_every_slice_stage_takes_full_advance(n, t, total):
    s = _split(n, t, StageUpdateMode.EVERY_SLICE)
    assert s.total_um == pytest.approx(total, abs=TOL_UM)
    assert s.stage_um == pytest.approx(total, abs=TOL_UM)
    assert s.beam_um == 0.0
    assert (s.stage_slices, s.beam_slices) == (n - 1, 0)


def test_every_slice_matches_stage_target_position_increment():
    """stage.target_position uses slice_thickness * (slice_number - 1).

    The +Z laser math is verified on hardware, so the stage part must equal
    that product exactly, not just approximately.
    """
    for t in (0.05, 1.0, 2.0, 2.5, 10.0, 30.0):
        for n in range(1, 401):
            s = _split(n, t, StageUpdateMode.EVERY_SLICE)
            assert s.stage_um == t * (n - 1)


# --- split: never -----------------------------------------------------------


@pytest.mark.parametrize(
    "n, t, total", [(1, 0.05, 0.0), (2, 0.05, 0.05), (7, 0.05, 0.30)]
)
def test_never_beam_takes_full_advance(n, t, total):
    s = _split(n, t, StageUpdateMode.NEVER)
    assert s.stage_um == 0.0
    assert s.beam_um == pytest.approx(total, abs=TOL_UM)
    assert (s.stage_slices, s.beam_slices) == (0, n - 1)


# --- split: interval --------------------------------------------------------

# t = 2 um, interval = 10 um, so k = 5. The stage updates before slices
# 6, 11, 16, ...; the beam carries the remainder in between.
INTERVAL_TABLE = [
    # n, total, stage, beam
    (1, 0.0, 0.0, 0.0),
    (2, 2.0, 0.0, 2.0),
    (5, 8.0, 0.0, 8.0),
    (6, 10.0, 10.0, 0.0),
    (7, 12.0, 10.0, 2.0),
    (10, 18.0, 10.0, 8.0),
    (11, 20.0, 20.0, 0.0),
    (12, 22.0, 20.0, 2.0),
]


@pytest.mark.parametrize("n, total, stage, beam", INTERVAL_TABLE)
def test_interval_split_table(n, total, stage, beam):
    s = _split(n, 2.0, StageUpdateMode.INTERVAL, interval_um=10.0)
    assert s.total_um == pytest.approx(total, abs=TOL_UM)
    assert s.stage_um == pytest.approx(stage, abs=TOL_UM)
    assert s.beam_um == pytest.approx(beam, abs=TOL_UM)


def test_interval_parts_sum_to_total():
    for n in range(1, 301):
        s = _split(n, 0.05, StageUpdateMode.INTERVAL, interval_um=10.0)
        assert s.stage_slices + s.beam_slices == n - 1
        assert s.stage_um + s.beam_um == pytest.approx(s.total_um, abs=TOL_UM)
        assert 0 <= s.beam_slices < 200


def test_interval_of_one_slice_equals_every_slice():
    for n in range(1, 101):
        a = _split(n, 2.0, StageUpdateMode.INTERVAL, interval_um=2.0)
        b = _split(n, 2.0, StageUpdateMode.EVERY_SLICE)
        assert a == b


def test_interval_longer_than_run_equals_never():
    for n in range(1, 101):
        a = _split(n, 0.05, StageUpdateMode.INTERVAL, interval_um=0.05 * 1000)
        b = _split(n, 0.05, StageUpdateMode.NEVER)
        assert a == b


# --- interval_slices ----------------------------------------------------------


@pytest.mark.parametrize(
    "t, interval, k",
    [(2.0, 2.0, 1), (2.0, 10.0, 5), (0.05, 10.0, 200), (0.1, 0.3, 3), (0.02, 1.0, 50)],
)
def test_interval_slices_whole_multiple(t, interval, k):
    # 0.1 -> 0.3 has ratio 2.9999999999999996 in binary floating point; the
    # tolerance must still accept it.
    assert adv.interval_slices(slice_thickness_um=t, interval_um=interval) == k


@pytest.mark.parametrize("t, interval", [(2.0, 3.0), (2.0, 1.0), (0.05, 10.01)])
def test_interval_slices_rejects_non_multiple(t, interval):
    with pytest.raises(ValueError, match="whole multiple"):
        adv.interval_slices(slice_thickness_um=t, interval_um=interval)


@pytest.mark.parametrize("interval", [0.0, -2.0, None, True, "10"])
def test_interval_slices_rejects_bad_values(interval):
    with pytest.raises(ValueError):
        adv.interval_slices(slice_thickness_um=2.0, interval_um=interval)


# --- split: argument validation ---------------------------------------------


def test_interval_mode_requires_interval():
    with pytest.raises(ValueError, match="required"):
        _split(3, 2.0, StageUpdateMode.INTERVAL)


@pytest.mark.parametrize("mode", [StageUpdateMode.EVERY_SLICE, StageUpdateMode.NEVER])
def test_other_modes_reject_interval(mode):
    with pytest.raises(ValueError, match="must be null"):
        _split(3, 2.0, mode, interval_um=10.0)


@pytest.mark.parametrize("n", [0, -1, 1.0, True, None])
def test_split_rejects_bad_slice_number(n):
    with pytest.raises(ValueError, match="slice_number"):
        _split(n, 2.0, StageUpdateMode.NEVER)


@pytest.mark.parametrize("t", [0.0, -1.0, None, True])
def test_split_rejects_bad_thickness(t):
    with pytest.raises(ValueError, match="slice_thickness_um"):
        _split(2, t, StageUpdateMode.NEVER)


def test_split_rejects_mode_string():
    with pytest.raises(TypeError):
        _split(2, 2.0, "never")


def test_split_is_keyword_only():
    with pytest.raises(TypeError):
        adv.split(2, 2.0, StageUpdateMode.NEVER)


# --- stage_slice_number -------------------------------------------------------


def _ssn(n, t, mode, interval_um=None):
    return adv.stage_slice_number(
        slice_number=n, slice_thickness_um=t, mode=mode, interval_um=interval_um
    )


def test_stage_slice_number_every_slice_is_identity():
    # stage.target_position(slice m) moves (m - 1) * t, so every_slice must pass
    # the slice number through unchanged to keep the verified +Z math.
    for n in range(1, 401):
        assert _ssn(n, 2.0, StageUpdateMode.EVERY_SLICE) == n


def test_stage_slice_number_never_is_one():
    for n in range(1, 401):
        assert _ssn(n, 0.05, StageUpdateMode.NEVER) == 1


@pytest.mark.parametrize(
    "n, m", [(1, 1), (2, 1), (5, 1), (6, 6), (7, 6), (10, 6), (11, 11), (12, 11)]
)
def test_stage_slice_number_interval(n, m):
    # t = 2 um, interval = 10 um (k = 5); matches INTERVAL_TABLE stage column.
    assert _ssn(n, 2.0, StageUpdateMode.INTERVAL, 10.0) == m
    assert (m - 1) * 2.0 == pytest.approx(
        _split(n, 2.0, StageUpdateMode.INTERVAL, 10.0).stage_um, abs=TOL_UM
    )


def test_stage_slice_number_is_keyword_only():
    with pytest.raises(TypeError):
        adv.stage_slice_number(2, 2.0, StageUpdateMode.NEVER)


# --- pattern_offset_um ------------------------------------------------------


def _offset(n, t, mode, advance, interval_um=None):
    return adv.pattern_offset_um(
        advance_split=_split(n, t, mode, interval_um),
        slice_thickness_um=t,
        pattern_advance=advance,
    )


def test_pattern_offset_never_y_plus():
    # Slice 3 at t = 0.05 um: B = 2 * 0.05 = 0.10 um along +y.
    o = _offset(3, 0.05, StageUpdateMode.NEVER, PatternAdvance(PatternAxis.Y, 1))
    assert o.dx_um == 0.0
    assert o.dy_um == pytest.approx(0.10, abs=TOL_UM)


def test_pattern_offset_slice_one_is_configured_center():
    o = _offset(1, 0.05, StageUpdateMode.NEVER, PatternAdvance(PatternAxis.Y, 1))
    assert o == (0.0, 0.0)


def test_pattern_offset_add_sums_each_axis():
    got = adv.pattern_offset_add(
        nominal=adv.PatternOffset(dx_um=0.0, dy_um=0.10),
        residual=adv.PatternOffset(dx_um=-0.03, dy_um=0.02),
    )
    assert got.dx_um == pytest.approx(-0.03, abs=TOL_UM)
    assert got.dy_um == pytest.approx(0.12, abs=TOL_UM)


def test_pattern_offset_add_is_keyword_only():
    zero = adv.PatternOffset(0.0, 0.0)
    with pytest.raises(TypeError):
        adv.pattern_offset_add(zero, zero)


@pytest.mark.parametrize("mode", [StageUpdateMode.NEVER, StageUpdateMode.INTERVAL])
def test_mode_warning_names_the_laser_step_and_mode(mode):
    text = adv.mode_warning_compose(mode=mode, step_name="cut", step_type="laser")
    assert "'cut'" in text
    assert f"'{mode.value}'" in text
    assert "not proven" in text


@pytest.mark.parametrize("step_type", ["image", "fib", "ebsd", "eds", "custom"])
def test_mode_warning_is_silent_for_other_step_types(step_type):
    got = adv.mode_warning_compose(
        mode=StageUpdateMode.NEVER, step_name="s", step_type=step_type
    )
    assert got is None


def test_mode_warning_is_silent_when_the_stage_follows():
    got = adv.mode_warning_compose(
        mode=StageUpdateMode.EVERY_SLICE, step_name="cut", step_type="laser"
    )
    assert got is None


def test_pattern_offset_x_minus():
    o = _offset(3, 0.05, StageUpdateMode.NEVER, PatternAdvance(PatternAxis.X, -1))
    assert o.dx_um == pytest.approx(-0.10, abs=TOL_UM)
    assert o.dy_um == 0.0


def test_pattern_offset_every_slice_is_zero():
    # The stage takes the whole advance, so the pattern stays at its center.
    o = _offset(10, 2.0, StageUpdateMode.EVERY_SLICE, PatternAdvance(PatternAxis.Y, 1))
    assert o == (0.0, 0.0)


def test_pattern_offset_interval_uses_beam_remainder():
    # t = 2, interval 10 (k = 5), slice 7: beam part = 2 um.
    o = _offset(
        7,
        2.0,
        StageUpdateMode.INTERVAL,
        PatternAdvance(PatternAxis.Y, 1),
        interval_um=10.0,
    )
    assert o.dy_um == pytest.approx(2.0, abs=TOL_UM)


def _mwe_nominal_advance_um(slice_number, t, axis, sign):
    """Copy of workflow_fib_ss.nominal_fib_pattern_advance_um (pre-refactor)."""
    advance_count = slice_number - 1
    advance_um = sign * advance_count * t
    if axis == "x":
        return advance_um, 0.0
    return 0.0, advance_um


def test_pattern_offset_reproduces_minimum_working_example():
    for axis in (PatternAxis.X, PatternAxis.Y):
        for sign in (1, -1):
            for n in range(1, 51):
                got = _offset(
                    n,
                    0.05,
                    StageUpdateMode.NEVER,
                    PatternAdvance(axis, sign),
                )
                want = _mwe_nominal_advance_um(n, 0.05, axis.value, sign)
                assert math.isclose(got.dx_um, want[0], abs_tol=TOL_UM)
                assert math.isclose(got.dy_um, want[1], abs_tol=TOL_UM)


@pytest.mark.parametrize("sign", [0, 2, True, 1.0])
def test_pattern_offset_rejects_bad_sign(sign):
    with pytest.raises(ValueError, match="sign"):
        _offset(2, 2.0, StageUpdateMode.NEVER, PatternAdvance(PatternAxis.Y, sign))


def test_pattern_offset_rejects_axis_string():
    with pytest.raises(TypeError):
        _offset(2, 2.0, StageUpdateMode.NEVER, PatternAdvance("y", 1))


# --- wd_change_per_advance ----------------------------------------------------

# The face direction is a = (0, -sin(alpha), cos(alpha)) for Z, with
# alpha = s * pre_tilt + T, and a = (0, +-cos T, +-sin T) for Y+ and Y- at zero
# pre-tilt. The beam is b = (0, 0, -1), so k = |a_Z|.
Z = adv.SectioningAxis.Z
Y_NEG = adv.SectioningAxis.Y_NEG
Y_POS = adv.SectioningAxis.Y_POS

WD_TABLE = [
    # axis, pre_tilt, T, side, k
    (Z, 36.0, 16.0, 1, math.cos(math.radians(52.0))),  # FIB normal-incidence position
    (Z, 36.0, 0.0, 1, math.cos(math.radians(36.0))),
    (Z, 36.0, 54.0, 1, 0.0),  # alpha = 90: top surface edge-on, face along the beam
    (Z, 36.0, -36.0, 1, 1.0),  # alpha = 0: top surface faces the beam
    (Z, 0.0, 52.0, 1, math.cos(math.radians(52.0))),
    (Z, 0.0, 52.0, -1, math.cos(math.radians(52.0))),  # zero pre-tilt: side is moot
    (Z, 36.0, -60.0, 1, math.cos(math.radians(24.0))),
    (Y_NEG, 0.0, 20.0, 1, math.sin(math.radians(20.0))),  # EBSD, 70 deg from the beam
    (Y_POS, 0.0, 20.0, 1, math.sin(math.radians(20.0))),  # sign of the axis drops out
    (Y_NEG, 0.0, 52.0, -1, math.sin(math.radians(52.0))),  # side is ignored for Y
    (Y_NEG, 0.0, 0.0, 1, 0.0),  # face advances along the image plane: edge-on
    (Y_NEG, 0.0, 90.0, 1, 1.0),  # stage Y points along the beam
]


@pytest.mark.parametrize("axis, pre_tilt, tilt, side, k", WD_TABLE)
def test_wd_change_per_advance_table(axis, pre_tilt, tilt, side, k):
    got = adv.wd_change_per_advance(
        sectioning_axis=axis,
        pre_tilt_deg=pre_tilt,
        stage_tilt_deg=tilt,
        rotation_side_sign=side,
    )
    assert got == pytest.approx(k, abs=1e-12)


def _k(axis, p, t, s=1):
    return adv.wd_change_per_advance(
        sectioning_axis=axis, pre_tilt_deg=p, stage_tilt_deg=t, rotation_side_sign=s
    )


def test_wd_change_per_advance_numbers():
    # Rounded values quoted in the guide and the design page.
    assert round(_k(Z, 36.0, 16.0), 3) == 0.616  # cos 52
    assert round(_k(Z, 36.0, 0.0), 3) == 0.809  # cos 36
    # EBSD at 70 deg: Y- cut at T = 20 gives sin 20, a Z cut at alpha = 20 gives cos 20.
    assert round(_k(Y_NEG, 0.0, 20.0), 3) == 0.342
    assert round(_k(Z, 0.0, 20.0), 3) == 0.940


def test_z_and_y_swap_sine_and_cosine_at_the_same_angle():
    # The two faces are perpendicular. At alpha = T = 20 deg their factors are
    # cos 20 = 0.940 (Z, top-surface normal) and sin 20 = 0.342 (Y, along stage Y).
    z = _k(Z, 0.0, 20.0)
    y = _k(Y_NEG, 0.0, 20.0)
    assert z == pytest.approx(math.cos(math.radians(20.0)), abs=1e-12)
    assert y == pytest.approx(math.sin(math.radians(20.0)), abs=1e-12)
    assert z**2 + y**2 == pytest.approx(1.0, abs=1e-12)


def test_wd_change_per_advance_never_negative():
    for axis in (Z, Y_NEG):
        for p in range(-60, 61, 5):
            if axis is not Z and p != 0:
                continue
            for t in range(-60, 61, 5):
                for s in (1, -1):
                    got = _k(axis, float(p), float(t), s)
                    assert 0.0 <= got <= 1.0


def test_wd_change_per_advance_rotation_side_flips_pre_tilt():
    # fib_mill (-1) at pre-tilt p equals fsl_mill (+1) at pre-tilt -p (axis Z).
    a = _k(Z, 36.0, 10.0, -1)
    b = _k(Z, -36.0, 10.0, 1)
    assert a == pytest.approx(b, abs=1e-12)
    assert a == pytest.approx(math.cos(math.radians(26.0)), abs=1e-12)


@pytest.mark.parametrize("side", [0, 2, True, 1.0, "fsl_mill"])
def test_wd_change_per_advance_rejects_bad_side_for_z(side):
    with pytest.raises(ValueError, match="rotation_side_sign"):
        _k(Z, 36.0, 16.0, side)


def test_wd_change_per_advance_y_ignores_a_bad_side():
    assert _k(Y_NEG, 0.0, 20.0, "anything") == pytest.approx(
        math.sin(math.radians(20.0)), abs=1e-12
    )


@pytest.mark.parametrize("value", [None, "36", True])
def test_wd_change_per_advance_rejects_bad_angle(value):
    with pytest.raises(ValueError, match="must be a number"):
        adv.wd_change_per_advance(
            sectioning_axis=Z,
            pre_tilt_deg=value,
            stage_tilt_deg=16.0,
            rotation_side_sign=1,
        )


@pytest.mark.parametrize("axis", [Y_NEG, Y_POS])
def test_wd_change_per_advance_y_axis_needs_zero_pre_tilt(axis):
    with pytest.raises(ValueError, match="needs pre_tilt_deg 0.0"):
        _k(axis, 36.0, 16.0)


def test_wd_change_per_advance_rejects_a_string_axis():
    with pytest.raises(TypeError, match="SectioningAxis"):
        adv.wd_change_per_advance(
            sectioning_axis="Z", pre_tilt_deg=0.0, stage_tilt_deg=0.0
        )


# --- cut_axis_check -------------------------------------------------------------


def _check(axis_value, pre_tilt=0.0):
    return adv.cut_axis_check(axis_value=axis_value, pre_tilt_deg=pre_tilt)


@pytest.mark.parametrize("pre_tilt", [0.0, 36.0, -6.0])
def test_cut_axis_check_z_accepts_any_pre_tilt(pre_tilt):
    assert _check("Z", pre_tilt) is adv.SectioningAxis.Z


@pytest.mark.parametrize("value, axis", [("Y-", Y_NEG), ("Y+", Y_POS)])
def test_cut_axis_check_y_accepts_zero_pre_tilt(value, axis):
    assert _check(value) is axis


@pytest.mark.parametrize("value", ["Y-", "Y+"])
@pytest.mark.parametrize("pre_tilt", [36.0, -6.0, 0.5])
def test_cut_axis_check_y_rejects_pre_tilt(value, pre_tilt):
    with pytest.raises(ValueError, match="needs pre_tilt_deg 0.0"):
        _check(value, pre_tilt=pre_tilt)


def test_cut_axis_check_takes_no_stage_update_mode():
    # Y cuts run with every stage_update_mode (user, 2026-12-04), so the check
    # must not read one.
    with pytest.raises(TypeError):
        adv.cut_axis_check(
            axis_value="Y-", pre_tilt_deg=0.0, mode=StageUpdateMode.EVERY_SLICE
        )


def test_mode_support_check_rejects_interval_at_validation():
    with pytest.raises(ValueError, match="'interval' is not supported yet"):
        adv.mode_support_check(mode=StageUpdateMode.INTERVAL)


@pytest.mark.parametrize("mode", [StageUpdateMode.EVERY_SLICE, StageUpdateMode.NEVER])
def test_mode_support_check_accepts_the_built_modes(mode):
    assert adv.mode_support_check(mode=mode) is None


# --- y_move_um ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "axis, side_sign, expected_um",
    [
        # Y-: fsl_mill subtracts, fib_mill adds (minimum working example).
        (Y_NEG, 1, -20.0),
        (Y_NEG, -1, 20.0),
        # Y+ is the mirror image.
        (Y_POS, 1, 20.0),
        (Y_POS, -1, -20.0),
    ],
)
def test_y_move_um_signs(axis, side_sign, expected_um):
    got = adv.y_move_um(
        sectioning_axis=axis, rotation_side_sign=side_sign, stage_um=20.0
    )
    assert got == pytest.approx(expected_um, abs=1e-12)


def test_y_move_um_is_zero_for_a_zero_stage_part():
    assert (
        adv.y_move_um(sectioning_axis=Y_NEG, rotation_side_sign=1, stage_um=0.0) == 0.0
    )


def test_y_move_um_rejects_the_z_axis():
    with pytest.raises(ValueError, match="needs a Y cut"):
        adv.y_move_um(sectioning_axis=Z, rotation_side_sign=1, stage_um=1.0)


@pytest.mark.parametrize("side_sign", [0, 2, None])
def test_y_move_um_rejects_a_bad_side_sign(side_sign):
    with pytest.raises(ValueError, match="rotation_side_sign"):
        adv.y_move_um(sectioning_axis=Y_NEG, rotation_side_sign=side_sign, stage_um=1.0)


@pytest.mark.parametrize("value", ["X+", "X-"])
def test_cut_axis_check_x_is_not_implemented(value):
    with pytest.raises(ValueError, match="not implemented"):
        _check(value)


@pytest.mark.parametrize("value", ["FIB_SS", "z", "", None])
def test_cut_axis_check_rejects_unknown_values(value):
    with pytest.raises(ValueError, match="Unsupported sectioning_axis"):
        _check(value)


# --- stage_update_parse (general section, config 1.3) -----------------------


def _stage(mode_value, interval_um=None, t=2.0):
    return adv.stage_update_parse(
        mode_value=mode_value, interval_um=interval_um, slice_thickness_um=t
    )


def test_stage_update_missing_mode_is_every_slice():
    assert _stage(None) == (StageUpdateMode.EVERY_SLICE, None)


@pytest.mark.parametrize("value", ["every_slice", "never"])
def test_stage_update_modes_without_interval(value):
    assert _stage(value) == (StageUpdateMode(value), None)


def test_stage_update_interval():
    assert _stage("interval", 10) == (StageUpdateMode.INTERVAL, 10.0)


@pytest.mark.parametrize(
    "mode_value, interval, match",
    [
        ("FIB_SS", None, "Unsupported stage_update_mode"),
        ("Never", None, "Unsupported stage_update_mode"),
        ("interval", None, "required"),
        ("interval", 3.0, "whole multiple"),
        ("never", 10.0, "must be null"),
        ("every_slice", 2.0, "must be null"),
    ],
)
def test_stage_update_errors(mode_value, interval, match):
    with pytest.raises(ValueError, match=match):
        _stage(mode_value, interval)


# --- scan_box_shift_um -----------------------------------------------------------


def _scan(**overrides):
    values = dict(
        beam_advance_um=50.0,
        sectioning_axis=Y_NEG,
        pre_tilt_deg=0.0,
        stage_tilt_deg=20.0,
        rotation_side_sign=1,
    )
    values.update(overrides)
    return adv.scan_box_shift_um(**values)


def test_scan_box_shift_y_cut_at_t20_is_the_image_plane_number():
    # Y- cut at T = 20 deg: a = (0, -cos 20, -sin 20). The image shows the part
    # perpendicular to the beam: B cos 20 = 50 * 0.9396926208 = 46.98 um.
    assert _scan() == pytest.approx(50.0 * 0.9396926208, abs=1e-6)


def test_scan_box_shift_z_cut_swaps_sine_and_cosine():
    # Z cut with alpha = 20 deg: a = (0, -sin 20, cos 20). B sin 20 = 17.10 um.
    got = _scan(sectioning_axis=Z, pre_tilt_deg=0.0, stage_tilt_deg=20.0)
    assert got == pytest.approx(50.0 * 0.3420201433, abs=1e-6)


def test_scan_box_shift_z_cut_uses_the_pre_tilt_and_side():
    # alpha = s * phi + T = -36 + 56 = 20 deg for fib_mill, the same as above.
    got = _scan(
        sectioning_axis=Z, pre_tilt_deg=36.0, stage_tilt_deg=56.0, rotation_side_sign=-1
    )
    assert got == pytest.approx(50.0 * 0.3420201433, abs=1e-6)


def test_scan_box_shift_is_zero_at_zero_advance():
    assert _scan(beam_advance_um=0.0) == 0.0


def test_scan_box_shift_is_linear_in_the_advance():
    assert _scan(beam_advance_um=50.0) == pytest.approx(
        50 * _scan(beam_advance_um=1.0), rel=1e-12
    )


def test_scan_box_shift_45_degrees_numbers():
    # T = 45 deg, Y- cut: B cos 45 = 35.3553 um.
    assert _scan(stage_tilt_deg=45.0) == pytest.approx(50.0 * math.sqrt(0.5), abs=1e-9)


def test_scan_box_shift_y_cut_at_zero_tilt_shows_the_whole_advance():
    # T = 0: stage Y lies in the image plane, so the edge moves the full 50 um.
    assert _scan(stage_tilt_deg=0.0) == pytest.approx(50.0, abs=1e-9)


def test_scan_box_shift_y_cut_along_the_beam_has_no_image_shift():
    # T = 90 deg: stage Y points along the beam, so the face recedes along it.
    assert _scan(stage_tilt_deg=90.0) == pytest.approx(0.0, abs=1e-9)


def test_scan_box_shift_y_axis_sign_drops_out():
    assert _scan(sectioning_axis=Y_POS) == pytest.approx(_scan(sectioning_axis=Y_NEG))


@pytest.mark.parametrize("advance_um", [-0.1, "5", True, None])
def test_scan_box_shift_rejects_a_bad_advance(advance_um):
    with pytest.raises(ValueError, match="beam_advance_um"):
        _scan(beam_advance_um=advance_um)


def test_scan_box_shift_is_keyword_only():
    with pytest.raises(TypeError):
        adv.scan_box_shift_um(50.0, Y_NEG, 0.0, 20.0, 1)


# --- line_fit ---------------------------------------------------------------------


def test_line_fit_recovers_an_exact_line():
    x = [0.0, 1.0, 2.0, 3.0]
    got = adv.line_fit(x=x, y=[2.0 * xi + 5.0 for xi in x])
    assert got.slope == pytest.approx(2.0, abs=1e-12)
    assert got.intercept == pytest.approx(5.0, abs=1e-12)
    assert got.max_abs_residual == pytest.approx(0.0, abs=1e-12)


def test_line_fit_least_squares_on_noisy_points():
    # Points (0,0), (1,1), (2,1), (3,3): mean x 1.5, mean y 1.25,
    # Sxy = 4.5, Sxx = 5, so slope 0.9 and intercept 1.25 - 0.9 * 1.5 = -0.1.
    got = adv.line_fit(x=[0, 1, 2, 3], y=[0, 1, 1, 3])
    assert got.slope == pytest.approx(0.9, abs=1e-12)
    assert got.intercept == pytest.approx(-0.1, abs=1e-12)
    # Residuals are 0.1, 0.2, -0.7, 0.4. The worst miss is at x = 2:
    # 1 - (0.9 * 2 - 0.1) = -0.7.
    assert got.max_abs_residual == pytest.approx(0.7, abs=1e-12)


def test_line_fit_negative_slope():
    got = adv.line_fit(x=[0.0, 10.0], y=[1.0, -4.0])
    assert got.slope == pytest.approx(-0.5, abs=1e-12)


@pytest.mark.parametrize(
    "x, y, match",
    [
        ([1.0], [1.0], "at least 2"),
        ([1.0, 1.0], [1.0, 2.0], "distinct"),
        ([1.0, 2.0], [1.0], "points"),
    ],
)
def test_line_fit_rejects_bad_input(x, y, match):
    with pytest.raises(ValueError, match=match):
        adv.line_fit(x=x, y=y)


# --- pattern_advance_parse (FIB mill.pattern.advance, config 1.3) ------------


def _pa(settings, mode, box=True):
    return adv.pattern_advance_parse(
        settings=settings, mode=mode, pattern_is_box=box, step_name="fib_slice"
    )


@pytest.mark.parametrize("settings", [None, {}, {"axis": None, "sign": None}])
def test_pattern_advance_missing_every_slice_defaults(settings):
    assert _pa(settings, StageUpdateMode.EVERY_SLICE) == PatternAdvance(
        PatternAxis.Y, 1
    )


@pytest.mark.parametrize("mode", [StageUpdateMode.NEVER, StageUpdateMode.INTERVAL])
def test_pattern_advance_required_when_stage_does_not_follow(mode):
    with pytest.raises(ValueError, match="is required"):
        _pa(None, mode)


def test_pattern_advance_never_needs_explicit_axis_and_sign():
    with pytest.raises(ValueError, match="explicit axis and sign"):
        _pa({"axis": "y"}, StageUpdateMode.NEVER)


def test_pattern_advance_full_block():
    got = _pa({"axis": "x", "sign": -1}, StageUpdateMode.NEVER)
    assert got == PatternAdvance(PatternAxis.X, -1)


def test_pattern_advance_rejects_removed_offset_slices_key():
    with pytest.raises(ValueError, match="unknown keys.*offset_slices"):
        _pa({"axis": "y", "sign": 1, "offset_slices": 0}, StageUpdateMode.NEVER)


@pytest.mark.parametrize(
    "settings, match",
    [
        ({"axis": "z", "sign": 1}, "axis must be one of"),
        ({"axis": "Y", "sign": 1}, "axis must be one of"),
        ({"axis": "y", "sign": 0}, "sign must be 1 or -1"),
        ({"axis": "y", "sign": 1.0}, "sign must be 1 or -1"),
        ({"axis": "y", "sign": True}, "sign must be 1 or -1"),
        ({"axis": "y", "sign": 1, "offset": 1}, "unknown keys"),
    ],
)
def test_pattern_advance_bad_values(settings, match):
    with pytest.raises(ValueError, match=match):
        _pa(settings, StageUpdateMode.NEVER)


@pytest.mark.parametrize("mode", [StageUpdateMode.NEVER, StageUpdateMode.INTERVAL])
def test_selected_area_cannot_advance(mode):
    with pytest.raises(ValueError, match="selected_area pattern cannot advance"):
        _pa(None, mode, box=False)


def test_selected_area_every_slice_without_block_is_none():
    assert _pa(None, StageUpdateMode.EVERY_SLICE, box=False) is None


def test_selected_area_rejects_advance_block():
    with pytest.raises(ValueError, match="not allowed for a selected_area"):
        _pa({"axis": "y", "sign": 1}, StageUpdateMode.EVERY_SLICE, box=False)
