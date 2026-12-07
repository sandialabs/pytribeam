#!/usr/bin/python3
"""Turn a finished run's h5 log into the numbers the hardware checks compare.

The module reads the `Autofocus` and `Alignment` datasets that the slice loop
writes, fits a line against the beam-side advance, and prints the slope next to
the value the geometry predicts. It does not touch the microscope and does not
import AutoScript, so it runs on any machine that has the log file.

Run it from a terminal:

    python -m pytribeam.check autofocus log.h5 --step 2 --name sem_face \\
        --axis-cut Y- --pre-tilt-deg 0 --tilt-deg 20 --side fsl_mill
    python -m pytribeam.check alignment log.h5 --step 2 --name sem_face \\
        --thickness-um 0.05 --hfw-mm 0.2 --width-px 1536 \\
        --axis-cut Y- --pre-tilt-deg 0 --tilt-deg 20 --side fsl_mill
"""

__all__ = [
    "AUTOFOCUS_DATASET_NAME",
    "ALIGNMENT_DATASET_NAME",
    "SlopeCheck",
    "autofocus_slope_check",
    "alignment_slope_check",
]

import argparse
import math
from pathlib import Path
from typing import NamedTuple, Optional

import h5py

import pytribeam.advance as advance

# These repeat `Constants.autofocus_dataset_name` and
# `Constants.alignment_dataset_name`. `constants` imports AutoScript through
# `types`, so this module cannot import it. `tests/test_check.py` compares the
# copies with `Constants` in the simulated tier.
AUTOFOCUS_DATASET_NAME = "Autofocus"
ALIGNMENT_DATASET_NAME = "Alignment"


class SlopeCheck(NamedTuple):
    """A fitted slope next to the value the geometry predicts.

    `slope` and `expected` share one unit, named in `unit`. `intercept` is the
    fitted value at zero advance, in the unit of the fitted quantity (um of WD
    or um of image shift). `points` is the number of slices fitted.
    `max_abs_residual` is the worst miss of the line, in the same unit.
    """

    slope: float
    expected: float
    unit: str
    points: int
    max_abs_residual: float
    intercept: float = 0.0


def _rows(*, log_filepath: Path, step_number: int, step_name: str, dataset: str):
    location = f"{step_number:02d}_{step_name}/{dataset}"
    with h5py.File(log_filepath, "r") as file:
        if location not in file:
            raise ValueError(f"'{location}' is not in {log_filepath}.")
        return file[location][()]


def autofocus_slope_check(
    *,
    log_filepath: Path,
    step_number: int,
    step_name: str,
    sectioning_axis: str,
    pre_tilt_deg: float,
    stage_tilt_deg: float,
    rotation_side_sign: int,
) -> SlopeCheck:
    """Fit the logged WD (mm) against the beam advance (um), in mm per mm.

    The expected slope is `advance.face_geometry(...).wd_per_advance`,
    cos(alpha): the WD change of one point of the material per unit advance.
    Run it on a step with `track_cut_face: false`, so autofocus measures the
    whole change. Compare the two to settle status-page open question 3.
    """

    rows = _rows(
        log_filepath=log_filepath,
        step_number=step_number,
        step_name=step_name,
        dataset=AUTOFOCUS_DATASET_NAME,
    )
    advance_um = [float(r["Beam Advance"]) for r in rows]
    wd_um = [float(r["WD"]) * 1000.0 for r in rows]  # mm to um
    fit = advance.line_fit(x=advance_um, y=wd_um)
    expected = advance.face_geometry(
        sectioning_axis=advance.SectioningAxis(sectioning_axis),
        pre_tilt_deg=pre_tilt_deg,
        stage_tilt_deg=stage_tilt_deg,
        rotation_side_sign=rotation_side_sign,
    ).wd_per_advance
    return SlopeCheck(
        slope=fit.slope,
        expected=expected,
        unit="um of WD per um of advance",
        points=len(rows),
        max_abs_residual=fit.max_abs_residual,
        intercept=fit.intercept,
    )


