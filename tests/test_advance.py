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


def test_pattern_offset_y_plus_moves_up_in_the_patterning_frame():
    # Hardware, 2026-12-08: advance {axis: y, sign: 1} milled each slice higher
    # in the ion image (patterning +y is up); sign -1 moved the pattern down.
    plus = _offset(11, 0.1, StageUpdateMode.NEVER, PatternAdvance(PatternAxis.Y, 1))
    assert (plus.dx_um, plus.dy_um) == (0.0, pytest.approx(1.0, abs=TOL_UM))
    minus = _offset(11, 0.1, StageUpdateMode.NEVER, PatternAdvance(PatternAxis.Y, -1))
    assert (minus.dx_um, minus.dy_um) == (0.0, pytest.approx(-1.0, abs=TOL_UM))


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


# --- face_geometry ------------------------------------------------------------

# The outward face normal is (0, -sin(alpha), cos(alpha)) in the chamber
# frame, with alpha = s * pre_tilt + T for Z and alpha = 90 - T for Y+ and Y-
# (zero pre-tilt). One point of the material moves t along the normal per
# slice: t cos(alpha) along the beam (WD), t sin(alpha) across the image, and
# -t tan(alpha) in EDAX y (tilt-corrected frame, box moved up).
Z = adv.SectioningAxis.Z
Y_NEG = adv.SectioningAxis.Y_NEG
Y_POS = adv.SectioningAxis.Y_POS

ANGLE_TABLE = [
    # axis, pre_tilt, T, side, alpha
    (Z, 36.0, 34.0, 1, 70.0),  # MWE EBSD step
    (Z, 36.0, 36.0, -1, 0.0),  # MWE SEM steps, face-on
    (Z, 36.0, -2.0, -1, -38.0),  # MWE FIB step
    (Z, 36.0, 16.0, 1, 52.0),
    (Z, 36.0, 0.0, 1, 36.0),
    (Z, 0.0, 52.0, -1, 52.0),  # zero pre-tilt: side is moot
    (Z, 36.0, 54.0, 1, 90.0),  # edge-on
    (Y_NEG, 0.0, 20.0, 1, 70.0),  # EBSD setup on a zero pre-tilt cross-section
    (Y_POS, 0.0, 20.0, 1, 70.0),
    (Y_NEG, 0.0, 90.0, -1, 0.0),  # stage Y along the beam: face-on
]


def _geo(axis, p, t, s=1):
    return adv.face_geometry(
        sectioning_axis=axis, pre_tilt_deg=p, stage_tilt_deg=t, rotation_side_sign=s
    )


@pytest.mark.parametrize("axis, pre_tilt, tilt, side, alpha", ANGLE_TABLE)
def test_face_geometry_angle_and_factors(axis, pre_tilt, tilt, side, alpha):
    got = _geo(axis, pre_tilt, tilt, side)
    rad = math.radians(alpha)
    assert got.face_angle_deg == pytest.approx(alpha, abs=1e-9)
    assert got.wd_per_advance == pytest.approx(math.cos(rad), abs=1e-12)
    assert got.image_shift_per_advance == pytest.approx(math.sin(rad), abs=1e-12)


def test_face_geometry_mwe_ebsd_step_numbers():
    # FIB-only minimum working example: pre_tilt 36, EBSD at T = 34, fsl_mill.
    # alpha = 70 deg. cos 70 = 0.3420201433, sin 70 = 0.9396926208,
    # tan 70 = 2.7474774195. The box moves up (EDAX -y), so its factor is
    # negative.
    got = _geo(Z, 36.0, 34.0, 1)
    assert got.wd_per_advance == pytest.approx(0.3420201433, abs=1e-9)
    assert got.image_shift_per_advance == pytest.approx(0.9396926208, abs=1e-9)
    assert got.box_y_per_advance == pytest.approx(-2.7474774195, abs=1e-9)


