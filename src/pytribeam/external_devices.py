"""
# External EBSD and EDS detectors, on the microscope side

pyTriBeam's single entry point for external detectors. It wraps
`pytribeam.external_oem.dispatch`, which talks to the vendor software and
imports no AutoScript, with the work that needs the microscope:

- the collision check before every insert (`insertable_devices`);
- the live chamber CCD around every insert and retract;
- the stage-motion check before each step's stage move;
- logging each map's metrics to the experiment's HDF5 log.

A step therefore runs: collision check, insert under the CCD, map (returns a
`MapResult`), log its metrics, retract under the CCD.
"""

# Default python modules
from typing import Dict, List, Sequence

# Local scripts
import pytribeam.insertable_devices as devices
import pytribeam.log as log
import pytribeam.types as tbt
from pytribeam.constants import Constants
from pytribeam.external_oem import dispatch
from pytribeam.external_oem.core.errors import DetectorError

EBSD = tbt.ExternalTechnique.EBSD
EDS = tbt.ExternalTechnique.EDS

#: The microscope detector type of each technique's external detector.
_DETECTOR = {EBSD: tbt.DetectorType.EBSD, EDS: tbt.DetectorType.EDS}

#: Step settings type whose steps each technique collects.
_STEP_SETTINGS_TYPE = {EBSD: tbt.EBSDSettings, EDS: tbt.EDSSettings}

#: Maps each metric name to the log call that records it. Adding a metric
#: reported by any vendor needs one entry here and a dataset in log.py.
_METRIC_LOGGERS = {
    tbt.CAMERA_SATURATION: lambda common, value: log.ebsd_camera_saturation(
        **common,
        dataset_name=Constants.ebsd_camera_saturation_dataset_name,
        cam_sat_p=value,
    ),
    tbt.AVERAGE_CI: lambda common, value: log.ebsd_average_ci(
        **common,
        dataset_name=Constants.ebsd_average_ci_dataset_name,
        avg_ci_p=value,
    ),
}


# ----------------------------------------------------------------------
# Preflight
# ----------------------------------------------------------------------


def technique_step_settings(
    *,
    steps: Sequence[tbt.Step],
    technique: tbt.ExternalTechnique,
) -> List:
    """Return the operation settings of every step that maps with a technique.

    Concurrent EDS during an EBSD scan is part of the EBSD step, so it is
    covered by EBSD.
    """
    settings_type = _STEP_SETTINGS_TYPE[technique]
    return [
        step.operation_settings
        for step in steps
        if isinstance(step.operation_settings, settings_type)
    ]


def preflight_ebsd(
    *,
    general_settings: tbt.GeneralSettings,
    steps: Sequence[tbt.Step],
) -> bool:
    """Run `dispatch.preflight_ebsd` on the experiment's EBSD steps."""
    return dispatch.preflight_ebsd(
        general_settings, technique_step_settings(steps=steps, technique=EBSD)
    )


def preflight_eds(
    *,
    general_settings: tbt.GeneralSettings,
    steps: Sequence[tbt.Step],
) -> bool:
    """Run `dispatch.preflight_eds` on the experiment's EDS steps."""
    return dispatch.preflight_eds(
        general_settings, technique_step_settings(steps=steps, technique=EDS)
    )


# ----------------------------------------------------------------------
# States, collisions and stage motion
# ----------------------------------------------------------------------


def external_detector_states(
    general_settings: tbt.GeneralSettings,
) -> Dict[tbt.DetectorType, tbt.RetractableDeviceState]:
    """
    Return the state of each configured external detector, keyed by detector.

    Techniques with no OEM are left out. A detector whose state cannot be read
    is reported as `ERROR`, so collision and stage checks treat it as in the way
    rather than assuming it is retracted.
    """
    states = {}
    for technique, detector in _DETECTOR.items():
        if dispatch.backend(general_settings, technique) is None:
            continue
        try:
            states[detector] = (
                dispatch.get_ebsd_camera_state(general_settings)
                if technique == EBSD
                else dispatch.get_eds_detector_state(general_settings)
            )
        except Exception as error:
            print(
                f"\tWARNING: could not read the {technique.value} detector state "
                f"({type(error).__name__}: {error}); treating it as in the way."
            )
            states[detector] = tbt.RetractableDeviceState.ERROR
    return states


