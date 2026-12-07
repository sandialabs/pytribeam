#!/usr/bin/python3
"""High-level experiment workflow orchestration.

This module coordinates complete `pytribeam` serial-sectioning experiments from
a YAML configuration file. It performs pre-flight validation, initializes the
microscope and experiment settings, prepares the log file, retracts insertable
devices, moves the stage to each step's slice-dependent position, dispatches the
configured operation, records position metadata, and runs the main slice/step
experiment loop.

Most users should enter this module through `run_experiment_cli`, which is used
by the command-line interface. Programmatic workflows may call
`setup_experiment` and `perform_step` directly when more control over execution
is needed.

## Typical usage

Run an experiment from a YAML configuration file:

```python
from pathlib import Path
from pytribeam import workflow

workflow.run_experiment_cli(
    start_slice=1,
    start_step=1,
    yml_path=Path("experiment.yml"),
)
```

Set up an experiment and manually perform a step:

```python
from pathlib import Path
from pytribeam import workflow

experiment = workflow.setup_experiment(Path("experiment.yml"))

workflow.perform_step(
    slice_number=1,
    step_number=1,
    experiment_settings=experiment,
)
```

## Main entry points

- `run_experiment_cli`: run the full command-line experiment loop.
- `setup_experiment`: validate configuration, create the log file, link the
  stage, and retract insertable devices.
- `pre_flight_check`: parse and validate the YAML file, connect to hardware, and
  construct `tbt.ExperimentSettings`.
- `perform_step`: execute one configured step for one slice, with its optional
  alignment and autofocus hooks.
- `alignment_run`: run, log, and check one step's template-matching alignment.
- `pattern_offset_compute`: return the FIB pattern offset for one slice.
- `perform_operation`: dispatch operation execution based on the step settings
  type.
- `ebsd_eds_conflict_free`: validate EBSD/EDS step compatibility constraints.

## Workflow sequence

The command-line workflow proceeds as follows:

1. Read the YAML configuration file.
2. Determine the supported YAML schema version.
3. Parse and validate general experiment settings.
4. Enable or validate EBSD/EDS control when configured.
5. Connect to the microscope.
6. Parse and validate the configured step sequence.
7. Check for unsupported EBSD/EDS step conflicts.
8. Create the experiment log file.
9. Link the stage to free working distance.
10. Retract all available and enabled insertable devices.
11. Log the experiment configuration.
12. Iterate over slices and steps.
13. For each executed step:
    - log the pre-operation stage position,
    - retract insertable devices,
    - move to the step start position (the stage follows `stage_update_mode`),
    - run the step's alignment, if enabled,
    - perform the step operation (autofocus runs inside its image, if enabled),
    - log the post-operation stage position,
    - retract insertable devices again.
14. Disconnect from the microscope when the experiment completes.

## Operation dispatch

Alignment and autofocus are subroutines of their step. A step skipped by its
`frequency` skips both. A FIB step that ran alignment uses the last alignment
image as its ion image and does not take a second one.

`perform_operation` is implemented with `functools.singledispatch`. Dispatch is
based on the type of `step.operation_settings`.

| Settings type | Operation |
| --- | --- |
| `tbt.ImageSettings` | Acquire an image using `pytribeam.image.image_operation`. |
| `tbt.FIBSettings` | Acquire an associated ion image, then run FIB milling. |
| `tbt.LaserSettings` | Run a laser milling operation. |
| `tbt.EBSDSettings` | Insert EBSD, optionally insert EDS, measure current, image, and map EBSD. |
| `tbt.EDSSettings` | Insert EDS, measure current, image, and map EDS. |
| `tbt.CustomSettings` | Execute a user-specified external script. |

Unsupported operation settings types raise `NotImplementedError`.

## Slice and step numbering

Slice and step numbers are user-facing and one-indexed. Step sequences are stored
internally as Python lists, so `perform_step` converts the requested
`step_number` to a zero-indexed list index.

Step frequency is evaluated relative to slice 1. A step with frequency `n` runs
on slice 1 and then every `n` slices thereafter.

## Logging

The workflow logs:

- experiment settings at the beginning of the run,
- stage position before each executed step,
- stage position after each executed step,
- specimen current for EBSD and EDS operations,
- laser power before and after laser operations.

Dataset names and HDF5 dtypes are defined in `pytribeam.constants.Constants`.

## Safety behavior

Before and after each step, all available and enabled insertable devices are
retracted. Stage movement is delegated to `pytribeam.stage`, which checks stage
limits and verifies final position. Detector insertion, EBSD/EDS control, laser
patterning, FIB milling, and imaging are delegated to their subsystem modules.

> **Warning**
>
> Functions in this module orchestrate microscope motion, detector insertion,
> FIB milling, laser firing, EBSD/EDS mapping, and external script execution.
> Confirm that the configuration file, microscope state, sample geometry,
> detector positions, laser state, and stage limits are safe before running an
> experiment.

<hr style="height: 12px; background-color: #333; border: none;">
"""

