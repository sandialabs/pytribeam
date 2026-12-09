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
    "rotation_side_sign",
    "FaceGeometry",
    "face_geometry",
    "CutFaceSettings",
    "CutFaceTrack",
    "track_cut_face_parse",
    "box_sign_parse",
    "cut_face_track",
    "cut_face_summary_compose",
    "LineFit",
    "line_fit",
    "stage_update_parse",
    "pattern_advance_parse",
]

# cos(alpha) below this counts as an edge-on face (the face plane contains the
# electron beam to within 0.06 degrees). The EDAX box shift divides by
# cos(alpha), so it is unbounded there. The value is arbitrary; any usable
# imaging geometry is far from it.
EDGE_ON_COS_MIN = 1e-3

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

    The slice loop supports ``Z`` and ``Y-``. ``Z`` is laser-style
    sectioning: the stage Z move (with its Y part for a pre-tilted sample)
    brings the cut face back, so the face recedes along the top-surface normal.
    ``Y_NEG`` is zero-pre-tilt sectioning: the face recedes along stage -Y.
    ``Y_POS`` keeps its geometry and stage-move code, but validation rejects it
    as not implemented, because its stage sign has no hardware check (user,
    2026-12-08). ``X_POS`` and ``X_NEG`` are parsed and rejected as not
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
    - ``Y-`` needs zero pre-tilt. A pre-tilted Y cut would also need a Z move,
      which is not wanted for thin slices. Every ``stage_update_mode`` is
      allowed; the stage part of the advance moves Y (:func:`y_move_um`).
    - ``Y+``, ``X+`` and ``X-`` are not implemented. ``Y+`` is the mirror image
      of ``Y-``, and its stage sign has no hardware check (user, 2026-12-08).

    Every rule raises ``ValueError`` here, at validation, so no run starts with
    an unsupported combination.
    """

    if axis_value in ("X+", "X-", "Y+"):
        raise ValueError(
            f"sectioning_axis '{axis_value}' is not implemented. Use 'Z' or 'Y-'."
        )
    try:
        axis = SectioningAxis(axis_value)
    except ValueError:
        axis = None
    if axis not in (SectioningAxis.Z, SectioningAxis.Y_NEG):
        raise ValueError(
            f"Unsupported sectioning_axis {axis_value!r}. Use 'Z' or 'Y-'."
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


def rotation_side_sign(*, rotation_side: str) -> int:
    """Return ``s``: +1 for ``fsl_mill``, -1 for ``fib_mill``.

    ``s`` is the sign of the pre-tilt seen at the step's R orientation. It is
    the one map from a ``rotation_side`` value to a sign. ``stage``, ``factory``,
    and ``check`` call it. Raises ``NotImplementedError`` for ``ebeam_normal``
    and any other value, which have no sign.
    """

    signs = {"fsl_mill": 1, "fib_mill": -1}
    if rotation_side not in signs:
        raise NotImplementedError(
            f"RotationSide '{rotation_side}' has no sign. Use fsl_mill or fib_mill."
        )
    return signs[rotation_side]


def _face_outward_normal_chamber(
    *,
    sectioning_axis: SectioningAxis,
    pre_tilt_deg: float,
    stage_tilt_deg: float,
    rotation_side_sign: int,
) -> Tuple[float, float, float]:
    """Return the cut-face normal that points out of the sample, chamber frame.

    The chamber frame has +X out of the door, +Y toward the laser, and +Z
    toward the electron column. A stage vector ``(0, y, z)`` at tilt ``T``
    maps to ``(0, y cos T - z sin T, y sin T + z cos T)`` (the tilt is a
    right-hand rotation about +X). The face recedes along minus this normal.

    - ``Z``: the top-surface normal. In the stage frame it is
      ``(0, -s sin(phi), cos(phi))``, the direction of the verified +Z stage
      move. In the chamber frame it is ``(0, -sin(alpha), cos(alpha))`` with
      ``alpha = s * phi + T``.
    - ``Y_POS`` and ``Y_NEG``: the face is perpendicular to an unpre-tilted
      top surface and recedes along stage Y. The guide defines
      ``alpha = 90 - T`` for both, so the normal is
      ``(0, -sin(alpha), cos(alpha)) = (0, -cos T, sin T)``. They need zero
      pre-tilt, because a pre-tilted Y cut would also need a Z move. The
      rotation side does not enter. The sign of ``alpha`` for a Y face has no
      hardware check.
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
    return (0.0, -math.cos(tilt_rad), math.sin(tilt_rad))


