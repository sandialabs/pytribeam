"""Insertable (retractable) detectors on a real microscope, through
``build_server``. The simulator has none, so these need hardware.

Runs only on machines listed in ``Constants.microscope_machines``.

These move hardware. Each test leaves every insertable detector retracted at
the end, and the one that inserts a detector retracts it again. Before running:
the stage must be clear of the detectors' paths, and an operator should be at
the microscope. Tests that would insert are skipped unless
``PYTRIBEAM_MCP_TEST_INSERT=1`` is set, so collecting this file never moves
anything by accident.
"""

## python standard libraries
import json
import os

# 3rd party libraries
import pytest

pytest.importorskip("mcp")  # the mcp extra needs Python >= 3.10
from mcp import Client  # noqa: E402

# local libraries
from pytribeam.mcp.config import ServerConfig  # noqa: E402
from pytribeam.mcp.server import build_server  # noqa: E402

pytestmark = [pytest.mark.hardware, pytest.mark.anyio]

MAY_INSERT = os.environ.get("PYTRIBEAM_MCP_TEST_INSERT") == "1"


@pytest.fixture
def anyio_backend():
    return "asyncio"


def _server(tmp_path, max_tier, **config):
    cfg = ServerConfig(
        max_tier=max_tier, microscope_host="localhost", project_dir=tmp_path, **config
    )
    return build_server(cfg)


async def _call(client, tool, args=None):
    result = await client.call_tool(tool, args or {})
    assert not result.is_error, result.content[0].text
    return json.loads(result.content[0].text)


async def _first_insertable(client):
    """An insertable detector and one of its modes, or None (skip outside
    the Client block: pytest.skip inside it is reported as a failure)."""
    listing = await _call(client, "list_detectors")
    for entry in listing["detectors"]:
        if entry["insertable"] and entry["modes"]:
            return entry
    return None


def _retract_all():
    """Leave the tool as the tests found it: every insertable detector out."""
    from pytribeam import insertable_devices as devices
    from pytribeam import types as tbt

    microscope = tbt.Microscope()
    microscope.connect("localhost")
    try:
        devices.retract_all_devices(microscope, enable_EBSD=False, enable_EDS=False)
    finally:
        microscope.disconnect()


async def test_insertable_detectors_are_listed(tmp_path):
    """On hardware the probe finds the retractable detectors and their states."""
    async with Client(_server(tmp_path, max_tier=1)) as client:
        result = await _call(client, "get_available_insertable_detectors")
        listing = await _call(client, "list_detectors")
    assert result["detectors"], "this tool reports no insertable detectors"
    for entry in result["detectors"]:
        assert set(entry) == {"detector", "state", "allowed"}
        assert entry["state"] != "Stationary"
    flagged = {d["type"] for d in listing["detectors"] if d["insertable"]}
    assert flagged == {d["detector"] for d in result["detectors"]}


async def test_retractable_detector_refused_below_tier_4(tmp_path):
    """At tier 3 a retractable detector is refused before anything moves."""
    async with Client(_server(tmp_path, max_tier=3)) as client:
        entry = await _first_insertable(client)
        result = None
        if entry is not None:
            before = await _call(client, "get_available_insertable_detectors")
            result = await client.call_tool(
                "prepare_imaging",
                {
                    "beam": "electron",
                    "detector": entry["type"],
                    "detector_mode": entry["modes"][0],
                },
            )
            await _call(client, "reconnect")  # drop the cached probe
            after = await _call(client, "get_available_insertable_detectors")
    if entry is None:
        pytest.skip("no insertable detector with modes on this tool")
    assert result.is_error and "needs tier 4" in result.content[0].text
    assert before["detectors"] == after["detectors"]  # nothing was inserted


async def test_retractable_detector_not_on_the_list_is_refused(tmp_path):
    """At tier 4, a retractable detector that is not on the allow-list is refused."""
    async with Client(
        _server(tmp_path, max_tier=4, allowed_detectors=("ETD",))
    ) as client:
        entry = await _first_insertable(client)
        result = None
        if entry is not None:
            result = await client.call_tool(
                "prepare_imaging",
                {
                    "beam": "electron",
                    "detector": entry["type"],
                    "detector_mode": entry["modes"][0],
                },
            )
    if entry is None:
        pytest.skip("no insertable detector with modes on this tool")
    assert (
        result.is_error
        and "not in this session's allowed detectors" in result.content[0].text
    )


@pytest.mark.skipif(
    not MAY_INSERT, reason="inserts a detector: set PYTRIBEAM_MCP_TEST_INSERT=1"
)
async def test_tier_4_inserts_then_a_move_retracts(tmp_path):
    """Tier 4 inserts a retractable detector to image with it; a stage move
    then retracts it first. Leaves every detector retracted."""

    def states(result):
        return {d["detector"]: d["state"] for d in result["detectors"]}

    entry = None
    try:
        async with Client(_server(tmp_path, max_tier=4)) as client:
            entry = await _first_insertable(client)
            if entry is not None:
                mode = entry["modes"][0]
                await _call(
                    client,
                    "prepare_imaging",
                    {
                        "beam": "electron",
                        "detector": entry["type"],
                        "detector_mode": mode,
                    },
                )
                await _call(client, "reconnect")  # drop the cached probe
                inserted = states(
                    await _call(client, "get_available_insertable_detectors")
                )
                position = await _call(client, "get_stage_position")
                await _call(client, "move_to_position", {"x_mm": position["x_mm"]})
                await _call(client, "reconnect")
                after_move = states(
                    await _call(client, "get_available_insertable_detectors")
                )
    finally:
        if entry is not None:
            _retract_all()
    if entry is None:
        pytest.skip("no insertable detector with modes on this tool")
    assert inserted[entry["type"]] == "Inserted"
    assert after_move[entry["type"]] == "Retracted"  # a move retracts first