__all__ = [
    "perform_operation",
    "ebsd_eds_conflict_free",
    "pre_flight_check",
    "setup_experiment",
    "perform_step",
    "alignment_run",
    "pattern_offset_compute",
    "cut_face_apply",
    "working_distance_log",
    "run_experiment_cli",
]

# Default python modules
# from functools import singledispatch
from pathlib import Path
import shutil
import sys
from typing import List, NamedTuple, Optional
from functools import singledispatch
import subprocess

# 3rd party module

# Local scripts
import pytribeam.advance as advance
import pytribeam.alignment as alignment
import pytribeam.constants as cs
import pytribeam.insertable_devices as devices
import pytribeam.factory as factory
import pytribeam.types as tbt
import pytribeam.utilities as ut
import pytribeam.stage as stage
import pytribeam.log as log
import pytribeam.laser as laser
import pytribeam.image as img
import pytribeam.fib as fib


@singledispatch
def perform_operation(
    step_settings,
    step: tbt.Step,
    general_settings: tbt.GeneralSettings,
    slice_number: int,
) -> bool:
    """
    Perform the operation for the specified step settings.

    This function performs the operation for the specified step settings, including validation.

    ## Parameters

    - `step_settings` (`Any`): The step settings for the operation.
    - `step` (`tbt.Step`): The step object containing the operation settings.
    - `general_settings` (`tbt.GeneralSettings`): The general settings object.
    - `slice_number` (`int`): The slice number for the operation.

    ## Returns

    - `bool`: True if the operation is performed successfully.

    ## Raises

    - `NotImplementedError`: If no handler is available for the provided step settings type.
    """
    _ = step_settings
    __ = step
    ___ = general_settings
    ____ = slice_number
    raise NotImplementedError(f"No handler for type {type(step_settings)}")


@perform_operation.register
def _perform_image_operation(
    step_settings: tbt.ImageSettings,
    step: tbt.Step,
    general_settings: tbt.GeneralSettings,
    slice_number: int,
) -> bool:
    """
    Perform the image operation for the specified step settings.

    ## Parameters

    - `step_settings` (`tbt.ImageSettings`): The image settings for the operation.
    - `step` (`tbt.Step`): The step object containing the operation settings.
    - `general_settings` (`tbt.GeneralSettings`): The general settings object.
    - `slice_number` (`int`): The slice number for the operation.

    ## Returns

    - `bool`: True if the image operation is performed successfully.
    """
    return img.image_operation(
        step=step,
        image_settings=step.operation_settings,
        general_settings=general_settings,
        slice_number=slice_number,
    )


@perform_operation.register
def _perform_fib_operation(
    step_settings: tbt.FIBSettings,
    step: tbt.Step,
    general_settings: tbt.GeneralSettings,
    slice_number: int,
) -> bool:
    """
    Perform the FIB operation for the specified step settings.

    ## Parameters

    - `step_settings` (`tbt.FIBSettings`): The FIB settings for the operation.
    - `step` (`tbt.Step`): The step object containing the operation settings.
    - `general_settings` (`tbt.GeneralSettings`): The general settings object.
    - `slice_number` (`int`): The slice number for the operation.

    ## Returns

    - `bool`: True if the FIB operation is performed successfully.

    `perform_step` has already moved the pattern center in `step_settings` by
    the slice's advance and alignment residual. Alignment, when enabled, has
    already taken the slice's ion image (`perform_step` copies it to the step
    folder), so this function takes a second one only when alignment is off.
    """
    if not step.alignment_settings.enabled:
        # collect image
        image_step = tbt.Step(
            type=tbt.StepType.IMAGE,
            name=step.name,
            number=step.number,
            frequency=step.frequency,
            stage=step.stage,
            operation_settings=step_settings.image,
        )
        perform_operation(
            image_step.operation_settings,
            step=image_step,
            general_settings=general_settings,
            slice_number=slice_number,
        )
    fib.mill_operation(
        step=step,
        fib_settings=step_settings,
        general_settings=general_settings,
        slice_number=slice_number,
    )
    return True