class FaceGeometry(NamedTuple):
    """How the receding cut face looks to the electron beam, per unit advance.

    The face recedes ``t`` along its normal each slice. Following one point of
    the material (the derivation is on ``dev/stage_update_design.md``,
    "Cut-face tracking"):

    - ``face_angle_deg``: the signed angle ``alpha`` from the electron beam
      (chamber +Z) to the outward face normal, positive toward chamber -Y.
      For ``Z`` it equals ``s * pre_tilt_deg + T``. 0 is face-on; 70 is the
      EBSD geometry of the FIB-only example. ``|alpha| >= 90`` means the beam
      cannot see the face.
    - ``wd_per_advance``: ``cos(alpha)``, um of working-distance increase per
      um of advance. Negative when the beam cannot see the face.
    - ``image_shift_per_advance``: ``sin(alpha)``, um of shift across the
      image per um of advance, with zero scan rotation.
    - ``box_y_per_advance``: ``-tan(alpha)``, um of EDAX ``y_start_um`` change
      per um of advance. EDAX places the box in a tilt-corrected frame, so the
      image shift is divided by ``cos(alpha)``; the minus sign moves the box
      up (EDAX ``-y``), back onto the same material. Signed infinity for an
      edge-on face (``|cos(alpha)| < EDGE_ON_COS_MIN``).
    """

    face_angle_deg: float
    wd_per_advance: float
    image_shift_per_advance: float
    box_y_per_advance: float


def face_geometry(
    *,
    sectioning_axis: SectioningAxis,
    pre_tilt_deg: float,
    stage_tilt_deg: float,
    rotation_side_sign: int,
) -> FaceGeometry:
    """Return the :class:`FaceGeometry` of a step's view of the cut face.

    - ``Z``: ``alpha = s * pre_tilt_deg + stage_tilt_deg``. This covers laser
      sectioning and the static FIB geometry, where the ion beam runs parallel
      to the pre-tilted plane (the FIB-only minimum working example: pre-tilt
      36 deg, EBSD at T = 34 deg with fsl_mill, alpha = 70 deg).
    - ``Y_POS``, ``Y_NEG``: ``alpha = 90 - T``. ``rotation_side_sign`` does
      not enter.

    ``rotation_side_sign`` is ``s`` from :func:`rotation_side_sign`.
    Units: degrees in.
    """

    normal = _face_outward_normal_chamber(
        sectioning_axis=sectioning_axis,
        pre_tilt_deg=pre_tilt_deg,
        stage_tilt_deg=stage_tilt_deg,
        rotation_side_sign=rotation_side_sign,
    )
    cos_alpha = normal[2]
    sin_alpha = -normal[1]
    if abs(cos_alpha) < EDGE_ON_COS_MIN:
        box = math.copysign(math.inf, -sin_alpha)
    else:
        box = -sin_alpha / cos_alpha
    return FaceGeometry(
        face_angle_deg=math.degrees(math.atan2(sin_alpha, cos_alpha)),
        wd_per_advance=cos_alpha,
        image_shift_per_advance=sin_alpha,
        box_y_per_advance=box,
    )


class LineFit(NamedTuple):
    """Least-squares line ``y = slope * x + intercept`` and its worst miss."""

    slope: float
    intercept: float
    max_abs_residual: float


