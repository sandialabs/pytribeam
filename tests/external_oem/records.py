"""AutoScript-free stand-ins for the pyTriBeam settings records adapters read.

`pytribeam.types` imports AutoScript, but the external OEM adapters only read
attributes of these records. These NamedTuples have the same field names,
order and defaults as the real ones, so the adapter tests run `detached`.
`tests/external_oem/test_records.py` (`simulated`) checks the fields still
match `pytribeam.types`.

Vendor records (`OxfordConfig`, `EdaxEDSStepSettings`, ...) and enums are the
real ones from `pytribeam.external_oem.core.types`.
"""

# Default python modules
from enum import Enum
from pathlib import Path
from typing import Any, NamedTuple

# Local scripts
from pytribeam.external_oem.core import types as oem_types

OEM = oem_types.ExternalDeviceOEM
STATE = oem_types.RetractableDeviceState
EBSD = oem_types.ExternalTechnique.EBSD
EDS = oem_types.ExternalTechnique.EDS

#: Stand-in microscope; adapters pass it through untouched.
MICROSCOPE = object()

#: `pytribeam.types.EBSDGridType.SQUARE`.
GRID_SQUARE = 1


class SectioningAxis(Enum):
    """The `pytribeam.types.SectioningAxis` member the tests use."""

    Z = "Z"


class MicroscopeConnection(NamedTuple):
    host: str
    port: int = None


class StageTolerance(NamedTuple):
    translational_um: float
    angular_deg: float


class GeneralSettings(NamedTuple):
    yml_version: float
    slice_thickness_um: float
    max_slice_number: int
    pre_tilt_deg: float
    sectioning_axis: Any
    stage_tolerance: StageTolerance
    connection: MicroscopeConnection
    EBSD_OEM: oem_types.ExternalDeviceOEM
    EDS_OEM: oem_types.ExternalDeviceOEM
    exp_dir: Path
    h5_log_name: str
    step_count: int
    EDAX_settings: oem_types.EDAXConfig = None
    Oxford_settings: oem_types.OxfordConfig = None
    Bruker_settings: oem_types.BrukerConfig = None

    @property
    def log_filepath(self) -> Path:
        return Path(self.exp_dir).joinpath(self.h5_log_name + ".h5")


class EBSDScanBox(NamedTuple):
    x_start_um: float
    y_start_um: float
    x_size_um: float
    y_size_um: float
    step_size_um: float


class EBSDSettings(NamedTuple):
    image: Any
    enable_eds: bool
    enable_ebsd: bool = True
    scan_box: EBSDScanBox = None
    grid_type: int = GRID_SQUARE
    save_patterns: bool = True
    bruker: oem_types.BrukerEBSDStepSettings = None
    oxford: oem_types.OxfordStepSettings = None


class EDSSettings(NamedTuple):
    image: Any
    enable_eds: bool = True
    bruker: oem_types.BrukerEDSStepSettings = None
    edax: oem_types.EdaxEDSStepSettings = None
    oxford: oem_types.OxfordStepSettings = None


#: Stand-in record name -> `pytribeam.types` record it mirrors.
MIRRORS = (
    "MicroscopeConnection",
    "StageTolerance",
    "GeneralSettings",
    "EBSDScanBox",
    "EBSDSettings",
    "EDSSettings",
)


def general_settings(
    ebsd_oem=OEM.NONE, eds_oem=OEM.NONE, exp_dir=".", **blocks
) -> GeneralSettings:
    """Build minimal GeneralSettings for adapter tests."""
    return GeneralSettings(
        yml_version=1.2,
        slice_thickness_um=1.0,
        max_slice_number=10,
        pre_tilt_deg=0.0,
        sectioning_axis=SectioningAxis.Z,
        stage_tolerance=StageTolerance(translational_um=1.0, angular_deg=1.0),
        connection=MicroscopeConnection(host="localhost"),
        EBSD_OEM=ebsd_oem,
        EDS_OEM=eds_oem,
        exp_dir=exp_dir,
        h5_log_name="log",
        step_count=1,
        **blocks,
    )


def ebsd_settings(enable_eds=False, scan_box=None, **fields) -> EBSDSettings:
    return EBSDSettings(image=None, enable_eds=enable_eds, scan_box=scan_box, **fields)


def eds_settings(**fields) -> EDSSettings:
    return EDSSettings(image=None, **fields)
