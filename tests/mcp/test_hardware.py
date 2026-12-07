"""Hardware query tools, driven through an in-process MCP client with a fake
microscope. No AutoScript, no hardware.

The pytribeam calls (``hardware._detector_types`` and so on) are replaced by
fakes that change the fake microscope the way the real functions do, so the
tests can check what the tools put back afterwards.
"""

## python standard libraries
import json
import types

# 3rd party libraries
import pytest

mcp = pytest.importorskip("mcp")  # the mcp extra needs Python >= 3.10
from mcp import Client  # noqa: E402

# local libraries
from pytribeam.mcp import connection  # noqa: E402
from pytribeam.mcp.capabilities import hardware  # noqa: E402
from pytribeam.mcp.config import ServerConfig  # noqa: E402
from pytribeam.mcp.server import build_server  # noqa: E402

pytestmark = [pytest.mark.detached, pytest.mark.anyio]

DEVICES = {"electron": "ELECTRON_BEAM", "ion": "ION_BEAM"}
DETECTORS = {"ELECTRON_BEAM": ["ETD", "TLD", "CBS"], "ION_BEAM": ["ETD", "ICE"]}
MODES = {"ETD": ["SecondaryElectrons", "BackscatterElectrons"], "TLD": ["None"]}


class FakeImaging:
    def __init__(self):
        self.view, self.device = 1, "ELECTRON_BEAM"
        self.fail_set_view = False

    def get_active_view(self):
        return self.view

    def set_active_view(self, view):
        if self.fail_set_view:
            raise RuntimeError("view locked")
        self.view = view

    def get_active_device(self):
        return self.device

    def set_active_device(self, device):
        self.device = device


class FakeSetting:
    """``detector.type`` or ``detector.mode``, held per device like xT does."""

    def __init__(self, scope, name):
        self._scope, self._name = scope, name

    @property
    def value(self):
        return self._scope.detectors[self._scope.imaging.device][self._name]

    @value.setter
    def value(self, value):
        self._scope.detectors[self._scope.imaging.device][self._name] = value


class FakeMicroscope:
    def __init__(self):
        self.imaging = FakeImaging()
        self.detectors = {
            "ELECTRON_BEAM": {"type": "TLD", "mode": "None"},
            "ION_BEAM": {"type": "ICE", "mode": "SecondaryIons"},
        }
        self.detector = types.SimpleNamespace(
            type=FakeSetting(self, "type"), mode=FakeSetting(self, "mode")
        )

    def snapshot(self):
        return (
            self.imaging.view,
            self.imaging.device,
            json.dumps(self.detectors, sort_keys=True),
        )


class ApplicationServerException(Exception):
    """Same name as the AutoScript exception, which is what the tools match."""


@pytest.fixture
def anyio_backend():
    return "asyncio"


class RestoreError(RuntimeError):
    """Same name as pytribeam's image.RestoreError, which the tools match."""


@pytest.fixture
def scope(monkeypatch):
    """A fake microscope behind the shared connection.

    The probe fakes behave like pytribeam's: they switch the device and
    detector, then put them back afterwards even if probing fails, and raise
    ``RestoreError`` if they cannot (set ``scope.fail_restore``).

    ``scope.calls`` counts calls to each probe; set ``scope.fail`` to an
    exception to make the next probe raise partway through.
    """
    microscope = FakeMicroscope()
    microscope.calls = {}
    microscope.fail = None
    microscope.fail_restore = False

    import contextlib

    @contextlib.contextmanager
    def restored(device):
        """As image.detector_settings_restored."""
        original = microscope.imaging.get_active_device()
        microscope.imaging.set_active_device(device)
        saved = dict(microscope.detectors[device])
        raised = True
        try:
            yield saved["type"]
            raised = False
        finally:
            if microscope.fail_restore:
                if not raised:
                    raise RestoreError("Could not restore the device (device busy).")
            else:
                microscope.detectors[device].update(saved)
                microscope.imaging.set_active_device(original)

    def probing(name, device):
        """Count a call, switch and disturb as pytribeam does, restoring after."""
        microscope.calls[name] = microscope.calls.get(name, 0) + 1
        return restored(device)

    def disturb():
        microscope.detector.type.value = "ETD"
        microscope.detector.mode.value = "BackscatterElectrons"
        if microscope.fail:
            raise microscope.fail

    def detector_types(scope_, beam):
        with probing("types", DEVICES[beam]):
            disturb()
            return list(DETECTORS[DEVICES[beam]])

    def detector_modes(scope_, beam, detector):
        if detector not in {"ETD", "TLD", "CBS", "ICE", "EBSD"}:
            raise ValueError(f"'{detector}' is not a valid DetectorType")
        with probing("modes", DEVICES[beam]):
            disturb()
            if detector not in DETECTORS[DEVICES[beam]]:
                return None
            return MODES.get(detector, [])

    def current_detector(scope_, beam):
        with restored(DEVICES[beam]) as current:
            return current

    def insertable(scope_):
        with probing("insertable", "ELECTRON_BEAM"):
            disturb()
            return [("CBS", "Retracted")]

    monkeypatch.setattr(connection, "_connect", lambda config: microscope)
    monkeypatch.setattr(hardware, "_device", DEVICES.__getitem__)
    monkeypatch.setattr(hardware, "_detector_types", detector_types)
    monkeypatch.setattr(hardware, "_detector_modes", detector_modes)
    monkeypatch.setattr(hardware, "_current_detector", current_detector)
    monkeypatch.setattr(hardware, "_insertable_detectors", insertable)
    return microscope


