"""Shared fixtures for the Bruker ESPRIT tests.

Every test file sits directly in this folder; its markers say what it needs:

- ``detached``: nothing; fake ESPRIT DLLs (``test_bruker_<module>.py``).
- ``simulated``: AutoScript, for the pyTriBeam side, with fake DLLs
  (``test_bruker_external_devices.py``).
- ``bruker_hardware``: live ESPRIT. The ``*_integration.py`` files target the
  ESPRIT simulator and use ``esprit_simulator_only``; the ``*_hardware.py``
  files need the real instrument.
- ``hardware``: also the TriBeam, for tests that move a detector.
"""

import os

import pytest

from pytribeam.external_oem.adapters import bruker as bruker_adapter
from pytribeam.external_oem.bruker.types import BrukerSessionSettings
from pytribeam.external_oem.core import types as oem_types
from pytribeam.external_oem.core.errors import DetectorError
from tests.external_oem import records
from tests.bruker.helpers import (
    BRUKER_TEST_ENV_VAR,
    bruker_test_environment,
    require_esprit,
    require_hardware,
)


@pytest.fixture
def bruker_session_settings():
    return BrukerSessionSettings(
        dll_dir=r"C:\Program Files\Bruker\Esprit API",
        mode="local",
        server="Lokaler Server",
        user="edx",
        password="edx",
        host=None,
        port=None,
        close_on_exit=False,
        keep_connection_open=True,
    )


@pytest.fixture
def connected_bruker_session(bruker_session_settings):
    session = require_esprit(bruker_session_settings)
    yield session
    if bruker_session_settings.close_on_exit:
        session.close()


@pytest.fixture
def connected_bruker_hardware_session(bruker_session_settings):
    session = require_hardware(bruker_session_settings, detector_index=1)
    yield session
    if bruker_session_settings.close_on_exit:
        session.close()


@pytest.fixture
def esprit_simulator_only():
    """Skip on a machine declared as real Bruker hardware.

    The integration tests acquire maps the ESPRIT simulator accepts, so they
    must not run against the instrument.
    """
    if bruker_test_environment() == "hardware":
        pytest.skip(
            f"Bruker integration tests target the ESPRIT simulator; skipped with "
            f"{BRUKER_TEST_ENV_VAR}=hardware."
        )


DEFAULT_DLL_DIR = r"C:\Program Files\Bruker\Esprit API"


@pytest.fixture(scope="module")
def esprit_adapter_settings(tmp_path_factory):
    """Settings for the Bruker adapter against live ESPRIT (EDS only).

    ``PYTRIBEAM_BRUKER_DLL_DIR`` overrides the default DLL folder. Skips when
    ESPRIT cannot be reached. Detector motion is on in the settings; only the
    motion test moves anything, behind its own opt-in.
    """
    root = tmp_path_factory.mktemp("bruker_adapter")
    settings = records.general_settings(
        records.OEM.NONE,
        records.OEM.BRUKER,
        exp_dir=str(root / "exp"),
        Bruker_settings=oem_types.BrukerConfig(
            dll_dir=os.environ.get("PYTRIBEAM_BRUKER_DLL_DIR", DEFAULT_DLL_DIR),
            move_detector=True,
        ),
    )
    try:
        bruker_adapter.test_connection(settings, oem_types.ExternalTechnique.EDS)
    except DetectorError as error:
        pytest.skip(f"ESPRIT not available or not connectable: {error}")
    yield settings
    bruker_adapter.close_sessions()
