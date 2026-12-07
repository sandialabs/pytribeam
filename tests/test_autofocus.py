"""Tests for pytribeam.autofocus: the step_general.autofocus block parser.

The guide page config_file/steps/general is the specification. Defaults are the
minimum-working-example values listed there.
"""

from __future__ import annotations

import math
import os
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.ndimage import gaussian_filter

import pytribeam.autofocus as af
from pytribeam.autofocus import AutofocusMethod, SobelBoundedSettings, WDGuess

pytestmark = pytest.mark.detached


def _parse(settings):
    return af.settings_parse(settings=settings, step_name="sem")


# --- disabled blocks ----------------------------------------------------------


@pytest.mark.parametrize(
    "settings",
    [None, {}, {"enabled": False}, {"enabled": None}, {"enabled": False, "x": None}],
)
def test_disabled_block_returns_disabled(settings):
    assert _parse(settings) == af.AutofocusSettings(enabled=False)


def test_disabled_block_with_method_still_rejects_typos():
    with pytest.raises(ValueError, match="unknown keys"):
        _parse({"enabled": False, "method": "sobel_bounded", "hfw_m": 0.02})


def test_disabled_block_without_method_rejects_values():
    with pytest.raises(ValueError, match="has no method"):
        _parse({"enabled": False, "hfw_mm": 0.02})


# --- enabled: defaults --------------------------------------------------------


def test_enabled_minimal_uses_minimum_working_example_defaults():
    got = _parse({"enabled": True, "method": "sobel_bounded"})
    assert got.enabled is True
    assert got.method is AutofocusMethod.SOBEL_BOUNDED
    assert got.params == SobelBoundedSettings(
        wd_guess=WDGuess.NOMINAL_PLUS_ADVANCE,
        search_range_mm=0.2,
        resolution_width_px=768,
        hfw_mm=0.020,
        dwell_us=3.0,
        tolerance_um=1.0,
        max_iterations=15,
        save_frames=False,
    )


def test_null_values_fall_back_to_defaults():
    got = _parse(
        {"enabled": True, "method": "sobel_bounded", "hfw_mm": None, "dwell_us": None}
    )
    assert got.params.hfw_mm == 0.020
    assert got.params.dwell_us == 3.0


def test_all_keys_set():
    got = _parse(
        {
            "enabled": True,
            "method": "sobel_bounded",
            "wd_guess": "previous_plus_advance",
            "search_range_mm": 0.02,
            "resolution_width_px": 1536,
            "hfw_mm": 0.05,
            "dwell_us": 1,
            "tolerance_um": 0.5,
            "max_iterations": 10,
            "save_frames": True,
        }
    )
    assert got.params == SobelBoundedSettings(
        wd_guess=WDGuess.PREVIOUS_PLUS_ADVANCE,
        search_range_mm=0.02,
        resolution_width_px=1536,
        hfw_mm=0.05,
        dwell_us=1.0,
        tolerance_um=0.5,
        max_iterations=10,
        save_frames=True,
    )
    assert isinstance(got.params.dwell_us, float)


def test_example_file_block_parses():
    # The sem_image block in docs/userguide/src/config_file/example/
    # no_stage_update.yml.
    got = _parse(
        {
            "enabled": True,
            "method": "sobel_bounded",
            "wd_guess": "previous_plus_advance",
            "search_range_mm": 0.02,
            "resolution_width_px": 768,
            "hfw_mm": 0.02,
            "dwell_us": 3.0,
            "tolerance_um": 1.0,
            "max_iterations": 15,
        }
    )
    assert got.params.wd_guess is WDGuess.PREVIOUS_PLUS_ADVANCE
    assert got.params.search_range_mm == 0.02


def test_removed_wd_change_per_advance_is_an_unknown_key():
    # Removed in 1.3 (decision 53): the predicted cut-face WD is the guess.
    with pytest.raises(ValueError, match="unknown keys"):
        _parse(
            {"enabled": True, "method": "sobel_bounded", "wd_change_per_advance": 1.0}
        )


