"""Autofocus settings, the method registry, and the routines.

A step's ``step_general.autofocus`` block names a ``method``. Every other key in
the block belongs to that method. The ``METHODS`` registry maps each method to
its settings record, its parser, and its routine, so a new routine plugs in by
adding one entry. The guide page ``config_file/steps/general`` is the
specification for every key, default, and error.

The routines reach the microscope only through the object passed in, by
attribute (``microscope.beams.electron_beam`` and ``microscope.imaging``).
This module does not import AutoScript, so detached tests cover it with a fake
microscope.
"""

from __future__ import annotations

import time
import warnings
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, NamedTuple, Optional, Tuple

import numpy as np
from scipy.ndimage import sobel
from scipy.optimize import minimize_scalar

__all__ = [
    "AutofocusMethod",
    "WDGuess",
    "SobelBoundedSettings",
    "AutofocusSettings",
    "AutofocusResult",
    "SearchResult",
    "LiveScan",
    "MethodEntry",
    "METHODS",
    "RESOLUTION_WIDTHS_PX",
    "BOUNDARY_FRACTION",
    "SHIFT_FRACTION",
    "settings_parse",
    "wd_guess_mm",
    "previous_select",
    "search_bounded",
    "sobel_variance",
    "frame_at_wd",
    "frame_save",
    "run",
]

# Preset scan widths the sobel_bounded routine can request, with the preset
# height of each (AutoScript ScanningResolution presets).
RESOLUTION_WIDTHS_PX = (768, 1536, 3072, 6144)
_RESOLUTION_HEIGHTS_PX = {768: 512, 1536: 1024, 3072: 2048, 6144: 4096}

# A search result within this fraction of the window width from a bound counts
# as "on the bound". 5 percent is the intent of the original check, which
# instead compared against 5 percent of the bound value in meters (0.8 um at
# 4 mm). The value is a judgment call, not a measured optimum.
BOUNDARY_FRACTION = 0.05
# On a boundary hit, the window shifts by this fraction of its width toward the
# bound, once. Ported unchanged from auto_functions.py.
SHIFT_FRACTION = 0.75

_UM_TO_MM = 1.0e-3
_MM_TO_M = 1.0e-3
_M_TO_MM = 1.0e3
_US_TO_S = 1.0e-6


class AutofocusMethod(Enum):
    """Registered autofocus routines."""

    SOBEL_BOUNDED = "sobel_bounded"


class WDGuess(Enum):
    """Where the autofocus search window centers.

    Both start from the predicted cut-face working distance
    ``WD_n = working_dist_mm + B_n * cos(alpha)`` (``advance.cut_face_track``),
    where ``B_n`` is the beam-side advance. Untracked steps have ``WD_n``
    equal to ``working_dist_mm``.
    """

    NOMINAL_PLUS_ADVANCE = "nominal_plus_advance"
    PREVIOUS_PLUS_ADVANCE = "previous_plus_advance"


class SobelBoundedSettings(NamedTuple):
    """Parameters of the ``sobel_bounded`` routine.

    Defaults are the values the first FIB-only experiments used, except
    ``save_frames`` (new; default off). With ``save_frames`` the routine writes
    every frame it scores to the frames directory the caller passes.
    """

    wd_guess: WDGuess = WDGuess.NOMINAL_PLUS_ADVANCE
    search_range_mm: float = 0.2
    resolution_width_px: int = 768
    hfw_mm: float = 0.020
    dwell_us: float = 3.0
    tolerance_um: float = 1.0
    max_iterations: int = 15
    save_frames: bool = False


class AutofocusSettings(NamedTuple):
    """A step's autofocus settings. ``params`` is the method's settings record."""

    enabled: bool = False
    method: Optional[AutofocusMethod] = None
    params: Optional[Any] = None


