#!/usr/bin/python3
"""
EDAX Workflow Glue
==================

Bridges pyTriBeam's experiment settings to the EDAX IPAPI wrapper. It imports
no AutoScript: the collision check and the live chamber CCD around detector
motion are pyTriBeam's job (`pytribeam.external_devices`), and maps never move
a detector. The orchestration it calls lives in
:mod:`pytribeam.external_oem.edax.mapping`, where it is unit-tested.

Callers should reach these functions through
:mod:`pytribeam.external_oem.dispatch`, which decides whether the native IPAPI
or the TFS LaserControl fallback handles a given operation.

Functions
---------
connection_settings(config) -> EdaxConnectionSettings
    Build IPAPI connection settings from the experiment's EDAX block.

check_connection(host, port) -> bool
    Open, unlock, and close a connection, to validate a configuration.

preflight(general_settings) -> bool
    Point EDAX at the experiment folder and project before the first slice.

map_ebsd(general_settings, step_settings, slice_number) -> EdaxMapResult
    Collect one EBSD map over the IPAPI.

preflight_eds(general_settings) -> bool
    Put APEX's EDS side in headless mode, pointed at the experiment folder.

eds_detector_state(general_settings) -> RetractableDeviceState
    Report the EDS detector slide position.

insert_eds_detector(general_settings) -> bool
    Insert the EDS detector over the IPAPI.

retract_eds_detector(general_settings) -> bool
    Retract the EDS detector over the IPAPI.

map_eds(general_settings, step_settings, slice_number) -> EdaxMapResult
    Collect one EDS map over the IPAPI.
"""

from __future__ import annotations

# Default python modules
from pathlib import Path
from typing import TYPE_CHECKING

# Local scripts
from pytribeam.external_oem.core import types as oem_types
from pytribeam.external_oem.core.constants import OemConstants
from pytribeam.external_oem.edax import mapping
from pytribeam.external_oem.edax.client import EdaxClient
from pytribeam.external_oem.edax.ebsd import EdaxEbsdController
from pytribeam.external_oem.edax.eds import EdaxEdsController
from pytribeam.external_oem.edax.errors import EdaxStateError
from pytribeam.external_oem.edax.types import (
    EdaxConnectionSettings,
    EdaxDetectorSlideStatus,
    EdaxEdsMapParams,
    EdaxMappingStatus,
    EdaxProjectInfo,
)

if TYPE_CHECKING:  # annotations only; pytribeam.types imports AutoScript
    import pytribeam.types as tbt

# EDS map statuses during which the detector must not be inserted.
_EDS_BUSY = frozenset(
    {
        EdaxMappingStatus.SETUP_ACTIVE,
        EdaxMappingStatus.SETUP_PAUSED,
        EdaxMappingStatus.MAPPING_ACTIVE,
        EdaxMappingStatus.MAPPING_PAUSED,
        EdaxMappingStatus.MAPPING_RESUMED,
    }
)

# EDS slide status as pyTriBeam's generic device state.
_SLIDE_STATE = {
    EdaxDetectorSlideStatus.SLIDE_IN: oem_types.RetractableDeviceState.INSERTED,
    EdaxDetectorSlideStatus.SLIDE_OUT: oem_types.RetractableDeviceState.RETRACTED,
    EdaxDetectorSlideStatus.UNKNOWN: (oem_types.RetractableDeviceState.INDERTERMINATE),
}

# Default IPAPI service port, used when a configuration omits one.
DEFAULT_PORT = 8301


def connection_settings(config: oem_types.EDAXConfig) -> EdaxConnectionSettings:
    """
    Build IPAPI connection settings from the experiment's EDAX block.

    Parameters
    ----------
    config : EDAXConfig
        The ``EDAX_settings`` block from the experiment configuration.

    Returns
    -------
    EdaxConnectionSettings
        Host and port, with the wrapper's default timing.
    """
    connection = config.connection
    return EdaxConnectionSettings(
        host=connection.host,
        port=DEFAULT_PORT if connection.port is None else int(connection.port),
    )


def check_connection(host: str, port: int) -> bool:
    """
    Open, unlock, and close a connection, to validate a configuration.

    Nothing is outstanding when the connection closes, so this is safe to run
    against a live service.

    Parameters
    ----------
    host : str
        Host running the IPAPI service.
    port : int
        IPAPI service port.

    Returns
    -------
    bool
        True when the service accepted the connection.

    Raises
    ------
    EdaxConnectionError
        If the service is unreachable or refuses the unlock.
    """
    settings = EdaxConnectionSettings(host=host, port=int(port))
    with EdaxClient(settings, quiet=True):
        pass
    return True