@pytest.fixture
def server(tmp_path):
    from pytribeam.mcp.capabilities import diagnostics

    config = ServerConfig(max_tier=5, project_dir=tmp_path)  # ion probes need 5
    return build_server(config, modules=(diagnostics, hardware))


async def _call(client, tool, args=None):
    result = await client.call_tool(tool, args or {})
    assert not result.is_error, result.content[0].text
    return json.loads(result.content[0].text)


async def _refused(client, tool, args=None):
    result = await client.call_tool(tool, args or {})
    assert result.is_error
    return result.content[0].text


async def test_annotations_are_honest(server):
    """Probes change the UI and stage tools the coordinate system, so they are
    not read-only; nothing here moves hardware, so nothing is destructive."""
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    changes_ui = {
        "get_available_detector_types",
        "get_available_detector_modes",
        "get_available_insertable_detectors",
        "get_stage_position",
        "get_stage_limits",
    }
    assert changes_ui | {"get_imaging_limits"} <= set(tools)
    assert not any(tools[name].annotations.read_only_hint for name in changes_ui)
    assert tools["get_imaging_limits"].annotations.read_only_hint is True
    assert not any(tools[name].annotations.destructive_hint for name in changes_ui)


@pytest.mark.parametrize(
    "tool, args",
    [
        ("get_available_detector_types", {"beam": "ion"}),
        ("get_available_detector_modes", {"beam": "ion", "detector": "ICE"}),
    ],
)
async def test_ion_probes_need_tier_5(tmp_path, scope, monkeypatch, tool, args):
    monkeypatch.setattr(
        hardware, "_imaging_limits", lambda m, beam: {"hfw_mm": {"min": 0, "max": 1}}
    )
    config = ServerConfig(max_tier=4, project_dir=tmp_path)
    before = scope.snapshot()
    async with Client(build_server(config, modules=(hardware,))) as client:
        message = await _refused(client, tool, args)
        limits = await _call(client, "get_imaging_limits", {"beam": "ion"})
    assert "needs tier 5" in message
    assert scope.calls == {} and scope.snapshot() == before  # nothing touched
    assert limits["beam"] == "ion"  # reading ion limits is not gated


async def test_hardware_tools_need_tier_1(tmp_path):
    config = ServerConfig(max_tier=0, project_dir=tmp_path)
    async with Client(build_server(config, modules=(hardware,))) as client:
        assert (await client.list_tools()).tools == []


async def test_beam_must_be_electron_or_ion(server, scope):
    async with Client(server) as client:
        await _refused(client, "get_available_detector_types", {"beam": "laser"})
    assert scope.calls == {}


# --- get_available_detector_types ---------------------------------------
@pytest.mark.parametrize("beam", ["electron", "ion"])
async def test_detector_types_restores_and_caches(server, scope, beam):
    before = scope.snapshot()
    async with Client(server) as client:
        first = await _call(client, "get_available_detector_types", {"beam": beam})
        second = await _call(client, "get_available_detector_types", {"beam": beam})

    assert first["beam"] == beam
    assert first["detector_types"] == DETECTORS[DEVICES[beam]]
    assert (first["cached"], second["cached"]) == (False, True)
    assert second["detector_types"] == first["detector_types"]
    assert scope.calls == {"types": 1}
    assert scope.snapshot() == before  # both devices' detectors put back