class SearchResult(NamedTuple):
    """The outcome of ``search_bounded``. Working distances are in meters.

    ``score`` is the sharpness at ``wd_m`` (higher is sharper).
    ``evaluations`` counts every score evaluation over all windows.
    ``window_shifts`` is 0 or 1. ``on_boundary`` is true when the final
    window's result still lies within ``BOUNDARY_FRACTION`` of a bound.
    ``bounds_m`` is the final window.
    """

    wd_m: float
    score: float
    evaluations: int
    window_shifts: int
    on_boundary: bool
    bounds_m: Tuple[float, float]


class AutofocusResult(NamedTuple):
    """The outcome of one autofocus run. Working distances are in millimeters.

    ``wd_mm`` is the working distance the step uses: the search result, or the
    guess when the guess scores at least as high. ``guess_score`` and
    ``search_score`` come from two extra frames taken after the search.
    ``evaluations`` counts the search frames only.
    """

    method: AutofocusMethod
    guess_wd_mm: float
    search_wd_mm: float
    wd_mm: float
    guess_score: float
    search_score: float
    evaluations: int
    window_shifts: int
    on_boundary: bool


class LiveScan(NamedTuple):
    """Microscope access for ``sobel_bounded``: one beam, scanning live.

    ``beam_name`` is ``"electron"`` or ``"ion"``. ``sleep`` is injectable so
    detached tests do not wait for real frame times.
    """

    microscope: Any
    beam_name: str
    resolution_width_px: int
    dwell_s: float
    hfw_m: float
    sleep: Callable[[float], None] = time.sleep


class MethodEntry(NamedTuple):
    """One registry entry: the method's settings record, parser, and routine.

    ``run`` has the signature
    ``run(*, microscope, beam_name, params, guess_wd_mm, sleep, frames_dir)``
    and returns an ``AutofocusResult``.
    """

    settings_type: type
    parse: Callable[..., Any]
    run: Callable[..., AutofocusResult]


def _sobel_bounded_parse(*, params: Dict[str, Any], where: str) -> SobelBoundedSettings:
    defaults = SobelBoundedSettings()
    allowed = SobelBoundedSettings._fields
    unknown = sorted(set(params) - set(allowed))
    if unknown:
        raise ValueError(
            f"{where} has unknown keys {unknown} for method 'sobel_bounded'. "
            f"Allowed keys: {['enabled', 'method'] + list(allowed)}."
        )

    def get(key):
        value = params.get(key)
        return getattr(defaults, key) if value is None else value

    guess_value = params.get("wd_guess")
    if guess_value is None:
        wd_guess = defaults.wd_guess
    else:
        valid = [g.value for g in WDGuess]
        if guess_value not in valid:
            raise ValueError(
                f"{where}.wd_guess must be one of {valid}, but {guess_value!r} "
                "was provided."
            )
        wd_guess = WDGuess(guess_value)

    search_range_mm = _number_check(
        value=get("search_range_mm"), name=f"{where}.search_range_mm", positive=True
    )
    width = get("resolution_width_px")
    if isinstance(width, bool) or width not in RESOLUTION_WIDTHS_PX:
        raise ValueError(
            f"{where}.resolution_width_px must be one of "
            f"{list(RESOLUTION_WIDTHS_PX)}, but {width!r} was provided."
        )
    hfw_mm = _number_check(value=get("hfw_mm"), name=f"{where}.hfw_mm", positive=True)
    dwell_us = _number_check(
        value=get("dwell_us"), name=f"{where}.dwell_us", positive=True
    )
    tolerance_um = _number_check(
        value=get("tolerance_um"), name=f"{where}.tolerance_um", positive=True
    )
    max_iterations = get("max_iterations")
    if (
        not isinstance(max_iterations, int)
        or isinstance(max_iterations, bool)
        or max_iterations < 1
    ):
        raise ValueError(
            f"{where}.max_iterations must be an integer of 1 or greater, but "
            f"{max_iterations!r} was provided."
        )
    save_frames = get("save_frames")
    if not isinstance(save_frames, bool):
        raise ValueError(
            f"{where}.save_frames must be true or false, but {save_frames!r} "
            "was provided."
        )
    return SobelBoundedSettings(
        wd_guess=wd_guess,
        search_range_mm=float(search_range_mm),
        resolution_width_px=int(width),
        hfw_mm=float(hfw_mm),
        dwell_us=float(dwell_us),
        tolerance_um=float(tolerance_um),
        max_iterations=max_iterations,
        save_frames=save_frames,
    )