@perform_operation.register
def _perform_custom_operation(
    step_settings: tbt.CustomSettings,
    step: tbt.Step,
    general_settings: tbt.GeneralSettings,
    slice_number: int,
) -> bool:
    """
    Perform the custom operation for the specified step settings.

    ## Parameters

    - `step_settings` (`tbt.CustomSettings`): The custom settings for the operation.
    - `step` (`tbt.Step`): The step object containing the operation settings.
    - `general_settings` (`tbt.GeneralSettings`): The general settings object.
    - `slice_number` (`int`): The slice number for the operation.

    ## Returns

    - `bool`: True if the custom operation is performed successfully.
    """
    # dump out .yml with experiment info
    slice_info_path = Path.joinpath(general_settings.exp_dir, "slice_info.yml")
    db = {"exp_dir": str(general_settings.exp_dir), "slice_number": slice_number}
    ut.dict_to_yml(db=db, file_path=slice_info_path)

    # output = subprocess.run(
    #     [step_settings.executable_path, step_settings.script_path],
    #     capture_output=True,
    # )

    output = subprocess.run(
        [
            step_settings.executable_path,
            step_settings.script_path,
            str(slice_info_path),
        ],
        capture_output=True,
    )

    stdout, stderr = output.stdout.decode("utf-8"), output.stderr.decode("utf-8")
    if stdout:
        print(f"\nCustom script output: {stdout}\n")

    if output.returncode != 0:
        if stderr:
            print(f"\nCustom script errors: {stderr}\n")
        raise ValueError(
            f"Subprocess call for script {step_settings.script_path} using executable {step_settings.executable_path} did not execute correctly."
        )

    slice_info_path.unlink()
    return True


@perform_operation.register
def _perform_ebsd_operation(
    step_settings: tbt.EBSDSettings,
    step: tbt.Step,
    general_settings: tbt.GeneralSettings,
    slice_number: int,
) -> bool:
    """
    Perform the EBSD operation for the specified step settings.

    ## Parameters

    - `step_settings` (`tbt.EBSDSettings`): The EBSD settings for the operation.
    - `step` (`tbt.Step`): The step object containing the operation settings.
    - `general_settings` (`tbt.GeneralSettings`): The general settings object.
    - `slice_number` (`int`): The slice number for the operation.

    ## Returns

    - `bool`: True if the EBSD operation is performed successfully.
    """
    image_settings = step_settings.image
    microscope = image_settings.microscope

    # insert detector
    devices.insert_EBSD(microscope=microscope)
    if step_settings.enable_eds:
        devices.insert_EDS(microscope=microscope)

    # measure and log specimen current
    found_current_na = devices.specimen_current(microscope=microscope)
    log.specimen_current(
        step_number=step.number,
        step_name=step.name,
        slice_number=slice_number,
        log_filepath=general_settings.log_filepath,
        dataset_name=cs.Constants.specimen_current_dataset_name,
        specimen_current_na=found_current_na,
    )

    # take image
    img.image_operation(
        step=step,
        image_settings=image_settings,
        general_settings=general_settings,
        slice_number=slice_number,
    )

    # set dynamic focus/tilt correction
    dynamic_focus = image_settings.beam.settings.dynamic_focus
    tilt_correction = image_settings.beam.settings.tilt_correction
    img.beam_angular_correction(
        microscope=microscope,
        dynamic_focus=dynamic_focus,
        tilt_correction=tilt_correction,
    )

    # take map
    laser.map_ebsd(
        general_settings=general_settings,
        step_settings=step_settings,
        slice_number=slice_number,
        step=step,
    )

    # retract detector(s)
    devices.retract_EBSD(microscope=microscope)
    if step_settings.enable_eds:
        devices.retract_EDS(microscope=microscope)

    return True


@perform_operation.register
def _perform_eds_operation(
    step_settings: tbt.EDSSettings,
    step: tbt.Step,
    general_settings: tbt.GeneralSettings,
    slice_number: int,
) -> bool:
    """
    Perform the EDS operation for the specified step settings.

    ## Parameters

    - `step_settings` (`tbt.EDSSettings`): The EDS settings for the operation.
    - `step` (`tbt.Step`): The step object containing the operation settings.
    - `general_settings` (`tbt.GeneralSettings`): The general settings object.
    - `slice_number` (`int`): The slice number for the operation.

    ## Returns

    - `bool`: True if the EDS operation is performed successfully.
    """
    image_settings = step_settings.image
    microscope = image_settings.microscope

    # insert detector
    devices.insert_EDS(microscope=microscope)

    # measure and log specimen current
    found_current_na = devices.specimen_current(microscope=microscope)
    log.specimen_current(
        step_number=step.number,
        step_name=step.name,
        slice_number=slice_number,
        log_filepath=general_settings.log_filepath,
        dataset_name=cs.Constants.specimen_current_dataset_name,
        specimen_current_na=found_current_na,
    )

    # take image
    img.image_operation(
        step=step,
        image_settings=image_settings,
        general_settings=general_settings,
        slice_number=slice_number,
    )

    # set dynamic focus/tilt correction
    dynamic_focus = image_settings.beam.settings.dynamic_focus
    tilt_correction = image_settings.beam.settings.tilt_correction
    img.beam_angular_correction(
        microscope=microscope,
        dynamic_focus=dynamic_focus,
        tilt_correction=tilt_correction,
    )

    # take map
    laser.map_eds()

    # retract detector
    devices.retract_EDS(microscope=microscope)

    return True


