"""
# External OEM dispatcher

The vendor-neutral entry point of `pytribeam.external_oem`. It picks the
backend that drives each technique (EBSD, EDS) and forwards each generic call,
such as `map_ebsd(...)`, to that backend's adapter.

This module imports no AutoScript and nothing from pyTriBeam outside
`external_oem`. Microscope-side work happens in pyTriBeam, in
`pytribeam.external_devices`, around these calls: the collision check before an
insert, the live chamber CCD around every insert and retract, the stage-motion
check, and logging each map's metrics to the experiment log.

### Functions

- `resolve_backend`, `backend`, `adapter`: choose a backend and its adapter.
- `test_connection`: check the vendor interface for a technique answers.
- `preflight_ebsd`, `preflight_eds`: check, before the first slice, everything
  a technique will do short of collecting data.
- `get_ebsd_camera_state`, `get_eds_detector_state`: detector state as a
  `RetractableDeviceState`.
- `insert_ebsd_camera`, `insert_eds_detector`, `retract_ebsd_camera`,
  `retract_eds_detector`: move a detector. No collision check and no CCD; the
  caller provides both.
- `set_ebsd_parameters`, `set_eds_parameters`: apply a step's parameters.
- `map_ebsd`, `map_eds`: collect one map and return its `MapResult`.

### External OEMs

EDAX, Oxford and Bruker each have a native backend. EDAX and Oxford also fall
back to ThermoFisher LaserControl (`adapters.tfs_laser`), which calls
`Laser.PythonControl` directly and is imported only when a configuration
selects it.
"""

from __future__ import annotations

# Default python modules
import importlib
from types import ModuleType
from typing import TYPE_CHECKING, Any, Optional, Sequence

# Local scripts
from pytribeam.external_oem.core import types as oem_types
from pytribeam.external_oem.core.errors import ConfigurationError, DetectorError

if TYPE_CHECKING:  # annotations only; pytribeam.types imports AutoScript
    import pytribeam.types as tbt

# ----------------------------------------------------------------------
# Adapter contract
# ----------------------------------------------------------------------
# Each backend has one adapter module. It is a plain module (no classes
# required) that exposes these functions, and it is the only code that
# translates between pyTriBeam types and a vendor API:
#
#   test_connection(general_settings, technique) -> bool
#   preflight_ebsd(general_settings, step_settings: List[EBSDSettings]) -> bool
#   preflight_eds(general_settings, step_settings: List[EDSSettings]) -> bool
#   get_ebsd_camera_state(general_settings) -> RetractableDeviceState
#   get_eds_detector_state(general_settings) -> RetractableDeviceState
#   insert_ebsd_camera(microscope, general_settings) -> bool
#   insert_eds_detector(microscope, general_settings) -> bool
#   retract_ebsd_camera(microscope, general_settings) -> bool
#   retract_eds_detector(microscope, general_settings) -> bool
#   set_ebsd_parameters(general_settings, step_settings) -> bool
#   set_eds_parameters(general_settings, step_settings) -> bool
#   map_ebsd(general_settings, step_settings, slice_number) -> MapResult
#   map_eds(general_settings, step_settings, slice_number) -> MapResult
#
# Rules for adapters:
# - States are returned as ``core.types.RetractableDeviceState``, never vendor
#   enums.
# - Failures raise ``core.errors.DetectorError`` subclasses with the reason.
# - Motion functions only move the detector (and may refuse unsafe vendor
#   states). pyTriBeam checks for collisions before every insert and shows the
#   live chamber CCD around every insert and retract
#   (``pytribeam.external_devices``). ``microscope`` is passed through
#   untouched; no adapter uses it today.
# - Maps never move a detector. pyTriBeam inserts before and retracts after.
# - No adapter calls AutoScript. Only ``adapters.tfs_laser`` calls LaserControl.
# - ``preflight_*`` does vendor-specific readiness and session setup only; the
#   dispatcher runs the connection test, the state check, and the per-step
#   ``set_*_parameters`` calls around it.
# - ``map_*`` returns a ``core.types.MapResult`` carrying the map's metrics.

#: Module implementing each backend, imported only when that backend is used,
#: so selecting one vendor never loads another's dependencies.
ADAPTER_MODULES = {
    oem_types.ExternalBackend.TFS_LASER: "pytribeam.external_oem.adapters.tfs_laser",
    oem_types.ExternalBackend.EDAX_IPAPI: "pytribeam.external_oem.adapters.edax",
    oem_types.ExternalBackend.OXFORD_AZTEC: "pytribeam.external_oem.adapters.oxford",
    oem_types.ExternalBackend.BRUKER_ESPRIT: "pytribeam.external_oem.adapters.bruker",
}