def wd_guess_mm(
    *,
    wd_guess: WDGuess,
    predicted_wd_mm: float,
    wd_per_advance: float,
    beam_advance_um: float,
    previous: Optional[Tuple[float, float]] = None,
) -> float:
    """Return the working distance the search window centers on, in mm.

    ``predicted_wd_mm`` is this slice's cut-face working distance ``WD_n``.
    ``wd_per_advance`` is ``cos(alpha)`` for a tracked step and 0 otherwise.
    ``beam_advance_um`` is ``B_n`` (``advance.split(...).beam_um``).

    - ``NOMINAL_PLUS_ADVANCE``: ``WD_n``.
    - ``PREVIOUS_PLUS_ADVANCE``: ``WD_prev + cos(alpha) * (B_n - B_prev)``,
      which is ``WD_prev`` plus the predicted change since that run. Autofocus
      keeps the drift it found. ``previous = (WD_prev_mm, B_prev_um)`` is this
      step's last autofocus run; ``None`` falls back to ``WD_n``.
    """

    if not isinstance(wd_guess, WDGuess):
        raise TypeError(f"wd_guess must be a WDGuess, not {type(wd_guess)}.")
    if wd_guess is WDGuess.PREVIOUS_PLUS_ADVANCE and previous is not None:
        previous_wd_mm, previous_advance_um = previous
        return (
            previous_wd_mm
            + wd_per_advance * (beam_advance_um - previous_advance_um) * _UM_TO_MM
        )
    return predicted_wd_mm


def previous_select(*, rows, slice_number: int) -> Optional[Tuple[float, float]]:
    """Return ``(wd_mm, beam_advance_um)`` of the last run before this slice.

    ``rows`` are ``(slice_number, wd_mm, beam_advance_um)`` tuples from this
    step's log, in the order written. Rows at or after ``slice_number`` are
    ignored, so re-running a slice after a restart reuses the same previous
    run. Returns ``None`` when no earlier slice has a row.
    """

    earlier = [row for row in rows if row[0] < slice_number]
    if not earlier:
        return None
    _, wd_mm, beam_advance_um = earlier[-1]
    return float(wd_mm), float(beam_advance_um)


def _boundary_side(*, wd_m: float, bounds_m: Tuple[float, float]) -> int:
    """Return -1 near the lower bound, +1 near the upper bound, 0 otherwise."""

    lower_m, upper_m = bounds_m
    margin_m = BOUNDARY_FRACTION * (upper_m - lower_m)
    if wd_m - lower_m <= margin_m:
        return -1
    if upper_m - wd_m <= margin_m:
        return 1
    return 0


