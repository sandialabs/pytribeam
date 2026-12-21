"""Enums and settings records shared by pyTriBeam and its external OEM backends.

This module does not import AutoScript, so the vendor packages and the Oxford
and Bruker adapters can be imported, and tested, on a computer without it.
`pytribeam.types` re-exports every name here, so `tbt.RetractableDeviceState`
and `core.types.RetractableDeviceState` are the same class.

Annotations are not evaluated (`from __future__ import annotations`), so a
record can name a `pytribeam.types` class, such as `MicroscopeConnection`,
without importing it at run time.
"""

from __future__ import annotations

# Default python modules
from enum import Enum
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Mapping, NamedTuple, Tuple

if TYPE_CHECKING:  # annotations only; pytribeam.types imports AutoScript
    from pytribeam.types import MicroscopeConnection


class ExternalDeviceOEM(Enum):
    """
    Specific EBSD and EDS OEMs supported for collection.

    ## Attributes

    - `OXFORD` (`str`): Oxford OEM.
    - `EDAX` (`str`): EDAX OEM.
    - `BRUKER` (`str`): BRUKER OEM.
    - `NONE` (`str`): No OEM.
    """

    OXFORD: str = "Oxford"
    EDAX: str = "EDAX"
    BRUKER: str = "Bruker"
    NONE: str = None


class ExternalBackend(Enum):
    """
    Software interface used to drive an external EBSD or EDS detector.

    The backend follows from the OEM and from which vendor settings block is
    present in the configuration; see `pytribeam.external_oem.dispatch`.

    ## Attributes

    - `TFS_LASER` (`str`): TFS LaserControl fallback (EDAX and Oxford only).
    - `EDAX_IPAPI` (`str`): EDAX IPAPI (TEAM/APEX) over TCP.
    - `OXFORD_AZTEC` (`str`): Oxford AZtec plugin API over .NET.
    - `BRUKER_ESPRIT` (`str`): Bruker ESPRIT API over its DLL.
    """

    TFS_LASER: str = "tfs_laser"
    EDAX_IPAPI: str = "edax_ipapi"
    OXFORD_AZTEC: str = "oxford_aztec"
    BRUKER_ESPRIT: str = "bruker_esprit"

    @property
    def label(self) -> str:
        """Readable name of the interface, for messages and the GUI."""
        return {
            "tfs_laser": "LaserControl",
            "edax_ipapi": "EDAX IPAPI",
            "oxford_aztec": "Oxford AZtec",
            "bruker_esprit": "Bruker ESPRIT",
        }[self.value]


class ExternalTechnique(Enum):
    """
    External detector technique.

    ## Attributes

    - `EBSD` (`str`): Electron backscatter diffraction.
    - `EDS` (`str`): Energy dispersive X-ray spectroscopy.
    """

    EBSD: str = "EBSD"
    EDS: str = "EDS"


class RetractableDeviceState(Enum):
    """
    State of a retractable detector, in AutoScript's terms.

    The first five values are the strings AutoScript's
    `enumerations.RetractableDeviceState` uses, written out so this module
    does not import AutoScript. `insertable_devices` builds a state from
    `microscope.detector.state`, so they must stay equal to AutoScript's;
    `tests/test_types.py` checks this on the simulated tier. Adapters map
    each vendor's states onto these members.

    ## Attributes

    - `BUSY` (`str`): Busy state.
    - `ERROR` (`str`): Error state.
    - `INSERTED` (`str`): Inserted state.
    - `OTHER` (`str`): Other state.
    - `RETRACTED` (`str`): Retracted state.
    - `INDERTERMINATE` (`str`): Indeterminate state (for Oxford EBSD and EDS detectors).
    - `CONNECTED` (`str`): Connected state (for laser status).
    """

    BUSY: str = "Busy"
    ERROR: str = "Error"
    INSERTED: str = "Inserted"
    OTHER: str = "Other"
    RETRACTED: str = "Retracted"
    INDERTERMINATE: str = "Indeterminate"  # For Oxford EBSD and EDS detectors
    CONNECTED: str = "Connected"  # For laser status
    # Need to add "Stationary"
    STATIONARY: str = "Stationary"


class OxfordConfig(NamedTuple):
    """
    General configuration for Oxford AZtec, driven through its plugin API.

    AZtec's plugin API cannot set technique parameters, so EBSD and EDS
    parameters are applied by loading an AZtec profile, named per step
    (`OxfordStepSettings`).

    ## Attributes

    - `connection` (`MicroscopeConnection`): Host and port of the AZtec plugin
      service (default port 22201).
    - `project_folder` (`Path`): Folder, on the AZtec computer, holding the
      experiment's AZtec project. Required for native Oxford control.
    - `project_name` (`str`): Name of the experiment's AZtec project. AZtec
      keeps it in `<project_folder>/<project_name>/`, with each map's `.h5oina`
      export (and `.ebsp` patterns) in its `data` folder. Required for native
      Oxford control.
    - `dll_dir` (`Path, optional`): Folder holding the AZtec plugin SDK DLLs.
      If None, the `AZTEC_PLUGIN_DIR` environment variable is used.
    """

    connection: MicroscopeConnection
    project_folder: Path = None
    project_name: str = None
    dll_dir: Path = None


class BrukerConnectionMode(Enum):
    """
    How the Bruker ESPRIT API is reached.

    ## Attributes

    - `LOCAL` (`str`): ESPRIT runs on this computer.
    - `TCP` (`str`): ESPRIT runs on another computer, reached at a host/port.
    """

    LOCAL: str = "local"
    TCP: str = "tcp"


