#!/usr/bin/python3
"""Microscope imaging configuration and acquisition utilities.

This module provides the imaging-control functions used throughout `pytribeam`.
It includes helpers for selecting microscope views and imaging devices,
configuring electron/ion beam parameters, setting detector state, configuring
scan settings, and acquiring image frames.

Most workflows should use `image_operation` or `prepare_imaging` rather than
calling low-level beam, detector, and scan setters directly.

## Typical usage

```python
from pytribeam import image

image.image_operation(
    step=step,
    image_settings=image_settings,
    general_settings=general_settings,
    slice_number=slice_number,
)
```

For lower-level control:

```python
from pytribeam import image
import pytribeam.types as tbt

image.set_view(microscope, tbt.ViewQuad.UPPER_LEFT)
image.set_beam_device(microscope, tbt.Device.ELECTRON_BEAM)
image.prepare_imaging(image_settings)
```

## Main entry points

- `image_operation`: perform a complete image-acquisition operation for one
  workflow step and slice.
- `prepare_imaging`: apply beam, detector, and scan settings before acquisition.
- `collect_single_image`: acquire and save one image frame.
- `collect_multiple_images`: acquire multiple image frames.
- `imaging_device`: select the active beam/device and prepare voltage/current.
- `imaging_detector`: configure and insert the requested detector when needed.
- `imaging_scan`: apply scan settings other than resolution.

## Beam configuration

Beam helper functions configure common electron- and ion-beam properties,
including voltage, current, dwell time, horizontal field width, working distance,
scan rotation, scan resolution, full-frame scan mode, and angular corrections.

The generic beam helpers operate on `tbt.ElectronBeam` and `tbt.IonBeam`
settings objects and use shared dispatch/utility behavior to access the
corresponding microscope beam object.

## Detector configuration

Detector helper functions select detector type and mode, set contrast and
brightness, and optionally run automatic contrast/brightness adjustment.
Insertable detectors are handled through `pytribeam.insertable_devices`.

## Image acquisition

The acquisition helpers support both preset and custom scan resolutions. Image
files are written according to the paths and formats defined by the active
`tbt.ImageSettings` and workflow settings.

## Unit conventions

User-facing imaging settings use explicit field names to indicate units:

| Quantity | Units |
| --- | --- |
| Beam voltage | kilovolts |
| Beam current | nanoamperes |
| Dwell time | microseconds |
| Horizontal field width | millimeters |
| Working distance | millimeters |
| Scan rotation | degrees |
| Contrast/brightness | normalized range from 0 to 1 |

Values are converted internally as needed before being passed to the microscope
API.

> **Warning**
>
> Functions in this module can change microscope beam, detector, scan, and image
> acquisition state. Confirm that the selected beam, detector, field of view,
> scan conditions, and save paths are appropriate before acquiring images.

<hr style="height: 12px; background-color: #333; border: none;">
"""

__all__ = [
    "RestoreError",
    "detector_settings_restored",
    "focus_bin",
    "focus_metric",
    "noise_sigma",
    "get_available_detector_types",
    "get_available_detector_modes",
    "get_available_insertable_detector_states",
    "get_available_insertable_detectors",
    "beam_angular_correction",
    "beam_current",
    "beam_dwell_time",
    "beam_hfw",
    "beam_ready",
    "beam_scan_full_frame",
    "beam_scan_resolution",
    "beam_scan_rotation",
    "beam_voltage",
    "beam_working_distance",
    "collect_multiple_images",
    "collect_single_image",
    "detector_auto_cb",
    "detector_brightness",
    "detector_cb",
    "detector_contrast",
    "detector_mode",
    "detector_type",
    "grab_custom_resolution_frame",
    "grab_preset_resolution_frame",
    "image_operation",
    "autofocus_apply",
    "imaging_detector",
    "imaging_device",
    "imaging_scan",
    "prepare_imaging",
    "read_beam_device",
    "read_view",
    "set_beam_device",
    "set_detector",
    "set_view",
]

# Default python modules
# from functools import singledispatch
import contextlib
from pathlib import Path
import time
import warnings
from typing import Iterator, List, Optional
import math

import numpy as np

# Local scripts
import pytribeam.constants as cs
import pytribeam.insertable_devices as devices
import pytribeam.types as tbt
import pytribeam.utilities as ut
import pytribeam.advance as advance
import pytribeam.autofocus as autofocus
import pytribeam.log as log


def get_available_detector_types(
    microscope: tbt.Microscope, device: Optional[tbt.Device] = None
) -> List[tbt.DetectorType]:
    """
    Get the list of available detector types for a given device

    ## Parameters

    - `microscope` (`Microscope`): The microscope object from which to retrieve the application files.
    - `device` (`Device`): The device to check.

    ## Returns

    - `List[DetectorType]`: A sorted list of detector types available on the microscope.
    """
    # Get the original device
    original_device = tbt.Device(microscope.imaging.get_active_device())

    # Parse device
    if device is None:
        device = original_device

    # Set device
    set_beam_device(microscope, device)

    # Get the original detector type and mode for the target device
    original_detector_type = tbt.DetectorType(microscope.detector.type.value)
    original_detector_mode = tbt.DetectorMode(microscope.detector.mode.value)

    # Loop over the modes that autoscript provides and make sure they can actually be set (it lies)
    available_types = []
    for dt in microscope.detector.type.available_values:
        dt = tbt.DetectorType(dt)
        try:
            # make requested detector the active detector
            detector_type(microscope, dt)
        except:
            pass
        else:
            available_types.append(dt)

    # Clean up
    detector_type(microscope, original_detector_type)
    detector_mode(microscope, original_detector_mode)
    set_beam_device(microscope, original_device)

    return available_types


def get_available_detector_modes(
    microscope: tbt.Microscope,
    device: Optional[tbt.Device] = None,
    detector: Optional[tbt.DetectorType] = None,
):
    """
    Get the list of available detector modes for a given detector type

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object from which to retrieve the application files.
    - `device` (`Device`): The device to check.
    - `detector_type` (`tbt.DetectorType`): The detector type to check modes for. If None, returns the modes for the current device

    ## Returns

    - `List[str]`: A sorted list of detector types available on the microscope.
    """
    # Get the original device
    original_device = tbt.Device(microscope.imaging.get_active_device())

    # Parse device
    if device is None:
        device = original_device

    # Set device
    set_beam_device(microscope, device)

    # Get the original detector type and mode for the target device
    original_detector_type = tbt.DetectorType(microscope.detector.type.value)
    original_detector_mode = tbt.DetectorMode(microscope.detector.mode.value)

    # Parse the detector type
    if detector is None:
        detector = original_detector_type

    # Set the detector to the requested value
    if original_detector_type != detector:
        try:
            # make requested detector the active detector
            detector_type(microscope, detector)
        except:
            warnings.warn(
                f"""Warning. Invalid detector type of "{detector.value}" for currently selected device
                of "{tbt.Device(microscope.imaging.get_active_device()).value}" or detector not found on this system.
                No detector modes will be returned."""
            )
            # Clean up
            detector_type(microscope, original_detector_type)
            detector_mode(microscope, original_detector_mode)
            set_beam_device(microscope, original_device)
            return

    # Get the available values of detector mode for this type
    available_modes = [
        tbt.DetectorMode(dm) for dm in microscope.detector.mode.available_values
    ]

    # Clean up
    detector_type(microscope, original_detector_type)
    detector_mode(microscope, original_detector_mode)
    set_beam_device(microscope, original_device)

    return available_modes


def get_available_insertable_detector_states(
    microscope: tbt.Microscope,
) -> List[tbt.DetectorType]:
    """
    Get the state of all insertable detectors available on the microscope

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object from which to retrieve the application files.

    ## Returns

    - `List[DetectorType]`: A sorted list of insertable detector types available on the microscope.
    """
    # Get the original device
    original_device = tbt.Device(microscope.imaging.get_active_device())
    device = tbt.Device.ELECTRON_BEAM
    set_beam_device(microscope, device)

    # Get the original detector type and mode for the target device
    original_detector_type = tbt.DetectorType(microscope.detector.type.value)
    original_detector_mode = tbt.DetectorMode(microscope.detector.mode.value)

    insertable_detector_states = []
    for dt in get_available_detector_types(microscope, device):
        if devices.detector_insertable(microscope=microscope, detector=dt):
            state = devices.detector_state(microscope=microscope, detector=dt)
            insertable_detector_states.append((dt, state))

    # Clean up
    detector_type(microscope, original_detector_type)
    detector_mode(microscope, original_detector_mode)
    set_beam_device(microscope, original_device)

    return insertable_detector_states