def _project(general_settings: tbt.GeneralSettings) -> EdaxProjectInfo:
    """Return the EDAX project for this experiment, shared by EBSD and EDS."""
    return EdaxProjectInfo(
        guid=OemConstants.EDAX_GUID,
        name=general_settings.EDAX_settings.project_name,
        num_slices=general_settings.max_slice_number,
        slice_thickness_um=general_settings.slice_thickness_um,
    )


def preflight(general_settings: tbt.GeneralSettings) -> bool:
    """
    Point EDAX at the experiment folder and project before the first slice.

    Parameters
    ----------
    general_settings : tbt.GeneralSettings
        Experiment settings carrying the ``EDAX_settings`` block, the slice
        count, and the slice thickness.

    Returns
    -------
    bool
        True on success.
    """
    config = general_settings.EDAX_settings
    with EdaxClient(connection_settings(config)) as client:
        mapping.run_ebsd_preflight(
            EdaxEbsdController(client),
            folder=Path(config.save_directory),
            project=_project(general_settings),
        )
    return True


def map_ebsd(
    general_settings: tbt.GeneralSettings,
    step_settings: tbt.EBSDSettings,
    slice_number: int,
) -> mapping.EdaxMapResult:
    """
    Collect one EBSD map over the IPAPI.

    The client is scoped with ``with``, so the connection is quiesced before it
    closes even when collection fails. Closing under an outstanding request is
    what stops the IPAPI Windows service.

    The camera stays inserted (``retract_after=False``): pyTriBeam retracts it
    afterwards under the live chamber CCD. If the map fails, the experiment's
    abort path retracts it.

    Parameters
    ----------
    general_settings : tbt.GeneralSettings
        Experiment settings carrying the ``EDAX_settings`` block.
    step_settings : tbt.EBSDSettings
        The EBSD step's scan box, grid, pattern, and concurrent-EDS settings.
    slice_number : int
        The slice being collected, which determines the map's tag.

    Returns
    -------
    EdaxMapResult
        Status, timing, and metrics (average CI) for the collected map.
    """
    plan = mapping.EbsdMapPlan(
        tag=mapping.slice_tag(slice_number),
        params=mapping.ebsd_map_params(
            scan_box=step_settings.scan_box,
            grid_type=step_settings.grid_type,
            save_patterns=step_settings.save_patterns,
            enable_eds=step_settings.enable_eds,
        ),
        start_delay_s=OemConstants.edax_map_start_delay_s,
        poll_interval_s=OemConstants.edax_map_status_interval_s,
        timeout_scalar=OemConstants.edax_timeout_scalar,
        retract_after=False,
    )

    with EdaxClient(connection_settings(general_settings.EDAX_settings)) as client:
        ebsd = EdaxEbsdController(client)
        # TODO(camera saturation): the saturation reading needs the beam on the
        # sample. If the IPAPI can place the beam and turn emission on, measure
        # it here without AutoScript and pass it in, for example
        # measure_saturation=lambda: _camera_saturation(ebsd), where
        # _camera_saturation parks the beam, waits, and returns
        # ebsd.camera_saturation(). run_ebsd_map then reports it as the
        # CAMERA_SATURATION metric, which pyTriBeam already logs.
        return mapping.run_ebsd_map(ebsd, plan)


# ----------------------------------------------------------------------
# EDS
# ----------------------------------------------------------------------
def preflight_eds(general_settings: tbt.GeneralSettings) -> bool:
    """
    Put APEX's EDS side in headless mode, pointed at the experiment folder.

    EDS maps are stored in the same folder and project as the EBSD maps, under
    their own tags. Without this, APEX saves EDS maps wherever its own EDS
    settings point, or nowhere once another client has set NoWait access.

    Parameters
    ----------
    general_settings : tbt.GeneralSettings
        Experiment settings carrying the ``EDAX_settings`` block.

    Returns
    -------
    bool
        True on success.

    Raises
    ------
    EdaxStateError
        If APEX is not running or the EDS detector is not ready.
    """
    config = general_settings.EDAX_settings
    with EdaxClient(connection_settings(config)) as client:
        mapping.run_eds_preflight(
            EdaxEdsController(client),
            folder=Path(config.save_directory),
            project=_project(general_settings),
        )
    return True


