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

from enum import Enum
from typing import NamedTuple, Optional

__all__ = [
    "StageUpdateMode",
    "PatternAxis",
    "AdvanceSplit",
    "PatternAdvance",
    "PatternOffset",
    "interval_slices",
    "split",
    "pattern_offset_um",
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
    field-of-view center, +y up). ``offset_slices`` adds that many slice
    thicknesses to every slice's advance.
    """

    axis: PatternAxis = PatternAxis.Y
    sign: int = 1
    offset_slices: int = 0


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


def pattern_offset_um(
    *,
    advance_split: AdvanceSplit,
    slice_thickness_um: float,
    pattern_advance: PatternAdvance,
) -> PatternOffset:
    """Return the nominal FIB pattern-center offset for one slice.

    The offset is ``sign * (B_n + offset_slices * t)`` along the advance axis,
    where ``B_n`` is the beam part of the advance. The alignment residual is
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
    offset_slices = pattern_advance.offset_slices
    if (
        not isinstance(offset_slices, int)
        or isinstance(offset_slices, bool)
        or offset_slices < 0
    ):
        raise ValueError(
            f"pattern advance offset_slices must be an integer of 0 or greater, "
            f"but {offset_slices!r} was provided."
        )
    if not isinstance(pattern_advance.axis, PatternAxis):
        raise TypeError(
            f"pattern advance axis must be a PatternAxis, not "
            f"{type(pattern_advance.axis)}."
        )

    slices = advance_split.beam_slices + offset_slices
    distance_um = pattern_advance.sign * slices * slice_thickness_um
    if pattern_advance.axis is PatternAxis.X:
        return PatternOffset(dx_um=distance_um, dy_um=0.0)
    return PatternOffset(dx_um=0.0, dy_um=distance_um)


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