EBSD = oem_types.ExternalTechnique.EBSD
EDS = oem_types.ExternalTechnique.EDS

#: OEMs that can fall back to TFS LaserControl when their native settings
#: block is absent, mapped to the native backend used when it is present.
_NATIVE_WITH_FALLBACK = {
    oem_types.ExternalDeviceOEM.EDAX: oem_types.ExternalBackend.EDAX_IPAPI,
    oem_types.ExternalDeviceOEM.OXFORD: oem_types.ExternalBackend.OXFORD_AZTEC,
}


def resolve_backend(
    oem: oem_types.ExternalDeviceOEM,
    *,
    edax_settings: Any = None,
    oxford_settings: Any = None,
    bruker_settings: Any = None,
) -> Optional[oem_types.ExternalBackend]:
    """
    Return the backend that drives a detector from this OEM.

    The native vendor API is used when that vendor's settings block is present;
    otherwise EDAX and Oxford fall back to TFS LaserControl. Only presence is
    checked, so the settings may be raw YAML dictionaries (during validation)
    or parsed config objects.

    ## Parameters

    - `oem` (`ExternalDeviceOEM`): The configured EBSD or EDS OEM.
    - `edax_settings`, `oxford_settings`, `bruker_settings`: The vendor
      settings blocks, or None when absent.

    ## Returns

    - `ExternalBackend`: The backend to use, or None when `oem` is
      `ExternalDeviceOEM.NONE`.

    ## Raises

    - `TypeError`: If `oem` is not an `ExternalDeviceOEM`.
    - `ConfigurationError`: If the OEM is Bruker and no `Bruker_settings`
      block is present; Bruker has no LaserControl fallback.
    """
    if not isinstance(oem, oem_types.ExternalDeviceOEM):
        raise TypeError(f"Expected an ExternalDeviceOEM, got {type(oem).__name__}.")
    if oem == oem_types.ExternalDeviceOEM.NONE:
        return None
    if oem == oem_types.ExternalDeviceOEM.BRUKER:
        if bruker_settings is None:
            raise ConfigurationError(
                "Bruker EBSD/EDS requires a 'Bruker_settings' block (config file "
                "version 1.2 or later); Bruker has no LaserControl fallback."
            )
        return oem_types.ExternalBackend.BRUKER_ESPRIT

    native_settings = {
        oem_types.ExternalDeviceOEM.EDAX: edax_settings,
        oem_types.ExternalDeviceOEM.OXFORD: oxford_settings,
    }[oem]
    if native_settings is not None:
        return _NATIVE_WITH_FALLBACK[oem]
    return oem_types.ExternalBackend.TFS_LASER


# ----------------------------------------------------------------------
# Backend lookup
# ----------------------------------------------------------------------


def oem(
    general_settings: tbt.GeneralSettings,
    technique: oem_types.ExternalTechnique,
) -> oem_types.ExternalDeviceOEM:
    """Return the OEM configured for a technique."""
    if technique == EBSD:
        return general_settings.EBSD_OEM
    if technique == EDS:
        return general_settings.EDS_OEM
    raise TypeError(f"Expected an ExternalTechnique, got {technique!r}.")


def backend(
    general_settings: tbt.GeneralSettings,
    technique: oem_types.ExternalTechnique,
) -> Optional[oem_types.ExternalBackend]:
    """
    Return the backend that drives a technique for these settings.

    ## Returns

    - `ExternalBackend`: The backend, or None when no OEM is configured for the
      technique.

    ## Raises

    - `ConfigurationError`: If the configuration names no usable backend
      (see `resolve_backend`).
    """
    return resolve_backend(
        oem(general_settings, technique),
        edax_settings=general_settings.EDAX_settings,
        oxford_settings=general_settings.Oxford_settings,
        bruker_settings=general_settings.Bruker_settings,
    )


def adapter(backend: oem_types.ExternalBackend) -> ModuleType:
    """Import and return the adapter module for a backend."""
    return importlib.import_module(ADAPTER_MODULES[backend])


def _required_adapter(
    general_settings: tbt.GeneralSettings,
    technique: oem_types.ExternalTechnique,
    action: str,
) -> ModuleType:
    """Return the technique's adapter, or raise if no OEM is configured."""
    found = backend(general_settings, technique)
    if found is None:
        raise ConfigurationError(
            f"{action} was requested, but no {technique.value} OEM is configured "
            f"('{technique.value}_OEM' is null)."
        )
    return adapter(found)