def use_for_collision_checks(general_settings: tbt.GeneralSettings) -> None:
    """
    Make microscope collision checks ask this experiment's external backends.

    `insertable_devices.detectors_will_collide`, used for every detector
    insertion including the CBS, then reads the EBSD/EDS states through the
    dispatcher instead of LaserControl. Called by the workflow once the
    experiment's settings are known.
    """
    devices.set_external_detector_states(
        lambda: external_detector_states(general_settings)
    )


def _collides_with_external(detector: tbt.DetectorType) -> bool:
    """Whether a detector's collision partners include an external detector."""
    return any(
        detector in combo
        and any(other in _DETECTOR.values() and other != detector for other in combo)
        for combo in Constants.detector_collisions
    )


def check_safe_for_stage_motion(general_settings: tbt.GeneralSettings) -> bool:
    """
    Refuse stage motion while a configured external detector may be in the way.

    Called before each step's stage move, after the detectors were retracted,
    so it catches a retraction that silently did not complete.

    ## Returns

    - `bool`: True when every configured detector reports retracted. A detector
      whose position is indeterminate is reported but does not stop the move.

    ## Raises

    - `DetectorError`: If a detector reports inserted, moving, or error (an
      unreadable state counts as error).
    """
    blocking = (
        tbt.RetractableDeviceState.INSERTED,
        tbt.RetractableDeviceState.BUSY,
        tbt.RetractableDeviceState.ERROR,
    )
    problems = []
    for detector, state in external_detector_states(general_settings).items():
        if state in blocking:
            problems.append(f"{detector.value} is {state.name}")
        elif state != tbt.RetractableDeviceState.RETRACTED:
            print(
                f"\tWARNING: the {detector.value} detector reports {state.name}; "
                "moving the stage anyway. Check it on the chamber CCD."
            )
    if problems:
        raise DetectorError(
            "Refusing to move the stage while an external detector may be in the "
            "way: " + "; ".join(problems)
        )
    return True


# ----------------------------------------------------------------------
# Motion
# ----------------------------------------------------------------------


def _guarded_insert(microscope, general_settings, technique) -> bool:
    """Check for collisions, then insert under the live chamber CCD."""
    detector = _DETECTOR[technique]
    states = (
        external_detector_states(general_settings)
        if _collides_with_external(detector)
        else None
    )
    if devices.detectors_will_collide(
        microscope=microscope, detector_to_insert=detector, external_states=states
    ):
        raise DetectorError(
            f"Cannot insert the {detector.value} detector, which may collide with "
            "another detector. Disallowed combinations are: "
            f"{Constants.detector_collisions}"
        )
    insert = (
        dispatch.insert_ebsd_camera
        if technique == EBSD
        else dispatch.insert_eds_detector
    )
    with devices.ccd_live_view(microscope=microscope):
        return insert(microscope, general_settings)


def _guarded_retract(microscope, general_settings, technique) -> bool:
    """Retract under the live chamber CCD; nothing to do without an OEM."""
    if dispatch.backend(general_settings, technique) is None:
        return True
    retract = (
        dispatch.retract_ebsd_camera
        if technique == EBSD
        else dispatch.retract_eds_detector
    )
    # Retracting is the safe direction: if the CCD cannot be shown (say the
    # microscope disconnected after an error), retract anyway, with a warning.
    with devices.ccd_live_view(microscope=microscope, required=False):
        return retract(microscope, general_settings)


def insert_ebsd_camera(
    *,
    microscope: tbt.Microscope,
    general_settings: tbt.GeneralSettings,
) -> bool:
    """Insert the EBSD camera, after a collision check, under the chamber CCD."""
    return _guarded_insert(microscope, general_settings, EBSD)


def insert_eds_detector(
    *,
    microscope: tbt.Microscope,
    general_settings: tbt.GeneralSettings,
) -> bool:
    """
    Insert the EDS detector, after a collision check, under the chamber CCD.

    Also used for concurrent EDS during an EBSD scan: detector motion follows
    the detector's own OEM, while the map follows the step type.
    """
    return _guarded_insert(microscope, general_settings, EDS)


def retract_ebsd_camera(
    *,
    microscope: tbt.Microscope,
    general_settings: tbt.GeneralSettings,
) -> bool:
    """Retract the EBSD camera under the chamber CCD. No EBSD OEM: nothing to do."""
    return _guarded_retract(microscope, general_settings, EBSD)


