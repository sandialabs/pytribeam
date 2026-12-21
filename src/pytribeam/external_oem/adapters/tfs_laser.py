"""
TFS LaserControl adapter
========================

Fallback backend for EDAX and Oxford configurations without a native settings
block. Detector motion, state and mapping go through ThermoFisher's
LaserControl Python API (`Laser.PythonControl`), which imports no AutoScript.
`Laser.PythonControl` is installed only on the microscope PC; without it this
module still imports, and every call raises `DetectorError`.

pyTriBeam checks for collisions and shows the chamber CCD around every move
(`pytribeam.external_devices`); this adapter only moves. It keeps the
LaserControl behaviour that pyTriBeam relied on before: two insert calls for
Oxford cameras, waiting for the EBSD map to finish before retracting, and
refusing a map that returns faster than `OemConstants.min_map_time_s`.

Every `Laser.PythonControl` call is an HTTP GET to the LaserControl UI on
localhost:34973. Its insert, retract and start-map calls block in their own
polling loops, which have no timeout. If the UI accepts an insert or retract
but the detector never reaches the target state, the call does not return; the
timeouts in `OemConstants` only bound the polling done here.

LaserControl cannot set EBSD or EDS parameters: the vendor software's current
settings apply. Preflight says so once, and `set_*_parameters` accepts any step.

See the adapter contract in `pytribeam.external_oem.dispatch`.
"""

from __future__ import annotations

# Default python modules
import contextlib
import io
import time
import warnings
from typing import TYPE_CHECKING, Any, List

# Local scripts
from pytribeam.external_oem.core import types as oem_types
from pytribeam.external_oem.core.constants import OemConstants
from pytribeam.external_oem.core.errors import DetectorError

try:
    import Laser.PythonControl as laser_control
except ImportError:  # not the microscope PC
    laser_control = None

if TYPE_CHECKING:  # annotations only; pytribeam.types imports AutoScript
    import pytribeam.types as tbt

STATE = oem_types.RetractableDeviceState
EBSD = oem_types.ExternalTechnique.EBSD
EDS = oem_types.ExternalTechnique.EDS

#: What `TestConnection` prints when LaserControl answers.
_CONNECTED_MESSAGE = "Connection test successful.\n"

_NOT_CONNECTED = (
    '{technique} control not connected: "Laser Control" from ThermoFisher must '
    "be open. Try closing Laser Control, restarting the EBSD/EDS software, then "
    "opening Laser Control again."
)

_PARAMETER_NOTICE = (
    "\tLaserControl cannot set {technique} parameters; the settings currently "
    "in the vendor software will be used for every {technique} map."
)


def _api() -> Any:
    """Return the LaserControl API, or raise if it is not installed here."""
    if laser_control is None:
        raise DetectorError(
            "LaserControl is not available: the TFS Laser API "
            "(Laser.PythonControl) could not be imported. Run on the microscope "
            "PC with LaserControl open, or configure the vendor's native API."
        )
    return laser_control


def _call(technique: oem_types.ExternalTechnique, name: str) -> Any:
    """Call `Laser.PythonControl.<name>()`; a dropped HTTP link is a DetectorError.

    Every PythonControl function is an HTTP GET to the LaserControl UI
    (localhost:34973). `requests` raises a `RequestException`, an `OSError`,
    when the UI is closed. Other exceptions pass through unchanged.
    """
    function = getattr(_api(), name)
    try:
        return function()
    except OSError as error:
        raise DetectorError(_NOT_CONNECTED.format(technique=technique.value)) from (
            error
        )


def _camera_state(technique: oem_types.ExternalTechnique) -> STATE:
    """Read the EBSD camera or EDS detector position from LaserControl.

    `*_CameraStatus` returns the UI's reply text, or '' on a non-200 reply.
    Any failure to read, and any text that is not a `RetractableDeviceState`,
    is a DetectorError.
    """
    read = getattr(_api(), f"{technique.value}_CameraStatus")
    try:
        status = read()
    except Exception as error:
        raise DetectorError(_NOT_CONNECTED.format(technique=technique.value)) from (
            error
        )
    try:
        return STATE(status)
    except ValueError:
        raise DetectorError(
            f"LaserControl reported {technique.value} camera status {status!r}, "
            "which is not a known detector state. "
            + _NOT_CONNECTED.format(technique=technique.value)
        ) from None


def _map_status(technique: oem_types.ExternalTechnique) -> oem_types.MapStatus:
    """Read the mapping state; '' (a non-200 reply) or other text is an error."""
    status = _call(technique, f"{technique.value}_MappingStatus")
    try:
        return oem_types.MapStatus(status)
    except ValueError:
        raise DetectorError(
            f"LaserControl reported {technique.value} mapping status {status!r}, "
            "not 'Active' or 'Idle'. "
            + _NOT_CONNECTED.format(technique=technique.value)
        ) from None


