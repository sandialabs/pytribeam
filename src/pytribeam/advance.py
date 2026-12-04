"""Split each slice's material advance between the stage and the beam side.

Every slice removes one slice thickness ``t`` of material. Before slice ``n``
(1-indexed), the total advance is ``A_n = (n - 1) * t``. This matches
``increment_factor_m = slice_thickness_m * (slice_number - 1)`` in
:func:`pytribeam.stage.target_position`.

The advance splits into a stage part ``S_n`` and a beam part ``B_n``, with
``A_n = S_n + B_n``:

- ``every_slice``: ``S_n = A_n``, ``B_n = 0`` (the +Z laser workflow).
- ``never``: ``S_n = 0``, ``B_n = A_n`` (thin FIB slicing).
- ``interval``: the stage updates every ``k`` slices, where the interval is
  ``k * t``. ``S_n = floor((n - 1) / k) * k * t`` and ``B_n = A_n - S_n``.

The math runs in whole slice counts, so no floating-point floor is taken.
The guide page ``dev/stage_update_design.md`` holds the derivation.

This module does not import AutoScript, so detached tests cover it.
"""

from __future__ import annotations

import math
from enum import Enum
from typing import Any, Dict, NamedTuple, Optional, Sequence, Tuple

__all__ = [
    "StageUpdateMode",
    "PatternAxis",
    "AdvanceSplit",
    "PatternAdvance",
    "PatternOffset",
    "interval_slices",
    "split",
    "stage_slice_number",
    "pattern_offset_um",
    "pattern_offset_add",
    "mode_warning_compose",
    "SectioningAxis",
    "cut_axis_check",
    "mode_support_check",
    "y_move_um",
    "wd_change_per_advance",
    "scan_box_shift_um",
    "LineFit",
    "line_fit",
    "stage_update_parse",
    "pattern_advance_parse",
]

# Relative tolerance for "interval is a whole multiple of the slice thickness".
# Chosen to absorb decimal-to-binary rounding of YAML floats (about 1e-16
# relative); any real mismatch is far larger. The value is otherwise arbitrary.
_MULTIPLE_REL_TOL = 1e-9


class StageUpdateMode(Enum):
    """How often the stage position updates as material is removed."""

    EVERY_SLICE = "every_slice"
    NEVER = "never"
    INTERVAL = "interval"


class PatternAxis(Enum):
    """Patterning-frame axis along which a FIB pattern advances."""

    X = "x"
    Y = "y"


class AdvanceSplit(NamedTuple):
    """The advance before one slice, split between stage and beam.

    All lengths are in microns. ``total_um == stage_um + beam_um``.
    ``stage_slices`` and ``beam_slices`` are the same split in whole slices.
    """

    total_um: float
    stage_um: float
    beam_um: float
    stage_slices: int
    beam_slices: int


class PatternAdvance(NamedTuple):
    """How a FIB pattern center moves from slice to slice.

    ``sign`` is +1 or -1 along ``axis`` in the patterning frame (origin at the
    field-of-view center, +y up). To start milling beyond the configured pattern
    center, move the center in the YAML.
    """

    axis: PatternAxis = PatternAxis.Y
    sign: int = 1


class PatternOffset(NamedTuple):
    """A pattern-center offset in the patterning frame, in microns."""

    dx_um: float
    dy_um: float


def interval_slices(*, slice_thickness_um: float, interval_um: float) -> int:
    """Return the stage-update interval as a whole number of slices ``k``.

    Raises ``ValueError`` unless ``interval_um`` is a positive whole multiple
    of ``slice_thickness_um``.
    """

    _thickness_check(slice_thickness_um=slice_thickness_um)
    if not isinstance(interval_um, (int, float)) or isinstance(interval_um, bool):
        raise ValueError(
            f"stage_update_interval_um must be a number, but {interval_um!r} "
            "was provided."
        )
    if interval_um <= 0:
        raise ValueError(
            f"stage_update_interval_um must be positive, but {interval_um} "
            "was provided."
        )
    ratio = interval_um / slice_thickness_um
    k = round(ratio)
    if k < 1 or abs(ratio - k) > _MULTIPLE_REL_TOL * ratio:
        raise ValueError(
            f"stage_update_interval_um ({interval_um}) must be a whole multiple "
            f"of slice_thickness_um ({slice_thickness_um}); the ratio is "
            f"{ratio:.6g}."
        )
    return int(k)


