"""The startup self-check (M2). No AutoScript, no hardware."""

## python standard libraries
import json

# 3rd party libraries
import pytest

pytest.importorskip("mcp")  # the mcp extra needs Python >= 3.10
from mcp import Client  # noqa: E402

# local libraries
from pytribeam.mcp import self_check  # noqa: E402
from pytribeam.mcp.capabilities import diagnostics  # noqa: E402
from pytribeam.mcp.config import ServerConfig  # noqa: E402
from pytribeam.mcp.connection import MicroscopeConnection  # noqa: E402
from pytribeam.mcp.server import build_server  # noqa: E402

pytestmark = pytest.mark.detached


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    """Each test starts with no result and its own copy of the steps."""
    monkeypatch.setattr(self_check, "RESULT", {})
    monkeypatch.setattr(self_check, "STEPS", dict(self_check.STEPS))


@pytest.fixture
def anyio_backend():
    return "asyncio"


def _config(tmp_path, host="scope-pc"):
    return ServerConfig(project_dir=tmp_path, microscope_host=host)


def test_all_checks_pass(tmp_path, monkeypatch):
    self_check.STEPS["import"] = lambda: "imports"
    self_check.STEPS["microscope"] = lambda connection: "connected; vacuum Pumped"
    config = _config(tmp_path)
    result = self_check.run(config, MicroscopeConnection(config))
    assert result["ok"] is True
    assert [c["check"] for c in result["checks"]] == ["import", "microscope"]


def test_failed_import_is_reported_and_stops_there(tmp_path):
    def no_autoscript():
        raise ModuleNotFoundError("No module named 'autoscript_sdb_microscope_client'")

    called = []
    self_check.STEPS["import"] = no_autoscript
    self_check.STEPS["microscope"] = lambda connection: called.append(1)
    config = _config(tmp_path)
    result = self_check.run(config, MicroscopeConnection(config))
    assert result["ok"] is False
    assert result["checks"][0]["detail"].startswith(
        "ModuleNotFoundError: No module named"
    )
    assert called == []  # no point connecting without pytribeam


def test_unreachable_microscope_is_reported(tmp_path):
    def refuse(connection):
        raise ConnectionError("no route to host")

    self_check.STEPS["import"] = lambda: "imports"
    self_check.STEPS["microscope"] = refuse
    config = _config(tmp_path)
    result = self_check.run(config, MicroscopeConnection(config))
    assert result["ok"] is False
    assert result["checks"][1] == {
        "check": "microscope",
        "ok": False,
        "detail": "ConnectionError: no route to host",
    }


def test_no_host_skips_the_connection(tmp_path):
    called = []
    self_check.STEPS["import"] = lambda: "imports"
    self_check.STEPS["microscope"] = lambda connection: called.append(1)
    config = _config(tmp_path, host=None)
    result = self_check.run(config, MicroscopeConnection(config))
    assert result["ok"] is True and called == []
    assert (
        result["checks"][-1]["ok"] is None
        and "skipped" in result["checks"][-1]["detail"]
    )


def test_report_before_running(tmp_path):
    assert self_check.report()["ok"] is None


@pytest.mark.anyio
async def test_ping_and_server_info_report_it(tmp_path):
    def no_autoscript():
        raise ModuleNotFoundError("No module named 'autoscript_sdb_microscope_client'")

    self_check.STEPS["import"] = no_autoscript
    config = _config(tmp_path)
    server = build_server(config, modules=(diagnostics,))
    self_check.run(config, server.pytribeam_connection)
    async with Client(server) as client:
        ping = json.loads((await client.call_tool("ping", {})).content[0].text)
        info = json.loads(
            (await client.call_tool("get_server_info", {})).content[0].text
        )
    assert ping["echo"] == "hello"  # ping still works
    for result in (ping, info):
        assert result["self_check"]["ok"] is False
        assert (
            "autoscript_sdb_microscope_client"
            in result["self_check"]["checks"][0]["detail"]
        )