def retract_eds_detector(
    *,
    microscope: tbt.Microscope,
    general_settings: tbt.GeneralSettings,
) -> bool:
    """Retract the EDS detector under the chamber CCD. No EDS OEM: nothing to do."""
    return _guarded_retract(microscope, general_settings, EDS)


def retract_all_external_devices(
    *,
    microscope: tbt.Microscope,
    general_settings: tbt.GeneralSettings,
) -> bool:
    """
    Retract every configured external detector.

    Used at the end of an experiment and on abort, so every retraction is
    attempted even if an earlier one fails.

    ## Returns

    - `bool`: True when every retraction succeeded.

    ## Raises

    - `DetectorError`: After attempting all retractions, if any failed.
    """
    failures = []
    for name, retract in (
        ("EBSD camera", retract_ebsd_camera),
        ("EDS detector", retract_eds_detector),
    ):
        try:
            if not retract(microscope=microscope, general_settings=general_settings):
                failures.append(f"{name}: retraction reported failure")
        except Exception as error:
            failures.append(f"{name}: {type(error).__name__}: {error}")
    if failures:
        raise DetectorError("Could not retract: " + "; ".join(failures))
    return True


# ----------------------------------------------------------------------
# Mapping and metric logging
# ----------------------------------------------------------------------


def log_metric(
    *,
    general_settings: tbt.GeneralSettings,
    step: tbt.Step,
    slice_number: int,
    name: str,
    value: float,
) -> bool:
    """
    Record one measured metric in the experiment log.

    A metric with no registered dataset is reported and skipped rather than
    raising, so a vendor reporting something new cannot abort a running
    experiment.

    ## Returns

    - `bool`: True when the metric was logged, False when no dataset is defined.
    """
    logger = _METRIC_LOGGERS.get(name)
    if logger is None:
        print(
            f"\tWARNING: no log dataset is defined for metric '{name}'; "
            f"value {value} is only in the "
            f"'{Constants.external_map_dataset_name}' row."
        )
        return False
    logger(
        {
            "step_number": step.number,
            "step_name": step.name,
            "slice_number": slice_number,
            "log_filepath": general_settings.log_filepath,
        },
        value,
    )
    return True


def map_result_record(
    *,
    general_settings: tbt.GeneralSettings,
    step: tbt.Step,
    slice_number: int,
    result: tbt.MapResult,
) -> tbt.MapResult:
    """Log a map's result row and metrics, and print its files and messages.

    The `External Map` row keeps every field of the result, so a metric with no
    dataset of its own is still recorded there.
    """
    log.external_map(
        step_number=step.number,
        step_name=step.name,
        slice_number=slice_number,
        log_filepath=general_settings.log_filepath,
        dataset_name=Constants.external_map_dataset_name,
        result=result,
    )
    for name, value in result.metrics.items():
        log_metric(
            general_settings=general_settings,
            step=step,
            slice_number=slice_number,
            name=name,
            value=value,
        )
    for path in result.files:
        print(f"\t{result.name}: wrote {path}")
    for message in result.messages:
        print(f"\t{result.name}: {message}")
    return result


def _check_step_settings(step_settings, technique) -> None:
    expected = _STEP_SETTINGS_TYPE[technique]
    if not isinstance(step_settings, expected):
        raise TypeError(
            f"{technique.value} needs {expected.__name__}, got "
            f"{type(step_settings).__name__}."
        )


def map_ebsd(
    *,
    general_settings: tbt.GeneralSettings,
    step_settings: tbt.EBSDSettings,
    slice_number: int,
    step: tbt.Step,
) -> tbt.MapResult:
    """
    Collect one EBSD map and log its metrics.

    The camera (and the EDS detector, for concurrent EDS) must already be
    inserted; retract them afterwards with `retract_ebsd_camera` (and
    `retract_eds_detector`).
    """
    _check_step_settings(step_settings, EBSD)
    return map_result_record(
        general_settings=general_settings,
        step=step,
        slice_number=slice_number,
        result=dispatch.map_ebsd(general_settings, step_settings, slice_number),
    )


def map_eds(
    *,
    general_settings: tbt.GeneralSettings,
    step_settings: tbt.EDSSettings,
    slice_number: int,
    step: tbt.Step,
) -> tbt.MapResult:
    """Collect one EDS map and log its metrics; see `map_ebsd`."""
    _check_step_settings(step_settings, EDS)
    return map_result_record(
        general_settings=general_settings,
        step=step,
        slice_number=slice_number,
        result=dispatch.map_eds(general_settings, step_settings, slice_number),
    )
