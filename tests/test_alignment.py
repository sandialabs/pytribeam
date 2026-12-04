"""Tests for pytribeam.alignment.settings_parse: the step_general.alignment block.

The guide page config_file/steps/general is the specification. Template
matching itself is not covered here (Block 5).
"""

from __future__ import annotations

from pathlib import Path

import pytest

import pytribeam.alignment as al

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
        debug_dir=Path("/exp") / "alignment_debug" / "fib_slice",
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
            debug_dir=str(tmp_path / "dbg"),
        )
    )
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
    assert got.debug_dir == tmp_path / "dbg"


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
        ("debug_dir", 5, "path string"),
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