async def test_detector_types_cached_per_beam_until_reconnect(server, scope):
    async with Client(server) as client:
        await _call(client, "get_available_detector_types", {"beam": "electron"})
        await _call(client, "get_available_detector_types", {"beam": "ion"})
        await _call(client, "get_available_detector_types", {"beam": "electron"})
        await _call(client, "reconnect")
        again = await _call(client, "get_available_detector_types")
    assert again["cached"] is False
    assert scope.calls == {"types": 3}


async def test_detector_types_restores_on_failure(server, scope):
    scope.fail = RuntimeError("detector server crashed")
    scope.imaging.view = 3
    before = scope.snapshot()
    async with Client(server) as client:
        message = await _refused(
            client, "get_available_detector_types", {"beam": "ion"}
        )
        # An unexpected error reaches the agent by type and message (M2).
        assert "failed unexpectedly: RuntimeError: detector server crashed" in message
        scope.fail = None
        retry = await _call(client, "get_available_detector_types", {"beam": "ion"})
    assert scope.snapshot() == before
    assert retry["cached"] is False  # a failure is not cached


async def test_value_errors_reach_the_agent(server, scope):
    scope.fail = ValueError("Could not correctly set detector type")
    before = scope.snapshot()
    async with Client(server) as client:
        message = await _refused(client, "get_available_detector_types")
    assert "Could not correctly set detector type" in message
    assert scope.snapshot() == before


async def test_restore_failure_is_refused_and_not_cached(server, scope):
    """pytribeam raises RestoreError if it cannot put the UI back; the call
    fails, and nothing is cached as if it had worked."""
    scope.fail_restore = True
    async with Client(server) as client:
        message = await _refused(
            client, "get_available_detector_types", {"beam": "ion"}
        )
    assert "could not restore it" in message and "clear_fault" in message
    assert scope.calls == {"types": 1}


# --- get_available_detector_modes ---------------------------------------
async def test_detector_modes(server, scope):
    before = scope.snapshot()
    async with Client(server) as client:
        first = await _call(client, "get_available_detector_modes", {"detector": "ETD"})
        second = await _call(
            client, "get_available_detector_modes", {"detector": "ETD"}
        )
    assert first == {
        "beam": "electron",
        "detector": "ETD",
        "modes": MODES["ETD"],
        "cached": False,
        "warnings": [],
        "detector_allowed": True,  # no allow-list set: every detector
    }
    assert second["cached"] is True
    assert scope.calls == {"modes": 1}
    assert scope.snapshot() == before


async def test_detector_modes_defaults_to_the_beams_current_detector(server, scope):
    async with Client(server) as client:
        electron = await _call(client, "get_available_detector_modes")
        ion = await _call(client, "get_available_detector_modes", {"beam": "ion"})
    assert electron["detector"] == "TLD"
    assert ion["detector"] == "ICE"  # read from the ion device, not the active one


async def test_detector_modes_wrong_beam_lists_valid_types(server, scope):
    before = scope.snapshot()
    async with Client(server) as client:
        message = await _refused(
            client, "get_available_detector_modes", {"beam": "ion", "detector": "TLD"}
        )
    assert "'TLD' does not work with the ion beam" in message
    assert "ETD, ICE" in message
    assert scope.snapshot() == before


async def test_detector_modes_unknown_type_is_refused(server, scope):
    async with Client(server) as client:
        message = await _refused(
            client, "get_available_detector_modes", {"detector": "NotADetector"}
        )
    assert "'NotADetector' is not a detector type" in message
    assert "ETD, TLD, CBS" in message
    assert "modes" not in scope.calls


# --- get_available_insertable_detectors ---------------------------------
async def test_insertable_detectors_from_the_ion_view(server, scope):
    scope.imaging.view, scope.imaging.device = 2, "ION_BEAM"
    before = scope.snapshot()
    async with Client(server) as client:
        first = await _call(client, "get_available_insertable_detectors")
        second = await _call(client, "get_available_insertable_detectors")
    assert first["detectors"] == [
        {"detector": "CBS", "state": "Retracted", "allowed": True}
    ]
    assert (first["cached"], second["cached"]) == (False, True)
    assert scope.calls == {"insertable": 1}
    assert scope.snapshot() == before