# --- enabled: errors ----------------------------------------------------------


def test_enabled_requires_method():
    with pytest.raises(ValueError, match="method is required"):
        _parse({"enabled": True})


def test_unknown_method():
    with pytest.raises(ValueError, match="method must be one of"):
        _parse({"enabled": True, "method": "laplacian"})


def test_unknown_key_rejected():
    with pytest.raises(ValueError, match="unknown keys"):
        _parse({"enabled": True, "method": "sobel_bounded", "resolution": 768})


@pytest.mark.parametrize("enabled", ["yes", 1, 0.0])
def test_enabled_must_be_bool(enabled):
    with pytest.raises(ValueError, match="enabled must be true or false"):
        _parse({"enabled": enabled, "method": "sobel_bounded"})


@pytest.mark.parametrize(
    "key, value, match",
    [
        ("wd_guess", "nominal", "wd_guess must be one of"),
        ("wd_guess", "previous", "wd_guess must be one of"),
        ("save_frames", 1, "save_frames must be true or false"),
        ("save_frames", "yes", "save_frames must be true or false"),
        ("search_range_mm", 0.0, "> 0"),
        ("search_range_mm", -0.2, "> 0"),
        ("resolution_width_px", 1024, "must be one of"),
        ("resolution_width_px", True, "must be one of"),
        ("resolution_width_px", "768", "must be one of"),
        ("hfw_mm", 0, "> 0"),
        ("dwell_us", -3.0, "> 0"),
        ("tolerance_um", 0.0, "> 0"),
        ("max_iterations", 0, "1 or greater"),
        ("max_iterations", 2.5, "1 or greater"),
    ],
)
def test_bad_values(key, value, match):
    with pytest.raises(ValueError, match=match):
        _parse({"enabled": True, "method": "sobel_bounded", key: value})


def test_block_must_be_mapping():
    with pytest.raises(ValueError, match="must be a mapping"):
        _parse(["enabled", True])


def test_registry_covers_every_method():
    assert set(af.METHODS) == set(AutofocusMethod)
    for method, entry in af.METHODS.items():
        assert entry.settings_type is SobelBoundedSettings
        assert entry.parse(params={}, where="x") == SobelBoundedSettings()
        assert callable(entry.run)


def test_settings_parse_is_keyword_only():
    with pytest.raises(TypeError):
        af.settings_parse({"enabled": False}, "sem")


# --- wd_guess_mm ----------------------------------------------------------------
# Lengths: WD in mm, advance in um. Tolerance 1e-12 mm, far below any focus step.

WD_TOL_MM = 1e-12


def test_guess_nominal_is_the_predicted_wd():
    # The cut-face prediction is already in predicted_wd_mm: 10 mm + 100 um *
    # cos 38 deg = 10.0788 mm. The guess is that number.
    got = af.wd_guess_mm(
        wd_guess=WDGuess.NOMINAL_PLUS_ADVANCE,
        predicted_wd_mm=10.0788,
        wd_per_advance=0.788,
        beam_advance_um=100.0,
    )
    assert got == pytest.approx(10.0788, abs=WD_TOL_MM)


def test_guess_slice_one_is_the_configured_wd():
    # B_1 = 0, so the prediction equals the configured WD.
    got = af.wd_guess_mm(
        wd_guess=WDGuess.NOMINAL_PLUS_ADVANCE,
        predicted_wd_mm=4.0,
        wd_per_advance=1.0,
        beam_advance_um=0.0,
    )
    assert got == 4.0