def get_available_insertable_detectors(
    microscope: tbt.Microscope,
) -> List[tbt.DetectorType]:
    """
    Get the list of available detector types that are insertable

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object from which to retrieve the application files.

    ## Returns

    - `List[DetectorType]`: A sorted list of insertable detector types available on the microscope.
    """
    # Get the original device
    original_device = tbt.Device(microscope.imaging.get_active_device())
    device = tbt.Device.ELECTRON_BEAM
    set_beam_device(microscope, device)

    # Get the original detector type and mode for the target device
    original_detector_type = tbt.DetectorType(microscope.detector.type.value)
    original_detector_mode = tbt.DetectorMode(microscope.detector.mode.value)

    insertable_detectors = []
    for dt in get_available_detector_types(microscope, device):
        if devices.detector_insertable(microscope=microscope, detector=dt):
            insertable_detectors.append(dt)

    # Clean up
    detector_type(microscope, original_detector_type)
    detector_mode(microscope, original_detector_mode)
    set_beam_device(microscope, original_device)

    return insertable_detectors


######################


class RestoreError(RuntimeError):
    """The device, detector type, or detector mode could not be restored after a
    temporary change, so the microscope UI may not be as it was."""


@contextlib.contextmanager
def detector_settings_restored(
    microscope: tbt.Microscope,
    device: Optional[tbt.Device] = None,
) -> Iterator[tbt.DetectorType]:
    """
    Temporarily switch the active device, and restore the device, detector type,
    and detector mode afterwards, however the block exits.

    Used by the functions that probe which detectors and modes are available,
    which change the active detector while they search. The detector type and
    mode are read after switching to *device*, since detector settings belong
    to the device, and restored on it before switching back.

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object to use.
    - `device` (`tbt.Device, optional`): The device to switch to while probing. If None, the active device is used.

    ## Yields

    - `tbt.DetectorType`: The detector type that was active on *device* before the block.

    ## Raises

    - `RestoreError`: If any setting could not be restored. Every setting is still attempted. If the block itself raised, that error propagates unchanged and the restore failure is reported as a warning, so neither is lost.
    """
    original_device = tbt.Device(microscope.imaging.get_active_device())
    if device is None:
        device = original_device
    set_beam_device(microscope, device)
    original_detector_type = tbt.DetectorType(microscope.detector.type.value)
    original_detector_mode = tbt.DetectorMode(microscope.detector.mode.value)
    block_raised = True
    try:
        yield original_detector_type
        block_raised = False
    finally:
        steps = (
            (
                "detector type",
                lambda: detector_type(microscope, original_detector_type),
            ),
            (
                "detector mode",
                lambda: detector_mode(microscope, original_detector_mode),
            ),
            ("device", lambda: set_beam_device(microscope, original_device)),
        )
        failed = []
        for name, step in steps:
            try:
                step()
            except Exception as error:
                failed.append(f"{name} ({error})")
        if failed:
            message = "Could not restore the " + ", ".join(failed) + "."
            if block_raised:
                warnings.warn(message)  # the block's own error is propagating
            else:
                raise RestoreError(message)


def get_available_detector_types(
    microscope: tbt.Microscope, device: Optional[tbt.Device] = None
) -> List[tbt.DetectorType]:
    """
    Get the list of available detector types for a given device

    ## Parameters

    - `microscope` (`Microscope`): The microscope object from which to retrieve the application files.
    - `device` (`Device`): The device to check.

    ## Returns

    - `List[DetectorType]`: A sorted list of detector types available on the microscope.

    The active device, detector type, and detector mode are restored afterwards,
    even if probing fails (see `detector_settings_restored`).

    ## Raises

    - `RestoreError`: If a setting could not be restored afterwards.
    """
    with detector_settings_restored(microscope, device):
        # Make sure each detector type AutoScript lists can actually be set (it lies)
        available_types = []
        for dt in microscope.detector.type.available_values:
            dt = tbt.DetectorType(dt)
            try:
                # make requested detector the active detector
                detector_type(microscope, dt)
            except:
                pass
            else:
                available_types.append(dt)
    return available_types


def get_available_detector_modes(
    microscope: tbt.Microscope,
    device: Optional[tbt.Device] = None,
    detector: Optional[tbt.DetectorType] = None,
):
    """
    Get the list of available detector modes for a given detector type

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object from which to retrieve the application files.
    - `device` (`Device`): The device to check.
    - `detector_type` (`tbt.DetectorType`): The detector type to check modes for. If None, returns the modes for the current device

    ## Returns

    - `List[DetectorMode]`: The detector modes available for the detector, or None (with a warning) if the detector cannot be selected on this device.

    The active device, detector type, and detector mode are restored afterwards,
    even if probing fails (see `detector_settings_restored`).

    ## Raises

    - `RestoreError`: If a setting could not be restored afterwards.
    """
    with detector_settings_restored(microscope, device) as original_detector_type:
        if detector is None:
            detector = original_detector_type

        # Set the detector to the requested value
        if original_detector_type != detector:
            try:
                # make requested detector the active detector
                detector_type(microscope, detector)
            except:
                warnings.warn(
                    f"""Warning. Invalid detector type of "{detector.value}" for currently selected device
                    of "{tbt.Device(microscope.imaging.get_active_device()).value}" or detector not found on this system.
                    No detector modes will be returned."""
                )
                return None

        # Get the available values of detector mode for this type
        available_modes = [
            tbt.DetectorMode(dm) for dm in microscope.detector.mode.available_values
        ]
    return available_modes


def get_available_insertable_detector_states(
    microscope: tbt.Microscope,
) -> List[tbt.DetectorType]:
    """
    Get the state of all insertable detectors available on the microscope

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object from which to retrieve the application files.

    ## Returns

    - `List[Tuple[DetectorType, RetractableDeviceState]]`: Each insertable detector and its state.

    The active device, detector type, and detector mode are restored afterwards,
    even if probing fails (see `detector_settings_restored`).

    ## Raises

    - `RestoreError`: If a setting could not be restored afterwards.
    """
    device = tbt.Device.ELECTRON_BEAM
    with detector_settings_restored(microscope, device):
        insertable_detector_states = []
        for dt in get_available_detector_types(microscope, device):
            if devices.detector_insertable(microscope=microscope, detector=dt):
                state = devices.detector_state(microscope=microscope, detector=dt)
                insertable_detector_states.append((dt, state))
    return insertable_detector_states


def get_available_insertable_detectors(
    microscope: tbt.Microscope,
) -> List[tbt.DetectorType]:
    """
    Get the list of available detector types that are insertable

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object from which to retrieve the application files.

    ## Returns

    - `List[DetectorType]`: A sorted list of insertable detector types available on the microscope.

    The active device, detector type, and detector mode are restored afterwards,
    even if probing fails (see `detector_settings_restored`).

    ## Raises

    - `RestoreError`: If a setting could not be restored afterwards.
    """
    device = tbt.Device.ELECTRON_BEAM
    with detector_settings_restored(microscope, device):
        insertable_detectors = []
        for dt in get_available_detector_types(microscope, device):
            if devices.detector_insertable(microscope=microscope, detector=dt):
                insertable_detectors.append(dt)
    return insertable_detectors


def beam_angular_correction(
    microscope: tbt.Microscope,
    dynamic_focus: bool,
    tilt_correction: bool,
    # correction_angle_deg: float = None,
    delay_s: float = 0.5,
) -> bool:
    """
    Uses auto mode to set tilt correction and dynamic focus.

    This function configures the electron beam's angular correction mode to automatic,
    sets the scan rotation to zero, and enables or disables dynamic focus and tilt correction
    based on the provided parameters.

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object to configure.
    - `dynamic_focus` (`bool`): If True, dynamic focus will be turned on. If False, dynamic focus will be turned off.
    - `tilt_correction` (`bool`): If True, tilt correction will be turned on. If False, tilt correction will be turned off.
    - `delay_s` (`float, optional`): The delay in seconds to wait after turning dynamic focus or tilt correction on or off (default is 0.5).

    ## Returns

    - `bool`: True if the configuration is successful, False otherwise.

    ## Raises

    - `SystemError`: If unable to turn dynamic focus or tilt correction on or off.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> success = beam_angular_correction(microscope, dynamic_focus=True, tilt_correction=False)
    >>> print(success)
    True"""
    angular_correction = microscope.beams.electron_beam.angular_correction
    angular_correction.mode = tbt.AngularCorrectionMode.AUTOMATIC
    # scan rotation must be zero for auto mode
    microscope.beams.electron_beam.scanning.rotation.value = 0.0

    # manual adjustment not implemented yet, only works at zero scan rotation
    # if correction_angle_deg is not None:
    #     angular_correction.mode = tbt.AngularCorrectionMode.MANUAL
    if dynamic_focus:
        angular_correction.dynamic_focus.turn_on()
        time.sleep(delay_s)
        if not angular_correction.dynamic_focus.is_on:
            raise SystemError("Unable to turn dynamic focus on.")
    if (not dynamic_focus) or (dynamic_focus is None):
        angular_correction.dynamic_focus.turn_off()
        time.sleep(delay_s)
        if angular_correction.dynamic_focus.is_on:
            raise SystemError("Unable to turn dynamic focus off.")

    if tilt_correction:
        angular_correction.tilt_correction.turn_on()
        time.sleep(delay_s)
        if not angular_correction.tilt_correction.is_on:
            raise SystemError("Unable to turn tilt correction on.")
    if (not tilt_correction) or (tilt_correction is None):
        angular_correction.tilt_correction.turn_off()
        time.sleep(delay_s)
        if angular_correction.tilt_correction.is_on:
            raise SystemError("Unable to turn tilt correction off.")


