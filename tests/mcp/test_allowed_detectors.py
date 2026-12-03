"""The operator's allow-list of detectors (M10). No AutoScript, no hardware.

Checking detector names needs ``pytribeam.types``, which imports AutoScript,
so these tests stand in a ``DetectorType`` with a few members. The simulator
runs exercise the real one.

These cover the setting. The tools' use of it is tested next to their fakes:
``test_imaging.py`` (refusals, carried-over detector, tier and list together),
``test_hardware.py`` (listing marks ``allowed``), and ``test_stage.py`` (moves
still retract everything).
"""

## python standard libraries
import os
import sys
import types
from enum import Enum

# 3rd party libraries
import pytest

pytest.importorskip("mcp")  # the mcp extra needs Python >= 3.10

# local libraries
from pytribeam.mcp.config import ServerConfig  # noqa: E402

pytestmark = pytest.mark.detached


class DetectorType(Enum):
    ETD = "ETD"
    TLD = "TLD"
    CBS = "CBS"
    ICE = "ICE"


@pytest.fixture
def detector_types(monkeypatch):
    """A stand-in pytribeam.types, so detector names can be validated."""
    import pytribeam

    tbt = types.ModuleType("pytribeam.types")
    tbt.DetectorType = DetectorType
    monkeypatch.setitem(sys.modules, "pytribeam.types", tbt)
    monkeypatch.setattr(pytribeam, "types", tbt, raising=False)


@pytest.fixture
def clean_env(monkeypatch):
    for key in [k for k in os.environ if k.startswith("PYTRIBEAM_MCP_")]:
        monkeypatch.delenv(key)


# --- config ------------------------------------------------------------------------
def test_unset_means_all(tmp_path, clean_env):
    cfg = ServerConfig.from_args(["--project-dir", str(tmp_path)])
    assert cfg.allowed_detectors == ()
    assert cfg.summary()["allowed_detectors"] == "all"


def test_empty_value_means_all(tmp_path, clean_env, monkeypatch):
    monkeypatch.setenv("PYTRIBEAM_MCP_ALLOWED_DETECTORS", "  ")
    assert (
        ServerConfig.from_args(["--project-dir", str(tmp_path)]).allowed_detectors == ()
    )


def test_list_from_env_and_flag(tmp_path, clean_env, monkeypatch, detector_types):
    monkeypatch.setenv("PYTRIBEAM_MCP_ALLOWED_DETECTORS", "ETD, TLD")
    base = ["--project-dir", str(tmp_path)]
    assert ServerConfig.from_args(base).allowed_detectors == ("ETD", "TLD")
    # The flag replaces the environment variable, as for every setting.
    flagged = ServerConfig.from_args([*base, "--allowed-detector", "CBS"])
    assert flagged.allowed_detectors == ("CBS",)


def test_unknown_name_fails_at_startup(tmp_path, clean_env, detector_types, capsys):
    with pytest.raises(SystemExit):  # a clean CLI error, not a traceback
        ServerConfig.from_args(
            ["--project-dir", str(tmp_path), "--allowed-detector", "ETDD"]
        )
    err = capsys.readouterr().err
    assert "Unknown detector type(s) in the allowed detectors: ETDD" in err
    assert "CBS, ETD, ICE, TLD" in err  # the valid values


def test_unknown_name_in_direct_config(tmp_path, detector_types):
    with pytest.raises(ValueError, match="Unknown detector type"):
        ServerConfig(project_dir=tmp_path, allowed_detectors=("Nope",))


def test_names_need_pytribeam(tmp_path, monkeypatch):
    """Without pytribeam's types the list cannot be checked, and is refused."""
    import pytribeam

    monkeypatch.setitem(sys.modules, "pytribeam.types", None)  # import fails
    monkeypatch.delattr(pytribeam, "types", raising=False)
    with pytest.raises(ValueError, match="cannot be checked"):
        ServerConfig(project_dir=tmp_path, allowed_detectors=("ETD",))