async def test_insertable_detectors_restores_on_failure(server, scope):
    scope.fail = RuntimeError("insert server timeout")
    scope.imaging.device = "ION_BEAM"
    before = scope.snapshot()
    async with Client(server) as client:
        await _refused(client, "get_available_insertable_detectors")
    assert scope.snapshot() == before


# --- limits and stage ---------------------------------------------------
async def test_imaging_limits(server, scope, monkeypatch):
    seen = []

    def limits(microscope, beam):
        seen.append(beam)
        return {"hfw_mm": {"min": 0.0001, "max": 2.5}}

    monkeypatch.setattr(hardware, "_imaging_limits", limits)
    async with Client(server) as client:
        ion = await _call(client, "get_imaging_limits", {"beam": "ion"})
        await _call(client, "get_imaging_limits", {"beam": "ion"})
    assert ion == {"beam": "ion", "hfw_mm": {"min": 0.0001, "max": 2.5}}
    assert seen == ["ion", "ion"]  # not cached: limits depend on current settings


async def test_stage_position_and_limits(server, scope, monkeypatch):
    position = {
        "x_mm": 1.0,
        "y_mm": -2.0,
        "z_mm": 4.0,
        "r_deg": 0.0,
        "t_deg": 0.0,
        "coordinate_system": "Raw",
    }
    limits = {"x_mm": {"min": -55.0, "max": 55.0}}
    monkeypatch.setattr(hardware, "_stage_position", lambda m: position)
    monkeypatch.setattr(hardware, "_stage_limits", lambda m: limits)
    async with Client(server) as client:
        assert await _call(client, "get_stage_position") == position
        assert await _call(client, "get_stage_limits") == limits


@pytest.mark.parametrize("tool", ["get_stage_position", "get_stage_limits"])
async def test_inactive_bulk_stage_is_reported(server, scope, monkeypatch, tool):
    def refuse(microscope):
        raise ApplicationServerException("Bulk stage is not an active stage.")

    monkeypatch.setattr(hardware, "_stage_position", refuse)
    monkeypatch.setattr(hardware, "_stage_limits", refuse)
    async with Client(server) as client:
        message = await _refused(client, tool)
    assert "Bulk stage is not an active stage" in message


def test_round_strips_conversion_noise():
    assert hardware._round(0.8999999999999999) == 0.9
    assert hardware._limit(
        types.SimpleNamespace(min=1e-3 * 3, max=30.000000000000004)
    ) == {
        "min": 0.003,
        "max": 30.0,
    }


# --- fail closed (security review P2) ----------------------------------------
async def test_failed_restore_sets_the_fault_and_blocks(tmp_path, scope, monkeypatch):
    from pytribeam.mcp.capabilities import diagnostics, records, views

    monkeypatch.setattr(hardware, "_imaging_limits", lambda m, beam: {})
    config = ServerConfig(max_tier=5, project_dir=tmp_path)
    server = build_server(config, modules=(diagnostics, records, hardware, views))
    scope.fail_restore = True
    async with Client(server) as client:
        failed = await _refused(client, "get_available_detector_types", {"beam": "ion"})
        scope.fail_restore = False
        blocked = await _refused(client, "get_available_detector_types")
        blocked_read = await _refused(client, "get_imaging_limits")
        info = await _call(client, "get_server_info")  # tier 0 still works
        listing = await _call(client, "list_images")
        cleared = await _call(client, "clear_fault")
        again = await _call(client, "get_available_detector_types", {"beam": "ion"})

    assert "could not restore it" in failed
    assert "after probing detectors" in blocked and "device busy" in blocked
    assert "clear_fault" in blocked and "Tier 0 tools still work" in blocked
    assert "after probing detectors" in blocked_read  # even read-only tier 1 tools
    assert info["pytribeam_version"] and listing["total"] == 0
    assert cleared["cleared"] is True and "device busy" in cleared["fault"]
    assert again["cached"] is False  # the failed probe was not cached