@perform_operation.register
def _perform_laser_operation(
    step_settings: tbt.LaserSettings,
    step: tbt.Step,
    general_settings: tbt.GeneralSettings,
    slice_number: int,
) -> bool:
    """
    Perform the laser operation for the specified step settings.

    ## Parameters

    - `step_settings` (`tbt.LaserSettings`): The laser settings for the operation.
    - `step` (`tbt.Step`): The step object containing the operation settings.
    - `general_settings` (`tbt.GeneralSettings`): The general settings object.
    - `slice_number` (`int`): The slice number for the operation.

    ## Returns

    - `bool`: True if the laser operation is performed successfully.
    """
    return laser.laser_operation(
        step=step,
        general_settings=general_settings,
        slice_number=slice_number,
    )


def ebsd_eds_conflict_free(step_sequence: List[tbt.Step]) -> bool:
    """
    Check if the step sequence is free of EBSD and EDS conflicts.

    This function checks if the step sequence is free of EBSD and EDS conflicts.

    ## Parameters

    - `step_sequence` (`List[tbt.Step]`): The step sequence to check.

    ## Returns

    - `bool`: True if the step sequence is free of EBSD and EDS conflicts.

    ## Raises

    - `ValueError`: If an EBSD or EDS conflict is found in the step sequence.
    """
    EBSD_EDS_conflict_msg = "Due to current limitations in 3rd party EBSD/EDS integration with the TriBeam, only one of these step types is allowed as only one map can be configured for an experiment, but EDS can be configured to be included with an EBSD type step. See User Guide for more details."

    found_EBSD = False
    found_EDS = False

    for step in step_sequence:
        if step.type == tbt.StepType.EBSD:
            if found_EDS == True:
                raise ValueError(
                    f"EBSD step found in sequence after EDS step was already defined. {EBSD_EDS_conflict_msg}"
                )
            found_EBSD = True

        if step.type == tbt.StepType.EDS:
            if found_EBSD == True:
                raise ValueError(
                    f"EDS step found in sequence after EBSD step was already defined. {EBSD_EDS_conflict_msg}"
                )
            found_EDS = True

    return True