def test_face_geometry_reproduces_the_email_numbers():
    # Email and slide 4: WD + t sin 20 = 34.20 nm and box -t / tan 20 =
    # -274.7 nm per 100 nm slice at 70 deg.
    got = _geo(Z, 36.0, 34.0, 1)
    assert 0.1 * got.wd_per_advance * 1000 == pytest.approx(34.20, abs=0.005)
    assert 0.1 * got.box_y_per_advance * 1000 == pytest.approx(-274.7, abs=0.05)


def test_face_geometry_face_on_moves_the_wd_one_to_one():
    # Face-on (alpha = 0), the WD still follows the face: 1 um per um of
    # advance, with no shift across the image and no box shift.
    got = _geo(Z, 36.0, 36.0, -1)
    assert got.wd_per_advance == pytest.approx(1.0, abs=1e-12)
    assert got.image_shift_per_advance == pytest.approx(0.0, abs=1e-12)
    assert got.box_y_per_advance == pytest.approx(0.0, abs=1e-12)


def test_face_geometry_mwe_mislabeled_side_gives_72_degrees():
    # Step 3 of the MWE says fsl_mill at the FIB R: alpha = 36 + 36 = 72 deg,
    # WD factor cos 72 = 0.309 instead of 1.0. Pre-flight prints the angle.
    got = _geo(Z, 36.0, 36.0, 1)
    assert got.face_angle_deg == pytest.approx(72.0, abs=1e-9)
    assert got.wd_per_advance == pytest.approx(0.3090169944, abs=1e-9)


def test_face_geometry_box_is_image_shift_over_wd_with_a_minus_sign():
    for alpha_t in (0.0, 10.0, 34.0, 50.0):
        got = _geo(Z, 36.0, alpha_t, 1)
        assert got.box_y_per_advance == pytest.approx(
            -got.image_shift_per_advance / got.wd_per_advance, rel=1e-12
        )


def test_face_geometry_box_moves_up_for_a_positive_angle():
    for tilt in range(-30, 50, 5):
        got = _geo(Z, 36.0, float(tilt), 1)
        if got.face_angle_deg > 0.0:
            assert got.box_y_per_advance < 0.0


def test_z_and_y_swap_sine_and_cosine_at_the_same_tilt():
    # The two faces are perpendicular. At T = 20 deg, zero pre-tilt, the WD
    # factors are cos 20 = 0.940 (Z) and sin 20 = 0.342 (Y).
    z = _geo(Z, 0.0, 20.0).wd_per_advance
    y = _geo(Y_NEG, 0.0, 20.0).wd_per_advance
    assert z == pytest.approx(math.cos(math.radians(20.0)), abs=1e-12)
    assert y == pytest.approx(math.sin(math.radians(20.0)), abs=1e-12)
    assert z**2 + y**2 == pytest.approx(1.0, abs=1e-12)


def test_face_geometry_edge_on_box_is_infinite():
    got = _geo(Y_NEG, 0.0, 0.0)
    assert got.face_angle_deg == pytest.approx(90.0, abs=1e-9)
    assert got.box_y_per_advance == -math.inf
    assert got.wd_per_advance == pytest.approx(0.0, abs=1e-12)


def test_face_geometry_hidden_face_has_negative_wd_factor():
    # alpha = 36 + 70 = 106 deg: the beam cannot see the face. The factory
    # rejects such a tracked step; the geometry reports the sign.
    got = _geo(Z, 36.0, 70.0, 1)
    assert got.face_angle_deg == pytest.approx(106.0, abs=1e-9)
    assert got.wd_per_advance < 0.0


def test_face_geometry_rotation_side_flips_pre_tilt():
    # fib_mill (-1) at pre-tilt p equals fsl_mill (+1) at pre-tilt -p (axis Z).
    a = _geo(Z, 36.0, 10.0, -1)
    b = _geo(Z, -36.0, 10.0, 1)
    assert a == pytest.approx(b, abs=1e-12)
    assert a.face_angle_deg == pytest.approx(-26.0, abs=1e-12)


@pytest.mark.parametrize("side", [0, 2, True, 1.0, "fsl_mill"])
def test_face_geometry_rejects_bad_side_for_z(side):
    with pytest.raises(ValueError, match="rotation_side_sign"):
        _geo(Z, 36.0, 16.0, side)