def search_bounded(
    *,
    score: Callable[[float], float],
    bounds_m: Tuple[float, float],
    tolerance_m: float,
    max_iterations: int,
) -> SearchResult:
    """Find the working distance in ``bounds_m`` that maximizes ``score``.

    Runs ``scipy.optimize.minimize_scalar(method="bounded")`` on ``-score``
    with ``xatol = tolerance_m`` and ``maxiter = max_iterations``. If the
    result lies within ``BOUNDARY_FRACTION`` of the window width from a bound,
    the window shifts by ``SHIFT_FRACTION`` of its width toward that bound,
    once, and the search repeats. A second boundary hit sets ``on_boundary``
    and warns; the window does not shift again.
    """

    lower_m, upper_m = (float(b) for b in bounds_m)
    if not lower_m < upper_m:
        raise ValueError(f"bounds_m must be increasing, but {bounds_m} was provided.")
    evaluations = [0]

    def negative_score(wd_m):
        evaluations[0] += 1
        value = score(wd_m)
        print(
            f"\t\t[eval {evaluations[0]}] WD = {wd_m * _M_TO_MM:.4f} mm, "
            f"sharpness = {value:.4g}"
        )
        return -value

    def window_search(bounds):
        found = minimize_scalar(
            negative_score,
            bounds=bounds,
            method="bounded",
            options={"xatol": tolerance_m, "maxiter": max_iterations},
        )
        return float(found.x), float(-found.fun)

    bounds = (lower_m, upper_m)
    wd_m, best = window_search(bounds)
    side = _boundary_side(wd_m=wd_m, bounds_m=bounds)
    window_shifts = 0
    if side != 0:
        shift_m = side * SHIFT_FRACTION * (upper_m - lower_m)
        bounds = (lower_m + shift_m, upper_m + shift_m)
        print(
            f"\t\tBest WD is on a search bound. Shifting the window to "
            f"[{bounds[0] * _M_TO_MM:.4f}, {bounds[1] * _M_TO_MM:.4f}] mm."
        )
        window_shifts = 1
        wd_m, best = window_search(bounds)
        side = _boundary_side(wd_m=wd_m, bounds_m=bounds)
        if side != 0:
            warnings.warn(
                f"Autofocus best WD {wd_m * _M_TO_MM:.4f} mm is still on a bound "
                "after one window shift. The true focus may lie outside the "
                "search; consider a larger search_range_mm."
            )
    return SearchResult(
        wd_m=wd_m,
        score=best,
        evaluations=evaluations[0],
        window_shifts=window_shifts,
        on_boundary=side != 0,
        bounds_m=bounds,
    )


def sobel_variance(*, image) -> float:
    """Return the variance of the Sobel gradient magnitude of ``image``.

    Higher is sharper. Ported unchanged from ``auto_functions.sobel_variance``.
    """

    pixels = np.asarray(image, dtype=np.float64)
    magnitude = np.hypot(sobel(pixels, axis=0), sobel(pixels, axis=1))
    return float(np.var(magnitude))


def _beam(*, scan: LiveScan):
    beams = scan.microscope.beams
    if scan.beam_name == "electron":
        return beams.electron_beam
    if scan.beam_name == "ion":
        return beams.ion_beam
    raise ValueError(
        f"beam_name must be 'electron' or 'ion', but {scan.beam_name!r} was provided."
    )


def _resolution_set(*, scan: LiveScan) -> None:
    width = scan.resolution_width_px
    height = _RESOLUTION_HEIGHTS_PX[width]
    _beam(scan=scan).scanning.resolution.value = f"{width}x{height}"
    scan.sleep(0.5)


def frame_at_wd(*, scan: LiveScan, wd_m: float):
    """Set the working distance on the live scan and return the next image.

    Returns the AutoScript ``AdornedImage`` from ``imaging.get_image()``, the
    same type ``grab_frame`` returns: ``.data`` holds the pixels and ``.save``
    writes a TIF with the microscope metadata.

    The call order and delays are ported unchanged from
    ``auto_functions.Autofocus.get_image``: set the resolution (0.5 s), wait
    0.1 s, set the WD without degauss, the dwell, the HFW, and the resolution
    again (0.5 s), wait 0.1 s, then wait 1.1 frame times and read the live
    image. The beam keeps scanning throughout. A frame can therefore mix
    lines from the old and new WD; the user accepts this, because
    ``grab_frame`` per evaluation was too slow (2026-12-03).
    """

    beam = _beam(scan=scan)
    _resolution_set(scan=scan)
    scan.sleep(0.1)
    beam.working_distance.set_value_no_degauss(wd_m)
    beam.scanning.dwell_time.value = scan.dwell_s
    beam.horizontal_field_width.value = scan.hfw_m
    _resolution_set(scan=scan)
    scan.sleep(0.1)
    width = scan.resolution_width_px
    frame_time_s = width * _RESOLUTION_HEIGHTS_PX[width] * scan.dwell_s
    scan.sleep(1.1 * frame_time_s)
    return scan.microscope.imaging.get_image()