def pre_flight_check(yml_path: Path) -> tbt.ExperimentSettings:
    """
    Perform a pre-flight check for the experiment.

    This function performs a pre-flight check for the experiment by validating the YAML configuration, connecting to the microscope, and validating the step sequence.

    ## Parameters

    - `yml_path` (`Path`): The path to the YAML configuration file.

    ## Returns

    - `tbt.ExperimentSettings`: The validated experiment settings.

    ## Raises

    - `SystemError`: If there are issues with the EBSD or EDS camera, or if the laser control is not enabled.
    - `ValueError`: If the step sequence is not parsed correctly or if there are EBSD/EDS conflicts.
    """
    # get configuration from yml
    yml_version = ut.yml_version(yml_path)
    experiment_settings = ut.yml_to_dict(
        yml_path_file=yml_path,
        version=yml_version,
        required_keys=(
            "general",
            "config_file_version",
        ),
    )
    yml_format = ut.yml_format(version=yml_version)

    # get general settings and validate them
    general_db = ut.general_settings(
        exp_settings=experiment_settings, yml_format=yml_format
    )
    general_settings = factory.general(
        general_db=general_db,
        yml_format=yml_format,
    )

    # whether to enable EBSD and EDS control
    enable_EBSD = ut.enable_external_device(general_settings.EBSD_OEM)
    enable_EDS = ut.enable_external_device(general_settings.EDS_OEM)
    if enable_EBSD:
        status = devices.connect_EBSD()
        if status == tbt.RetractableDeviceState.ERROR:
            raise SystemError("EBSD camera is connected but in error state.")
        if (
            general_settings.EBSD_OEM == tbt.ExternalDeviceOEM.EDAX
            and general_settings.yml_version >= 1.1
        ):
            laser.ebsd_preflight(general_settings=general_settings)
    if enable_EDS:
        status = devices.connect_EDS()
        if status == tbt.RetractableDeviceState.ERROR:
            raise SystemError("EDS camera is connected but in error state.")

    # connect to microscope:
    connection = general_settings.connection
    microscope = tbt.Microscope()
    ut.connect_microscope(
        microscope=microscope,
        quiet_output=True,
        connection_host=connection.host,
        connection_port=connection.port,
    )

    # get step_count and validate settings
    num_steps = ut.step_count(exp_settings=experiment_settings, yml_format=yml_format)
    step_sequence = []  # empty list of tbt.Step type objects
    for step in range(1, num_steps + 1):
        step_name, step_settings = ut.step_settings(
            exp_settings=experiment_settings,
            step_number_key=yml_format.step_number_key,
            step_number_val=step,
            yml_format=yml_format,
        )
        if not step_name:
            raise KeyError(
                f"Step name for step {step} of {num_steps} is empty. Please provide a unique name for each step in your configuration."
            )
        step_type = ut.step_type(
            settings=step_settings,
            yml_format=yml_format,
        )

        # validate connections for specific step types
        if step_type == tbt.StepType.LASER:
            laser_enabled = laser.laser_connected()
            if not laser_enabled:
                raise SystemError(
                    f"Step name '{step_name}' is a Laser step type but Laser control is not currently enabled. Ensure TFS laser API is installed, Laser Control application is open."
                )
        if (step_type == tbt.StepType.EDS) and (not enable_EDS):
            raise SystemError(
                f"Step name '{step_name}' is an EDS step type but EDS control is not currently enabled."
            )
        if (step_type == tbt.StepType.EBSD) and (not enable_EBSD):
            raise SystemError(
                f"Step name '{step_name}' is an EBSD step type but EDS control is not currently enabled."
            )
        # if (step_type == tbt.StepType.EBSD_EDS) and (
        #     (not enable_EBSD) or (not enable_EDS)
        # ):
        #     raise SystemError(
        #         f"Step name '{step_name}' is an EBSD_EDS step type but EBSD and EDS control are not both currently enabled."
        #     )
        # create the step settings
        step = factory.step(
            microscope=microscope,
            step_name=step_name,
            step_settings=step_settings,
            general_settings=general_settings,
            yml_format=yml_format,
        )

        step_sequence.append(step)
        summary = advance.cut_face_summary_compose(
            step_name=step.name,
            settings=step.cut_face_settings,
            slice_thickness_um=general_settings.slice_thickness_um,
            mode=general_settings.stage_update_mode,
        )
        if summary is not None:
            print(summary)

    if len(step_sequence) != num_steps:
        raise ValueError(
            f"Settings not parsed correctly, expected {num_steps} but only {len(step_sequence)} have been parsed."
        )

    # ensure only EBSD or EDS step type exists
    ebsd_eds_conflict_free(step_sequence=step_sequence)

    experiment_settings = tbt.ExperimentSettings(
        microscope=microscope,
        general_settings=general_settings,
        step_sequence=step_sequence,
        enable_EBSD=enable_EBSD,
        enable_EDS=enable_EDS,
    )
    # print("Pre-flight check complete.")
    return experiment_settings


def setup_experiment(
    yml_path: Path,
) -> tbt.ExperimentSettings:
    """
    Set up the experiment based on the YAML configuration.

    This function sets up the experiment by validating the YAML configuration, creating the log file, linking the stage, and retracting all devices.

    ## Parameters

    - `yml_path` (`Path`): The path to the YAML configuration file.

    ## Returns

    - `tbt.ExperimentSettings`: The experiment settings.
    """
    # validate yml
    experiment_settings = pre_flight_check(yml_path=yml_path)

    log_filepath = experiment_settings.general_settings.log_filepath
    log.create_file(log_filepath)

    # link stage to free working distance
    experiment_settings.microscope.specimen.stage.link()

    # retract all devices
    print("\tRetracting all devices...")
    devices.retract_all_devices(
        microscope=experiment_settings.microscope,
        enable_EBSD=experiment_settings.enable_EBSD,
        enable_EDS=experiment_settings.enable_EDS,
    )

    return experiment_settings


def alignment_image_acquire(
    *,
    step: tbt.Step,
    general_settings: tbt.GeneralSettings,
    slice_number: int,
    iteration: int,
) -> Path:
    """Take one alignment image and return its saved path.

    The image uses the step's own image settings (a FIB step's ion image
    settings) and is saved as
    `<exp_dir>/<step name>_alignment/<slice>_<iteration>.tif`, so every round
    leaves an audit trail. The image step carries default (disabled) autofocus
    settings, so alignment images keep the configured working distance.
    """

    image_settings = factory.operation_image_settings(step.operation_settings)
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
    )
    return Path(general_settings.exp_dir).joinpath(
        image_step.name, f"{slice_number:04}_{iteration:02}.tif"
    )