def line_fit(*, x: Sequence[float], y: Sequence[float]) -> LineFit:
    """Fit ``y`` against ``x`` by ordinary least squares.

    The hardware check scripts use it to turn logged rows into one number:
    the slope of autofocus WD against beam advance (compare
    ``FaceGeometry.wd_per_advance``), and of the alignment residual against
    beam advance (compare ``FaceGeometry.image_shift_per_advance``).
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


class CutFaceSettings(NamedTuple):
    """How a step follows the receding cut face (``track_cut_face``, 1.3).

    ``factory`` fills it. ``enabled`` comes from ``step_general.track_cut_face``
    (default true for electron-beam image, EBSD, and EDS steps). The factors
    come from :class:`FaceGeometry`:

    - ``face_angle_deg``: for the pre-flight printout; ``None`` when the
      geometry cannot be computed and the correction is zero anyway
      (``every_slice``).
    - ``wd_per_advance``: ``cos(alpha)``, um of WD per um of beam-side advance.
    - ``box_y_per_advance``: ``-tan(alpha)``, um of EDAX ``y_start_um`` per um
      of beam-side advance; ``None`` for a step without a tracked EDAX box.
    """

    enabled: bool = False
    face_angle_deg: Optional[float] = None
    wd_per_advance: float = 0.0
    box_y_per_advance: Optional[float] = None


class CutFaceTrack(NamedTuple):
    """One slice's cut-face correction, in microns.

    ``wd_change_um`` is added to the configured working distance.
    ``box_y_shift_um`` is added to the EDAX ``y_start_um`` (negative: the box
    moves up), or ``None`` without a tracked box. Both are 0 when the
    beam-side advance is 0 (``every_slice``).
    """

    beam_advance_um: float
    wd_change_um: float
    box_y_shift_um: Optional[float]


def track_cut_face_parse(*, value: Any, step_name: str) -> Optional[bool]:
    """Validate ``step_general.track_cut_face``: ``None``, ``True``, or ``False``.

    ``None`` means the key is absent, and ``factory`` applies the default for
    the step type. The checks that need the step are in ``factory``.
    """

    if value is None or isinstance(value, bool):
        return value
    raise ValueError(
        f"In step '{step_name}', step_general.track_cut_face must be true or "
        f"false, but {value!r} was provided."
    )


def box_sign_parse(*, value: Any, step_name: str) -> int:
    """Validate ``step_general.edax_box_sign`` (temporary): 1 or -1, default 1.

    The sign multiplies the derived EDAX ``y_start_um`` shift. ``1`` keeps the
    derived ``-B_n * tan(alpha)`` (the box moves toward -y). ``-1`` gives
    ``+B_n * tan(alpha)`` (toward +y). Hardware decides which one is right.
    """

    if value is None:
        return 1
    if not isinstance(value, int) or isinstance(value, bool) or value not in (1, -1):
        raise ValueError(
            f"In step '{step_name}', step_general.edax_box_sign must be 1 or -1, "
            f"but {value!r} was provided."
        )
    return value


def cut_face_track(
    *, settings: CutFaceSettings, beam_advance_um: float
) -> CutFaceTrack:
    """Return one slice's WD change and EDAX box shift for a beam-side advance.

    ``beam_advance_um`` is ``B_n`` from :func:`split`: 0 for ``every_slice``,
    so the working distance and the box stay at their configured values.
    WD change ``= B_n * cos(alpha)``; box shift ``= -B_n * tan(alpha)``.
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
    if not settings.enabled:
        return CutFaceTrack(
            beam_advance_um=float(beam_advance_um),
            wd_change_um=0.0,
            box_y_shift_um=None,
        )
    box = None
    if settings.box_y_per_advance is not None:
        box = beam_advance_um * settings.box_y_per_advance if beam_advance_um else 0.0
    return CutFaceTrack(
        beam_advance_um=float(beam_advance_um),
        wd_change_um=beam_advance_um * settings.wd_per_advance,
        box_y_shift_um=box,
    )


def cut_face_summary_compose(
    *,
    step_name: str,
    settings: CutFaceSettings,
    slice_thickness_um: float,
    mode: StageUpdateMode,
) -> Optional[str]:
    """Return the pre-flight line that states how a step follows the cut face.

    Returns ``None`` when the step does not track the face. The line gives the
    face angle and the per-slice WD and box change, so a wrong
    ``rotation_side`` or ``pre_tilt_deg`` shows up before the run.
    """

    if not settings.enabled:
        return None
    if mode is StageUpdateMode.EVERY_SLICE:
        angle = (
            ""
            if settings.face_angle_deg is None
            else f"face angle {settings.face_angle_deg:.4g} deg; "
        )
        return (
            f"Step '{step_name}' cut face: {angle}the stage takes up the advance "
            "(every_slice), so the WD and the EDAX box stay at their configured "
            "values."
        )
    parts = [
        f"Step '{step_name}' cut face: face angle "
        f"{settings.face_angle_deg:.4g} deg from the electron beam",
        f"WD {settings.wd_per_advance * slice_thickness_um * 1e3:+.4g} nm per "
        f"{slice_thickness_um:.4g} um slice",
    ]
    if settings.box_y_per_advance is not None:
        parts.append(
            f"EDAX y_start_um "
            f"{settings.box_y_per_advance * slice_thickness_um * 1e3:+.4g} nm per slice"
        )
    return "; ".join(parts) + "."