def frame_save(*, image, path: Path) -> Path:
    """Write one autofocus frame to ``path`` with its microscope metadata.

    ``image`` is the ``AdornedImage`` from :func:`frame_at_wd`. Its own
    ``save`` keeps the metadata, as for every other image the repo writes
    (``image.collect_single_image``).
    """

    image.save(str(path))
    return path


def _sobel_bounded_run(
    *,
    microscope,
    beam_name: str,
    params: SobelBoundedSettings,
    guess_wd_mm: float,
    sleep: Callable[[float], None] = time.sleep,
    frames_dir: Optional[Path] = None,
) -> AutofocusResult:
    """Run ``sobel_bounded`` around ``guess_wd_mm`` and return the result.

    Starts live acquisition, searches ``guess +/- search_range_mm``, then
    takes one more frame at the guess and one at the search result, and keeps
    the search result only if it scores strictly higher. Acquisition stops on
    exit, also on error. The caller applies the returned WD to its image.

    With ``params.save_frames``, every scored frame goes to ``frames_dir`` as
    ``NN_wd_<mm>mm.tif`` (evaluation order), plus ``guess_wd_<mm>mm.tif`` and
    ``result_wd_<mm>mm.tif`` for the two comparison frames.
    """

    scan = LiveScan(
        microscope=microscope,
        beam_name=beam_name,
        resolution_width_px=params.resolution_width_px,
        dwell_s=params.dwell_us * _US_TO_S,
        hfw_m=params.hfw_mm * _MM_TO_M,
        sleep=sleep,
    )

    if params.save_frames:
        if frames_dir is None:
            raise ValueError("save_frames is on, but no frames_dir was given.")
        frames_dir = Path(frames_dir)
        frames_dir.mkdir(parents=True, exist_ok=True)
    evaluation = [0]

    def score(wd_m, label=None):
        frame = frame_at_wd(scan=scan, wd_m=wd_m)
        if params.save_frames:
            if label is None:
                evaluation[0] += 1
                label = f"{evaluation[0]:02d}"
            frame_save(
                image=frame,
                path=frames_dir / f"{label}_wd_{wd_m * _M_TO_MM:.6f}mm.tif",
            )
        return sobel_variance(image=frame.data)

    guess_wd_m = guess_wd_mm * _MM_TO_M
    range_m = params.search_range_mm * _MM_TO_M
    print(
        f"\tAutofocus (sobel_bounded): guess {guess_wd_mm:.4f} mm, window "
        f"+/- {params.search_range_mm} mm"
    )
    microscope.imaging.start_acquisition()
    try:
        search = search_bounded(
            score=score,
            bounds_m=(guess_wd_m - range_m, guess_wd_m + range_m),
            tolerance_m=params.tolerance_um * _UM_TO_MM * _MM_TO_M,
            max_iterations=params.max_iterations,
        )
        guess_score = score(guess_wd_m, label="guess")
        search_score = score(search.wd_m, label="result")
    finally:
        microscope.imaging.stop_acquisition()

    search_wd_mm = search.wd_m * _M_TO_MM
    wd_mm = search_wd_mm if guess_score < search_score else guess_wd_mm
    print(
        f"\tAutofocus: search {search_wd_mm:.4f} mm (sharpness {search_score:.4g}), "
        f"guess {guess_wd_mm:.4f} mm (sharpness {guess_score:.4g}); "
        f"using {wd_mm:.4f} mm"
    )
    return AutofocusResult(
        method=AutofocusMethod.SOBEL_BOUNDED,
        guess_wd_mm=guess_wd_mm,
        search_wd_mm=search_wd_mm,
        wd_mm=wd_mm,
        guess_score=guess_score,
        search_score=search_score,
        evaluations=search.evaluations,
        window_shifts=search.window_shifts,
        on_boundary=search.on_boundary,
    )