def test_guess_previous_adds_the_predicted_change_since_then():
    # WD_prev 10.05 mm found at B_prev 40 um; now B = 100 um, cos(alpha) = 0.5:
    # 10.05 + 0.5 * 60 um = 10.08 mm. Autofocus keeps the drift it found.
    got = af.wd_guess_mm(
        wd_guess=WDGuess.PREVIOUS_PLUS_ADVANCE,
        predicted_wd_mm=10.05,
        wd_per_advance=0.5,
        beam_advance_um=100.0,
        previous=(10.05, 40.0),
    )
    assert got == pytest.approx(10.08, abs=WD_TOL_MM)


def test_guess_previous_untracked_step_keeps_the_previous_wd():
    # An untracked step has wd_per_advance 0, so the guess is WD_prev.
    got = af.wd_guess_mm(
        wd_guess=WDGuess.PREVIOUS_PLUS_ADVANCE,
        predicted_wd_mm=10.0,
        wd_per_advance=0.0,
        beam_advance_um=100.0,
        previous=(10.03, 40.0),
    )
    assert got == pytest.approx(10.03, abs=WD_TOL_MM)


def test_guess_previous_without_history_falls_back_to_the_prediction():
    got = af.wd_guess_mm(
        wd_guess=WDGuess.PREVIOUS_PLUS_ADVANCE,
        predicted_wd_mm=10.05,
        wd_per_advance=0.5,
        beam_advance_um=100.0,
        previous=None,
    )
    assert got == pytest.approx(10.05, abs=WD_TOL_MM)


def test_guess_nominal_ignores_previous():
    got = af.wd_guess_mm(
        wd_guess=WDGuess.NOMINAL_PLUS_ADVANCE,
        predicted_wd_mm=10.05,
        wd_per_advance=0.5,
        beam_advance_um=100.0,
        previous=(11.0, 0.0),
    )
    assert got == pytest.approx(10.05, abs=WD_TOL_MM)


# --- previous_select ------------------------------------------------------------


def test_previous_select_takes_last_earlier_slice():
    rows = [(1, 10.0, 0.0), (2, 10.01, 2.0), (3, 10.02, 4.0)]
    assert af.previous_select(rows=rows, slice_number=3) == (10.01, 2.0)
    assert af.previous_select(rows=rows, slice_number=4) == (10.02, 4.0)


def test_previous_select_ignores_rerun_of_same_slice():
    # A restart re-runs slice 3; its first row must not become "previous".
    rows = [(1, 10.0, 0.0), (2, 10.01, 2.0), (3, 10.5, 4.0)]
    assert af.previous_select(rows=rows, slice_number=3) == (10.01, 2.0)


def test_previous_select_empty():
    assert af.previous_select(rows=[], slice_number=5) is None
    assert af.previous_select(rows=[(5, 10.0, 0.0)], slice_number=5) is None


# --- search_bounded ---------------------------------------------------------------
# Score is a Gaussian peak in WD (meters), width 50 um. Window 10 mm +/- 0.2 mm.

LOWER_M, UPPER_M = 9.8e-3, 10.2e-3


def _peak(center_m, width_m=50e-6):
    def score(wd_m):
        return math.exp(-(((wd_m - center_m) / width_m) ** 2))

    return score


def _search(score, tolerance_m=1e-6, max_iterations=15):
    return af.search_bounded(
        score=score,
        bounds_m=(LOWER_M, UPPER_M),
        tolerance_m=tolerance_m,
        max_iterations=max_iterations,
    )


@pytest.mark.parametrize("center_m", [10.03e-3, 9.9e-3, 10.1e-3])
def test_search_finds_interior_peak(center_m):
    got = _search(_peak(center_m))
    # tolerance_m = 1 um, so the result is within 2 um of the peak.
    assert got.wd_m == pytest.approx(center_m, abs=2e-6)
    assert got.window_shifts == 0
    assert got.on_boundary is False
    assert got.bounds_m == (LOWER_M, UPPER_M)
    assert 1 <= got.evaluations <= 15


