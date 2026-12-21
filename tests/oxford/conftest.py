"""Shared fixtures for the Oxford AZtec tests.

Every test file sits directly in this folder; its markers say what it needs:

- ``detached``: nothing; the in-process AZtec simulator
  (`pytribeam.external_oem.oxford.simulator`) stands in for AZtec.
- ``simulated``: AutoScript, for the pyTriBeam side
  (`test_oxford_external_devices.py`).
- ``oxford_hardware``: live AZtec, real or in AZtec's simulation mode
  (`test_oxford_adapter_hardware.py`).
- ``hardware``: also the TriBeam, for tests that move a detector
  (`test_oxford_motion_hardware.py`).
"""

# Default python modules
import os

# Third-party modules
import pytest

# Local scripts
from pytribeam.external_oem.adapters import oxford as oxford_adapter
from pytribeam.external_oem.core import types as oem_types
from pytribeam.external_oem.oxford.session import AztecSession
from pytribeam.external_oem.oxford.simulator import Simulator
from tests.external_oem import records


@pytest.fixture
def sim(monkeypatch):
    """A fast simulator; every adapter call opens a new session on it.

    ``sim.sessions`` lists every session the adapter opened.
    """
    simulator = Simulator(
        acquisition_seconds=0.05,
        progress_steps=2,
        event_delay_s=0.001,
        ebsd_speed_mm_s=100000.0,
        eds_move_s=0.01,
        eds_cool_s=0.01,
    )
    sessions = []

    def factory(general_settings):
        session = AztecSession.simulated(simulator)
        sessions.append(session)
        return session

    monkeypatch.setattr(oxford_adapter, "session_factory", factory)
    simulator.sessions = sessions
    return simulator


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@pytest.fixture(scope="module")
def aztec_settings():
    """Settings for live AZtec, from the ``PYTRIBEAM_OXFORD_*`` variables.

    Skips when ``PYTRIBEAM_OXFORD_HOST`` is unset. The AZtec project folder is
    on the AZtec PC; preflight creates or reopens the test project there.
    """
    host = _env("PYTRIBEAM_OXFORD_HOST")
    if not host:
        pytest.skip("PYTRIBEAM_OXFORD_HOST is not set")
    oxford = oem_types.OxfordConfig(
        connection=records.MicroscopeConnection(
            host=host, port=int(_env("PYTRIBEAM_OXFORD_PORT", "22201"))
        ),
        project_folder=_env("PYTRIBEAM_OXFORD_PROJECT_FOLDER", "C:/pytribeam_projects"),
        project_name=_env("PYTRIBEAM_OXFORD_PROJECT_NAME", "pytribeam_hardware_test"),
        dll_dir=_env("AZTEC_PLUGIN_DIR") or None,
    )
    return records.general_settings(
        records.OEM.OXFORD, records.OEM.OXFORD, Oxford_settings=oxford
    )