async def test_reconnect_does_not_clear_the_fault(tmp_path, scope):
    from pytribeam.mcp.capabilities import diagnostics, views

    config = ServerConfig(max_tier=5, project_dir=tmp_path)
    server = build_server(config, modules=(diagnostics, hardware, views))
    scope.fail_restore = True
    async with Client(server) as client:
        await _refused(client, "get_available_detector_types", {"beam": "ion"})
        scope.fail_restore = False
        await client.call_tool("reconnect", {})
        message = await _refused(client, "get_available_detector_types")
    assert "after probing detectors" in message


async def test_clear_fault_is_audited(tmp_path, scope, caplog):
    from pytribeam.mcp.capabilities import views

    caplog.set_level("INFO", logger="pytribeam.mcp.audit")
    config = ServerConfig(max_tier=1, project_dir=tmp_path)
    server = build_server(config, modules=(hardware, views))
    scope.fail_restore = True
    async with Client(server) as client:
        await _refused(client, "get_available_detector_types")
        await _call(client, "clear_fault")
        nothing = await _call(client, "clear_fault")
    audit = [
        json.loads(r.getMessage())
        for r in caplog.records
        if r.name == "pytribeam.mcp.audit"
    ]
    cleared = [r for r in audit if r["tool"] == "clear_fault" and r["event"] == "ended"]
    assert len(cleared) == 2 and all(r["ok"] for r in cleared)
    assert "after probing detectors" in cleared[0]["cleared_fault"]  # which fault
    assert cleared[1]["cleared_fault"] is None
    assert nothing == {"cleared": False, "fault": None}


# --- the pytribeam wrapper, against a stand-in module -------------------------
def test_current_detector_uses_pytribeams_restoring_context(monkeypatch):
    """_current_detector reads the beam's detector inside pytribeam's
    detector_settings_restored, so selecting the device is undone."""
    import contextlib
    import sys
    import types

    import pytribeam

    entered = []

    @contextlib.contextmanager
    def detector_settings_restored(microscope, device):
        entered.append(device)
        yield types.SimpleNamespace(value="TLD")

    image = types.ModuleType("pytribeam.image")
    image.detector_settings_restored = detector_settings_restored
    monkeypatch.setitem(sys.modules, "pytribeam.image", image)
    monkeypatch.setattr(pytribeam, "image", image, raising=False)
    monkeypatch.setattr(hardware, "_device", lambda beam: f"device-{beam}")

    assert hardware._current_detector(None, "ion") == "TLD"
    assert entered == ["device-ion"]


def test_stage_position_is_labelled_raw_mm_deg(monkeypatch):
    """Every RAW position the tools report says its units (M6)."""
    import sys
    import types
    from enum import Enum

    import pytribeam

    class CS(Enum):
        RAW = "Raw"

    position = types.SimpleNamespace(
        x_mm=1.0, y_mm=2.0, z_mm=3.0, r_deg=4.0, t_deg=5.0, coordinate_system=CS.RAW
    )
    factory = types.ModuleType("pytribeam.factory")
    factory.active_stage_position_settings = lambda microscope: position
    monkeypatch.setitem(sys.modules, "pytribeam.factory", factory)
    monkeypatch.setattr(pytribeam, "factory", factory, raising=False)

    reported = hardware._stage_position(None)
    assert reported["coordinate_system"] == "Raw" and reported["units"] == "mm, deg"
    assert reported["z_mm"] == 3.0


# --- operator allow-list of detectors (M10) ------------------------------------------
@pytest.fixture
def known_detectors(monkeypatch):
    import sys
    import types
    from enum import Enum

    import pytribeam

    tbt = types.ModuleType("pytribeam.types")
    tbt.DetectorType = Enum(
        "DetectorType", {d: d for d in ("ETD", "TLD", "CBS", "ICE")}
    )
    monkeypatch.setitem(sys.modules, "pytribeam.types", tbt)
    monkeypatch.setattr(pytribeam, "types", tbt, raising=False)