def _require_movable(technique: oem_types.ExternalTechnique) -> STATE:
    """Refuse to insert a detector in error, or while its mapping is not idle."""
    state = _camera_state(technique)
    if state == STATE.ERROR:
        raise DetectorError(
            f"The {technique.value} detector is in an error state; check the "
            "EBSD/EDS software or restart LaserControl."
        )
    status = _map_status(technique)
    if status != oem_types.MapStatus.IDLE:
        raise DetectorError(
            f"{technique.value} mapping is '{status.value}', not "
            f"'{oem_types.MapStatus.IDLE.value}', so the detector will not move."
        )
    return state


# ----------------------------------------------------------------------
# Connection and preflight
# ----------------------------------------------------------------------


def laser_control_connected() -> bool:
    """Return True when LaserControl answers its connection test."""
    if laser_control is None:
        return False
    output = io.StringIO()
    try:
        with contextlib.redirect_stdout(output):
            laser_control.TestConnection()
    except Exception:
        return False
    return output.getvalue() == _CONNECTED_MESSAGE


def test_connection(
    general_settings: tbt.GeneralSettings,
    technique: oem_types.ExternalTechnique,
) -> bool:
    """Check LaserControl answers and can reach the technique's software."""
    if not laser_control_connected():
        return False
    _camera_state(technique)
    return True


test_connection.__test__ = False


def _preflight(technique: oem_types.ExternalTechnique) -> bool:
    status = _map_status(technique)
    if status != oem_types.MapStatus.IDLE:
        raise DetectorError(
            f"{technique.value} mapping is '{status.value}', not "
            f"'{oem_types.MapStatus.IDLE.value}'. Reset the vendor software before "
            "starting."
        )
    print(_PARAMETER_NOTICE.format(technique=technique.value))
    return True


def preflight_ebsd(
    general_settings: tbt.GeneralSettings,
    step_settings: List[tbt.EBSDSettings],
) -> bool:
    """Check the EBSD software is idle, and note that parameters are not set."""
    return _preflight(EBSD)


def preflight_eds(
    general_settings: tbt.GeneralSettings,
    step_settings: List[tbt.EDSSettings],
) -> bool:
    """Check the EDS software is idle, and note that parameters are not set."""
    return _preflight(EDS)


# ----------------------------------------------------------------------
# State and motion
# ----------------------------------------------------------------------


def get_ebsd_camera_state(
    general_settings: tbt.GeneralSettings,
) -> oem_types.RetractableDeviceState:
    return _camera_state(EBSD)


def get_eds_detector_state(
    general_settings: tbt.GeneralSettings,
) -> oem_types.RetractableDeviceState:
    return _camera_state(EDS)


def insert_ebsd_camera(microscope: Any, general_settings: tbt.GeneralSettings) -> bool:
    """
    Insert the EBSD camera through LaserControl.

    Oxford cameras need two insert calls, so the insert repeats every
    `laser_control_insert_poll_s` until the camera reports inserted, for up to
    `laser_control_insert_timeout_s`.
    """
    if _require_movable(EBSD) != STATE.INSERTED:
        print("\tInserting EBSD Camera...")
        remaining_s = OemConstants.laser_control_insert_timeout_s
        while True:
            _call(EBSD, "EBSD_InsertCamera")
            if _camera_state(EBSD) == STATE.INSERTED:
                break
            time.sleep(OemConstants.laser_control_insert_poll_s)
            remaining_s -= OemConstants.laser_control_insert_poll_s
            if remaining_s < 1:
                warnings.warn("EBSD insert timeout. Trying to continue...")
                break
    state = _camera_state(EBSD)
    if state != STATE.INSERTED:
        raise DetectorError(
            f"The EBSD camera is not inserted; it reports {state.name}."
        )
    print("\tEBSD Camera inserted")
    return True


def insert_eds_detector(microscope: Any, general_settings: tbt.GeneralSettings) -> bool:
    """Insert the EDS detector through LaserControl."""
    if _require_movable(EDS) != STATE.INSERTED:
        print("\tInserting EDS Camera...")
        _call(EDS, "EDS_InsertCamera")
    state = _camera_state(EDS)
    if state != STATE.INSERTED:
        raise DetectorError(
            f"The EDS detector is not inserted; it reports {state.name}."
        )
    print("\tEDS Camera inserted")
    return True


