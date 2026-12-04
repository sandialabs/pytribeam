#!/usr/bin/python3
"""FIB-only serial sectioning workflow (bridge until the loops merge).

This module runs the thin-slicing workflow for ``stage_update_mode: never``:
the stage stays put, the FIB pattern advances, and template-matching alignment
holds the field of view. The GUI runner dispatches ``never`` experiments here.
Block 6 folds it into :mod:`pytribeam.workflow` and deletes this file.

Design notes
------------
- The alignment loop, its sign conventions, and its result checks live in
  :mod:`pytribeam.alignment`. This module supplies the hardware: it takes the
  alignment image through ``image.image_operation`` and reads and writes the
  beam shift through :mod:`pytribeam.image`.
- Each alignment run is logged to the step's ``Alignment`` h5 dataset before the
  result is checked, so a failed run leaves a row.
- The FIB pattern advance and the residual pattern shift are applied here to a
  copy of the step's pattern geometry.
- Python 3.8 compatible.
"""

__all__ = [
    "FIBSSControlSettings",
    "image_settings_for_alignment_step",
    "acquire_alignment_image",
    "perform_step_alignment",
    "perform_fibss_operation",
    "perform_fibss_step",
    "run_fib_ss_experiment_cli",
]


from pathlib import Path
from typing import NamedTuple, Optional, Tuple

import pytribeam.alignment as alignment
import pytribeam.constants as cs
import pytribeam.factory as factory
import pytribeam.fib as fib
import pytribeam.image as img
import pytribeam.insertable_devices as devices
import pytribeam.stage as stage
import pytribeam.types as tbt
import pytribeam.utilities as ut
import pytribeam.log as log
from pytribeam.image import read_beam_shift, set_beam_shift
from pytribeam.workflow import perform_operation, setup_experiment


class FIBSSControlSettings(NamedTuple):
    """FIB pattern advance for one FIB step, from ``mill.pattern.advance``.

    Block 5 removed the alignment fields: ``step.alignment_settings`` carries
    them. Block 6 replaces this record with ``advance.PatternAdvance``.
    """

    fib_pattern_advance_axis: str = "y"
    fib_pattern_advance_sign: float = 1.0
    fib_pattern_advance_offset_slices: int = 0  # first slice at original pattern center


def image_settings_for_alignment_step(step: tbt.Step) -> tbt.ImageSettings:
    """Return the image settings used to acquire alignment imagery for a step.

    This helper is what makes alignment step-wise and beam-agnostic:

    - IMAGE steps align using their own ``ImageSettings``.
    - FIB steps align using the embedded ion image settings in ``FIBSettings.image``.
    - Future operation types can opt in by exposing an ``image`` attribute.

    Keeping this logic centralized avoids a long chain of type checks throughout
    the workflow loop and gives factory validation one clear behavior to enforce.
    """

    operation_settings = step.operation_settings
    if isinstance(operation_settings, tbt.ImageSettings):
        return operation_settings
    if isinstance(operation_settings, tbt.FIBSettings):
        return operation_settings.image
    image_settings = getattr(operation_settings, "image", None)
    if isinstance(image_settings, tbt.ImageSettings):
        return image_settings
    raise ValueError(
        f"Step '{step.name}' has template matching enabled but does not expose image settings."
    )


def shift_fib_pattern_center_um(
    fib_settings: tbt.FIBSettings,
    dx_um: float,
    dy_um: float,
) -> tbt.FIBSettings:
    """Return FIB settings with a box-like pattern center shifted in micrometers"""

    pattern = fib_settings.pattern
    geometry = pattern.geometry

    if not isinstance(
        geometry,
        (
            tbt.FIBRectanglePattern,
            tbt.FIBRegularCrossSection,
            tbt.FIBCleaningCrossSection,
        ),
    ):
        raise NotImplementedError(
            f"FIB pattern shifting is not implemented for geometry type {type(geometry)}."
        )

    shifted_geometry = shift_fib_box_geometry_um(
        geometry=geometry,
        dx_um=dx_um,
        dy_um=dy_um,
    )

    shifted_pattern = pattern._replace(geometry=shifted_geometry)
    return fib_settings._replace(pattern=shifted_pattern)