async def test_probes_list_every_detector_and_mark_allowed(
    tmp_path, scope, known_detectors
):
    from pytribeam.mcp.capabilities import diagnostics

    config = ServerConfig(max_tier=5, project_dir=tmp_path, allowed_detectors=("ETD",))
    server = build_server(config, modules=(diagnostics, hardware))
    async with Client(server) as client:
        detector_types = await _call(client, "get_available_detector_types")
        cached = await _call(client, "get_available_detector_types")
        modes = await _call(client, "get_available_detector_modes", {"detector": "TLD"})
        insertable = await _call(client, "get_available_insertable_detectors")
        info = await _call(client, "get_server_info")

    assert detector_types["detector_types"] == ["ETD", "TLD", "CBS"]  # nothing hidden
    assert detector_types["allowed"] == {"ETD": True, "TLD": False, "CBS": False}
    assert cached["cached"] is True and cached["allowed"] == detector_types["allowed"]
    assert modes["detector_allowed"] is False and modes["modes"]  # listed, not allowed
    assert insertable["detectors"] == [
        {"detector": "CBS", "state": "Retracted", "allowed": False}
    ]
    assert info["allowed_detectors"] == ["ETD"]


# --- list_detectors (M7) ------------------------------------------------------------
@pytest.fixture
def descriptions(monkeypatch):
    """Stand-in for pytribeam's Constants.detector_descriptions."""
    table = {"ETD": "Everhart-Thornley: topography.", "TLD": "In-lens: fine detail."}
    monkeypatch.setattr(
        hardware,
        "_describe_detector",
        lambda d: table.get(d, "No description: unknown."),
    )
    return table


async def test_list_detectors_combines_the_probes(server, scope, descriptions):
    async with Client(server) as client:
        first = await _call(client, "list_detectors")
        calls_after_first = dict(scope.calls)
        second = await _call(client, "list_detectors")
    by_type = {d["type"]: d for d in first["detectors"]}
    assert list(by_type) == ["ETD", "TLD", "CBS"]
    assert by_type["ETD"] == {
        "type": "ETD",
        "modes": MODES["ETD"],
        "insertable": False,
        "state": "Stationary",
        "description": "Everhart-Thornley: topography.",
        "allowed": True,
    }
    assert (
        by_type["CBS"]["insertable"] is True and by_type["CBS"]["state"] == "Retracted"
    )
    assert by_type["CBS"]["description"].startswith("No description")
    # The second call is served from the shared cache: nothing is probed again.
    assert dict(scope.calls) == calls_after_first
    assert second["detectors"] == first["detectors"]


async def test_list_detectors_marks_disallowed(
    tmp_path, scope, descriptions, known_detectors
):
    config = ServerConfig(max_tier=5, project_dir=tmp_path, allowed_detectors=("ETD",))
    async with Client(build_server(config, modules=(hardware,))) as client:
        listing = await _call(client, "list_detectors")
    assert {d["type"]: d["allowed"] for d in listing["detectors"]} == {
        "ETD": True,
        "TLD": False,
        "CBS": False,
    }


async def test_list_detectors_on_the_ion_beam(server, scope, descriptions):
    async with Client(server) as client:
        listing = await _call(client, "list_detectors", {"beam": "ion"})
    assert [d["type"] for d in listing["detectors"]] == ["ETD", "ICE"]
    assert not any(d["insertable"] for d in listing["detectors"])  # electron only
    assert "insertable" not in scope.calls


async def test_list_detectors_ion_needs_tier_5(tmp_path, scope):
    config = ServerConfig(max_tier=4, project_dir=tmp_path)
    async with Client(build_server(config, modules=(hardware,))) as client:
        message = await _refused(client, "list_detectors", {"beam": "ion"})
    assert "needs tier 5" in message and scope.calls == {}


def test_describe_detector_uses_pytribeam(monkeypatch):
    import sys
    import types
    from enum import Enum

    import pytribeam

    DetectorType = Enum("DetectorType", {"ETD": "ETD"})
    tbt = types.ModuleType("pytribeam.types")
    tbt.DetectorType = DetectorType
    constants = types.ModuleType("pytribeam.constants")
    constants.Constants = types.SimpleNamespace(
        detector_descriptions={DetectorType.ETD: "Everhart-Thornley."}
    )
    for name, module in (("types", tbt), ("constants", constants)):
        monkeypatch.setitem(sys.modules, f"pytribeam.{name}", module)
        monkeypatch.setattr(pytribeam, name, module, raising=False)
    assert hardware._describe_detector("ETD") == "Everhart-Thornley."
    assert hardware._describe_detector("FutureDetector").startswith("No description")