class BrukerConfig(NamedTuple):
    """
    General configuration for Bruker ESPRIT, set once per instrument.

    Everything else the ESPRIT API needs (server, user, timeouts, profile
    options, file formats) is a fixed default in the Bruker adapter; map
    parameters are set per step (`BrukerEDSStepSettings`,
    `BrukerEBSDStepSettings`).

    ## Attributes

    - `dll_dir` (`Path`): Folder holding the ESPRIT API DLLs.
    - `mode` (`BrukerConnectionMode`): Local ESPRIT, or over TCP.
    - `host` (`str, optional`): ESPRIT host, for TCP mode.
    - `port` (`int, optional`): ESPRIT port, for TCP mode.
    - `detector_index` (`int`): EDS detector (and spectrometer) number, 1-4.
    - `move_detector` (`bool`): Whether pyTriBeam moves the EDS detector
      between park and acquire. Off unless set: an unticked GUI checkbox and a
      missing value both mean False.
    - `ebsd_inserted_position_mm` (`float, optional`): EBSD camera position
      when inserted, measured on the instrument. Required for Bruker EBSD.
    - `ebsd_retracted_position_mm` (`float, optional`): EBSD camera position
      when retracted. Required for Bruker EBSD.
    """

    dll_dir: Path
    mode: BrukerConnectionMode = BrukerConnectionMode.LOCAL
    host: str = None
    port: int = None
    detector_index: int = 1
    move_detector: bool = False
    ebsd_inserted_position_mm: float = None
    ebsd_retracted_position_mm: float = None


class OxfordStepSettings(NamedTuple):
    """
    Oxford settings for one EBSD or EDS step.

    ## Attributes

    - `profile` (`str`): AZtec profile loaded before this step's maps. For an
      EBSD step with concurrent EDS, the profile carries the EDS settings too
      (enable *Include EDS* in it).
    - `run_name` (`str`): Base name for the step's maps and exported files; the
      step name.
    """

    profile: str
    run_name: str = "oxford"


class BrukerMapSettings(NamedTuple):
    """
    Bruker map size and dwell, set per step.

    ## Attributes

    - `width_px` (`int`): Map width in pixels.
    - `height_px` (`int`): Map height in pixels.
    - `dwell_us` (`int`): Pixel dwell time in microseconds.
    """

    width_px: int
    height_px: int
    dwell_us: int


class BrukerEDSStepSettings(NamedTuple):
    """
    Bruker settings for one EDS step.

    ## Attributes

    - `output_path` (`Path`): Folder, on the ESPRIT computer, for the maps.
    - `map` (`BrukerMapSettings`): Map size and dwell.
    - `run_name` (`str`): Base name for the run folders; the step name.
    """

    output_path: Path
    map: BrukerMapSettings
    run_name: str = "eds"


class BrukerEBSDStepSettings(NamedTuple):
    """
    Bruker settings for one EBSD step. Not yet validated on hardware.

    ## Attributes

    - `output_path` (`Path`): Folder, on the ESPRIT computer, for the maps.
    - `profile_name` (`str`): ESPRIT EBSD acquisition profile to use.
    - `map` (`BrukerMapSettings`): Scan size and dwell.
    - `save_patterns` (`bool`): Whether ESPRIT saves the EBSD patterns.
    - `run_name` (`str`): Base name for the run folders; the step name.
    """

    output_path: Path
    profile_name: str
    map: BrukerMapSettings
    save_patterns: bool = False
    run_name: str = "ebsd"


#: Vendor-neutral metric names a `MapResult` can carry. pyTriBeam logs each
#: name it knows to its own HDF5 dataset.
CAMERA_SATURATION = "camera_saturation"
AVERAGE_CI = "average_ci"


class MapResult(NamedTuple):
    """
    What one EBSD or EDS map reports back to pyTriBeam.

    A map that fails raises a `core.errors.DetectorError`; it never returns a
    result, so there is no success flag.

    ## Attributes

    - `name` (`str`): Name or tag the vendor stored the map under.
    - `metrics` (`Mapping[str, float]`): Scalar measurements keyed by metric
      name (`CAMERA_SATURATION`, `AVERAGE_CI`). Empty when the vendor reports
      none.
    - `duration_s` (`float, optional`): Measured collection time, when the
      vendor reports it.
    - `predicted_duration_s` (`float, optional`): Collection time the vendor
      predicted, when it reports one.
    - `files` (`Tuple[str, ...]`): Data files the vendor wrote, as paths on the
      vendor computer.
    - `messages` (`Tuple[str, ...]`): Warnings and notes for the operator, such
      as a missing output file.
    """

    name: str
    metrics: Mapping[str, float] = MappingProxyType({})
    duration_s: float = None
    predicted_duration_s: float = None
    files: Tuple[str, ...] = ()
    messages: Tuple[str, ...] = ()


class EDAXConfig(NamedTuple):
    """General configuration for EDAX"""

    save_directory: Path  # on EDAX computer
    project_name: str
    connection: MicroscopeConnection = None


class EdaxEDSStepSettings(NamedTuple):
    """
    EDAX settings for one EDS step. Unset fields leave APEX's value in place.

    ## Attributes

    - `resolution` (`str, optional`): Map size preset, e.g. `"512x400"`.
    - `num_frames` (`int, optional`): Number of frames in the map.
    - `dwell_us` (`float, optional`): Dwell time per point in microseconds.
    """

    resolution: str = None
    num_frames: int = None
    dwell_us: float = None


class MapStatus(Enum):
    """
    Map status for EBSD or EDS.

    ## Attributes

    - `ACTIVE` (`str`): Active map status.
    - `IDLE` (`str`): Idle map status.
    - `ERROR` (`str`): Error map status.
    """

    ACTIVE = "Active"
    IDLE = "Idle"
    ERROR = "Error"