def beam_current(
    beam: tbt.Beam,
    microscope: tbt.Microscope,
    current_na: float,
    current_tol_na: float,
    delay_s: float = 5.0,
) -> bool:
    """
    Sets the current for the selected beam type, with inputs in units of nanoamps.

    This function sets the beam current for the specified beam type on the microscope.
    If the current difference exceeds the tolerance, it adjusts the beam current and
    waits for the specified delay.

    ## Parameters

    - `beam` (`tbt.Beam`): The beam type to configure.
    - `microscope` (`tbt.Microscope`): The microscope object to configure.
    - `current_na` (`float`): The desired beam current in nanoamps.
    - `current_tol_na` (`float`): The tolerance for the beam current in nanoamps.
    - `delay_s` (`float, optional`): The delay in seconds to wait after adjusting the beam current (default is 5.0).

    ## Returns

    - `bool`: True if the beam current is set successfully, False otherwise.

    ## Raises

    - `ValueError`: If the beam current cannot be adjusted within the specified tolerance.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> beam = tbt.ElectronBeam(settings=None)
    >>> success = beam_current(beam, microscope, current_na=1.0, current_tol_na=0.1)
    >>> print(success)
    True"""
    selected_beam = ut.beam_type(beam, microscope)

    exisiting_current_a = selected_beam.beam_current.value  # amps
    delta_current_na = abs(
        exisiting_current_a * cs.Conversions.A_TO_NA - current_na
    )  # nanoamps
    if delta_current_na > current_tol_na:
        warnings.warn(
            "Requested beam current is not the current setting, imaging conditions may be non-ideal."
        )
        print("Adjusting beam current...")
        selected_beam.beam_current.value = current_na * cs.Conversions.NA_TO_A
        time.sleep(delay_s)

        new_current_na = selected_beam.beam_current.value * cs.Conversions.A_TO_NA
        current_diff_na = abs(new_current_na - current_na)
        if current_diff_na > current_tol_na:
            raise ValueError(
                f"""Could not correctly adjust beam voltage,
                requested {current_na} nA, current beam current is
                {new_current_na} nA"""
            )

    return True


def beam_dwell_time(
    beam: tbt.Beam,
    microscope: tbt.Microscope,
    dwell_us: float,
    delay_s: float = 0.1,
) -> bool:
    """
    Sets the dwell time for the selected beam, with inputs in units of microseconds.

    This function sets the dwell time for the specified beam type on the microscope.
    It converts the dwell time from microseconds to seconds, sets the dwell time, and
    waits for the specified delay.

    ## Parameters

    - `beam` (`tbt.Beam`): The beam type to configure.
    - `microscope` (`tbt.Microscope`): The microscope object to configure.
    - `dwell_us` (`float`): The desired dwell time in microseconds.
    - `delay_s` (`float, optional`): The delay in seconds to wait after adjusting the dwell time (default is 0.1).

    ## Returns

    - `bool`: True if the dwell time is set successfully, False otherwise.

    ## Raises

    - `ValueError`: If the dwell time cannot be adjusted correctly.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> beam = tbt.ElectronBeam(settings=None)
    >>> success = beam_dwell_time(beam, microscope, dwell_us=10.0)
    >>> print(success)
    True"""
    selected_beam = ut.beam_type(beam, microscope)
    dwell_s = dwell_us * cs.Conversions.US_TO_S
    selected_beam.scanning.dwell_time.value = dwell_s
    time.sleep(delay_s)
    if not math.isclose(
        selected_beam.scanning.dwell_time.value,
        dwell_s,
        rel_tol=cs.Constants.beam_dwell_tol_ratio,
    ):
        raise ValueError(
            f"""Could not correctly adjust dwell time,
            requested {dwell_s} seconds, current dwell time is
            {selected_beam.scanning.dwell_time.value} seconds"""
        )

    return True


def beam_hfw(
    beam: tbt.Beam,
    microscope: tbt.Microscope,
    hfw_mm: float,
    delay_s: float = 0.1,
    hfw_tol_mm: float = 1e-6,  # 1 nm of tolerance
) -> bool:
    """
    Sets the horizontal field width for the selected beam, with inputs in units of millimeters.

    This function sets the horizontal field width (HFW) for the specified beam type on the microscope.
    It converts the HFW from millimeters to meters, sets the HFW, and waits for the specified delay.
    This should be done after adjusting the working distance.

    ## Parameters

    - `beam` (`tbt.Beam`): The beam type to configure.
    - `microscope` (`tbt.Microscope`): The microscope object to configure.
    - `hfw_mm` (`float`): The desired horizontal field width in millimeters.
    - `delay_s` (`float, optional`): The delay in seconds to wait after adjusting the HFW (default is 0.1).

    ## Returns

    - `bool`: True if the HFW is set successfully, False otherwise.

    ## Raises

    - `ValueError`: If the HFW cannot be adjusted correctly.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> beam = tbt.ElectronBeam(settings=None)
    >>> success = beam_hfw(beam, microscope, hfw_mm=1.0)
    >>> print(success)
    True"""
    selected_beam = ut.beam_type(beam, microscope)
    hfw_m = hfw_mm * cs.Conversions.MM_TO_M
    selected_beam.horizontal_field_width.value = hfw_m
    time.sleep(delay_s)
    if not math.isclose(
        selected_beam.horizontal_field_width.value,
        hfw_m,
        abs_tol=hfw_tol_mm
        * cs.Conversions.MM_TO_M,  # convert to meters for autoscript calls
    ):
        raise ValueError(
            f"""Could not correctly adjust horizontal field width,
            requested {hfw_mm} millimeters, current field with is
            {selected_beam.horizontal_field_width.value * cs.Conversions.M_TO_MM} millimeters"""
        )

    return True


def read_beam_shift(
    beam: tbt.Beam,
    microscope: tbt.Microscope,
) -> tbt.Point:
    selected_beam = ut.beam_type(beam, microscope)
    return selected_beam.beam_shift.value


def set_beam_shift(
    beam: tbt.Beam,
    microscope: tbt.Microscope,
    shift: tbt.Point,
    delay_s: float = 0.1,
    shift_tol_m: float = 0.01e-6,  # 10 nm of tolerance
) -> bool:
    selected_beam = ut.beam_type(beam, microscope)
    selected_beam.beam_shift.value = shift
    time.sleep(delay_s)
    if not math.isclose(
        selected_beam.beam_shift.value.x, shift.x, abs_tol=shift_tol_m
    ) or not math.isclose(
        selected_beam.beam_shift.value.y, shift.y, abs_tol=shift_tol_m
    ):
        raise ValueError(
            f"""Could not correctly adjust beam shift,
            requested {shift}, current shift is
            {selected_beam.beam_shift.value}"""
        )