def nominal_fib_pattern_advance_um(
    slice_number: int,
    general_settings: tbt.GeneralSettings,
    control: FIBSSControlSettings,
) -> Tuple[float, float]:
    """Return nominal FIB pattern advance from slice number and slice thickness

    with fib_pattern_advance_offset_slices = 0:
        slice 1 advances by 0 * slice_thickness_um
        slice 2 advances by 1 * slice_thickness_um

    with fib_pattern_advance_offset_slices = 1:
        slice 1 advances by 1 * slice_thickness_um
        slice 2 advances by 2 * slice_thickness_um
    """

    advance_count = slice_number - 1 + control.fib_pattern_advance_offset_slices
    advance_um = (
        control.fib_pattern_advance_sign
        * advance_count
        * general_settings.slice_thickness_um
    )

    if control.fib_pattern_advance_axis.lower() == "x":
        return advance_um, 0.0
    if control.fib_pattern_advance_axis.lower() == "y":
        return 0.0, advance_um

    raise ValueError(
        "fib_pattern_advance_axis must be either 'x' or 'y', "
        f"but {control.fib_pattern_advance_axis!r} was provided."
    )


def shift_fib_box_geometry_um(geometry, dx_um: float, dy_um: float):
    """Return a shifted copy of a box-like FIB geometry object."""

    new_center = tbt.Point(
        x=geometry.center_um.x + dx_um,
        y=geometry.center_um.y + dy_um,
    )
    return geometry._replace(center_um=new_center)


def acquire_alignment_image(
    step: tbt.Step,
    general_settings: tbt.GeneralSettings,
    slice_number: int,
    iteration: int,
) -> Path:
    """Take one alignment image and return its saved path.

    The image uses the step's own image settings (a FIB step's ion image
    settings) and is saved as
    ``<exp_dir>/<step name>_alignment/<slice>_<iteration>.tif``, so every round
    leaves an audit trail. Alignment images skip autofocus and keep the
    configured working distance.
    """

    image_settings = image_settings_for_alignment_step(step)
    image_step = tbt.Step(
        type=tbt.StepType.IMAGE,
        name=f"{step.name}_alignment",
        number=step.number,
        frequency=step.frequency,
        stage=step.stage,
        operation_settings=image_settings,
    )
    img.image_operation(
        step=image_step,
        image_settings=image_settings,
        general_settings=general_settings,
        slice_number=slice_number,
        suffix=iteration,
        perform_autofocus=False,
    )
    return Path(general_settings.exp_dir).joinpath(
        image_step.name, f"{slice_number:04}_{iteration:02}.tif"
    )


def perform_step_alignment(
    step: tbt.Step,
    general_settings: tbt.GeneralSettings,
    microscope: tbt.Microscope,
    slice_number: int,
) -> Optional[alignment.AlignmentResult]:
    """Run, log, and check the step's alignment. Return ``None`` when disabled.

    The step must expose image settings (:func:`image_settings_for_alignment_step`).
    The result is logged before :func:`pytribeam.alignment.result_check` raises
    for a failed run.
    """

    settings = step.alignment_settings
    if not settings.enabled:
        return None

    image_settings = image_settings_for_alignment_step(step)
    beam = image_settings.beam

    def beam_shift_read():
        point = read_beam_shift(beam=beam, microscope=microscope)
        return (point.x, point.y)

    def beam_shift_write(x_m, y_m):
        set_beam_shift(beam=beam, microscope=microscope, shift=tbt.Point(x=x_m, y=y_m))

    result = alignment.run(
        settings=settings,
        image_acquire=lambda iteration: acquire_alignment_image(
            step=step,
            general_settings=general_settings,
            slice_number=slice_number,
            iteration=iteration,
        ),
        beam_shift_read=beam_shift_read,
        beam_shift_write=beam_shift_write,
        pixel_size_m=alignment.pixel_size_compute(
            hfw_mm=beam.settings.hfw_mm,
            width_px=image_settings.scan.resolution.width,
        ),
        slice_number=slice_number,
    )
    log.alignment(
        step_number=step.number,
        step_name=step.name,
        slice_number=slice_number,
        log_filepath=general_settings.log_filepath,
        result=result,
    )
    return alignment.result_check(
        result=result, step_name=step.name, slice_number=slice_number
    )