def test_face_geometry_y_ignores_a_bad_side():
    assert _geo(Y_NEG, 0.0, 20.0, "anything").wd_per_advance == pytest.approx(
        math.sin(math.radians(20.0)), abs=1e-12
    )


@pytest.mark.parametrize("value", [None, "36", True])
def test_face_geometry_rejects_bad_angle(value):
    with pytest.raises(ValueError, match="must be a number"):
        adv.face_geometry(
            sectioning_axis=Z,
            pre_tilt_deg=value,
            stage_tilt_deg=16.0,
            rotation_side_sign=1,
        )


@pytest.mark.parametrize("axis", [Y_NEG, Y_POS])
def test_face_geometry_y_axis_needs_zero_pre_tilt(axis):
    with pytest.raises(ValueError, match="needs pre_tilt_deg 0.0"):
        _geo(axis, 36.0, 16.0)


def test_face_geometry_rejects_a_string_axis():
    with pytest.raises(TypeError, match="SectioningAxis"):
        adv.face_geometry(
            sectioning_axis="Z",
            pre_tilt_deg=0.0,
            stage_tilt_deg=0.0,
            rotation_side_sign=1,
        )


def test_face_geometry_is_keyword_only():
    with pytest.raises(TypeError):
        adv.face_geometry(Z, 36.0, 34.0, 1)


# --- rotation_side_sign ----------------------------------------------------------


def test_rotation_side_sign_values():
    assert adv.rotation_side_sign(rotation_side="fsl_mill") == 1
    assert adv.rotation_side_sign(rotation_side="fib_mill") == -1


@pytest.mark.parametrize("value", ["ebeam_normal", "FSL_MILL", "", None])
def test_rotation_side_sign_rejects_values_without_a_sign(value):
    with pytest.raises(NotImplementedError, match="has no sign"):
        adv.rotation_side_sign(rotation_side=value)


# --- cut_axis_check -------------------------------------------------------------


def _check(axis_value, pre_tilt=0.0):
    return adv.cut_axis_check(axis_value=axis_value, pre_tilt_deg=pre_tilt)


@pytest.mark.parametrize("pre_tilt", [0.0, 36.0, -6.0])
def test_cut_axis_check_z_accepts_any_pre_tilt(pre_tilt):
    assert _check("Z", pre_tilt) is adv.SectioningAxis.Z


def test_cut_axis_check_y_neg_accepts_zero_pre_tilt():
    assert _check("Y-") is Y_NEG


@pytest.mark.parametrize("pre_tilt", [36.0, -6.0, 0.5])
def test_cut_axis_check_y_neg_rejects_pre_tilt(pre_tilt):
    with pytest.raises(ValueError, match="needs pre_tilt_deg 0.0"):
        _check("Y-", pre_tilt=pre_tilt)


@pytest.mark.parametrize("pre_tilt", [0.0, 36.0])
@pytest.mark.parametrize("value", ["Y+", "X+", "X-"])
def test_cut_axis_check_rejects_axes_that_are_not_implemented(value, pre_tilt):
    # Y+ is the mirror image of Y-, and its stage sign has no hardware check.
    with pytest.raises(ValueError, match="is not implemented. Use 'Z' or 'Y-'"):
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


# --- track_cut_face_parse ------------------------------------------------------


@pytest.mark.parametrize("value", [None, True, False])
def test_track_cut_face_parse_accepts_bool_or_absent(value):
    assert adv.track_cut_face_parse(value=value, step_name="s") is value


@pytest.mark.parametrize("value", [1, 0, "true", "yes", {}, []])
def test_track_cut_face_parse_rejects_non_bool(value):
    with pytest.raises(ValueError, match="track_cut_face must be true or false"):
        adv.track_cut_face_parse(value=value, step_name="s")


# --- cut_face_track -------------------------------------------------------------