def _checked_state(state: Any, source: str) -> oem_types.RetractableDeviceState:
    """Enforce that an adapter translated its vendor state."""
    if not isinstance(state, oem_types.RetractableDeviceState):
        raise TypeError(
            f"{source} returned {state!r}; adapters must return a "
            "RetractableDeviceState."
        )
    return state


def _checked_result(result: Any, source: str) -> oem_types.MapResult:
    """Enforce that an adapter reported its map as a MapResult."""
    if not isinstance(result, oem_types.MapResult):
        raise TypeError(
            f"{source} returned {result!r}; adapters must return a MapResult."
        )
    return result


# ----------------------------------------------------------------------
# Connection and preflight
# ----------------------------------------------------------------------


def test_connection(
    general_settings: tbt.GeneralSettings,
    technique: oem_types.ExternalTechnique,
) -> bool:
    """
    Test that the vendor interface for a technique is reachable and working.

    ## Returns

    - `bool`: True when the connection works.

    ## Raises

    - `ConfigurationError`: If no OEM is configured for the technique.
    - `DetectorError`: If the vendor interface cannot be reached.
    """
    found = _required_adapter(general_settings, technique, "A connection test")
    if not found.test_connection(general_settings, technique):
        raise DetectorError(
            f"{technique.value} connection test failed for "
            f"{oem(general_settings, technique).value}."
        )
    return True


# Not a pytest test, despite the name.
test_connection.__test__ = False


def _preflight(
    general_settings: tbt.GeneralSettings,
    technique: oem_types.ExternalTechnique,
    step_settings: Sequence[Any],
) -> bool:
    """Check everything a technique will do, short of collecting data."""
    step_settings = list(step_settings)
    if backend(general_settings, technique) is None:
        if step_settings:
            raise ConfigurationError(
                f"The experiment has {technique.value} steps, but no "
                f"{technique.value} OEM is configured "
                f"('{technique.value}_OEM' is null)."
            )
        return True

    # Concurrent EDS inserts the EDS detector, which follows EDS_OEM.
    if (
        technique == EBSD
        and any(settings.enable_eds for settings in step_settings)
        and backend(general_settings, EDS) is None
    ):
        raise ConfigurationError(
            "An EBSD step enables concurrent EDS, but no EDS OEM is configured "
            "('EDS_OEM' is null), so the EDS detector cannot be inserted."
        )

    test_connection(general_settings, technique)

    state = _get_state(general_settings, technique)
    if state == oem_types.RetractableDeviceState.ERROR:
        raise DetectorError(f"The {technique.value} detector is in an error state.")

    found = _required_adapter(general_settings, technique, "Preflight")
    if technique == EBSD:
        found.preflight_ebsd(general_settings, step_settings)
        set_parameters = found.set_ebsd_parameters
    else:
        found.preflight_eds(general_settings, step_settings)
        set_parameters = found.set_eds_parameters

    # Prove every step's parameters can be applied before the first slice.
    for settings in step_settings:
        set_parameters(general_settings, settings)
    return True


def preflight_ebsd(
    general_settings: tbt.GeneralSettings,
    step_settings: Sequence[tbt.EBSDSettings],
) -> bool:
    """
    Verify, before the first slice, that every EBSD step can run.

    Tests the connection, checks the camera is not in an error state, runs the
    vendor's readiness checks and session setup, then applies the parameters of
    every EBSD step (including concurrent EDS). Stops short of collecting data.

    ## Parameters

    - `general_settings` (`tbt.GeneralSettings`): The experiment settings.
    - `step_settings` (`Sequence[tbt.EBSDSettings]`): The operation settings of
      every EBSD step in the experiment.

    ## Returns

    - `bool`: True when every check passed. With no EBSD OEM and no EBSD
      steps, there is nothing to check.

    ## Raises

    - `ConfigurationError`: If there are EBSD steps but no EBSD OEM.
    - `DetectorError`: If any check fails.
    """
    return _preflight(general_settings, EBSD, step_settings)


def preflight_eds(
    general_settings: tbt.GeneralSettings,
    step_settings: Sequence[tbt.EDSSettings],
) -> bool:
    """
    Verify, before the first slice, that every EDS step can run.

    The EDS counterpart of `preflight_ebsd`. Concurrent EDS during an EBSD scan
    belongs to the EBSD step and is checked by `preflight_ebsd`.
    """
    return _preflight(general_settings, EDS, step_settings)


# ----------------------------------------------------------------------
# Detector state and motion
# ----------------------------------------------------------------------