METHODS: Dict[AutofocusMethod, MethodEntry] = {
    AutofocusMethod.SOBEL_BOUNDED: MethodEntry(
        settings_type=SobelBoundedSettings,
        parse=_sobel_bounded_parse,
        run=_sobel_bounded_run,
    ),
}


def run(
    *,
    settings: AutofocusSettings,
    microscope,
    beam_name: str,
    guess_wd_mm: float,
    sleep: Callable[[float], None] = time.sleep,
    frames_dir: Optional[Path] = None,
) -> AutofocusResult:
    """Run the step's autofocus method and return its result.

    ``settings`` must be enabled. ``beam_name`` is ``"electron"`` or
    ``"ion"`` (``tbt.BeamType`` values). The method's ``run`` does the work.
    ``frames_dir`` receives the frames when the method saves them.
    """

    if not settings.enabled:
        raise ValueError("autofocus.run called with autofocus disabled.")
    entry = METHODS[settings.method]
    return entry.run(
        microscope=microscope,
        beam_name=beam_name,
        params=settings.params,
        guess_wd_mm=guess_wd_mm,
        sleep=sleep,
        frames_dir=frames_dir,
    )


def settings_parse(
    *,
    settings: Optional[Dict[str, Any]],
    step_name: str,
) -> AutofocusSettings:
    """Validate a ``step_general.autofocus`` dictionary and return its settings.

    ``None`` or an empty dictionary means autofocus is disabled. When enabled,
    ``method`` is required and the remaining keys go to that method's parser,
    which rejects keys it does not know. Step-type rules (no autofocus on FIB,
    laser, or custom steps) live in ``factory.step``.
    """

    where = f"In step '{step_name}', autofocus"
    if settings is None:
        return AutofocusSettings()
    if not isinstance(settings, dict):
        raise ValueError(f"{where} must be a mapping, not {type(settings).__name__}.")

    enabled = settings.get("enabled")
    if enabled is None:
        enabled = False
    if not isinstance(enabled, bool):
        raise ValueError(
            f"{where}.enabled must be true or false, but {enabled!r} was provided."
        )
    method_value = settings.get("method")
    params = {k: v for k, v in settings.items() if k not in ("enabled", "method")}
    if not enabled:
        # Still reject typos in a disabled block. With a method, its parser
        # checks the keys; without one, any non-null key is an error.
        if method_value is not None:
            method = _method_lookup(method_value=method_value, where=where)
            METHODS[method].parse(params=params, where=where)
        else:
            extra = sorted(k for k, v in params.items() if v is not None)
            if extra:
                raise ValueError(
                    f"{where} sets {extra} but has no method. Add a method or "
                    "remove these keys."
                )
        return AutofocusSettings()

    if method_value is None:
        raise ValueError(
            f"{where}.method is required when autofocus is enabled. "
            f"Available methods: {[m.value for m in AutofocusMethod]}."
        )
    method = _method_lookup(method_value=method_value, where=where)
    parsed = METHODS[method].parse(params=params, where=where)
    return AutofocusSettings(enabled=True, method=method, params=parsed)


def _method_lookup(*, method_value: Any, where: str) -> AutofocusMethod:
    valid = [m.value for m in AutofocusMethod]
    if method_value not in valid:
        raise ValueError(
            f"{where}.method must be one of {valid}, but {method_value!r} was provided."
        )
    return AutofocusMethod(method_value)


def _number_check(
    *,
    value,
    name: str,
    minimum: Optional[float] = None,
    maximum: Optional[float] = None,
    positive: bool = False,
) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"{name} must be a number, but {value!r} was provided.")
    if positive and value <= 0:
        raise ValueError(f"{name} must be > 0, but {value} was provided.")
    if minimum is not None and value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, but {value} was provided.")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name} must be <= {maximum}, but {value} was provided.")
    return value
