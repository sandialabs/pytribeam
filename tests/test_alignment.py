"""Tests for pytribeam.alignment.settings_parse: the step_general.alignment block.

The guide page config_file/steps/general is the specification. Template
matching itself is not covered here (Block 5).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from scipy.ndimage import gaussian_filter
from scipy.ndimage import shift as image_shift

import pytribeam.alignment as al
from pytribeam.alignment import AlignmentStatus

pytestmark = pytest.mark.detached


@pytest.fixture
def refs(tmp_path):
    image = tmp_path / "ref.tif"
    patch = tmp_path / "patch.tif"
    image.write_bytes(b"x")
    patch.write_bytes(b"x")
    return image, patch


def _parse(settings, *, exp_dir=Path("/exp"), step_is_fib=True):
    return al.settings_parse(
        settings=settings,
        exp_dir=exp_dir,
        step_name="fib_slice",
        step_is_fib=step_is_fib,
    )


def _enabled(refs, **extra):
    image, patch = refs
    d = {
        "enabled": True,
        "reference_image_path": str(image),
        "reference_patch_path": str(patch),
    }
    d.update(extra)
    return d


# --- disabled ---------------------------------------------------------------


@pytest.mark.parametrize("settings", [None, {}, {"enabled": False}, {"enabled": None}])
def test_disabled(settings):
    assert _parse(settings) == al.AlignmentSettings(enabled=False)


def test_disabled_block_rejects_unknown_keys():
    with pytest.raises(ValueError, match="unknown keys"):
        _parse({"enabled": False, "use_stage_recenter": True})


# --- enabled: defaults --------------------------------------------------------


def test_enabled_fib_defaults(refs):
    got = _parse(_enabled(refs), exp_dir=Path("/exp"))
    image, patch = refs
    assert got == al.AlignmentSettings(
        enabled=True,
        reference_image_path=image,
        reference_patch_path=patch,
        match_threshold=0.85,
        max_pixel_shift=2.0,
        max_iterations=3,
        max_beam_shift_um=None,
        max_residual_for_pattern_shift_um=None,
        use_beam_shift=True,
        use_pattern_shift=True,
        save_debug_images=True,
        debug_dir=Path("/exp") / "fib_slice_alignment",
        save_debug_heatmap=True,
    )


def test_use_pattern_shift_defaults_false_for_non_fib(refs):
    got = _parse(_enabled(refs), step_is_fib=False)
    assert got.use_pattern_shift is False


def test_use_pattern_shift_true_on_non_fib_is_error(refs):
    with pytest.raises(ValueError, match="applies only to fib steps"):
        _parse(_enabled(refs, use_pattern_shift=True), step_is_fib=False)


def test_explicit_values(refs, tmp_path):
    got = _parse(
        _enabled(
            refs,
            match_threshold=0.9,
            max_pixel_shift=1,
            max_iterations=5,
            max_beam_shift_um=20,
            max_residual_for_pattern_shift_um=0.5,
            use_beam_shift=False,
            use_pattern_shift=False,
            save_debug_images=False,
            save_debug_heatmap=True,
        )
    )
    assert got.save_debug_heatmap is True
    assert got.match_threshold == 0.9
    assert got.max_pixel_shift == 1.0 and isinstance(got.max_pixel_shift, float)
    assert got.max_iterations == 5
    assert got.max_beam_shift_um == 20.0
    assert got.max_residual_for_pattern_shift_um == 0.5
    assert (got.use_beam_shift, got.use_pattern_shift, got.save_debug_images) == (
        False,
        False,
        False,
    )
    # no YAML key: the folder is fixed, like autofocus
    assert got.debug_dir == Path("/exp") / "fib_slice_alignment"


def test_debug_dir_key_is_removed(refs, tmp_path):
    with pytest.raises(ValueError, match="unknown keys.*debug_dir"):
        _parse(_enabled(refs, debug_dir=str(tmp_path)))


def test_heatmap_follows_save_debug_images_unless_set(refs):
    assert _parse(_enabled(refs)).save_debug_heatmap is True
    assert _parse(_enabled(refs, save_debug_images=False)).save_debug_heatmap is False
    assert (
        _parse(_enabled(refs, save_debug_images=False, save_debug_heatmap=True))
    ).save_debug_heatmap is True
    assert (
        _parse(_enabled(refs, save_debug_images=True, save_debug_heatmap=False))
    ).save_debug_heatmap is False
    # null means "follow", like an absent key
    assert (
        _parse(_enabled(refs, save_debug_images=False, save_debug_heatmap=None))
    ).save_debug_heatmap is False


# --- enabled: errors ----------------------------------------------------------


def test_reference_paths_required(refs):
    image, _ = refs
    with pytest.raises(ValueError, match="reference_patch_path is required"):
        _parse({"enabled": True, "reference_image_path": str(image)})


def test_reference_file_must_exist(refs, tmp_path):
    with pytest.raises(ValueError, match="does not exist"):
        _parse(_enabled(refs, reference_image_path=str(tmp_path / "missing.tif")))


@pytest.mark.parametrize(
    "key, value, match",
    [
        ("match_threshold", 1.1, "<= 1.0"),
        ("match_threshold", -0.1, ">= 0.0"),
        ("match_threshold", "0.9", "must be a number"),
        ("max_pixel_shift", -1.0, ">= 0.0"),
        ("max_iterations", 0, "1 or greater"),
        ("max_iterations", True, "1 or greater"),
        ("max_beam_shift_um", 0.0, "> 0.0"),
        ("max_beam_shift_um", -5.0, "> 0.0"),
        ("max_residual_for_pattern_shift_um", -0.1, ">= 0.0"),
        ("use_beam_shift", "yes", "true or false"),
        ("save_debug_images", 1, "true or false"),
        ("save_debug_heatmap", "yes", "true or false"),
    ],
)
def test_bad_values(refs, key, value, match):
    with pytest.raises(ValueError, match=match):
        _parse(_enabled(refs, **{key: value}))


@pytest.mark.parametrize("key", ["use_stage_recenter", "stage_move_threshold_um"])
def test_removed_stage_recenter_keys_rejected(refs, key):
    with pytest.raises(ValueError, match="unknown keys"):
        _parse(_enabled(refs, **{key: True}))


def test_settings_parse_is_keyword_only():
    with pytest.raises(TypeError):
        al.settings_parse(None, Path("/exp"), "s", True)


def test_shift_magnitude_um_without_constants():
    # alignment no longer imports pytribeam.constants; 3-4-5 triangle in meters.
    assert al.ShiftDistanceM(dx=3e-6, dy=4e-6).magnitude_um == pytest.approx(5.0)


# =============================================================================
# Alignment loop (Block 5)
# =============================================================================
#
# Scene: Gaussian-smoothed noise, 300 x 300 px, 8 bit. Patch: its 64 x 64 crop
# with the upper-left corner at (x, y) = (100, 100), so the reference match is
# at (100, 100). Pixel size 1 um, so 1 px = 1e-6 m.
#
# Fake physics: image content moves by
#     dx_px = drift_x + gain * bs_x / pixel_size
#     dy_px = drift_y - gain * bs_y / pixel_size
# where bs is the beam shift. This is the physics under which the hardware-
# verified correction (x - dx, y + dy) cancels the drift: a wrong sign makes the
# loop diverge. The tests check that the code and this physics agree. They do
# not measure the microscope.

PIXEL_M = 1.0e-6
PATCH_ORIGIN = (100, 100)
PATCH_SIZE = 64


def _scene(seed=0):
    noise = np.random.default_rng(seed).normal(size=(300, 300))
    smooth = gaussian_filter(noise, sigma=2.0)
    scaled = (smooth - smooth.min()) / (smooth.max() - smooth.min())
    return np.rint(255.0 * scaled)


def _tif_write(array, path):
    Image.fromarray(np.clip(np.rint(array), 0, 255).astype(np.uint8)).save(path)
    return path


@pytest.fixture
def scene():
    return _scene()


@pytest.fixture
def references(tmp_path, scene):
    x0, y0 = PATCH_ORIGIN
    reference = _tif_write(scene, tmp_path / "reference.tif")
    patch = _tif_write(
        scene[y0 : y0 + PATCH_SIZE, x0 : x0 + PATCH_SIZE], tmp_path / "patch.tif"
    )
    return reference, patch


class _FakeScope:
    """Records beam-shift writes and renders the drifting scene."""

    def __init__(self, directory, scene, drift_px=(0.0, 0.0), gain=1.0):
        self.directory = directory
        self.scene = scene
        self.drift_px = drift_px
        self.gain = gain
        self.beam_shift_m = (0.0, 0.0)
        self.writes = []
        self.iterations = []

    def beam_shift_read(self):
        return self.beam_shift_m

    def beam_shift_write(self, x_m, y_m):
        self.writes.append((x_m, y_m))
        self.beam_shift_m = (x_m, y_m)

    def content_shift_px(self):
        return (
            self.drift_px[0] + self.gain * self.beam_shift_m[0] / PIXEL_M,
            self.drift_px[1] - self.gain * self.beam_shift_m[1] / PIXEL_M,
        )

    def image_acquire(self, iteration):
        self.iterations.append(iteration)
        dx, dy = self.content_shift_px()
        image = image_shift(self.scene, (dy, dx), order=3, mode="nearest")
        return _tif_write(image, self.directory / f"image_{iteration:02d}.tif")


def _settings(references, tmp_path, **overrides):
    reference, patch = references
    values = dict(
        enabled=True,
        reference_image_path=reference,
        reference_patch_path=patch,
        debug_dir=tmp_path / "debug",
    )
    values.update(overrides)
    return al.AlignmentSettings(**values)


def _run(settings, scope, slice_number=7):
    return al.run(
        settings=settings,
        image_acquire=scope.image_acquire,
        beam_shift_read=scope.beam_shift_read,
        beam_shift_write=scope.beam_shift_write,
        pixel_size_m=PIXEL_M,
        slice_number=slice_number,
    )


# --- small conversions ---------------------------------------------------------


def test_pixel_size_compute():
    # 0.5 mm over 768 px = 6.5104e-7 m (analytic: 0.5e-3 / 768).
    got = al.pixel_size_compute(hfw_mm=0.5, width_px=768)
    assert got == pytest.approx(0.5e-3 / 768, rel=1e-12)


@pytest.mark.parametrize("hfw_mm, width_px", [(0.0, 768), (0.5, 0), (-1.0, 768)])
def test_pixel_size_compute_rejects_non_positive(hfw_mm, width_px):
    with pytest.raises(ValueError, match="positive"):
        al.pixel_size_compute(hfw_mm=hfw_mm, width_px=width_px)


def test_beam_shift_compute_sign_and_number():
    # Measured (dx, dy) = (+0.3, +0.5) um with beam shift (1, 2) um gives
    # (1 - 0.3, 2 + 0.5) = (0.7, 2.5) um. x subtracts, y adds.
    got = al.beam_shift_compute(
        current_m=(1.0e-6, 2.0e-6),
        shift_m=al.ShiftDistanceM(dx=0.3e-6, dy=0.5e-6),
    )
    assert got == pytest.approx((0.7e-6, 2.5e-6), abs=1e-15)


def test_beam_shift_within_is_per_axis():
    limit_um = 25.0
    # Each axis at 0.9 * limit: the magnitude is 1.27 * limit, still allowed.
    assert al.beam_shift_within(shift_m=(22.5e-6, -22.5e-6), limit_um=limit_um)
    assert not al.beam_shift_within(shift_m=(27.5e-6, 0.0), limit_um=limit_um)
    assert not al.beam_shift_within(shift_m=(0.0, -27.5e-6), limit_um=limit_um)


def test_beam_shift_within_value_at_limit_passes():
    # A shift equal to the limit passes (compared in micrometers).
    assert al.beam_shift_within(shift_m=(25.0e-6, 0.0), limit_um=25.0)
    assert al.beam_shift_within(shift_m=(0.0, -25.0e-6), limit_um=25.0)


def test_beam_shift_within_rejects_just_above_the_limit():
    # 1 ppm above the limit fails.
    assert not al.beam_shift_within(shift_m=(25.000025e-6, 0.0), limit_um=25.0)


# --- template matching (integer and subpixel) ----------------------------------


def test_template_match_finds_patch_in_reference(references):
    reference, patch = references
    position, score = al.template_match(input_image=reference, reference_patch=patch)
    assert (position.dx, position.dy) == PATCH_ORIGIN
    assert score == pytest.approx(1.0, abs=1e-6)


def test_template_match_follows_a_shifted_scene(tmp_path, scene, references):
    _, patch = references
    # Content moved +7 px in x and -3 px in y: the patch is found at (107, 97).
    shifted = _tif_write(np.roll(scene, (-3, 7), axis=(0, 1)), tmp_path / "s.tif")
    position, score = al.template_match(input_image=shifted, reference_patch=patch)
    assert (position.dx, position.dy) == (107, 97)
    assert score == pytest.approx(1.0, abs=1e-6)


def test_subpixel_match_is_within_tolerance_of_a_fractional_shift(
    tmp_path, scene, references
):
    _, patch = references
    # Content moved (+2.4, -1.3) px. Tolerance 0.15 px: the quadratic peak
    # refinement erred by at most 0.035 px over 5 fractional shifts on this
    # scene (measured 2026-12-03), so the tolerance has about 4x margin.
    shifted = _tif_write(
        image_shift(scene, (-1.3, 2.4), order=3, mode="nearest"), tmp_path / "f.tif"
    )
    position, _ = al.template_match_subpixel(input_image=shifted, reference_patch=patch)
    assert position.dx - PATCH_ORIGIN[0] == pytest.approx(2.4, abs=0.15)
    assert position.dy - PATCH_ORIGIN[1] == pytest.approx(-1.3, abs=0.15)


def test_relative_shift_px_is_current_minus_baseline():
    got = al.relative_shift_px(
        current_match_px=al.ShiftPx(dx=107.0, dy=97.0),
        baseline_match_px=al.ShiftPx(dx=100.0, dy=100.0),
    )
    assert (got.dx, got.dy) == (7.0, -3.0)


def test_px_to_dist_m_scales_by_pixel_size():
    got = al.px_to_dist_m(al.ShiftPx(dx=7.0, dy=-3.0), px_res_m=2.0e-7)
    assert got.dx == pytest.approx(1.4e-6, rel=1e-12)
    assert got.dy == pytest.approx(-6.0e-7, rel=1e-12)


def test_measure_template_offset_reports_pixels_meters_and_debug_image(
    tmp_path, scene, references
):
    settings = _settings(references, tmp_path)
    baseline, _ = al.baseline_measure(settings=settings)
    shifted = _tif_write(np.roll(scene, (-3, 7), axis=(0, 1)), tmp_path / "s.tif")
    got = al.measure_template_offset(
        input_image=shifted,
        settings=al._template_settings(settings),
        baseline_match_px=baseline,
        px_res_m=PIXEL_M,
        debug_name="slice_0001_iter_01.png",
    )
    assert (got.relative_shift_px.dx, got.relative_shift_px.dy) == pytest.approx(
        (7.0, -3.0), abs=0.05
    )
    assert got.relative_shift_m.dx == pytest.approx(7.0e-6, abs=0.05e-6)
    assert got.relative_shift_m.dy == pytest.approx(-3.0e-6, abs=0.05e-6)
    assert got.debug_image_path == tmp_path / "debug" / "match_box" / (
        "slice_0001_iter_01_template_match.png"
    )
    assert got.debug_image_path.is_file()


def test_measure_template_offset_skips_debug_image_when_disabled(
    tmp_path, scene, references
):
    settings = _settings(
        references, tmp_path, save_debug_images=False, save_debug_heatmap=False
    )
    baseline, _ = al.baseline_measure(settings=settings)
    got = al.measure_template_offset(
        input_image=references[0],
        settings=al._template_settings(settings),
        baseline_match_px=baseline,
        px_res_m=PIXEL_M,
    )
    assert got.debug_image_path is None
    assert not (tmp_path / "debug").exists()


def test_measure_template_offset_saves_the_score_map_when_enabled(
    tmp_path, scene, references
):
    settings = _settings(
        references, tmp_path, save_debug_images=False, save_debug_heatmap=True
    )
    baseline, _ = al.baseline_measure(settings=settings)
    got = al.measure_template_offset(
        input_image=references[0],
        settings=al._template_settings(settings),
        baseline_match_px=baseline,
        px_res_m=PIXEL_M,
        debug_name="slice_0001_iter_01.png",
    )
    assert got.debug_image_path is None  # the overlay is independent of the map
    assert got.debug_heatmap_path == tmp_path / "debug" / "heatmap" / (
        "slice_0001_iter_01_template_heatmap.png"
    )
    heatmap = np.asarray(Image.open(got.debug_heatmap_path))
    assert heatmap.dtype == np.uint8
    # Scaled from minimum to maximum: the brightest pixel is the match.
    assert heatmap.max() == 255 and heatmap.min() == 0
    row, col = np.unravel_index(np.argmax(heatmap), heatmap.shape)
    assert (col, row) == pytest.approx(
        (got.match_position_px.dx, got.match_position_px.dy), abs=1.0
    )


def test_measure_template_offset_saves_no_score_map_when_switched_off(
    tmp_path, scene, references
):
    settings = _settings(references, tmp_path, save_debug_heatmap=False)
    baseline, _ = al.baseline_measure(settings=settings)
    got = al.measure_template_offset(
        input_image=references[0],
        settings=al._template_settings(settings),
        baseline_match_px=baseline,
        px_res_m=PIXEL_M,
    )
    assert got.debug_heatmap_path is None
    assert not (tmp_path / "debug" / "heatmap").exists()


def test_baseline_measure_rejects_a_reference_that_does_not_match_the_patch(
    tmp_path, references
):
    other = _tif_write(_scene(seed=99), tmp_path / "other.tif")
    settings = _settings((other, references[1]), tmp_path)
    with pytest.raises(ValueError, match="below match_threshold"):
        al.baseline_measure(settings=settings)


# --- run: convergence and sign --------------------------------------------------


def test_run_converges_and_cancels_the_drift(tmp_path, scene, references):
    scope = _FakeScope(tmp_path, scene, drift_px=(6.0, -4.0))
    got = _run(_settings(references, tmp_path), scope)
    assert got.status is AlignmentStatus.CONVERGED
    assert got.ok
    # Round 1 measures (6, -4) px and corrects; round 2 measures (0, 0).
    assert got.iterations == 2
    assert scope.iterations == [1, 2]
    assert len(scope.writes) == 1
    # Beam shift (x - dx, y + dy) = (-6, -4) um for a measured (+6, -4) px.
    assert scope.writes[0] == pytest.approx((-6.0e-6, -4.0e-6), abs=1e-9)
    assert got.beam_shift_start_m == (0.0, 0.0)
    assert got.beam_shift_end_m == pytest.approx((-6.0e-6, -4.0e-6), abs=1e-9)
    assert got.shifts_px[0].dx == pytest.approx(6.0, abs=0.05)
    assert got.shifts_px[0].dy == pytest.approx(-4.0, abs=0.05)
    assert abs(got.final_shift_px.dx) < 0.05 and abs(got.final_shift_px.dy) < 0.05
    assert got.final_score == pytest.approx(1.0, abs=1e-3)
    assert [p.name for p in got.image_paths] == ["image_01.tif", "image_02.tif"]


def test_run_corrects_from_a_nonzero_start(tmp_path, scene, references):
    scope = _FakeScope(tmp_path, scene, drift_px=(3.0, 2.0))
    scope.beam_shift_m = (5.0e-6, -2.0e-6)  # content already at (8, 4) px
    got = _run(_settings(references, tmp_path), scope)
    assert got.status is AlignmentStatus.CONVERGED
    assert got.beam_shift_start_m == (5.0e-6, -2.0e-6)
    assert got.beam_shift_end_m == pytest.approx((-3.0e-6, -2.0e-6 + 4.0e-6), abs=1e-9)


def test_run_without_drift_takes_one_image_and_writes_nothing(
    tmp_path, scene, references
):
    scope = _FakeScope(tmp_path, scene)
    got = _run(_settings(references, tmp_path), scope)
    assert got.status is AlignmentStatus.CONVERGED
    assert got.iterations == 1
    assert scope.writes == []


def test_run_leaves_a_residual_within_max_pixel_shift_alone(
    tmp_path, scene, references
):
    # 1 px residual, max_pixel_shift 2: converged at once, no correction.
    scope = _FakeScope(tmp_path, scene, drift_px=(1.0, 0.0))
    got = _run(_settings(references, tmp_path, max_pixel_shift=2.0), scope)
    assert got.status is AlignmentStatus.CONVERGED
    assert got.iterations == 1
    assert scope.writes == []


def test_run_corrects_a_residual_above_max_pixel_shift(tmp_path, scene, references):
    # The same 1 px residual with max_pixel_shift 0.5 needs a correction.
    scope = _FakeScope(tmp_path, scene, drift_px=(1.0, 0.0))
    got = _run(_settings(references, tmp_path, max_pixel_shift=0.5), scope)
    assert got.status is AlignmentStatus.CONVERGED
    assert len(scope.writes) == 1


def test_run_measures_without_correcting_when_beam_shift_is_off(
    tmp_path, scene, references
):
    scope = _FakeScope(tmp_path, scene, drift_px=(6.0, -4.0))
    got = _run(_settings(references, tmp_path, use_beam_shift=False), scope)
    assert got.status is AlignmentStatus.MEASURED
    assert got.ok
    assert got.iterations == 1
    assert scope.writes == []
    assert got.final_shift_m.dx == pytest.approx(6.0e-6, abs=0.05e-6)
    assert got.final_shift_m.dy == pytest.approx(-4.0e-6, abs=0.05e-6)


# --- run: failures --------------------------------------------------------------


def test_run_stops_on_a_low_score_without_correcting(tmp_path, references):
    scope = _FakeScope(tmp_path, _scene(seed=99), drift_px=(6.0, -4.0))
    got = _run(_settings(references, tmp_path), scope)
    assert got.status is AlignmentStatus.LOW_SCORE
    assert not got.ok
    assert got.iterations == 1
    assert scope.writes == []
    assert "below match_threshold 0.85" in got.detail
    assert "Restored" not in got.detail  # nothing was written, nothing to restore


def test_run_reports_not_converged_after_max_iterations(tmp_path, scene, references):
    # gain 0: the beam shift does nothing, so the drift never cancels.
    scope = _FakeScope(tmp_path, scene, drift_px=(6.0, -4.0), gain=0.0)
    got = _run(_settings(references, tmp_path, max_iterations=3), scope)
    assert got.status is AlignmentStatus.NOT_CONVERGED
    assert got.iterations == 3
    assert scope.iterations == [1, 2, 3]
    # Rounds 1 and 2 write a correction. Round 3 writes none, because it could
    # not be verified. The failure then restores the starting beam shift.
    assert len(scope.writes) == 3
    assert scope.writes[-1] == (0.0, 0.0)
    assert scope.beam_shift_m == (0.0, 0.0)
    assert got.beam_shift_end_m == got.beam_shift_start_m
    assert "after 3 rounds" in got.detail
    assert "Restored the beam shift" in got.detail


def test_run_restores_a_nonzero_starting_beam_shift_on_failure(
    tmp_path, scene, references
):
    start = (2.0e-6, -1.0e-6)
    scope = _FakeScope(tmp_path, scene, drift_px=(6.0, -4.0), gain=0.0)
    scope.beam_shift_m = start
    got = _run(_settings(references, tmp_path, max_iterations=2), scope)
    assert got.status is AlignmentStatus.NOT_CONVERGED
    assert scope.beam_shift_m == start
    assert got.beam_shift_end_m == start
    assert "(2, -1) um" in got.detail


def test_run_does_not_restore_after_a_converged_run(tmp_path, scene, references):
    scope = _FakeScope(tmp_path, scene, drift_px=(6.0, -4.0))
    got = _run(_settings(references, tmp_path), scope)
    assert got.status is AlignmentStatus.CONVERGED
    assert scope.beam_shift_m != (0.0, 0.0)
    assert got.beam_shift_end_m == scope.beam_shift_m
    assert got.detail == ""


def test_run_stops_before_a_correction_beyond_the_beam_shift_limit(
    tmp_path, scene, references
):
    scope = _FakeScope(tmp_path, scene, drift_px=(6.0, -4.0))
    got = _run(_settings(references, tmp_path, max_beam_shift_um=5.0), scope)
    assert got.status is AlignmentStatus.BEAM_SHIFT_LIMIT
    assert scope.writes == []
    assert got.beam_shift_end_m == got.beam_shift_start_m
    assert "max_beam_shift_um 5.0" in got.detail


def test_run_restores_earlier_corrections_when_a_later_one_hits_the_limit(
    tmp_path, scene, references
):
    # Round 1 writes (-6, -4) um, within the 7 um limit. A gain of 0.5 leaves a
    # (3, -2) px residual, so round 2 needs (-9, -6) um, beyond the limit on x.
    # The run restores (0, 0).
    scope = _FakeScope(tmp_path, scene, drift_px=(6.0, -4.0), gain=0.5)
    settings = _settings(references, tmp_path, max_beam_shift_um=7.0)
    got = _run(settings, scope)
    assert got.status is AlignmentStatus.BEAM_SHIFT_LIMIT
    assert got.iterations == 2
    assert len(scope.writes) == 2
    assert scope.writes[0] == pytest.approx((-6.0e-6, -4.0e-6), abs=0.05e-6)
    assert scope.writes[1] == (0.0, 0.0)
    assert scope.beam_shift_m == (0.0, 0.0)
    assert "Restored the beam shift" in got.detail


def test_run_beam_shift_limit_applies_per_axis(tmp_path, scene, references):
    # The correction is (-6, -4) um: magnitude 7.2 um, largest axis 6 um.
    # A 7 um limit passes per axis and would fail on the magnitude.
    scope = _FakeScope(tmp_path, scene, drift_px=(6.0, -4.0))
    got = _run(_settings(references, tmp_path, max_beam_shift_um=7.0), scope)
    assert got.status is AlignmentStatus.CONVERGED


def test_run_without_a_limit_does_not_check_the_beam_shift(tmp_path, scene, references):
    scope = _FakeScope(tmp_path, scene, drift_px=(6.0, -4.0))
    got = _run(_settings(references, tmp_path, max_beam_shift_um=None), scope)
    assert got.status is AlignmentStatus.CONVERGED


def test_run_rejects_disabled_settings(tmp_path, scene, references):
    scope = _FakeScope(tmp_path, scene)
    with pytest.raises(ValueError, match="disabled"):
        _run(_settings(references, tmp_path, enabled=False), scope)


def test_run_is_keyword_only():
    with pytest.raises(TypeError):
        al.run(None, None, None, None, 1e-6, 1)


def test_run_saves_a_debug_overlay_per_round(tmp_path, scene, references):
    scope = _FakeScope(tmp_path, scene, drift_px=(6.0, -4.0))
    _run(_settings(references, tmp_path), scope, slice_number=7)
    debug = tmp_path / "debug"
    assert sorted(p.name for p in debug.iterdir()) == ["heatmap", "match_box"]
    for folder, suffix in (("match_box", "match"), ("heatmap", "heatmap")):
        names = sorted(p.name for p in (debug / folder).iterdir())
        assert names == [
            f"slice_0007_iter_01_template_{suffix}.png",
            f"slice_0007_iter_02_template_{suffix}.png",
        ]


# --- result_check -----------------------------------------------------------------


def _result_with(status):
    return al.AlignmentResult(
        status=status,
        iterations=2,
        final_shift_px=al.ShiftPx(dx=0.0, dy=0.0),
        final_shift_m=al.ShiftDistanceM(dx=0.0, dy=0.0),
        final_score=1.0,
        image_paths=(),
        scores=(),
        shifts_px=(),
        beam_shift_start_m=(0.0, 0.0),
        beam_shift_end_m=(0.0, 0.0),
        detail="the detail",
    )


@pytest.mark.parametrize(
    "status", [AlignmentStatus.CONVERGED, AlignmentStatus.MEASURED]
)
def test_result_check_passes_good_runs(status):
    result = _result_with(status)
    assert al.result_check(result=result, step_name="fib", slice_number=3) is result


@pytest.mark.parametrize(
    "status",
    [
        AlignmentStatus.NOT_CONVERGED,
        AlignmentStatus.LOW_SCORE,
        AlignmentStatus.BEAM_SHIFT_LIMIT,
    ],
)
def test_result_check_raises_with_step_slice_status_and_detail(status):
    with pytest.raises(ValueError) as error:
        al.result_check(result=_result_with(status), step_name="fib", slice_number=3)
    message = str(error.value)
    assert "'fib'" in message
    assert "slice 3" in message
    assert status.value in message
    assert "the detail" in message


# --- pattern_shift_compute ----------------------------------------------------------


def _residual(dx_um, dy_um):
    return _result_with(AlignmentStatus.CONVERGED)._replace(
        final_shift_m=al.ShiftDistanceM(dx=dx_um * 1e-6, dy=dy_um * 1e-6)
    )


def test_pattern_shift_compute_sign_and_number():
    # Residual (+3, +2) um in image axes moves the pattern by (+3, -2) um.
    settings = al.AlignmentSettings(enabled=True, use_pattern_shift=True)
    got = al.pattern_shift_compute(settings=settings, result=_residual(3.0, 2.0))
    assert (got.dx_um, got.dy_um) == pytest.approx((3.0, -2.0), abs=1e-9)


def test_pattern_shift_compute_is_zero_when_disabled():
    settings = al.AlignmentSettings(enabled=True, use_pattern_shift=False)
    got = al.pattern_shift_compute(settings=settings, result=_residual(3.0, 2.0))
    assert (got.dx_um, got.dy_um) == (0.0, 0.0)


def test_pattern_shift_compute_enforces_the_residual_limit():
    # The residual magnitude is sqrt(3^2 + 2^2) = 3.606 um.
    allowed = al.AlignmentSettings(
        enabled=True, use_pattern_shift=True, max_residual_for_pattern_shift_um=4.0
    )
    al.pattern_shift_compute(settings=allowed, result=_residual(3.0, 2.0))
    refused = allowed._replace(max_residual_for_pattern_shift_um=3.0)
    with pytest.raises(ValueError, match="max_residual_for_pattern_shift_um 3.0"):
        al.pattern_shift_compute(settings=refused, result=_residual(3.0, 2.0))


def test_pattern_shift_compute_ignores_the_limit_when_disabled():
    settings = al.AlignmentSettings(
        enabled=True, use_pattern_shift=False, max_residual_for_pattern_shift_um=0.1
    )
    got = al.pattern_shift_compute(settings=settings, result=_residual(3.0, 2.0))
    assert (got.dx_um, got.dy_um) == (0.0, 0.0)