def split(
    *,
    slice_number: int,
    slice_thickness_um: float,
    mode: StageUpdateMode,
    interval_um: Optional[float] = None,
) -> AdvanceSplit:
    """Return the stage and beam parts of the advance before ``slice_number``.

    ``slice_number`` is 1-indexed: slice 1 has zero advance.
    ``interval_um`` is required for ``INTERVAL`` and must be ``None`` otherwise.
    """

    if (
        not isinstance(slice_number, int)
        or isinstance(slice_number, bool)
        or slice_number < 1
    ):
        raise ValueError(
            f"slice_number must be an integer of 1 or greater, but "
            f"{slice_number!r} was provided."
        )
    _thickness_check(slice_thickness_um=slice_thickness_um)
    if not isinstance(mode, StageUpdateMode):
        raise TypeError(f"mode must be a StageUpdateMode, not {type(mode)}.")

    total_slices = slice_number - 1

    if mode is StageUpdateMode.INTERVAL:
        if interval_um is None:
            raise ValueError(
                "stage_update_interval_um is required when stage_update_mode "
                "is 'interval'."
            )
        k = interval_slices(
            slice_thickness_um=slice_thickness_um, interval_um=interval_um
        )
        stage_slices = (total_slices // k) * k
    else:
        if interval_um is not None:
            raise ValueError(
                f"stage_update_interval_um must be null when stage_update_mode "
                f"is '{mode.value}', but {interval_um} was provided."
            )
        if mode is StageUpdateMode.EVERY_SLICE:
            stage_slices = total_slices
        else:
            stage_slices = 0

    beam_slices = total_slices - stage_slices
    return AdvanceSplit(
        total_um=total_slices * slice_thickness_um,
        stage_um=stage_slices * slice_thickness_um,
        beam_um=beam_slices * slice_thickness_um,
        stage_slices=stage_slices,
        beam_slices=beam_slices,
    )


def stage_slice_number(
    *,
    slice_number: int,
    slice_thickness_um: float,
    mode: StageUpdateMode,
    interval_um: Optional[float] = None,
) -> int:
    """Return the slice number whose stage position slice ``slice_number`` uses.

    ``stage.target_position`` moves the stage by ``(m - 1) * t`` for slice
    ``m``. Passing ``m = stage_slices + 1`` makes that move equal the stage
    part ``S_n``, without touching the verified +Z math:
    ``every_slice`` returns ``slice_number`` itself, ``never`` returns 1 (the
    initial position), and ``interval`` returns the last stage-update slice.
    """

    advance_split = split(
        slice_number=slice_number,
        slice_thickness_um=slice_thickness_um,
        mode=mode,
        interval_um=interval_um,
    )
    return advance_split.stage_slices + 1


def pattern_offset_um(
    *,
    advance_split: AdvanceSplit,
    slice_thickness_um: float,
    pattern_advance: PatternAdvance,
) -> PatternOffset:
    """Return the nominal FIB pattern-center offset for one slice.

    The offset is ``sign * B_n`` along the advance axis, where ``B_n`` is the
    beam part of the advance. The alignment residual is
    not included; the caller adds it.

    This is a linear shift in the patterning frame. It is valid only when the
    ion beam is perpendicular to the sample top surface.
    """

    _thickness_check(slice_thickness_um=slice_thickness_um)
    sign = pattern_advance.sign
    if not isinstance(sign, int) or isinstance(sign, bool) or sign not in (1, -1):
        raise ValueError(
            f"pattern advance sign must be 1 or -1, but "
            f"{pattern_advance.sign!r} was provided."
        )
    if not isinstance(pattern_advance.axis, PatternAxis):
        raise TypeError(
            f"pattern advance axis must be a PatternAxis, not "
            f"{type(pattern_advance.axis)}."
        )

    slices = advance_split.beam_slices
    distance_um = pattern_advance.sign * slices * slice_thickness_um
    if pattern_advance.axis is PatternAxis.X:
        return PatternOffset(dx_um=distance_um, dy_um=0.0)
    return PatternOffset(dx_um=0.0, dy_um=distance_um)


def pattern_offset_add(
    *, nominal: PatternOffset, residual: PatternOffset
) -> PatternOffset:
    """Return the nominal slice offset plus the alignment residual shift.

    Both are in the patterning frame, in microns. Neither input changes.
    """

    return PatternOffset(
        dx_um=nominal.dx_um + residual.dx_um,
        dy_um=nominal.dy_um + residual.dy_um,
    )


def mode_warning_compose(
    *, mode: StageUpdateMode, step_name: str, step_type: str
) -> Optional[str]:
    """Return the pre-flight warning for a step type and mode, or ``None``.

    Only laser steps warn, and only when the stage does not follow the advance.
    Laser thin slicing is unproven (user, 2026-12-03). EBSD and EDS steps run
    without a warning: the first FIB-only experiments used EBSD.
    """

    if mode is StageUpdateMode.EVERY_SLICE or step_type != "laser":
        return None
    return (
        f"Step '{step_name}' is a laser step with stage_update_mode "
        f"'{mode.value}'. Laser thin slicing is not proven, and the laser "
        "pattern does not yet track the receding cut face."
    )


def _thickness_check(*, slice_thickness_um: float) -> None:
    if (
        not isinstance(slice_thickness_um, (int, float))
        or isinstance(slice_thickness_um, bool)
        or slice_thickness_um <= 0
    ):
        raise ValueError(
            f"slice_thickness_um must be a positive number, but "
            f"{slice_thickness_um!r} was provided."
        )


class SectioningAxis(Enum):
    """The sectioning direction. The one definition; `types` re-exports it.

    The slice loop supports ``Z`` and the two Y directions. ``Z`` is laser-style
    sectioning: the stage Z move (with its Y part for a pre-tilted sample)
    brings the cut face back, so the face recedes along the top-surface normal.
    ``Y_POS`` and ``Y_NEG`` are zero-pre-tilt sectioning: the face recedes along
    stage +Y or -Y. ``X_POS`` and ``X_NEG`` are parsed and rejected as not
    implemented. ``FIB_SS`` is a retired name that every version rejects.
    """

    X_POS = "X+"
    X_NEG = "X-"
    Y_POS = "Y+"
    Y_NEG = "Y-"
    Z = "Z"
    FIB_SS = "FIB_SS"


def cut_axis_check(
    *,
    axis_value: str,
    pre_tilt_deg: float,
) -> SectioningAxis:
    """Validate ``sectioning_axis`` against the pre-tilt.

    Returns the :class:`SectioningAxis`. The rules (user, 2026-12-04):

    - ``Z`` supports any pre-tilt. It is the verified laser path.
    - ``Y+`` and ``Y-`` need zero pre-tilt. A pre-tilted Y cut would also need a
      Z move, which is not wanted for thin slices. Every ``stage_update_mode``
      is allowed; the stage part of the advance moves Y (:func:`y_move_um`).
    - ``X+`` and ``X-`` are not implemented.

    Every rule raises ``ValueError`` here, at validation, so no run starts with
    an unsupported combination.
    """

    if axis_value in ("X+", "X-"):
        raise ValueError(
            f"sectioning_axis '{axis_value}' is not implemented. Use 'Z', 'Y+', "
            "or 'Y-'."
        )
    try:
        axis = SectioningAxis(axis_value)
    except ValueError:
        axis = None
    if axis not in (SectioningAxis.Z, SectioningAxis.Y_POS, SectioningAxis.Y_NEG):
        raise ValueError(
            f"Unsupported sectioning_axis {axis_value!r}. Use 'Z', 'Y+', or 'Y-'."
        )
    if axis is not SectioningAxis.Z and pre_tilt_deg != 0.0:
        raise ValueError(
            f"sectioning_axis '{axis.value}' needs pre_tilt_deg 0.0, but "
            f"{pre_tilt_deg!r} was provided. A pre-tilted Y cut would also need a "
            "Z move. Use sectioning_axis 'Z' for a pre-tilted sample."
        )
    return axis


def mode_support_check(*, mode: StageUpdateMode) -> None:
    """Raise ``ValueError`` for a ``stage_update_mode`` that cannot run yet.

    ``interval`` parses and has tested advance math, but its stage moves have
    no hardware check. Rejecting it at validation keeps a run from stopping at
    the first stage move.
    """

    if mode is StageUpdateMode.INTERVAL:
        raise ValueError(
            "stage_update_mode 'interval' is not supported yet. Use 'every_slice' "
            "or 'never'."
        )


def y_move_um(
    *,
    sectioning_axis: SectioningAxis,
    rotation_side_sign: int,
    stage_um: float,
) -> float:
    """Return the stage Y move, in microns, for a ``Y+`` or ``Y-`` cut.

    ``stage_um`` is the stage part ``S_n`` of the advance. ``rotation_side_sign``
    is ``s``: +1 for ``fsl_mill``, -1 for ``fib_mill``. The move in stage
    coordinates is ``-s * S_n`` for ``Y-`` and ``+s * S_n`` for ``Y+``. The
    ``Y-`` signs come from the minimum working example's ``stage.target_position``
    (``fsl_mill`` subtracts, ``fib_mill`` adds); ``Y+`` is the mirror image and
    has no hardware check. Rotating the stage 180 degrees flips the stage Y
    axis against the chamber, so ``s`` flips the move.
    """

    if sectioning_axis is SectioningAxis.Y_NEG:
        direction = -1.0
    elif sectioning_axis is SectioningAxis.Y_POS:
        direction = 1.0
    else:
        raise ValueError(
            f"y_move_um needs a Y cut, but sectioning_axis is {sectioning_axis!r}."
        )
    if rotation_side_sign not in (-1, 1):
        raise ValueError(
            f"rotation_side_sign must be 1 or -1, but {rotation_side_sign!r} "
            "was provided."
        )
    return direction * rotation_side_sign * stage_um


def _face_normal_chamber(
    *,
    sectioning_axis: SectioningAxis,
    pre_tilt_deg: float,
    stage_tilt_deg: float,
    rotation_side_sign: int,
) -> Tuple[float, float, float]:
    """Return the unit direction the cut face recedes, in the chamber frame.

    The chamber frame has +X out of the door, +Y toward the laser, and +Z
    toward the electron column. A stage vector ``(0, y, z)`` at tilt ``T``
    maps to ``(0, y cos T - z sin T, y sin T + z cos T)`` (the tilt is a
    right-hand rotation about +X).

    - ``Z``: the top-surface normal. In the stage frame it is
      ``(0, -s sin(phi), cos(phi))``, the direction of the verified +Z stage
      move. In the chamber frame it makes the signed angle
      ``alpha = s * phi + T`` with +Z, so it is ``(0, -sin(alpha), cos(alpha))``.
    - ``Y_POS`` and ``Y_NEG``: stage ``+Y`` or ``-Y``. They need zero pre-tilt,
      because a pre-tilted Y cut would also need a Z move. The rotation side
      does not enter.
    """

    for name, value in (
        ("pre_tilt_deg", pre_tilt_deg),
        ("stage_tilt_deg", stage_tilt_deg),
    ):
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValueError(f"{name} must be a number, but {value!r} was provided.")
    if not isinstance(sectioning_axis, SectioningAxis):
        raise TypeError(
            f"sectioning_axis must be a SectioningAxis, not {type(sectioning_axis)}."
        )
    if sectioning_axis not in (
        SectioningAxis.Z,
        SectioningAxis.Y_POS,
        SectioningAxis.Y_NEG,
    ):
        raise ValueError(
            f"sectioning_axis '{sectioning_axis.value}' has no cut-face geometry. "
            "Use 'Z', 'Y+', or 'Y-'."
        )
    tilt_rad = math.radians(stage_tilt_deg)
    if sectioning_axis is SectioningAxis.Z:
        s = rotation_side_sign
        if not isinstance(s, int) or isinstance(s, bool) or s not in (1, -1):
            raise ValueError(
                f"rotation_side_sign must be 1 (fsl_mill) or -1 (fib_mill), but "
                f"{s!r} was provided."
            )
        alpha_rad = math.radians(s * pre_tilt_deg + stage_tilt_deg)
        return (0.0, -math.sin(alpha_rad), math.cos(alpha_rad))
    if pre_tilt_deg != 0.0:
        raise ValueError(
            f"sectioning_axis '{sectioning_axis.value}' needs pre_tilt_deg 0.0, "
            f"but {pre_tilt_deg!r} was provided. A pre-tilted Y cut would also "
            "need a Z move. Use sectioning_axis 'Z' for a pre-tilted sample."
        )
    sign = 1.0 if sectioning_axis is SectioningAxis.Y_POS else -1.0
    return (0.0, sign * math.cos(tilt_rad), sign * math.sin(tilt_rad))


def wd_change_per_advance(
    *,
    sectioning_axis: SectioningAxis,
    pre_tilt_deg: float,
    stage_tilt_deg: float,
    rotation_side_sign: int = 1,
) -> float:
    """Return k, the electron-beam WD change per unit advance of the cut face.

    ``k = |a . b|``, where ``a`` is the direction the face recedes
    (:func:`_face_normal_chamber`) and ``b = (0, 0, -1)`` is the electron beam.

    - ``Z``: ``k = |cos(alpha)|`` with ``alpha = s * pre_tilt_deg + stage_tilt_deg``.
    - ``Y_POS``, ``Y_NEG`` (``pre_tilt_deg`` must be 0): ``k = |sin(stage_tilt_deg)|``.

    ``rotation_side_sign`` is +1 for ``fsl_mill`` and -1 for ``fib_mill``, the
    sign the verified +Z stage move uses for Y. It matters only for ``Z``.

    k is never negative: the electron beam sees the cut face only from the open
    trench side, so the face recedes away from the beam and the working distance
    grows. The user confirmed this sign on hardware for a FIB-only cut
    (2026-12-03). The Z-axis value follows from the same geometry and has not
    been measured. The derivation is on ``dev/stage_update_design.md``.
    Units: degrees in, mm per mm out.
    """

    face = _face_normal_chamber(
        sectioning_axis=sectioning_axis,
        pre_tilt_deg=pre_tilt_deg,
        stage_tilt_deg=stage_tilt_deg,
        rotation_side_sign=rotation_side_sign,
    )
    return abs(face[2])


def scan_box_shift_um(
    *,
    beam_advance_um: float,
    sectioning_axis: SectioningAxis,
    pre_tilt_deg: float,
    stage_tilt_deg: float,
    rotation_side_sign: int = 1,
) -> float:
    """Return how far the cut face's top edge moves in the electron image, in um.

    The face recedes ``beam_advance_um`` along ``a`` (:func:`_face_normal_chamber`).
    The image shows the component perpendicular to the electron beam, with no
    tilt correction (user, 2026-12-04: the EBSD step is viewed uncorrected). With
    zero scan rotation that component is along chamber Y, so the shift is
    ``B * |a_Y|``. The result is a magnitude. The sign is not derived yet
    (design page, EBSD scan-box shift, check A).

    UNVERIFIED on hardware: the sign, and that EDAX places its scan box in this
    image frame (hardware check 7b). Nothing calls this function in the slice
    loop yet.

    Raises ``ValueError`` when ``beam_advance_um`` is negative.
    """

    if (
        not isinstance(beam_advance_um, (int, float))
        or isinstance(beam_advance_um, bool)
        or beam_advance_um < 0
    ):
        raise ValueError(
            f"beam_advance_um must be a number of 0 or greater, but "
            f"{beam_advance_um!r} was provided."
        )
    face = _face_normal_chamber(
        sectioning_axis=sectioning_axis,
        pre_tilt_deg=pre_tilt_deg,
        stage_tilt_deg=stage_tilt_deg,
        rotation_side_sign=rotation_side_sign,
    )
    return beam_advance_um * abs(face[1])


class LineFit(NamedTuple):
    """Least-squares line ``y = slope * x + intercept`` and its worst miss."""

    slope: float
    intercept: float
    max_abs_residual: float


def line_fit(*, x: Sequence[float], y: Sequence[float]) -> LineFit:
    """Fit ``y`` against ``x`` by ordinary least squares.

    The hardware check scripts use it to turn logged rows into one number:
    the slope of autofocus WD against beam advance (compare ``k``), and of
    the alignment residual against beam advance (compare ``|cos(alpha)|``).
    Needs at least 2 points and 2 distinct ``x`` values.
    """

    if len(x) != len(y):
        raise ValueError(f"x has {len(x)} points but y has {len(y)}.")
    count = len(x)
    if count < 2:
        raise ValueError(f"A line fit needs at least 2 points, but got {count}.")
    mean_x = math.fsum(x) / count
    mean_y = math.fsum(y) / count
    spread_x = math.fsum((xi - mean_x) ** 2 for xi in x)
    if spread_x == 0.0:
        raise ValueError("A line fit needs at least 2 distinct x values.")
    slope = math.fsum((xi - mean_x) * (yi - mean_y) for xi, yi in zip(x, y)) / spread_x
    intercept = mean_y - slope * mean_x
    worst = max(abs(yi - (slope * xi + intercept)) for xi, yi in zip(x, y))
    return LineFit(slope=slope, intercept=intercept, max_abs_residual=worst)


# --- YAML configuration (config_file_version 1.3) ---------------------------

_PATTERN_ADVANCE_KEYS = ("axis", "sign")


def stage_update_parse(
    *,
    mode_value: Any,
    interval_um: Any,
    slice_thickness_um: float,
) -> Tuple[StageUpdateMode, Optional[float]]:
    """Validate ``general.stage_update_mode`` and ``stage_update_interval_um``.

    ``mode_value`` ``None`` means ``every_slice``, the behavior of files at
    versions 1.0 to 1.2. ``interval_um`` is required for ``interval``, must be
    a whole multiple of ``slice_thickness_um``, and must be ``None`` otherwise.
    """

    if mode_value is None:
        mode = StageUpdateMode.EVERY_SLICE
    else:
        valid = [m.value for m in StageUpdateMode]
        if mode_value not in valid:
            raise ValueError(
                f"Unsupported stage_update_mode of {mode_value!r}. "
                f"Supported values: {valid}."
            )
        mode = StageUpdateMode(mode_value)

    if mode is StageUpdateMode.INTERVAL:
        if interval_um is None:
            raise ValueError(
                "stage_update_interval_um is required when stage_update_mode is "
                "'interval'."
            )
        interval_slices(slice_thickness_um=slice_thickness_um, interval_um=interval_um)
        return mode, float(interval_um)

    if interval_um is not None:
        raise ValueError(
            f"stage_update_interval_um must be null when stage_update_mode is "
            f"'{mode.value}', but {interval_um!r} was provided."
        )
    return mode, None


def pattern_advance_parse(
    *,
    settings: Optional[Dict[str, Any]],
    mode: StageUpdateMode,
    pattern_is_box: bool,
    step_name: str,
) -> Optional[PatternAdvance]:
    """Validate a FIB step's ``mill.pattern.advance`` dictionary.

    Required for ``never`` and ``interval``, where ``axis`` and ``sign`` must be
    given explicitly. Optional for ``every_slice``, where a missing
    block means ``PatternAdvance()`` (``y``, ``+1``). A ``selected_area`` pattern (``pattern_is_box`` false)
    cannot advance: the block must be absent, and ``never`` or ``interval``
    raises ``ValueError``. Returns ``None`` for a ``selected_area`` pattern.
    """

    where = f"In step '{step_name}', mill.pattern.advance"
    moving = mode is not StageUpdateMode.EVERY_SLICE
    given = settings is not None and not (
        isinstance(settings, dict) and all(v is None for v in settings.values())
    )

    if not pattern_is_box:
        if moving:
            raise ValueError(
                f"In step '{step_name}', a selected_area pattern cannot advance, so "
                f"stage_update_mode '{mode.value}' is not supported for this step. "
                "Use a rectangle, regular_cross_section, or cleaning_cross_section "
                "pattern, or stage_update_mode 'every_slice'."
            )
        if given:
            raise ValueError(
                f"{where} is not allowed for a selected_area pattern. Remove it."
            )
        return None

    if not given:
        if moving:
            raise ValueError(
                f"{where} is required when stage_update_mode is '{mode.value}'. "
                "Give at least axis and sign."
            )
        return PatternAdvance()

    if not isinstance(settings, dict):
        raise ValueError(f"{where} must be a mapping, not {type(settings).__name__}.")
    unknown = sorted(set(settings) - set(_PATTERN_ADVANCE_KEYS))
    if unknown:
        raise ValueError(
            f"{where} has unknown keys {unknown}. Allowed keys: "
            f"{list(_PATTERN_ADVANCE_KEYS)}."
        )

    axis_value = settings.get("axis")
    sign = settings.get("sign")
    if moving and (axis_value is None or sign is None):
        raise ValueError(
            f"{where} needs explicit axis and sign when stage_update_mode is "
            f"'{mode.value}'."
        )
    defaults = PatternAdvance()
    if axis_value is None:
        axis = defaults.axis
    else:
        valid_axes = [a.value for a in PatternAxis]
        if axis_value not in valid_axes:
            raise ValueError(
                f"{where}.axis must be one of {valid_axes}, but {axis_value!r} "
                "was provided."
            )
        axis = PatternAxis(axis_value)
    if sign is None:
        sign = defaults.sign
    if not isinstance(sign, int) or isinstance(sign, bool) or sign not in (1, -1):
        raise ValueError(f"{where}.sign must be 1 or -1, but {sign!r} was provided.")
    return PatternAdvance(axis=axis, sign=sign)