def shift_fib_pattern_for_slice(
    fib_settings: tbt.FIBSettings,
    general_settings: tbt.GeneralSettings,
    slice_number: int,
    control: FIBSSControlSettings,
    alignment_result: Optional[alignment.AlignmentResult],
    alignment_settings: alignment.AlignmentSettings,
) -> tbt.FIBSettings:
    """Apply the nominal slice advance plus the alignment residual to the pattern.

    The residual comes from :func:`pytribeam.alignment.pattern_shift_compute`,
    which is zero unless ``use_pattern_shift`` is true and raises when the
    residual exceeds ``max_residual_for_pattern_shift_um``.
    """

    dx_um, dy_um = nominal_fib_pattern_advance_um(
        slice_number=slice_number,
        general_settings=general_settings,
        control=control,
    )

    if alignment_result is not None:
        residual = alignment.pattern_shift_compute(
            settings=alignment_settings, result=alignment_result
        )
        dx_um += residual.dx_um
        dy_um += residual.dy_um

    return shift_fib_pattern_center_um(
        fib_settings=fib_settings,
        dx_um=dx_um,
        dy_um=dy_um,
    )


def perform_fibss_operation(
    step: tbt.Step,
    general_settings: tbt.GeneralSettings,
    slice_number: int,
    alignment_result: Optional[alignment.AlignmentResult],
    control: FIBSSControlSettings,
) -> bool:
    """Perform a step after optional FIB-SS alignment.

    FIB steps are special because the milling pattern should be shifted from the
    residual alignment measurement before milling. Non-FIB steps are delegated to
    the existing workflow operation dispatcher.
    """

    if isinstance(step.operation_settings, tbt.FIBSettings):
        fib_settings = step.operation_settings
        original_center = fib_settings.pattern.geometry.center_um

        # update and create new step object, keeping original one intact
        fib_settings = shift_fib_pattern_for_slice(
            fib_settings=fib_settings,
            general_settings=general_settings,
            slice_number=slice_number,
            control=control,
            alignment_result=alignment_result,
            alignment_settings=step.alignment_settings,
        )
        shifted_center = fib_settings.pattern.geometry.center_um

        print(
            f"\tFIB pattern center update for step '{step.name}', slice {slice_number}: "
            f"({original_center.x:.6g}, {original_center.y:.6g}) um -> "
            f"({shifted_center.x:.6g}, {shifted_center.y:.6g}) um"
        )

        step = step._replace(operation_settings=fib_settings)

        fib.mill_operation(
            step=step,
            fib_settings=fib_settings,
            general_settings=general_settings,
            slice_number=slice_number,
        )
        return True

    return perform_operation(
        step.operation_settings,
        step=step,
        general_settings=general_settings,
        slice_number=slice_number,
    )