def _wait_for_ebsd_map_end() -> None:
    """Wait for LaserControl to report the EBSD map finished, before retracting.

    EDAX reports the end of a map late through LaserControl, so the map must
    read not-active `laser_control_map_confirmations` times in a row.
    """
    remaining_s = OemConstants.laser_control_map_wait_s
    confirmations = OemConstants.laser_control_map_confirmations
    poll_s = OemConstants.laser_control_map_poll_s
    if _map_status(EBSD) == oem_types.MapStatus.ACTIVE:
        print("\t\t\tEBSD mapping currently active, waiting for mapping to finish")
    while True:
        if _map_status(EBSD) != oem_types.MapStatus.ACTIVE:
            confirmations -= 1
            poll_s = OemConstants.laser_control_map_confirm_poll_s
        time.sleep(poll_s)
        remaining_s -= poll_s
        if confirmations < 1:
            return
        if remaining_s < 1:
            warnings.warn("EBSD mapping timeout. Trying to continue...")
            return


def _retract(technique: oem_types.ExternalTechnique) -> bool:
    state = _camera_state(technique)
    if state == STATE.ERROR:
        raise DetectorError(
            f"The {technique.value} detector is in an error state; check the "
            "EBSD/EDS software or restart LaserControl."
        )
    if state == STATE.RETRACTED:
        return True
    if technique == EBSD:
        _wait_for_ebsd_map_end()
        print("\t\t\tEBSD Camera retracting...")
        _call(EBSD, "EBSD_RetractCamera")
    else:
        print("\t\t\tEDS Camera retracting...")
        _call(EDS, "EDS_RetractCamera")
    time.sleep(OemConstants.laser_control_retract_settle_s)
    state = _camera_state(technique)
    if state != STATE.RETRACTED:
        raise DetectorError(
            f"The {technique.value} detector retraction failed; it reports "
            f"{state.name}."
        )
    print(f"\t\t{technique.value} Camera retracted")
    return True


def retract_ebsd_camera(microscope: Any, general_settings: tbt.GeneralSettings) -> bool:
    """Retract the EBSD camera, after the map has finished."""
    return _retract(EBSD)


def retract_eds_detector(
    microscope: Any, general_settings: tbt.GeneralSettings
) -> bool:
    return _retract(EDS)


# ----------------------------------------------------------------------
# Parameters and mapping
# ----------------------------------------------------------------------


def set_ebsd_parameters(
    general_settings: tbt.GeneralSettings,
    step_settings: tbt.EBSDSettings,
) -> bool:
    """Nothing can be set through LaserControl; the vendor settings apply."""
    return True


def set_eds_parameters(
    general_settings: tbt.GeneralSettings,
    step_settings: tbt.EDSSettings,
) -> bool:
    """Nothing can be set through LaserControl; the vendor settings apply."""
    return True


def _map(technique: oem_types.ExternalTechnique, slice_number: int):
    """Run one map through LaserControl and time it.

    `*_StartMap` blocks until the mapping status leaves 'Active'. It returns at
    once, without mapping, when `*_GetMapExpectedDuration` reads 0.0, so that
    case is refused here first. The expected duration is in minutes.
    """
    expected_min = _call(technique, f"{technique.value}_GetMapExpectedDuration")
    if not expected_min:
        raise DetectorError(
            f"LaserControl could not read the expected {technique.value} map "
            "duration, so the map cannot start. Check that the vendor software "
            "has a map set up and that LaserControl is connected to it."
        )
    start_s = time.time()
    _call(technique, f"{technique.value}_StartMap")
    if technique == EDS:
        time.sleep(1)
    duration_s = time.time() - start_s
    if duration_s < OemConstants.min_map_time_s:
        raise DetectorError(
            f"The {technique.value} map returned after {duration_s:.0f} s, under "
            f"the minimum of {OemConstants.min_map_time_s} s; reset the "
            f"{technique.value} mapping software."
        )
    print(f"\t\tMapping Complete in {int(duration_s)} seconds.")
    return oem_types.MapResult(
        name=f"{technique.value} slice {slice_number}",
        duration_s=duration_s,
        predicted_duration_s=float(expected_min) * 60.0,
    )


def map_ebsd(
    general_settings: tbt.GeneralSettings,
    step_settings: tbt.EBSDSettings,
    slice_number: int,
) -> oem_types.MapResult:
    """Collect an EBSD map (with concurrent EDS if the vendor software has it on).

    LaserControl reports no metrics, so the result carries none.
    """
    return _map(EBSD, slice_number)


def map_eds(
    general_settings: tbt.GeneralSettings,
    step_settings: tbt.EDSSettings,
    slice_number: int,
) -> oem_types.MapResult:
    """Collect an EDS map. LaserControl reports no metrics."""
    return _map(EDS, slice_number)