def eds_detector_state(
    general_settings: tbt.GeneralSettings,
) -> oem_types.RetractableDeviceState:
    """
    Report the EDS detector slide position.

    Parameters
    ----------
    general_settings : tbt.GeneralSettings
        Experiment settings carrying the ``EDAX_settings`` block.

    Returns
    -------
    RetractableDeviceState
        ``INSERTED`` or ``RETRACTED``, or ``INDERTERMINATE`` when EDAX cannot
        report the position.
    """
    with EdaxClient(
        connection_settings(general_settings.EDAX_settings), quiet=True
    ) as client:
        return _SLIDE_STATE[EdaxEdsController(client).slide_status()]


def insert_eds_detector(general_settings: tbt.GeneralSettings) -> bool:
    """
    Insert the EDS detector over the IPAPI.

    Refuses while an EDS map is running, and refuses a detector whose position
    EDAX cannot report, since the move could then not be confirmed. The
    collision check and the live chamber CCD are pyTriBeam's
    (`pytribeam.external_devices.insert_eds_detector`).

    Parameters
    ----------
    general_settings : tbt.GeneralSettings
        Experiment settings carrying the ``EDAX_settings`` block.

    Returns
    -------
    bool
        True once the detector is inserted.

    Raises
    ------
    EdaxStateError
        If an EDS map is running, or the slide position cannot be read.
    """
    with EdaxClient(connection_settings(general_settings.EDAX_settings)) as client:
        eds = EdaxEdsController(client)
        position = eds.slide_status()
        if position is EdaxDetectorSlideStatus.SLIDE_IN:
            return True
        if position is EdaxDetectorSlideStatus.UNKNOWN:
            raise EdaxStateError(
                "EDAX cannot report the EDS detector position, so it will not be "
                "inserted. Check the detector in APEX."
            )
        if eds.map_status() in _EDS_BUSY:
            raise EdaxStateError(
                "An EDS map or setup is running, so the detector will not be moved."
            )
        eds.insert_detector()
    return True


def retract_eds_detector(general_settings: tbt.GeneralSettings) -> bool:
    """
    Retract the EDS detector over the IPAPI.

    Retraction is the safe direction, so unlike insertion it proceeds even when
    EDAX cannot report the position. The live chamber CCD is pyTriBeam's.

    Parameters
    ----------
    general_settings : tbt.GeneralSettings
        Experiment settings carrying the ``EDAX_settings`` block.

    Returns
    -------
    bool
        True once the detector is retracted.
    """
    with EdaxClient(connection_settings(general_settings.EDAX_settings)) as client:
        eds = EdaxEdsController(client)
        if eds.slide_status() is EdaxDetectorSlideStatus.SLIDE_OUT:
            return True
        eds.retract_detector()
    return True


def map_eds(
    general_settings: tbt.GeneralSettings,
    step_settings: tbt.EDSSettings,
    slice_number: int,
    params: EdaxEdsMapParams = None,
) -> mapping.EdaxMapResult:
    """
    Collect one EDS map over the IPAPI.

    Parameters
    ----------
    general_settings : tbt.GeneralSettings
        Experiment settings carrying the ``EDAX_settings`` block.
    step_settings : tbt.EDSSettings
        The EDS step's settings.
    slice_number : int
        The slice being collected, which determines the map's tag.
    params : EdaxEdsMapParams, optional
        EDS map parameters to apply before collecting. None leaves APEX's own
        EDS map settings in force, which is what LaserControl collection did.

    Returns
    -------
    EdaxMapResult
        Status and timing for the collected map.
    """
    plan = mapping.EdsMapPlan(
        tag=mapping.eds_slice_tag(slice_number),
        params=EdaxEdsMapParams() if params is None else params,
        start_delay_s=OemConstants.edax_map_start_delay_s,
        poll_interval_s=OemConstants.edax_map_status_interval_s,
        timeout_scalar=OemConstants.edax_timeout_scalar,
        start_timeout_s=OemConstants.edax_eds_map_start_timeout_s,
    )
    with EdaxClient(connection_settings(general_settings.EDAX_settings)) as client:
        return mapping.run_eds_map(EdaxEdsController(client), plan)