def beam_ready(
    beam: tbt.Beam,
    microscope: tbt.Microscope,
    delay_s: float = 5.0,
    attempts: int = 2,
) -> bool:
    """
    Checks if the beam is on or blanked, and tries to turn it on and unblank it if possible.

    This function checks the vacuum state, ensures the beam is on, and unblanks the beam if it is blanked.
    It makes multiple attempts to turn on and unblank the beam, waiting for the specified delay between attempts.

    ## Parameters

    - `beam` (`tbt.Beam`): The beam type to check.
    - `microscope` (`tbt.Microscope`): The microscope object to check.
    - `delay_s` (`float, optional`): The delay in seconds to wait between attempts (default is 5.0).
    - `attempts` (`int, optional`): The number of attempts to turn on and unblank the beam (default is 2).

    ## Returns

    - `bool`: True if the beam is ready (on and unblanked), False otherwise.

    ## Raises

    - `ValueError`: If the vacuum is not pumped. If the beam cannot be turned on after the specified number of attempts. If the beam cannot be unblanked after the specified number of attempts.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> beam = tbt.ElectronBeam(settings=None)
    >>> success = beam_ready(beam, microscope)
    >>> print(success)
    True"""
    selected_beam = ut.beam_type(beam, microscope)

    # check vaccum
    vacuum = microscope.vacuum.chamber_state
    if vacuum != tbt.VacuumState.PUMPED.value:
        raise ValueError(f'Vacuum is not pumped, current state is "{vacuum}"')

    # check beam on
    count: int = 0
    while count < attempts:
        beam_on = selected_beam.is_on
        if not beam_on:
            selected_beam.turn_on()
            time.sleep(delay_s)
        count += 1
    if not beam_on:
        raise ValueError(
            f"Unable to turn on {beam.type} beam after {attempts} attempts."
        )

    # check beam blank
    count: int = 0
    while count < attempts:
        beam_blank = selected_beam.is_blanked
        if beam_blank:
            selected_beam.unblank()
            time.sleep(delay_s)
        count += 1
    if beam_blank:
        raise ValueError(
            f"Unable to unblank {beam.type} beam after {attempts} attempts."
        )

    return True


def beam_scan_full_frame(
    beam: tbt.Beam,
    microscope: tbt.Microscope,
) -> bool:
    """
    Set beam scan mode to full frame.

    This function sets the scanning mode of the specified beam to full frame on the microscope.

    ## Parameters

    - `beam` (`tbt.Beam`): The beam type to configure.
    - `microscope` (`tbt.Microscope`): The microscope object to configure.

    ## Returns

    - `bool`: True if the scan mode is set to full frame successfully, False otherwise.

    ## Raises

    - `SystemError`: If unable to set the scan mode to full frame.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> beam = tbt.ElectronBeam(settings=None)
    >>> success = beam_scan_full_frame(beam, microscope)
    >>> print(success)
    True"""
    selected_beam = ut.beam_type(beam, microscope)
    selected_beam.scanning.mode.set_full_frame()
    scan_mode = selected_beam.scanning.mode.value
    if not scan_mode == tbt.ScanMode.FULL_FRAME.value:
        raise SystemError(
            f"Unable to set imaging to full frame. Current scan mode is {scan_mode}."
        )
    return True


def beam_scan_resolution(
    beam: tbt.Beam,
    microscope: tbt.Microscope,
    resolution: tbt.Resolution,
    delay_s: float = 0.1,
) -> bool:
    """
    Sets the scan resolution for the selected beam, with inputs in units of preset resolutions.

    This function sets the scan resolution for the specified beam type on the microscope.
    It only works for preset resolutions and waits for the specified delay after setting the resolution.

    ## Parameters

    - `beam` (`tbt.Beam`): The beam type to configure.
    - `microscope` (`tbt.Microscope`): The microscope object to configure.
    - `resolution` (`tbt.Resolution`): The desired scan resolution (must be a preset resolution).
    - `delay_s` (`float, optional`): The delay in seconds to wait after adjusting the resolution (default is 0.1).

    ## Returns

    - `bool`: True if the scan resolution is set successfully, False otherwise.

    ## Raises

    - `ValueError`: If a custom resolution is requested or if the resolution cannot be adjusted correctly.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> import pytribeam.utility as ut
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> beam = tbt.ElectronBeam(settings=None)
    >>> resolution = tbt.PresetResolution.HIGH
    >>> success = beam_scan_resolution(beam, microscope, resolution)
    >>> print(success)
    True"""
    if not isinstance(resolution, tbt.PresetResolution):
        raise ValueError(
            f"Requested a custom resolution of {resolution.value}. Only preset resolutions allowed."
        )

    selected_beam = ut.beam_type(beam, microscope)
    selected_beam.scanning.resolution.value = resolution.value
    time.sleep(delay_s)
    if selected_beam.scanning.resolution.value != resolution.value:
        raise ValueError(
            f"""Could not correctly adjust scan resolution,
            requested {resolution}, current resolution is
            {selected_beam.scanning.resolution.value}"""
        )

    return True


def beam_scan_rotation(
    beam: tbt.Beam,
    microscope: tbt.Microscope,
    rotation_deg: float,
    delay_s: float = 0.1,
) -> bool:
    """
    Sets the scan rotation for the selected beam, with inputs in units of degrees.

    This function sets the scan rotation for the specified beam type on the microscope.
    It converts the rotation from degrees to radians, sets the scan rotation, and waits for the specified delay.

    ## Parameters

    - `beam` (`tbt.Beam`): The beam type to configure.
    - `microscope` (`tbt.Microscope`): The microscope object to configure.
    - `rotation_deg` (`float`): The desired scan rotation in degrees.
    - `delay_s` (`float, optional`): The delay in seconds to wait after adjusting the scan rotation (default is 0.1).

    ## Returns

    - `bool`: True if the scan rotation is set successfully, False otherwise.

    ## Raises

    - `ValueError`: If the scan rotation cannot be adjusted correctly.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> beam = tbt.ElectronBeam(settings=None)
    >>> success = beam_scan_rotation(beam, microscope, rotation_deg=45.0)
    >>> print(success)
    True"""
    selected_beam = ut.beam_type(beam, microscope)
    rotation_rad = rotation_deg * cs.Conversions.DEG_TO_RAD
    selected_beam.scanning.rotation.value = rotation_rad
    time.sleep(delay_s)
    if selected_beam.scanning.rotation.value != rotation_rad:
        raise ValueError(
            f"""Could not correctly adjust scan rotation,
            requested {rotation_rad} radians, current scan rotation is
            {selected_beam.scanning.rotation.value} radians"""
        )

    return True


def beam_voltage(
    beam: tbt.Beam,
    microscope: tbt.Microscope,
    voltage_kv: float,
    voltage_tol_kv: float,
    delay_s: float = 5.0,
) -> bool:
    """
    Sets the voltage for a given beam type, with inputs in units of kilovolts.

    This function sets the beam voltage for the specified beam type on the microscope.
    If the voltage difference exceeds the tolerance, it adjusts the beam voltage and waits for the specified delay.

    ## Parameters

    - `beam` (`tbt.Beam`): The beam type to configure.
    - `microscope` (`tbt.Microscope`): The microscope object to configure.
    - `voltage_kv` (`float`): The desired beam voltage in kilovolts.
    - `voltage_tol_kv` (`float`): The tolerance for the beam voltage in kilovolts.
    - `delay_s` (`float, optional`): The delay in seconds to wait after adjusting the beam voltage (default is 5.0).

    ## Returns

    - `bool`: True if the beam voltage is set successfully, False otherwise.

    ## Raises

    - `ValueError`: If the beam voltage cannot be adjusted within the specified tolerance. If the beam is not controllable.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> beam = tbt.ElectronBeam(settings=None)
    >>> success = beam_voltage(beam, microscope, voltage_kv=15.0, voltage_tol_kv=0.5)
    >>> print(success)
    True"""
    selected_beam = ut.beam_type(beam, microscope)

    exisiting_voltage_v = selected_beam.high_voltage.value  # volts
    delta_voltage_kv = abs(
        exisiting_voltage_v * cs.Conversions.V_TO_KV - voltage_kv
    )  # kilovolts
    if delta_voltage_kv > voltage_tol_kv:
        warnings.warn(
            "Requested beam current is not the current setting, imaging conditions may be non-ideal."
        )
        beam_controllable = selected_beam.high_voltage.is_controllable

        if not beam_controllable:
            raise ValueError(
                f"Unable to modify beam voltage, beam is not currently controllable."
            )
        print("Adjusting beam voltage...")
        selected_beam.high_voltage.value = voltage_kv * cs.Conversions.KV_TO_V
        time.sleep(delay_s)
        new_voltage_kv = selected_beam.high_voltage.value * cs.Conversions.V_TO_KV
        voltage_diff_kv = abs(new_voltage_kv - voltage_kv)
        if voltage_diff_kv > voltage_tol_kv:
            raise ValueError(
                f"""Could not correctly adjust beam voltage,
                requested {voltage_kv} kV, current beam voltage is
                {new_voltage_kv} kV"""
            )

    return True