def test_search_shifts_once_toward_upper_bound():
    # Peak at 10.35 mm, outside the window. Shift = 0.75 * 0.4 mm = 0.3 mm,
    # new window [10.1, 10.5] mm, which contains the peak.
    got = _search(_peak(10.35e-3))
    assert got.window_shifts == 1
    assert got.bounds_m == pytest.approx((10.1e-3, 10.5e-3), abs=1e-12)
    assert got.wd_m == pytest.approx(10.35e-3, abs=2e-6)
    assert got.on_boundary is False


def test_search_shifts_once_toward_lower_bound():
    got = _search(_peak(9.65e-3))
    assert got.window_shifts == 1
    assert got.bounds_m == pytest.approx((9.5e-3, 9.9e-3), abs=1e-12)
    assert got.wd_m == pytest.approx(9.65e-3, abs=2e-6)


def test_search_never_shifts_twice():
    # Peak at 12 mm: still on the bound after one shift. The original loop
    # shifted twice in this case; the fix shifts once and warns.
    with pytest.warns(UserWarning, match="still on a bound"):
        got = _search(_peak(12.0e-3, width_m=1e-3))
    assert got.window_shifts == 1
    assert got.bounds_m == pytest.approx((10.1e-3, 10.5e-3), abs=1e-12)
    assert got.on_boundary is True


def test_search_boundary_margin_is_five_percent_of_width():
    # A peak 15 um inside the upper bound is within 5 % of 0.4 mm (20 um):
    # counts as on the bound. The original check used 5 % of the bound value
    # in meters (about 0.5 um here) and would not have shifted.
    got = _search(_peak(10.185e-3, width_m=1e-3))
    assert got.window_shifts == 1


def test_search_counts_evaluations_over_both_windows():
    calls = []

    def score(wd_m):
        calls.append(wd_m)
        return _peak(10.35e-3)(wd_m)

    got = _search(score)
    assert got.evaluations == len(calls)


def test_search_rejects_bad_bounds():
    with pytest.raises(ValueError, match="increasing"):
        af.search_bounded(
            score=_peak(10e-3),
            bounds_m=(UPPER_M, LOWER_M),
            tolerance_m=1e-6,
            max_iterations=15,
        )


# --- sobel_variance -------------------------------------------------------------


def test_sobel_variance_sharp_beats_blurred():
    rng = np.random.default_rng(0)
    sharp = rng.integers(0, 256, size=(64, 64)).astype(np.uint8)
    blurred = gaussian_filter(sharp.astype(float), sigma=3.0)
    assert af.sobel_variance(image=sharp) > af.sobel_variance(image=blurred)


def test_sobel_variance_flat_image_is_zero():
    assert af.sobel_variance(image=np.full((32, 32), 7, dtype=np.uint8)) == 0.0


# --- run (fake microscope) --------------------------------------------------------


class _FakeBeam:
    """Records WD, dwell, HFW, and resolution writes, like AutoScript beams."""

    def __init__(self, log):
        self._log = log
        self.working_distance = SimpleNamespace(
            set_value_no_degauss=lambda wd_m: self._set("wd_m", wd_m)
        )
        self.scanning = SimpleNamespace(
            dwell_time=_Recorder(log, "dwell_s"),
            resolution=_Recorder(log, "resolution"),
        )
        self.horizontal_field_width = _Recorder(log, "hfw_m")
        self.wd_m = None

    def _set(self, key, value):
        self.wd_m = value
        self._log.append((key, value))


class _Recorder:
    def __init__(self, log, key):
        object.__setattr__(self, "_log", log)
        object.__setattr__(self, "_key", key)

    def __setattr__(self, name, value):
        assert name == "value"
        self._log.append((self._key, value))


