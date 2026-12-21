"""Shared settings and helpers for the Oxford AZtec tests.

AutoScript-free: the settings are the stand-ins from
`tests/external_oem/records.py`, so the tests that use them run `detached`.
"""

# Default python modules
from pathlib import Path

# Local scripts
from pytribeam.external_oem.core import types as oem_types
from tests.external_oem import records

EBSD_PROFILE = "EBSD 1um step"
EDS_PROFILE = "EDS 512px 50us"

#: On no PC, so the project folder is never "visible" (as from a support PC).
PROJECT_FOLDER = "D:/pytribeam_not_on_this_pc/AZtec projects"
#: The experiment's AZtec project: the configured name, not the experiment
#: directory's ("exp1"), so nothing about the layout is a surprise.
PROJECT_FILE = PROJECT_FOLDER + "/sample_A/sample_A.oipx"
DATA_FOLDER = PROJECT_FOLDER + "/sample_A/data"

SETTINGS = records.general_settings(
    records.OEM.OXFORD,
    records.OEM.OXFORD,
    exp_dir="E:/experiments/exp1",
    Oxford_settings=oem_types.OxfordConfig(
        connection=records.MicroscopeConnection(host="aztec-pc", port=22201),
        project_folder=Path(PROJECT_FOLDER),
        project_name="sample_A",
    ),
)


def oxford_step(profile, run_name="step"):
    """A step's `oxford_settings`, or None for a step that names no profile."""
    if profile is None:
        return None
    return oem_types.OxfordStepSettings(profile=profile, run_name=run_name)


def ebsd_settings(enable_eds=False, profile=EBSD_PROFILE, run_name="step"):
    """An EBSD step naming its AZtec profile (the simulator has this one)."""
    return records.ebsd_settings(
        enable_eds=enable_eds, oxford=oxford_step(profile, run_name)
    )


def eds_settings(profile=EDS_PROFILE, run_name="step"):
    """An EDS step naming its AZtec profile (the simulator has this one)."""
    return records.eds_settings(oxford=oxford_step(profile, run_name))


def slashes(path: str) -> str:
    return path.replace("\\", "/")


def all_disconnected(sim) -> bool:
    """True when every session the adapter opened on `sim` is closed."""
    return all(not session.is_connected for session in sim.sessions)