def _get_state(
    general_settings: tbt.GeneralSettings,
    technique: oem_types.ExternalTechnique,
) -> oem_types.RetractableDeviceState:
    if technique == EBSD:
        found = _required_adapter(general_settings, EBSD, "EBSD camera state")
        return _checked_state(
            found.get_ebsd_camera_state(general_settings),
            f"{found.__name__}.get_ebsd_camera_state",
        )
    found = _required_adapter(general_settings, EDS, "EDS detector state")
    return _checked_state(
        found.get_eds_detector_state(general_settings),
        f"{found.__name__}.get_eds_detector_state",
    )


def get_ebsd_camera_state(
    general_settings: tbt.GeneralSettings,
) -> oem_types.RetractableDeviceState:
    """Return the EBSD camera state."""
    return _get_state(general_settings, EBSD)


def get_eds_detector_state(
    general_settings: tbt.GeneralSettings,
) -> oem_types.RetractableDeviceState:
    """Return the EDS detector state."""
    return _get_state(general_settings, EDS)


def insert_ebsd_camera(
    microscope: Any,
    general_settings: tbt.GeneralSettings,
) -> bool:
    """
    Insert the EBSD camera.

    No collision check and no CCD view: the caller provides both
    (`pytribeam.external_devices.insert_ebsd_camera`).
    """
    found = _required_adapter(general_settings, EBSD, "EBSD camera insertion")
    return found.insert_ebsd_camera(microscope, general_settings)


def insert_eds_detector(
    microscope: Any,
    general_settings: tbt.GeneralSettings,
) -> bool:
    """
    Insert the EDS detector; see `insert_ebsd_camera`.

    Also used for concurrent EDS during an EBSD scan: detector motion follows
    the detector's own OEM, while the map follows the step type.
    """
    found = _required_adapter(general_settings, EDS, "EDS detector insertion")
    return found.insert_eds_detector(microscope, general_settings)


def retract_ebsd_camera(
    microscope: Any,
    general_settings: tbt.GeneralSettings,
) -> bool:
    """Retract the EBSD camera. No EBSD OEM: nothing to do. No CCD view."""
    found = backend(general_settings, EBSD)
    if found is None:
        return True
    return adapter(found).retract_ebsd_camera(microscope, general_settings)


def retract_eds_detector(
    microscope: Any,
    general_settings: tbt.GeneralSettings,
) -> bool:
    """Retract the EDS detector. No EDS OEM: nothing to do. No CCD view."""
    found = backend(general_settings, EDS)
    if found is None:
        return True
    return adapter(found).retract_eds_detector(microscope, general_settings)


# ----------------------------------------------------------------------
# Parameters and mapping
# ----------------------------------------------------------------------


def set_ebsd_parameters(
    general_settings: tbt.GeneralSettings,
    step_settings: tbt.EBSDSettings,
) -> bool:
    """
    Apply an EBSD step's parameters on the vendor side.

    Vendors that cannot set a parameter check it instead, and raise
    `ConfigurationError` telling the operator what to change in the vendor GUI.
    """
    found = _required_adapter(general_settings, EBSD, "Setting EBSD parameters")
    return found.set_ebsd_parameters(general_settings, step_settings)


def set_eds_parameters(
    general_settings: tbt.GeneralSettings,
    step_settings: tbt.EDSSettings,
) -> bool:
    """Apply an EDS step's parameters on the vendor side; see `set_ebsd_parameters`."""
    found = _required_adapter(general_settings, EDS, "Setting EDS parameters")
    return found.set_eds_parameters(general_settings, step_settings)


def map_ebsd(
    general_settings: tbt.GeneralSettings,
    step_settings: tbt.EBSDSettings,
    slice_number: int,
) -> oem_types.MapResult:
    """
    Collect one EBSD map (with concurrent EDS when the step enables it).

    The step's parameters are applied first, since steps may differ. The camera
    (and the EDS detector, for concurrent EDS) must already be inserted; the map
    leaves them inserted.

    ## Returns

    - `MapResult`: The map's name, metrics, timing and files.

    ## Raises

    - `DetectorError`: If the map fails.
    """
    found = _required_adapter(general_settings, EBSD, "An EBSD map")
    found.set_ebsd_parameters(general_settings, step_settings)
    return _checked_result(
        found.map_ebsd(general_settings, step_settings, slice_number),
        f"{found.__name__}.map_ebsd",
    )


def map_eds(
    general_settings: tbt.GeneralSettings,
    step_settings: tbt.EDSSettings,
    slice_number: int,
) -> oem_types.MapResult:
    """Collect one EDS map; see `map_ebsd`."""
    found = _required_adapter(general_settings, EDS, "An EDS map")
    found.set_eds_parameters(general_settings, step_settings)
    return _checked_result(
        found.map_eds(general_settings, step_settings, slice_number),
        f"{found.__name__}.map_eds",
    )