def beam_working_distance(
    beam: tbt.Beam,
    microscope: tbt.Microscope,
    wd_mm: float,
    delay_s: float = 0.1,
) -> bool:
    """
    Sets the working distance for the selected beam, with inputs in units of millimeters.

    This function sets the working distance (WD) for the specified beam type on the microscope.
    It converts the WD from millimeters to meters, sets the WD, and waits for the specified delay.
    This should be done before adjusting the horizontal field width.

    ## Parameters

    - `beam` (`tbt.Beam`): The beam type to configure.
    - `microscope` (`tbt.Microscope`): The microscope object to configure.
    - `wd_mm` (`float`): The desired working distance in millimeters.
    - `delay_s` (`float, optional`): The delay in seconds to wait after adjusting the working distance (default is 0.1).

    ## Returns

    - `bool`: True if the working distance is set successfully, False otherwise.

    ## Raises

    - `ValueError`: If the working distance cannot be adjusted correctly.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> beam = tbt.ElectronBeam(settings=None)
    >>> success = beam_working_dist(beam, microscope, wd_mm=5.0)
    >>> print(success)
    True"""
    selected_beam = ut.beam_type(beam, microscope)
    wd_m = wd_mm * cs.Conversions.MM_TO_M
    selected_beam.working_distance.value = wd_m
    time.sleep(delay_s)
    if selected_beam.working_distance.value != wd_m:
        raise ValueError(
            f"""Could not correctly adjust working distance,
            requested {wd_m} meters, current working distance is
            {selected_beam.working_distance.value} meters"""
        )

    return True


def detector_auto_cb(
    microscope: tbt.Microscope,
    beam: tbt.Beam,
    settings: tbt.ScanArea,
    delay_s: float = 0.1,
) -> bool:
    """
    Detector auto contrast brightness. Currently only reduced scan area option is supported.

    This function sets the scanning mode to reduced area, runs the auto contrast-brightness function,
    and then sets the scanning mode back to full frame.

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object to configure.
    - `beam` (`tbt.Beam`): The beam type to configure.
    - `settings` (`tbt.ScanArea`): The scan area settings for the reduced area.
    - `delay_s` (`float, optional`): The delay in seconds to wait after each operation (default is 0.1).

    ## Returns

    - `bool`: True if the auto contrast-brightness is completed successfully, False otherwise.

    ## Raises

    - `SystemError`: If unable to set the scan mode to reduced area or full frame.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> beam = tbt.ElectronBeam(settings=None)
    >>> auto_cb_settings = tbt.ScanArea(left=0.1, top=0.1, width=0.8, height=0.8)
    >>> success = detector_auto_cb(microscope, beam, auto_cb_settings)
    >>> print(success)
    True"""
    selected_beam = ut.beam_type(beam, microscope)
    selected_beam.scanning.mode.set_reduced_area(
        left=settings.left,
        top=settings.top,
        width=settings.width,
        height=settings.height,
    )
    scan_mode = selected_beam.scanning.mode.value
    if not scan_mode == tbt.ScanMode.REDUCED_AREA.value:
        raise SystemError(
            f"Unable to set imaging to reduced area before auto contrast-brightness. Current scan mode is {scan_mode}."
        )
    microscope.auto_functions.run_auto_cb()
    time.sleep(delay_s)
    selected_beam.scanning.mode.set_full_frame()
    time.sleep(delay_s)

    new_scan_mode = selected_beam.scanning.mode.value
    if new_scan_mode != tbt.ScanMode.FULL_FRAME.value:
        raise SystemError(
            f"Unable to set imaging back to full frame after auto contrast-brightness. Current scan mode is {new_scan_mode}."
        )
    return True


def detector_brightness(
    microscope: tbt.Microscope,
    brightness: float,
    delay_s: float = 0.1,
) -> bool:
    """
    Sets the detector brightness with input from 0 to 1.

    This function sets the brightness for the detector on the microscope and waits for the specified delay.

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object to configure.
    - `brightness` (`float`): The desired brightness value (from 0 to 1).
    - `delay_s` (`float, optional`): The delay in seconds to wait after adjusting the brightness (default is 0.1).

    ## Returns

    - `bool`: True if the brightness is set successfully, False otherwise.

    ## Raises

    - `ValueError`: If the brightness cannot be adjusted correctly.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> success = detector_brightness(microscope, brightness=0.5)
    >>> print(success)
    True"""
    microscope.detector.brightness.value = brightness
    current_detector = microscope.detector.type.value
    time.sleep(delay_s)
    if not math.isclose(
        microscope.detector.brightness.value,
        brightness,
        abs_tol=cs.Constants.contrast_brightness_tolerance,
    ):
        raise ValueError(
            f"""Could not correctly adjust detector brightness,
            requested {brightness} on {current_detector} detector, 
            current brightness is {microscope.detector.brightness.value}"""
        )
    return True


def detector_contrast(
    microscope: tbt.Microscope,
    contrast: float,
    delay_s: float = 0.1,
) -> bool:
    """
    Sets the detector contrast with input from 0 to 1.

    This function sets the contrast for the detector on the microscope and waits for the specified delay.

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object to configure.
    - `contrast` (`float`): The desired contrast value (from 0 to 1).
    - `delay_s` (`float, optional`): The delay in seconds to wait after adjusting the contrast (default is 0.1).

    ## Returns

    - `bool`: True if the contrast is set successfully, False otherwise.

    ## Raises

    - `ValueError`: If the contrast cannot be adjusted correctly.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> success = detector_contrast(microscope, contrast=0.5)
    >>> print(success)
    True"""
    microscope.detector.contrast.value = contrast
    current_detector = microscope.detector.type.value
    time.sleep(delay_s)
    if not math.isclose(
        microscope.detector.contrast.value,
        contrast,
        abs_tol=cs.Constants.contrast_brightness_tolerance,
    ):
        raise ValueError(
            f"""Could not correctly adjust detector contrast,
            requested {contrast} on {current_detector} detector, 
            current contrast is {microscope.detector.contrast.value}"""
        )
    return True


def detector_cb(
    microscope: tbt.Microscope,
    detector_settings: tbt.Detector,
    beam: tbt.Beam,
) -> bool:
    """
    Sets detector contrast and brightness.

    This function sets the contrast and brightness for the detector on the microscope.
    It also runs the auto contrast-brightness function if specified in the detector settings.
    Supports initial settings of contrast and brightness with fixed values before auto adjustment.

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object to configure.
    - `detector_settings` (`tbt.Detector`): The detector settings, including contrast, brightness, and auto contrast-brightness settings.
    - `beam` (`tbt.Beam`): The beam type to configure.

    ## Returns

    - `bool`: True if the contrast and brightness are set successfully, False otherwise.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> beam = tbt.ElectronBeam(settings=None)
    >>> detector_settings = tbt.Detector(contrast=None, brightness=None, auto_cb_settings=tbt.ScanArea(left=0.1, top=0.1, width=0.8, height=0.8))
    >>> success = detector_cb(microscope, detector_settings, beam)
    >>> print(success)
    True

    >>> detector_settings = tbt.Detector(contrast=0.2, brightness=0.3, auto_cb_settings=None)
    >>> success = detector_cb(microscope, detector_settings, beam)
    >>> print(success)
    True
    >>> beam_brightness = microscope.detector.brightness.value
    >>> print(beam_brightness)
    0.3
    >>> beam_contrast = microscope.detector.contrast.value
    >>> print(beam_contrast)
    0.2"""
    ### cannot ensure detector is the active one, will overwrite mode settings, so following line is not used
    # microscope.detector.type.value = detector_settings.type.value
    contrast = detector_settings.contrast
    brightness = detector_settings.brightness
    if contrast is not None:
        detector_contrast(microscope=microscope, contrast=contrast)
    if brightness is not None:
        detector_brightness(microscope=microscope, brightness=brightness)

    null_scan = tbt.ScanArea(left=None, top=None, width=None, height=None)
    if not null_scan == detector_settings.auto_cb_settings:
        detector_auto_cb(
            microscope=microscope,
            settings=detector_settings.auto_cb_settings,
            beam=beam,
        )
    return True


def detector_mode(
    microscope: tbt.Microscope,
    detector_mode: tbt.DetectorMode,
    delay_s: float = 0.1,
) -> bool:
    """
    Sets the detector mode.

    This function sets the mode for the detector on the microscope and waits for the specified delay.

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object to configure.
    - `detector_mode` (`tbt.DetectorMode`): The desired detector mode.
    - `delay_s` (`float, optional`): The delay in seconds to wait after setting the detector mode (default is 0.1).

    ## Returns

    - `bool`: True if the detector mode is set successfully, False otherwise.

    ## Raises

    - `ValueError`: If the detector mode cannot be set correctly.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> mode = tbt.DetectorMode.SECONDARY_ELECTRONS
    >>> success = detector_mode(microscope, mode)
    >>> print(success)
    True"""
    microscope.detector.mode.value = detector_mode.value
    time.sleep(delay_s)
    if microscope.detector.mode.value != detector_mode.value:
        raise ValueError(
            f"""Could not correctly set detector mode,
            requested {detector_mode}, current mode is
            {microscope.detector.mode.value}"""
        )
    return True