class _FakeMicroscope:
    """Image sharpness peaks at ``focus_m``: a 64 x 64 noise pattern, blurred
    by a Gaussian whose sigma grows with |WD - focus|."""

    def __init__(self, focus_m, blur_px_per_um=0.05):
        self.log = []
        self.electron = _FakeBeam(self.log)
        self.beams = SimpleNamespace(electron_beam=self.electron, ion_beam=None)
        self.focus_m = focus_m
        self.blur_px_per_um = blur_px_per_um
        self._pattern = (
            np.random.default_rng(1).integers(0, 256, (64, 64)).astype(float)
        )
        self.imaging = SimpleNamespace(
            start_acquisition=lambda: self.log.append(("start", None)),
            stop_acquisition=lambda: self.log.append(("stop", None)),
            get_image=self._image,
        )

    def _image(self):
        sigma = 0.3 + self.blur_px_per_um * abs(self.electron.wd_m - self.focus_m) * 1e6
        return _FakeAdornedImage(
            data=gaussian_filter(self._pattern, sigma=sigma),
            wd_m=self.electron.wd_m,
        )


class _FakeAdornedImage:
    """Stands in for AutoScript's AdornedImage: pixels plus a metadata save."""

    def __init__(self, data, wd_m):
        self.data = data
        self.wd_m = wd_m

    def save(self, path):
        # A text file marks that the image's own save ran, with its metadata.
        with open(path, "w") as file:
            file.write(f"AdornedImage WD {self.wd_m!r}\n")


def _enabled(**params):
    return af.AutofocusSettings(
        enabled=True,
        method=AutofocusMethod.SOBEL_BOUNDED,
        params=SobelBoundedSettings(**params),
    )


def _run(scope, guess_wd_mm, frames_dir=None, **params):
    sleeps = []
    result = af.run(
        settings=_enabled(**params),
        microscope=scope,
        beam_name="electron",
        guess_wd_mm=guess_wd_mm,
        sleep=sleeps.append,
        frames_dir=frames_dir,
    )
    return result, sleeps


def test_run_saves_every_frame_when_asked(tmp_path):
    scope = _FakeMicroscope(focus_m=10.05e-3)
    frames_dir = tmp_path / "step_autofocus" / "0003"
    result, _ = _run(scope, guess_wd_mm=10.0, frames_dir=frames_dir, save_frames=True)
    names = sorted(p.name for p in frames_dir.iterdir())
    numbered = [n for n in names if n[:2].isdigit()]
    assert len(numbered) == result.evaluations
    assert numbered[0].startswith("01_wd_")
    assert [n for n in names if n.startswith("guess_wd_")] == [
        f"guess_wd_{10.0:.6f}mm.tif"
    ]
    assert len([n for n in names if n.startswith("result_wd_")]) == 1
    assert all(n.endswith("mm.tif") for n in names)
    # Each file comes from the image's own save, with the WD it was taken at.
    guess = (frames_dir / f"guess_wd_{10.0:.6f}mm.tif").read_text()
    assert guess == f"AdornedImage WD {10.0e-3!r}\n"


def test_run_saves_nothing_by_default(tmp_path):
    scope = _FakeMicroscope(focus_m=10.05e-3)
    _run(scope, guess_wd_mm=10.0, frames_dir=tmp_path / "frames")
    assert not (tmp_path / "frames").exists()


def test_run_save_frames_needs_a_directory():
    scope = _FakeMicroscope(focus_m=10.05e-3)
    with pytest.raises(ValueError, match="frames_dir"):
        _run(scope, guess_wd_mm=10.0, save_frames=True)


def test_run_finds_focus_within_tolerance():
    scope = _FakeMicroscope(focus_m=10.05e-3)
    result, _ = _run(scope, guess_wd_mm=10.0)
    # tolerance_um = 1, so within 2 um (0.002 mm) of the true focus.
    assert result.search_wd_mm == pytest.approx(10.05, abs=0.002)
    assert result.wd_mm == result.search_wd_mm
    assert result.search_score > result.guess_score
    assert result.window_shifts == 0