def alignment_run(
    *,
    step: tbt.Step,
    general_settings: tbt.GeneralSettings,
    microscope: tbt.Microscope,
    slice_number: int,
) -> Optional[alignment.AlignmentResult]:
    """Run, log, and check the step's alignment. Return `None` when disabled.

    The result is logged before `alignment.result_check` raises for a failed
    run, so a failed run leaves a row in the step's `Alignment` dataset.
    """

    settings = step.alignment_settings
    if not settings.enabled:
        return None

    image_settings = factory.operation_image_settings(step.operation_settings)
    beam = image_settings.beam

    def beam_shift_read():
        point = img.read_beam_shift(beam=beam, microscope=microscope)
        return (point.x, point.y)

    def beam_shift_write(x_m, y_m):
        img.set_beam_shift(
            beam=beam, microscope=microscope, shift=tbt.Point(x=x_m, y=y_m)
        )

    result = alignment.run(
        settings=settings,
        image_acquire=lambda iteration: alignment_image_acquire(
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


def alignment_image_keep(
    *,
    step: tbt.Step,
    general_settings: tbt.GeneralSettings,
    slice_number: int,
    alignment_result: alignment.AlignmentResult,
) -> Path:
    """Copy the last alignment image to the step's own image name and return it.

    A FIB step uses that image as its ion image. The copy lands in
    `<exp_dir>/<step name>/<slice>.tif`, the name `image_operation` gives an
    ordinary image, in a folder separate from the alignment iterations.
    """

    destination = Path(general_settings.exp_dir).joinpath(
        step.name, f"{slice_number:04}.tif"
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(alignment_result.image_paths[-1], destination)
    print(f"\tIon image for the step saved to {destination}")
    return destination


def pattern_offset_compute(
    *,
    step: tbt.Step,
    general_settings: tbt.GeneralSettings,
    slice_number: int,
    alignment_result: Optional[alignment.AlignmentResult],
) -> advance.PatternOffset:
    """Return the FIB pattern-center offset for one slice, in microns.

    The offset is the nominal beam-side advance (`advance.pattern_offset_um`)
    plus the alignment residual (`alignment.pattern_shift_compute`, zero unless
    `use_pattern_shift`). A pattern without an advance block (`selected_area`)
    gets zero.
    """

    zero = advance.PatternOffset(dx_um=0.0, dy_um=0.0)
    pattern_advance = step.operation_settings.pattern.advance
    if pattern_advance is None:
        return zero
    nominal = advance.pattern_offset_um(
        advance_split=advance.split(
            slice_number=slice_number,
            slice_thickness_um=general_settings.slice_thickness_um,
            mode=general_settings.stage_update_mode,
            interval_um=general_settings.stage_update_interval_um,
        ),
        slice_thickness_um=general_settings.slice_thickness_um,
        pattern_advance=pattern_advance,
    )
    if alignment_result is None:
        return nominal
    return advance.pattern_offset_add(
        nominal=nominal,
        residual=alignment.pattern_shift_compute(
            settings=step.alignment_settings, result=alignment_result
        ),
    )


class CutFaceApplied(NamedTuple):
    """A step with this slice's cut-face WD and EDAX box, and what was applied.

    `step` is the copy the slice uses. WDs are in mm, the advance and the box
    in um. `wd_configured_mm` and `wd_predicted_mm` are `None` for a step
    without image settings; `box_y_start_um` is `None` without a tracked box.
    """

    step: tbt.Step
    beam_advance_um: float
    wd_configured_mm: Optional[float]
    wd_predicted_mm: Optional[float]
    box_y_start_um: Optional[float]


def cut_face_apply(
    *,
    step: tbt.Step,
    general_settings: tbt.GeneralSettings,
    slice_number: int,
) -> CutFaceApplied:
    """Return the step with this slice's predicted cut-face WD and EDAX box.

    The beam-side advance $B_n$ (`advance.split`) sets both: the WD grows by
    $B_n \cos\alpha$ and the EDAX `y_start_um` changes by $-B_n \tan\alpha$
    (`advance.cut_face_track`). With `every_slice`, $B_n = 0$ and both stay at
    their configured values. The configured step is not changed; the caller
    uses the returned copy. An untracked step comes back unchanged.
    """

    beam_advance_um = advance.split(
        slice_number=slice_number,
        slice_thickness_um=general_settings.slice_thickness_um,
        mode=general_settings.stage_update_mode,
        interval_um=general_settings.stage_update_interval_um,
    ).beam_um
    operation_settings = step.operation_settings
    image_settings = factory.operation_image_settings(operation_settings)
    if image_settings is None:
        return CutFaceApplied(
            step=step,
            beam_advance_um=beam_advance_um,
            wd_configured_mm=None,
            wd_predicted_mm=None,
            box_y_start_um=None,
        )
    beam_settings = image_settings.beam.settings
    wd_configured_mm = beam_settings.working_dist_mm
    settings = step.cut_face_settings
    if not settings.enabled:
        return CutFaceApplied(
            step=step,
            beam_advance_um=beam_advance_um,
            wd_configured_mm=wd_configured_mm,
            wd_predicted_mm=wd_configured_mm,
            box_y_start_um=None,
        )

    track = advance.cut_face_track(settings=settings, beam_advance_um=beam_advance_um)
    wd_mm = wd_configured_mm + track.wd_change_um * cs.Conversions.UM_TO_MM
    image_settings = image_settings._replace(
        beam=image_settings.beam._replace(
            settings=beam_settings._replace(working_dist_mm=wd_mm)
        )
    )
    if isinstance(operation_settings, tbt.ImageSettings):
        operation_settings = image_settings
    else:
        operation_settings = operation_settings._replace(image=image_settings)

    box_y_start_um = None
    if track.box_y_shift_um is not None:
        scan_box = operation_settings.scan_box
        box_y_start_um = scan_box.y_start_um + track.box_y_shift_um
        operation_settings = operation_settings._replace(
            scan_box=scan_box._replace(y_start_um=box_y_start_um)
        )

    message = (
        f"\tCut face, slice {slice_number}: beam advance "
        f"{beam_advance_um:.6g} um, WD {wd_mm:.6g} mm"
    )
    if box_y_start_um is not None:
        message += f", EDAX y_start_um {box_y_start_um:.6g} um"
    print(message)
    return CutFaceApplied(
        step=step._replace(operation_settings=operation_settings),
        beam_advance_um=beam_advance_um,
        wd_configured_mm=wd_configured_mm,
        wd_predicted_mm=wd_mm,
        box_y_start_um=box_y_start_um,
    )


def working_distance_log(
    *,
    step: tbt.Step,
    applied: CutFaceApplied,
    general_settings: tbt.GeneralSettings,
    slice_number: int,
    wd_read_back_mm: float,
) -> bool:
    """Write the slice's `Working Distance` row for a step with image settings.

    `wd_read_back_mm` is the beam's WD after the operation, so it includes
    autofocus. Returns False, and writes nothing, for a step without image
    settings (laser, custom).
    """

    if applied.wd_configured_mm is None:
        return False
    nan = float("nan")
    angle = step.cut_face_settings.face_angle_deg
    log.working_distance(
        step_number=step.number,
        step_name=step.name,
        slice_number=slice_number,
        log_filepath=general_settings.log_filepath,
        beam_advance_um=applied.beam_advance_um,
        wd_configured_mm=applied.wd_configured_mm,
        wd_predicted_mm=applied.wd_predicted_mm,
        wd_read_back_mm=wd_read_back_mm,
        face_angle_deg=nan
        if angle is None or not step.cut_face_settings.enabled
        else angle,
        box_y_start_um=nan
        if applied.box_y_start_um is None
        else applied.box_y_start_um,
    )
    return True


def _wd_read_back_mm(*, step: tbt.Step) -> Optional[float]:
    """Return the WD of the step's imaging beam read from the microscope, in mm."""

    image_settings = factory.operation_image_settings(step.operation_settings)
    if image_settings is None:
        return None
    beam = ut.beam_type(image_settings.beam, image_settings.microscope)
    return beam.working_distance.value * cs.Conversions.M_TO_MM


def perform_step(
    slice_number: int,
    step_number: int,
    experiment_settings: tbt.ExperimentSettings,
) -> None:
    """
    Perform a step in the experiment.

    This function performs a step in the experiment based on the slice number, step number, and experiment settings.

    ## Parameters

    - `slice_number` (`int`): The slice number for the step.
    - `step_number` (`int`): The step number for the experiment.
    - `experiment_settings` (`tbt.ExperimentSettings`): The experiment settings.

    ## Returns

    - `bool`: True if the step is performed successfully.
    """
    # # breakout experiment settings elements
    microscope = experiment_settings.microscope
    general_settings = experiment_settings.general_settings
    step_sequence = experiment_settings.step_sequence
    enable_EBSD = experiment_settings.enable_EBSD
    enable_EDS = experiment_settings.enable_EDS

    # get operation settings, execute operation.
    operation = step_sequence[step_number - 1]  # list is 0-indexed
    print(
        f"Slice {slice_number}, Step {step_number} of {general_settings.step_count}, '{operation.name}', a {operation.type.value} type step."
    )
    # slices start at 1, perform all steps on slice 1.
    if (slice_number - 1) % operation.frequency != 0:
        print(
            f"\tStep frequency is every {operation.frequency} slices, starting on slice 1. Skipping step on this slice.\n"
        )
        return

    # log step_start position
    log.position(
        step_number=step_number,
        step_name=operation.name,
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
        operation=operation,
        general_settings=general_settings,
    )

    # cut face: the WD (and an EDAX scan box) follow the receding face, so the
    # alignment images, the autofocus guess, and the operation use this slice's
    # values
    applied = cut_face_apply(
        step=operation,
        general_settings=general_settings,
        slice_number=slice_number,
    )
    operation = applied.step

    # alignment hook: a subroutine of the step, skipped with it by frequency
    alignment_result = alignment_run(
        step=operation,
        general_settings=general_settings,
        microscope=microscope,
        slice_number=slice_number,
    )

    # FIB steps: the alignment image is the ion image, and the pattern center
    # moves by the slice's advance plus the alignment residual before milling
    if operation.type == tbt.StepType.FIB:
        if alignment_result is not None:
            alignment_image_keep(
                step=operation,
                general_settings=general_settings,
                slice_number=slice_number,
                alignment_result=alignment_result,
            )
        offset = pattern_offset_compute(
            step=operation,
            general_settings=general_settings,
            slice_number=slice_number,
            alignment_result=alignment_result,
        )
        fib_settings = operation.operation_settings
        if offset.dx_um != 0.0 or offset.dy_um != 0.0:
            before = fib_settings.pattern.geometry.center_um
            fib_settings = fib.pattern_shift(
                fib_settings=fib_settings, dx_um=offset.dx_um, dy_um=offset.dy_um
            )
            after = fib_settings.pattern.geometry.center_um
            print(
                f"\tFIB pattern center for slice {slice_number}: "
                f"({before.x:.6g}, {before.y:.6g}) um -> "
                f"({after.x:.6g}, {after.y:.6g}) um"
            )
            operation = operation._replace(operation_settings=fib_settings)

    # perform specific operation
    perform_operation(
        operation.operation_settings,
        step=operation,
        general_settings=general_settings,
        slice_number=slice_number,
    )

    # log the WD of the final image or map (includes autofocus)
    if applied.wd_configured_mm is not None:
        working_distance_log(
            step=operation,
            applied=applied,
            general_settings=general_settings,
            slice_number=slice_number,
            wd_read_back_mm=_wd_read_back_mm(step=operation),
        )

    # log step end position
    log.position(
        step_number=step_number,
        step_name=operation.name,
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


def run_experiment_cli(
    start_slice: int,
    start_step: int,
    yml_path: Path,
) -> None:
    """
    Main loop for the experiment, accessed through the command line.

    This function runs the main loop for the experiment based on the specified start slice, start step, and YAML configuration file.

    ## Parameters

    - `start_slice` (`int`): The starting slice number for the experiment.
    - `start_step` (`int`): The starting step number for the experiment.
    - `yml_path` (`Path`): The path to the YAML configuration file.

    ## Returns

    - `None`
    """

    experiment_settings = setup_experiment(yml_path=yml_path)

    num_steps = len(experiment_settings.step_sequence)
    if start_step < 1 or start_step > num_steps:
        raise ValueError(
            f"start_step must satisfy 1 <= start_step <= {num_steps}, "
            f"but {start_step} was provided."
        )

    # warn user of any EBSD/EDS lack of control
    warning_text = """is not enabled, you will not have access to safety
    checking and these modalities during data collection. Please ensure 
    this detector is retracted before proceeding."""
    if not experiment_settings.enable_EBSD:
        print(f"\nWARNING: EBSD {warning_text}")
        if not ut.yes_no("Continue?"):
            print("\nExiting now...")
            sys.exit()
    if not experiment_settings.enable_EDS:
        print(f"\nWARNING: EDS {warning_text}")
        if not ut.yes_no("Continue?"):
            print("\nExiting now...")
            sys.exit()

    # main loop
    log.experiment_settings(
        slice_number=start_slice,
        step_number=start_step,
        log_filepath=experiment_settings.general_settings.log_filepath,
        yml_path=yml_path,
    )
    print(
        f"\n\nBeginning serial sectioning experiment on slice {start_slice}, step {start_step} of {num_steps}.\n"
    )

    for slice_number in range(
        start_slice, experiment_settings.general_settings.max_slice_number + 1
    ):  # inclusive of max slice number
        for step_number in range(start_step, num_steps + 1):  # list is 1-indexed
            perform_step(
                slice_number=slice_number,
                step_number=step_number,
                experiment_settings=experiment_settings,
            )

        # reset start_step to 1 at end of slice
        start_step = 1

    ut.disconnect_microscope(
        microscope=experiment_settings.microscope,
        quiet_output=True,
    )

    print("\n\nExperiment complete.")