def detector_type(
    microscope: tbt.Microscope,
    detector: tbt.DetectorType,
    delay_s: float = 0.1,
) -> bool:
    """
    Sets the detector type.

    This function sets the type for the detector on the microscope and waits for the specified delay.

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object to configure.
    - `detector` (`tbt.DetectorType`): The desired detector type.
    - `delay_s` (`float, optional`): The delay in seconds to wait after setting the detector type (default is 0.1).

    ## Returns

    - `bool`: True if the detector type is set successfully, False otherwise.

    ## Raises

    - `ValueError`: If the detector type cannot be set correctly.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> detector = tbt.DetectorType.ETD
    >>> success = detector_type(microscope, detector)
    >>> print(success)
    True"""
    microscope.detector.type.value = detector.value
    time.sleep(delay_s)
    if microscope.detector.type.value != detector.value:
        raise ValueError(
            f"""Could not correctly set detector type,
            requested {detector}, current detector is
            {microscope.detector.type.value}"""
        )
    return True


def noise_sigma(data: np.ndarray) -> float:
    """
    Estimate the per-pixel noise (standard deviation) of an image.

    Neighbouring pixels share most of their signal but not their shot noise,
    so the difference of horizontal neighbours is mostly noise, with variance
    twice the pixel noise. A median absolute deviation makes the estimate
    robust to edges, which add a few large differences.

    ## Parameters

    - `data` (`np.ndarray`): A 2-D grayscale image.

    ## Returns

    - `float`: The estimated noise per pixel, in the image's own units.
    """
    d = np.diff(np.asarray(data, dtype=np.float64), axis=1).ravel()
    return float(1.4826 * np.median(np.abs(d - np.median(d))) / np.sqrt(2))


def focus_bin(data: np.ndarray, target_noise: float = 2.0, max_bin: int = 8) -> int:
    """
    Choose the pixel binning for `focus_metric` from an image's noise.

    Bins by powers of two until the noise per binned pixel is below
    *target_noise*, up to *max_bin*. Choose it once, from the first image, and
    use the same value for every image in a series: scores are only
    comparable at the same binning.

    ## Parameters

    - `data` (`np.ndarray`): A 2-D grayscale image.
    - `target_noise` (`float, optional`): Noise per binned pixel to reach, in the image's units (default 2.0).
    - `max_bin` (`int, optional`): Largest binning to use (default 8).

    ## Returns

    - `int`: The binning, a power of two from 1 to *max_bin*.
    """
    sigma = noise_sigma(data)
    b = 1
    while b < max_bin and sigma / b > target_noise:
        b *= 2
    return b