def alignment_slope_check(
    *,
    log_filepath: Path,
    step_number: int,
    step_name: str,
    slice_thickness_um: float,
    pixel_size_um: float,
    sectioning_axis: str,
    pre_tilt_deg: float,
    stage_tilt_deg: float,
    rotation_side_sign: int,
    axis: str = "y",
) -> SlopeCheck:
    """Fit the logged residual (um) along one image axis against the advance.

    Use it on a measure-only run (`use_beam_shift: false`), so the residual is
    the whole recession seen in the image. The advance for slice n is
    (n - 1) * t, valid for `stage_update_mode: never`. The expected slope is
    `advance.face_geometry(...).image_shift_per_advance`, sin(alpha), the
    in-image shift. The sign of the fitted slope is the image direction,
    which is not derived.
    """

    if axis not in ("x", "y"):
        raise ValueError(f"axis must be 'x' or 'y', but {axis!r} was provided.")
    rows = _rows(
        log_filepath=log_filepath,
        step_number=step_number,
        step_name=step_name,
        dataset=ALIGNMENT_DATASET_NAME,
    )
    column = "Residual X" if axis == "x" else "Residual Y"
    advance_um = [(int(r["Slice"]) - 1) * slice_thickness_um for r in rows]
    residual_um = [float(r[column]) * pixel_size_um for r in rows]
    fit = advance.line_fit(x=advance_um, y=residual_um)
    expected = abs(
        advance.face_geometry(
            sectioning_axis=advance.SectioningAxis(sectioning_axis),
            pre_tilt_deg=pre_tilt_deg,
            stage_tilt_deg=stage_tilt_deg,
            rotation_side_sign=rotation_side_sign,
        ).image_shift_per_advance
    )
    return SlopeCheck(
        slope=fit.slope,
        expected=expected,
        unit="um of image shift per um of advance",
        points=len(rows),
        max_abs_residual=fit.max_abs_residual,
        intercept=fit.intercept,
    )


def _report(check: SlopeCheck, *, label: str, sign_matters: bool) -> str:
    ratio = abs(check.slope) / check.expected if check.expected else math.nan
    lines = [
        f"{label}: {check.points} slices fitted",
        f"  measured slope : {check.slope:+.4f} ({check.unit})",
        f"  predicted      : {check.expected:.4f}",
        f"  intercept at zero advance = {check.intercept:+.4g} um",
        f"  |measured| / predicted = {ratio:.3f}",
        f"  worst miss of the line = {check.max_abs_residual:.4g}",
    ]
    if sign_matters:
        lines.append(
            "  sign of the slope is the image direction: record it on the status page."
        )
    return "\n".join(lines)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m pytribeam.check",
        description="Compare a run's h5 log with the geometry's prediction.",
    )
    parser.add_argument("kind", choices=("autofocus", "alignment"))
    parser.add_argument("log", type=Path, help="the experiment .h5 log")
    parser.add_argument("--step", type=int, required=True, help="step number")
    parser.add_argument("--name", required=True, help="step name")
    parser.add_argument(
        "--axis-cut",
        choices=["Z", "Y+", "Y-"],
        required=True,
        help="the general sectioning_axis of the run",
    )
    parser.add_argument("--pre-tilt-deg", type=float, required=True)
    parser.add_argument("--tilt-deg", type=float, required=True, help="step T")
    parser.add_argument("--side", choices=["fib_mill", "fsl_mill"], required=True)
    parser.add_argument("--thickness-um", type=float, help="alignment only")
    parser.add_argument("--hfw-mm", type=float, help="alignment only")
    parser.add_argument("--width-px", type=int, help="alignment only")
    parser.add_argument("--axis", choices=("x", "y"), default="y")
    return parser


def main(argv: Optional[list] = None) -> None:
    """Print the check named on the command line."""

    args = _parser().parse_args(argv)
    side = advance.rotation_side_sign(rotation_side=args.side)
    if args.kind == "autofocus":
        check = autofocus_slope_check(
            log_filepath=args.log,
            step_number=args.step,
            step_name=args.name,
            sectioning_axis=args.axis_cut,
            pre_tilt_deg=args.pre_tilt_deg,
            stage_tilt_deg=args.tilt_deg,
            rotation_side_sign=side,
        )
        print(_report(check, label="Autofocus WD vs advance", sign_matters=False))
        return
    missing = [
        flag
        for flag, value in (
            ("--thickness-um", args.thickness_um),
            ("--hfw-mm", args.hfw_mm),
            ("--width-px", args.width_px),
        )
        if value is None
    ]
    if missing:
        raise SystemExit(f"alignment needs {', '.join(missing)}.")
    check = alignment_slope_check(
        log_filepath=args.log,
        step_number=args.step,
        step_name=args.name,
        slice_thickness_um=args.thickness_um,
        pixel_size_um=args.hfw_mm * 1000.0 / args.width_px,
        sectioning_axis=args.axis_cut,
        pre_tilt_deg=args.pre_tilt_deg,
        stage_tilt_deg=args.tilt_deg,
        rotation_side_sign=side,
        axis=args.axis,
    )
    print(_report(check, label="Alignment residual vs advance", sign_matters=True))


if __name__ == "__main__":
    main()