# The MWE EBSD step (alpha = 70 deg) as the factory fills it.
MWE_EBSD = adv.CutFaceSettings(
    enabled=True,
    face_angle_deg=70.0,
    wd_per_advance=math.cos(math.radians(70.0)),
    box_y_per_advance=-math.tan(math.radians(70.0)),
)


def test_cut_face_track_mwe_slice_201():
    # never mode, t = 0.1 um, slice 201: B = 20 um. WD + 20 cos 70 =
    # 6.840402866 um; box -20 tan 70 = -54.94954839 um.
    got = adv.cut_face_track(settings=MWE_EBSD, beam_advance_um=20.0)
    assert got.beam_advance_um == 20.0
    assert got.wd_change_um == pytest.approx(6.840402866, abs=1e-8)
    assert got.box_y_shift_um == pytest.approx(-54.94954839, abs=1e-7)


def test_box_sign_parse_default_and_values():
    assert adv.box_sign_parse(value=None, step_name="s") == 1
    assert adv.box_sign_parse(value=-1, step_name="s") == -1
    for bad in (0, 2, "1", True, 1.0):
        with pytest.raises(ValueError, match="edax_box_sign must be 1 or -1"):
            adv.box_sign_parse(value=bad, step_name="s")


def test_cut_face_track_face_on_wd_follows_the_advance():
    settings = adv.CutFaceSettings(enabled=True, face_angle_deg=0.0, wd_per_advance=1.0)
    got = adv.cut_face_track(settings=settings, beam_advance_um=0.3)
    assert got.wd_change_um == pytest.approx(0.3, abs=1e-12)
    assert got.box_y_shift_um is None


def test_cut_face_track_every_slice_changes_nothing():
    got = adv.cut_face_track(settings=MWE_EBSD, beam_advance_um=0.0)
    assert got.wd_change_um == 0.0
    assert got.box_y_shift_um == 0.0


def test_cut_face_track_off_changes_nothing():
    got = adv.cut_face_track(settings=adv.CutFaceSettings(), beam_advance_um=5.0)
    assert got.wd_change_um == 0.0
    assert got.box_y_shift_um is None


@pytest.mark.parametrize("advance_um", [-0.1, None, "1", True])
def test_cut_face_track_rejects_a_bad_advance(advance_um):
    with pytest.raises(ValueError, match="beam_advance_um"):
        adv.cut_face_track(settings=MWE_EBSD, beam_advance_um=advance_um)


def test_cut_face_track_is_keyword_only():
    with pytest.raises(TypeError):
        adv.cut_face_track(MWE_EBSD, 1.0)


# --- cut_face_summary_compose -----------------------------------------------------


def test_cut_face_summary_states_angle_wd_and_box():
    line = adv.cut_face_summary_compose(
        step_name="ebsd_1",
        settings=MWE_EBSD,
        slice_thickness_um=0.1,
        mode=adv.StageUpdateMode.NEVER,
    )
    assert line == (
        "Step 'ebsd_1' cut face: face angle 70 deg from the electron beam; "
        "WD +34.2 nm per 0.1 um slice; EDAX y_start_um -274.7 nm per slice."
    )


def test_cut_face_summary_notes_every_slice():
    line = adv.cut_face_summary_compose(
        step_name="ebsd_1",
        settings=MWE_EBSD,
        slice_thickness_um=2.0,
        mode=adv.StageUpdateMode.EVERY_SLICE,
    )
    assert "face angle 70 deg" in line
    assert "the stage takes up the advance (every_slice)" in line


def test_cut_face_summary_every_slice_without_geometry():
    line = adv.cut_face_summary_compose(
        step_name="s",
        settings=adv.CutFaceSettings(enabled=True),
        slice_thickness_um=2.0,
        mode=adv.StageUpdateMode.EVERY_SLICE,
    )
    assert "face angle" not in line
    assert "every_slice" in line


def test_cut_face_summary_is_none_when_off():
    assert (
        adv.cut_face_summary_compose(
            step_name="s",
            settings=adv.CutFaceSettings(),
            slice_thickness_um=0.1,
            mode=adv.StageUpdateMode.NEVER,
        )
        is None
    )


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