def focus_metric(data: np.ndarray, bin_px: Optional[int] = None) -> float:
    """
    Score how sharp an image is, robust to shot noise.

    Bins the image by *bin_px* to suppress shot noise, takes the variance of
    a 3x3 Laplacian (high-frequency content), subtracts what the remaining
    noise alone contributes (a white-noise Laplacian has variance 20 times
    the noise variance), and normalizes by the mean intensity squared so the
    score does not change with brightness.

    A plain Laplacian variance on noisy SEM frames is dominated by noise and
    does not track focus; removing the noise term is what makes this one
    track it. The score is only comparable between images of the same area
    at the same imaging settings and the same *bin_px*. It can be slightly
    negative for a featureless or very blurred image: use it to rank images,
    not as an absolute measure.

    ## Parameters

    - `data` (`np.ndarray`): A 2-D grayscale image.
    - `bin_px` (`int, optional`): Binning in pixels. If None, chosen from this image with `focus_bin`; pass the same value for every image in a series.

    ## Returns

    - `float`: The focus score; higher is sharper.
    """
    values = np.asarray(data, dtype=np.float64)
    if values.ndim != 2:
        raise ValueError(f"focus_metric needs a 2-D image, got shape {values.shape}")
    if bin_px is None:
        bin_px = focus_bin(values)
    if bin_px < 1:
        raise ValueError(f"bin_px must be at least 1, got {bin_px}")
    sigma = noise_sigma(values)

    h = (values.shape[0] // bin_px) * bin_px
    w = (values.shape[1] // bin_px) * bin_px
    if h < 3 * bin_px or w < 3 * bin_px:
        raise ValueError(
            f"image of shape {values.shape} is too small for binning {bin_px}"
        )
    binned = values[:h, :w].reshape(h // bin_px, bin_px, w // bin_px, bin_px)
    binned = binned.mean(axis=(1, 3))

    lap = (
        -4 * binned[1:-1, 1:-1]
        + binned[:-2, 1:-1]
        + binned[2:, 1:-1]
        + binned[1:-1, :-2]
        + binned[1:-1, 2:]
    )
    mean = binned.mean()
    if mean == 0:
        return 0.0
    noise_term = 20.0 * (sigma / bin_px) ** 2
    return float((lap.var() - noise_term) / mean**2)


def grab_custom_resolution_frame(
    img_settings: tbt.ImageSettings,
    save_path: Path,
) -> bool:
    """
    Method for single frame imaging used with custom resolutions.

    This function captures a single frame image using custom resolutions and saves it to the specified path.

    ## Parameters

    - `img_settings` (`tbt.ImageSettings`): The image settings, including the microscope and scan resolution.
    - `save_path` (`Path`): The path to save the captured image.

    ## Returns

    - `bool`: True if the image is captured and saved successfully, False otherwise.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> from pathlib import Path
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> img_settings = tbt.ImageSettings(
    ...     microscope=microscope,
    ...     beam=tbt.ElectronBeam(settings=None),
    ...     detector=tbt.Detector(),
    ...     scan=tbt.Scan(resolution=tbt.Resolution(width=1024, height=768)),
    ...     bit_depth=tbt.ColorDepth.BITS_8,
    ... )
    >>> save_path = Path("/path/to/save/image.tif")
    >>> success = grab_custom_resolution_frame(img_settings, save_path)
    >>> print(success)
    True"""
    microscope = img_settings.microscope
    resolution = img_settings.scan.resolution
    microscope.imaging.grab_frame_to_disk(
        save_path.absolute().as_posix(),
        file_format=tbt.ImageFileFormat.TIFF.value,
        settings=tbt.GrabFrameSettings(
            resolution=f"{resolution.width}x{resolution.height}"
        ),
    )
    return True


def grab_preset_resolution_frame(
    img_settings: tbt.ImageSettings,
) -> tbt.AdornedImage:
    """
    Method for single frame imaging used with preset resolutions.

    This function captures a single frame image using preset resolutions.

    ## Parameters

    - `img_settings` (`tbt.ImageSettings`): The image settings, including the microscope, beam, detector, and scan resolution.

    ## Returns

    - `tbt.AdornedImage`: The captured image.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> img_settings = tbt.ImageSettings(
    ...     microscope=microscope,
    ...     beam=tbt.ElectronBeam(settings=None),
    ...     detector=tbt.Detector(),
    ...     scan=tbt.Scan(resolution=tbt.PresetResolution.PRESET_768X512),
    ...     bit_depth=tbt.ColorDepth.BITS_8,
    ... )
    >>> image = grab_preset_resolution_frame(img_settings)
    >>> print(image)
    AdornedImage(width=768, height=512, bit_depth=8)"""
    beam = img_settings.beam
    microscope = img_settings.microscope
    beam_scan_resolution(
        beam=beam,
        microscope=microscope,
        resolution=img_settings.scan.resolution,
    )
    return microscope.imaging.grab_frame(
        tbt.GrabFrameSettings(bit_depth=img_settings.bit_depth)
    )


def imaging_detector(img_settings: tbt.ImageSettings) -> bool:
    """
    Prepares the detector and inserts it if applicable.

    This function sets the detector type, inserts the detector if necessary, sets the detector mode,
    and adjusts the contrast and brightness settings. It is important to set detector mode settings
    right before contrast and brightness as any subsequent calls to a detector type can overwrite the mode.

    ## Parameters

    - `img_settings` (`tbt.ImageSettings`): The image settings, including the microscope, beam, and detector settings.

    ## Returns

    - `bool`: True if the detector is prepared successfully, False otherwise.

    ## Examples

    >>> import pytribeam.types as tbt
    >>> microscope = tbt.Microscope()
    >>> microscope.connect("localhost")
    Client connecting to [localhost:7520]...
    Client connected to [localhost:7520]
    >>> img_settings = tbt.ImageSettings(
    ...     microscope=microscope,
    ...     beam=tbt.ElectronBeam(settings=None),
    ...     detector=tbt.Detector(
    ...         type=tbt.DetectorType.ETD,
    ...         mode=tbt.DetectorMode.SECONDARY_ELECTRONS,
    ...         brightness=0.4,
    ...         contrast=0.2,
    ...     ),
    ...     scan=tbt.Scan(resolution=tbt.PresetResolution.PRESET_768X512),
    ...     bit_depth=tbt.ColorDepth.BITS_8,
    ... )
    >>> success = imaging_detector(img_settings)
    >>> print(success)
    True"""
    microscope = img_settings.microscope
    detector = img_settings.detector.type
    detector_type(
        microscope=microscope,
        detector=detector,
    )
    detector_state = devices.detector_state(
        microscope=microscope,
        detector=detector,
    )
    if detector_state is not tbt.RetractableDeviceState.STATIONARY:
        devices.insert_detector(
            microscope=microscope,
            detector=detector,
        )
    detector_mode(
        microscope=microscope,
        detector_mode=img_settings.detector.mode,
    )
    detector_cb(
        microscope=microscope,
        detector_settings=img_settings.detector,
        beam=img_settings.beam,
    )
    return True


def imaging_device(
    microscope: tbt.Microscope,
    beam: tbt.Beam,
) -> bool:
    """
    Prepares the imaging beam, viewing quad, and the beam voltage and current.

    This function sets the beam device, ensures the beam is ready, sets the beam voltage and current,
    and applies angular correction if the beam type is electron.

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object to configure.
    - `beam` (`tbt.Beam`): The beam type to configure, including its settings.

    ## Returns

    - `bool`: True if the imaging device is prepared successfully, False otherwise."""
    set_beam_device(microscope=microscope, device=beam.device)
    beam_ready(beam=beam, microscope=microscope)
    beam_voltage(
        beam=beam,
        microscope=microscope,
        voltage_kv=beam.settings.voltage_kv,
        voltage_tol_kv=beam.settings.voltage_tol_kv,
    )
    beam_current(
        beam=beam,
        microscope=microscope,
        current_na=beam.settings.current_na,
        current_tol_na=beam.settings.current_tol_na,
    )
    if beam.type == tbt.BeamType.ELECTRON:
        beam_angular_correction(
            microscope=microscope,
            dynamic_focus=beam.settings.dynamic_focus,
            tilt_correction=beam.settings.tilt_correction,
        )
    return True


def imaging_scan(img_settings: tbt.ImageSettings) -> bool:
    """
    Sets all scan settings except for the resolution.

    This function configures the scan settings for the specified image settings, including
    setting the scan mode to full frame, scan rotation, working distance, horizontal field width,
    and dwell time.

    ## Parameters

    - `img_settings` (`tbt.ImageSettings`): The image settings, including the microscope, beam, and scan settings.

    ## Returns

    - `bool`: True if the scan settings are configured successfully, False otherwise."""
    microscope = img_settings.microscope
    beam = img_settings.beam
    beam_scan_full_frame(
        beam=beam,
        microscope=microscope,
    )
    beam_scan_rotation(
        beam=beam, microscope=microscope, rotation_deg=img_settings.scan.rotation_deg
    )
    beam_working_distance(
        beam=beam,
        microscope=microscope,
        wd_mm=img_settings.beam.settings.working_dist_mm,
    )
    beam_hfw(beam=beam, microscope=microscope, hfw_mm=img_settings.beam.settings.hfw_mm)
    beam_dwell_time(
        beam=beam, microscope=microscope, dwell_us=img_settings.scan.dwell_time_us
    )
    return True


def prepare_imaging(img_settings: tbt.ImageSettings) -> bool:
    """
    Prepares various imaging settings.

    This function prepares the imaging device, scan settings, and detector settings
    based on the specified image settings.

    ## Parameters

    - `img_settings` (`tbt.ImageSettings`): The image settings, including the microscope, beam, scan, and detector settings.

    ## Returns

    - `bool`: True if the imaging settings are prepared successfully, False otherwise."""
    imaging_device(microscope=img_settings.microscope, beam=img_settings.beam)
    imaging_scan(img_settings=img_settings)
    imaging_detector(img_settings=img_settings)
    return True


def set_detector(
    microscope: tbt.Microscope,
    device: tbt.Device,
    detector: tbt.DetectorType,
    mode: Optional[tbt.DetectorMode] = None,
) -> bool:
    """
    Select a detector, and optionally its mode, on a device, from any state.

    Sets the device, then the detector type, then the mode if given. It reads
    nothing about the current detector first, so it works even when the
    current detector cannot be read: for example, after a failure left the
    microscope on a detector whose brightness or mode raises when read. Use it
    to get back to a known detector.

    It does not insert anything. A retractable detector is selected but left
    in whatever position it is in; inserting is
    `insertable_devices.insert_detector`'s job.

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object to configure.
    - `device` (`tbt.Device`): The imaging device to select first, e.g. the electron beam.
    - `detector` (`tbt.DetectorType`): The detector type to select.
    - `mode` (`tbt.DetectorMode, optional`): The detector mode to select. If None, the mode is left as the detector selects it.

    ## Returns

    - `bool`: True if the detector (and mode) was selected.

    ## Raises

    - `ValueError`: If the device, detector type, or mode could not be set, for example a detector not available on that device.
    """
    set_beam_device(microscope=microscope, device=device)
    detector_type(microscope=microscope, detector=detector)
    if mode is not None:
        detector_mode(microscope=microscope, detector_mode=mode)
    return True


def read_view(
    microscope: tbt.Microscope,
) -> tbt.ViewQuad:
    """
    Reads the active quad.

    This function reads the active imaging quad on the microscope.

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object to configure.

    ## Returns

    - `quad` (`tbt.ViewQuad`): The active quad: - 1 is upper left - 2 is upper right - 3 is lower left - 4 is lower right
    """
    return tbt.ViewQuad(microscope.imaging.get_active_view())


def set_view(
    microscope: tbt.Microscope,
    quad: tbt.ViewQuad,
) -> None:
    """
    Sets the active view to the specified quad.

    This function sets the active imaging view to the specified quad on the microscope.

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object to configure.
    - `quad` (`tbt.ViewQuad`): The imaging view to select: - 1 is upper left - 2 is upper right - 3 is lower left - 4 is lower right
    """
    microscope.imaging.set_active_view(quad.value)


def read_beam_device(
    microscope: tbt.Microscope,
) -> tbt.Device:
    """
    Reads the active imaging device.

    This function reads the imaging device of the active view on the microscope.

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object to read from.

    ## Returns

    - `tbt.Device`: The active imaging device.
    """
    return tbt.Device(microscope.imaging.get_active_device())


def set_beam_device(
    microscope: tbt.Microscope,
    device: tbt.Device,
    delay_s: float = 0.1,
) -> bool:
    """
    Sets the active imaging device.

    This function sets the active imaging device on the microscope and waits for the specified delay.

    ## Parameters

    - `microscope` (`tbt.Microscope`): The microscope object to configure.
    - `device` (`tbt.Device`): The desired imaging device.
    - `delay_s` (`float, optional`): The delay in seconds to wait after setting the device (default is 0.1).

    ## Returns

    - `bool`: True if the active device is set successfully, False otherwise.

    ## Raises

    - `ValueError`: If the active device cannot be set correctly."""
    microscope.imaging.set_active_device(device)
    time.sleep(delay_s)
    curr_device = tbt.Device(microscope.imaging.get_active_device())
    if curr_device != device.value:
        raise ValueError(
            f"""Could not set active device,
            requested device {device.value} but current device is {curr_device}.
            Device list:
                {tbt.Device.ELECTRON_BEAM.value}: Electron Beam
                {tbt.Device.ION_BEAM.value}: Ion Beam
                {tbt.Device.CCD_CAMERA.value}: CCD Camera
                {tbt.Device.IR_CAMERA.value}: IR Camera
                {tbt.Device.NAV_CAM.value}: Nav Cam"""
        )
    return True


#################


def collect_single_image(
    save_path: Path,
    img_settings: tbt.ImageSettings,
) -> bool:
    """
    Collects a single frame image with defined image settings.

    This function prepares the imaging settings, sets the view, and captures a single frame image.
    It saves the image to the specified path. If a non-preset resolution is requested, the image
    will be saved at 8-bit color depth.

    ## Parameters

    - `save_path` (`Path`): The path to save the captured image.
    - `img_settings` (`tbt.ImageSettings`): The image settings, including the microscope, beam, scan, and detector settings.

    ## Returns

    - `bool`: True if the image is captured and saved successfully, False otherwise."""
    beam = img_settings.beam
    microscope = img_settings.microscope
    set_view(microscope=microscope, quad=beam.default_view)
    prepare_imaging(img_settings=img_settings)

    resolution = img_settings.scan.resolution
    if isinstance(resolution, tbt.PresetResolution):
        img = grab_preset_resolution_frame(img_settings=img_settings)
        img.save(str(save_path))
        return True
    warnings.warn(
        f'Warning, non-preset resolution of "{img_settings.scan.resolution}" requested. Image will automatically be saved at 8-bit color depth'
    )
    if img_settings.bit_depth != tbt.ColorDepth.BITS_8:
        warnings.warn(
            f"Warning, non-preset resolution necessitates images be stored at 8-bit color depth, requested bit-depth of {img_settings.bit_depth.value} will be ignored."
        )
    grab_custom_resolution_frame(
        img_settings=img_settings,
        save_path=save_path,
    )
    return True


def collect_multiple_images(
    multiple_img_settings: List[tbt.ImageSettings], num_frames: int
) -> List[tbt.AdornedImage]:
    """
    Sets up scanning for multiple frames.

    This function is best used for collecting multiple segments on a single detector simultaneously.
    It is limited to preset resolutions only.

    ## Parameters

    - `multiple_img_settings` (`List[tbt.ImageSettings]`): The list of image settings for each frame, including the microscope, beam, scan, and detector settings.
    - `num_frames` (`int`): The number of frames to collect.

    ## Returns

    - `List[tbt.AdornedImage]`: The list of captured images.

    ## Raises

    - `ValueError`: If a non-preset resolution is requested for simultaneous multiple frame imaging.

    ## Notes

    This method has not yet been tested."""
    # TODO test this

    # Ensure that an insertable detector is done first so that inserting the detector doesn't interfere with other detectors
    # Will need to make sure that only one insertable detector at a time
    insertable_detector = [
        devices.detector_state(
            microscope=_set.microscope,
            detector=_set.detector,
        )
        is not tbt.RetractableDeviceState.STATIONARY
        for _set in multiple_img_settings
    ]
    if sum(insertable_detector) > 1:
        raise NotImplementedError(
            "Collecting multiple images with more than one insertable detector is not supported."
        )
    elif sum(insertable_detector) == 1:
        start = multiple_img_settings[insertable_detector.index(True)]
        multiple_img_settings = [start] + multiple_img_settings

    warnings.warn("Method not yet tested")
    views = []
    for quad in range(1, num_frames + 1):
        img_settings = multiple_img_settings[quad - 1]
        resolution = img_settings.scan.resolution
        if not isinstance(resolution, tbt.PresetResolution):
            raise ValueError(
                f'Only preset resolutions allowed for simultaneous multiple frame imaging, but resolution of "{resolution.width}x{resolution.height}" was requested.'
            )

        microscope = img_settings.microscope
        beam = img_settings.beam
        views.append(quad)
        set_view(microscope=microscope, quad=img_settings.beam.default_view)
        prepare_imaging(microscope=microscope, beam=beam, img_settings=img_settings)
    frames = microscope.imaging.grab_multiple_frames(
        tbt.GrabFrameSettings(bit_depth=img_settings.bit_depth, views=views)
    )
    return frames


# TODO
# def image_method(dict):
#     """determine imaging method and return associated function"""
#     pass

# TODO
# def collect_tiling_image():
#     for loop
#         collect_standard_image
#         #stage move


# TODO add more complex imaging behavior, determine method in this function
def image_operation(
    step: tbt.Step,
    image_settings: tbt.ImageSettings,
    general_settings: tbt.GeneralSettings,
    slice_number: int,
    suffix: Optional[int] = None,
) -> bool:
    """
    Performs an image operation based on the specified settings.

    This function collects an image, saves it to the specified directory, and turns off tilt correction and dynamic focus.

    ## Parameters

    - `step` (`tbt.Step`): The step information, including the name of the step.
    - `image_settings` (`tbt.ImageSettings`): The image settings, including the microscope, beam, scan, and detector settings.
    - `general_settings` (`tbt.GeneralSettings`): The general settings, including the experimental directory.
    - `slice_number` (`int`): The slice number for naming the saved image file.

    ## Returns

    - `bool`: True if the image operation is performed successfully, False otherwise."""
    print("\tCollecting image")
    # create folder in same directory as experimental directory
    image_directory = Path(general_settings.exp_dir).joinpath(step.name)
    image_directory.mkdir(parents=True, exist_ok=True)

    # TODO
    # determine_image_method()
    # collect_multiple_images()

    # single image process:
    if suffix is None:
        save_path = image_directory.joinpath(f"{slice_number:04}.tif")
    else:
        save_path = image_directory.joinpath(f"{slice_number:04}_{suffix:02}.tif")

    # Autofocus on the cut face (step_general.autofocus, config 1.3). Alignment
    # images use a step copy with autofocus disabled, so they keep the
    # configured WD.
    if step.autofocus_settings.enabled:
        image_settings = autofocus_apply(
            step=step,
            image_settings=image_settings,
            general_settings=general_settings,
            slice_number=slice_number,
        )

    collect_single_image(save_path=save_path, img_settings=image_settings)
    print(f"\tImage saved to {save_path}")

    # turn off tilt correction and dynamic focus
    beam_angular_correction(
        microscope=image_settings.microscope,
        dynamic_focus=False,
        tilt_correction=False,
    )

    return True


def autofocus_apply(
    *,
    step: tbt.Step,
    image_settings: tbt.ImageSettings,
    general_settings: tbt.GeneralSettings,
    slice_number: int,
) -> tbt.ImageSettings:
    """Run the step's autofocus, log it, and return settings with the new WD.

    `image_settings` already carries this slice's predicted cut-face WD
    (`workflow.cut_face_apply`), so `nominal_plus_advance` centers on it.
    `previous_plus_advance` reads this step's earlier results from the h5 log
    and adds the predicted change since then (`cos(alpha)` times the change in
    the beam-side advance $B_n$). With `save_frames`, the frames go to
    `<exp_dir>/<step name>_autofocus/<slice>/`.
    The returned settings change only `working_dist_mm`.
    """

    params = step.autofocus_settings.params
    beam = image_settings.beam
    microscope = image_settings.microscope
    beam_advance_um = advance.split(
        slice_number=slice_number,
        slice_thickness_um=general_settings.slice_thickness_um,
        mode=general_settings.stage_update_mode,
        interval_um=general_settings.stage_update_interval_um,
    ).beam_um
    previous = None
    if params.wd_guess is autofocus.WDGuess.PREVIOUS_PLUS_ADVANCE:
        try:
            rows = log.autofocus_rows(
                step_number=step.number,
                step_name=step.name,
                log_filepath=general_settings.log_filepath,
            )
        except OSError as error:
            warnings.warn(
                f"Step '{step.name}': the h5 log could not be read for "
                f"previous_plus_advance ({error}). Using nominal_plus_advance."
            )
            rows = []
        previous = autofocus.previous_select(rows=rows, slice_number=slice_number)
        if previous is None and slice_number > 1:
            warnings.warn(
                f"Step '{step.name}': no earlier autofocus result in the h5 log "
                f"before slice {slice_number}. Using nominal_plus_advance."
            )
    cut_face = step.cut_face_settings
    guess_wd_mm = autofocus.wd_guess_mm(
        wd_guess=params.wd_guess,
        predicted_wd_mm=beam.settings.working_dist_mm,
        wd_per_advance=cut_face.wd_per_advance if cut_face.enabled else 0.0,
        beam_advance_um=beam_advance_um,
        previous=previous,
    )
    frames_dir = Path(general_settings.exp_dir).joinpath(
        f"{step.name}_autofocus", f"{slice_number:04}"
    )

    set_view(microscope=microscope, quad=beam.default_view)
    prepare_imaging(img_settings=image_settings)
    result = autofocus.run(
        settings=step.autofocus_settings,
        microscope=microscope,
        beam_name=beam.type.value,
        guess_wd_mm=guess_wd_mm,
        frames_dir=frames_dir,
    )
    log.autofocus(
        step_number=step.number,
        step_name=step.name,
        slice_number=slice_number,
        log_filepath=general_settings.log_filepath,
        result=result,
        beam_advance_um=beam_advance_um,
    )
    updated_beam_settings = beam.settings._replace(working_dist_mm=result.wd_mm)
    return image_settings._replace(beam=beam._replace(settings=updated_beam_settings))
