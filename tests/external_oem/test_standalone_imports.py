"""Every module of external_oem imports without AutoScript.

Each check runs in a fresh interpreter that blocks AutoScript, so it holds on
the microscope PC and on the simulator machine too, where AutoScript is
installed. The microscope-side work (collision checks, the chamber CCD, metric
logging) lives in pyTriBeam: `pytribeam.external_devices`.
"""

import subprocess
import sys

import pytest

STANDALONE_MODULES = [
    "pytribeam.external_oem.core.constants",
    "pytribeam.external_oem.core.errors",
    "pytribeam.external_oem.core.types",
    "pytribeam.external_oem.core.vendor",
    "pytribeam.external_oem.dispatch",
    "pytribeam.external_oem.oxford",
    "pytribeam.external_oem.oxford.simulator",
    "pytribeam.external_oem.oxford.h5oina",
    "pytribeam.external_oem.adapters.oxford",
    "pytribeam.external_oem.bruker.config",
    "pytribeam.external_oem.bruker.session",
    "pytribeam.external_oem.adapters.bruker",
    "pytribeam.external_oem.edax",
    "pytribeam.external_oem.edax.workflow",
    "pytribeam.external_oem.adapters.edax",
    "pytribeam.external_oem.adapters.tfs_laser",
]

#: Modules that must stay unloaded: each imports AutoScript.
AUTOSCRIPT_BOUND = [
    "pytribeam.types",
    "pytribeam.constants",
    "pytribeam.log",
    "pytribeam.insertable_devices",
    "pytribeam.image",
    "pytribeam.laser",
]

_PROBE = """
import sys
sys.modules["autoscript_sdb_microscope_client"] = None  # import now raises
import importlib
importlib.import_module({module!r})
loaded = [name for name in {bound!r} if name in sys.modules]
assert not loaded, "loaded AutoScript-bound modules: %s" % loaded
"""


@pytest.mark.detached
@pytest.mark.parametrize("module", STANDALONE_MODULES)
def test_imports_without_autoscript(module):
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(module=module, bound=AUTOSCRIPT_BOUND)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