def test_run_keeps_guess_when_guess_scores_higher(monkeypatch):
    # Force the search to return 10.1 mm while the true focus is the 10.0 mm
    # guess: the guess frame is sharper, so the routine must keep the guess.
    scope = _FakeMicroscope(focus_m=10.0e-3)
    fake = af.SearchResult(
        wd_m=10.1e-3,
        score=0.0,
        evaluations=3,
        window_shifts=0,
        on_boundary=False,
        bounds_m=(9.8e-3, 10.2e-3),
    )
    monkeypatch.setattr(af, "search_bounded", lambda **kwargs: fake)
    result, _ = _run(scope, guess_wd_mm=10.0)
    assert result.guess_score > result.search_score
    assert result.search_wd_mm == pytest.approx(10.1, abs=1e-12)
    assert result.wd_mm == 10.0


def test_run_ties_keep_the_guess(monkeypatch):
    # Equal scores keep the guess (strict "<" in the comparison, as before).
    scope = _FakeMicroscope(focus_m=10.0e-3)
    fake = af.SearchResult(
        wd_m=10.0e-3,
        score=0.0,
        evaluations=1,
        window_shifts=0,
        on_boundary=False,
        bounds_m=(9.8e-3, 10.2e-3),
    )
    monkeypatch.setattr(af, "search_bounded", lambda **kwargs: fake)
    result, _ = _run(scope, guess_wd_mm=10.0)
    assert result.guess_score == result.search_score
    assert result.wd_mm == result.guess_wd_mm


def test_run_sets_scan_parameters_in_si_units():
    scope = _FakeMicroscope(focus_m=10.05e-3)
    _run(scope, guess_wd_mm=10.0, hfw_mm=0.05, dwell_us=2.0, resolution_width_px=1536)
    values = {}
    for key, value in scope.log:
        values.setdefault(key, set()).add(value)
    assert values["hfw_m"] == {5.0e-5}
    assert values["dwell_s"] == {2.0e-6}
    assert values["resolution"] == {"1536x1024"}


def test_run_waits_one_point_one_frame_times():
    scope = _FakeMicroscope(focus_m=10.05e-3)
    result, sleeps = _run(scope, guess_wd_mm=10.0)
    # 768 x 512 px at 3 us = 1.179648 s; the wait is 1.1 times that.
    frame_wait_s = 1.1 * 768 * 512 * 3e-6
    frames = result.evaluations + 2  # search frames plus guess and result
    assert sleeps.count(pytest.approx(frame_wait_s, rel=1e-9)) == frames


def test_run_stops_acquisition_on_error():
    scope = _FakeMicroscope(focus_m=10.05e-3)

    def broken():
        raise RuntimeError("scan failed")

    scope.imaging.get_image = broken
    with pytest.raises(RuntimeError, match="scan failed"):
        _run(scope, guess_wd_mm=10.0)
    assert scope.log[0] == ("start", None)
    assert scope.log[-1] == ("stop", None)


def test_run_rejects_disabled_settings():
    with pytest.raises(ValueError, match="disabled"):
        af.run(
            settings=af.AutofocusSettings(),
            microscope=None,
            beam_name="electron",
            guess_wd_mm=10.0,
        )


def test_run_rejects_unknown_beam():
    scope = _FakeMicroscope(focus_m=10.05e-3)
    with pytest.raises(ValueError, match="beam_name"):
        af.run(
            settings=_enabled(),
            microscope=scope,
            beam_name="laser",
            guess_wd_mm=10.0,
            sleep=lambda s: None,
        )


def test_module_does_not_import_autoscript():
    # Import in a fresh interpreter and list the modules it loaded.
    code = (
        "import sys, pytribeam.autofocus; "
        "print(any(m.startswith('autoscript') for m in sys.modules))"
    )
    # pytest adds src to sys.path (pyproject pythonpath); pass it to the child.
    env = {"PYTHONPATH": os.pathsep.join(sys.path)}
    out = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, **env},
    )
    assert out.stdout.strip() == "False"