def perform_fibss_step(
    slice_number: int,
    step_number: int,
    experiment_settings: tbt.ExperimentSettings,
) -> None:
    """Perform one workflow step with optional alignment first."""

    # # breakout experiment settings elements
    microscope = experiment_settings.microscope
    general_settings = experiment_settings.general_settings
    step_sequence = experiment_settings.step_sequence
    enable_EBSD = experiment_settings.enable_EBSD
    enable_EDS = experiment_settings.enable_EDS

    # get operation (step) settings, execute operation.
    step = step_sequence[step_number - 1]  # list is 0-indexed

    # Bridge to config 1.3 until workflow.py absorbs this module (Block 6):
    # the pattern advance comes from the FIB step's mill.pattern.advance.
    pattern_advance = None
    if isinstance(step.operation_settings, tbt.FIBSettings):
        pattern_advance = step.operation_settings.pattern.advance
    if pattern_advance is None:
        pattern_advance = tbt.PatternAdvance()
    control = FIBSSControlSettings(
        fib_pattern_advance_axis=pattern_advance.axis.value,
        fib_pattern_advance_sign=float(pattern_advance.sign),
        fib_pattern_advance_offset_slices=pattern_advance.offset_slices,
    )

    print(
        f"Slice {slice_number}, Step {step_number} of {general_settings.step_count}, '{step.name}', a {step.type.value} type step."
    )

    if (slice_number - 1) % step.frequency != 0:
        print(
            f"\tStep '{step.name}' frequency is every {step.frequency} slices. Skipping."
        )
        return

    # log step_start position
    log.position(
        step_number=step_number,
        step_name=step.name,
        slice_number=slice_number,
        log_filepath=general_settings.log_filepath,
        dataset_name=cs.Constants.pre_position_dataset_name,
        current_position=factory.active_stage_position_settings(
            microscope=microscope,
        ),
    )

    # retract all devices
    print("\tRetracting all devices...")
    # with ut.nostdout():
    devices.retract_all_devices(
        microscope=microscope,
        enable_EBSD=enable_EBSD,
        enable_EDS=enable_EDS,
    )
    print("\tDevices retracted.")

    # move stage to starting position for slice
    stage.step_start_position(
        microscope=microscope,
        slice_number=slice_number,
        operation=step,
        general_settings=general_settings,
    )

    # perform alignment if indicated
    alignment_result = perform_step_alignment(
        step=step,
        general_settings=general_settings,
        microscope=microscope,
        slice_number=slice_number,
    )

    # perform specific operation
    perform_fibss_operation(
        step=step,
        general_settings=general_settings,
        slice_number=slice_number,
        alignment_result=alignment_result,
        control=control,
    )

    # log step end position
    log.position(
        step_number=step_number,
        step_name=step.name,
        slice_number=slice_number,
        log_filepath=general_settings.log_filepath,
        dataset_name=cs.Constants.post_position_dataset_name,
        current_position=factory.active_stage_position_settings(
            microscope=microscope,
        ),
    )

    # retract all devices
    print("\tRetracting all devices...")
    # with ut.nostdout():
    devices.retract_all_devices(
        microscope=microscope,
        enable_EBSD=enable_EBSD,
        enable_EDS=enable_EDS,
    )
    print("\tDevices retracted. Step Complete.\n")


def run_fib_ss_experiment_cli(
    start_slice: int,
    start_step: int,
    yaml_path: Path,
) -> None:
    """Run the generalized FIB-only serial sectioning workflow.

    This loop no longer looks for the first FIB step as the only alignment step.
    Instead, every configured step is inspected. If the step has template
    matching enabled, alignment runs first. The step operation then runs with any
    alignment result available to it.

    For FIB steps, ``perform_fibss_operation`` shifts the pattern center from the
    final alignment residual before milling. For non-FIB steps, it delegates to
    the existing ``workflow.perform_operation`` dispatcher.

    ``start_step`` is one-indexed, matching the existing workflow module. It is
    only used on ``start_slice``. After the first slice completes, subsequent
    slices begin at step 1. This allows safe restart/recovery from the middle of
    a slice without permanently skipping earlier steps on later slices.
    """

    experiment_settings = setup_experiment(yml_path=yaml_path)
    general_settings = experiment_settings.general_settings
    microscope = experiment_settings.microscope

    num_steps = len(experiment_settings.step_sequence)
    if start_step < 1 or start_step > num_steps:
        raise ValueError(
            f"start_step must satisfy 1 <= start_step <= {num_steps}, "
            f"but {start_step} was provided."
        )

    devices.retract_all_devices(
        microscope=microscope,
        enable_EBSD=experiment_settings.enable_EBSD,
        enable_EDS=experiment_settings.enable_EDS,
    )

    print(
        f"\n\nBeginning generalized FIB-only serial sectioning at "
        f"slice {start_slice}, step {start_step} of {num_steps}.\n"
    )

    for slice_number in range(start_slice, general_settings.max_slice_number + 1):
        print(f"\nSlice {slice_number} of {general_settings.max_slice_number}")

        first_step_for_this_slice = start_step if slice_number == start_slice else 1
        for step_number, step in enumerate(experiment_settings.step_sequence, start=1):
            if step_number < first_step_for_this_slice:
                print(
                    f"\tSkipping step {step_number} on start slice {slice_number}; "
                    f"restart requested step {first_step_for_this_slice}."
                )
                continue

            perform_fibss_step(
                slice_number=slice_number,
                step_number=step_number,
                experiment_settings=experiment_settings,
            )

    ut.disconnect_microscope(microscope=microscope, quiet_output=True)
