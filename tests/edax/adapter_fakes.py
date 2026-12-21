"""Shared fakes for the EDAX adapter tests (AutoScript-free)."""

# Default python modules
from types import SimpleNamespace

# Third-party modules
import pytest

# Local scripts
from pytribeam.external_oem.adapters import edax as edax_adapter
from pytribeam.external_oem.core import types as oem_types
from pytribeam.external_oem.edax import mapping
from pytribeam.external_oem.edax.types import (
    EdaxCameraStatus,
    EdaxDetectorSlideStatus,
    EdaxDetectorStatus,
    EdaxMappingStatus,
)
from tests.external_oem import records

OEM = records.OEM
STATE = records.STATE

SETTINGS = records.general_settings(
    OEM.EDAX,
    OEM.EDAX,
    EDAX_settings=oem_types.EDAXConfig(
        save_directory="D:/EDAX Data/exp1",
        project_name="exp1",
        connection=records.MicroscopeConnection(host="edax-pc", port=8301),
    ),
)


def ipapi_install(monkeypatch):
    """Fake IPAPI client and controllers; record commands and client lifetimes.

    Each move records the chamber CCD events at the time it ran. The default
    ``state.chamber`` records nothing; `test_edax_external_devices.py` swaps in
    the `chamber` fixture to check moves happen inside the CCD view.
    """
    state = SimpleNamespace(
        calls=[],
        camera=EdaxCameraStatus.SLIDE_OUT,
        map_status=EdaxMappingStatus.READY,
        eds_status=EdaxDetectorStatus.READY,
        eds_slide=EdaxDetectorSlideStatus.SLIDE_IN,
        open_clients=0,
        chamber=SimpleNamespace(events=[], checked=[]),
    )

    class FakeClient:
        def __init__(self, settings, quiet=False):
            state.calls.append(("connect", settings.host, settings.port))

        def __enter__(self):
            state.open_clients += 1
            return self

        def __exit__(self, *exc):
            state.open_clients -= 1
            return False

    class FakeEbsd:
        def __init__(self, client):
            pass

        def camera_status(self):
            return state.camera

        def map_status(self):
            return state.map_status

        def insert_camera(self):
            state.calls.append(("insert_camera", list(state.chamber.events)))
            state.camera = EdaxCameraStatus.SLIDE_IN

        def retract_camera(self):
            state.calls.append(("retract_camera", list(state.chamber.events)))
            state.camera = EdaxCameraStatus.SLIDE_OUT

        def apply_map_parameters(self, params):
            state.calls.append(("apply_map_parameters", params))

    class FakeEds:
        def __init__(self, client):
            pass

        def detector_status(self):
            return state.eds_status

        def apply_map_parameters(self, params):
            state.calls.append(("apply_eds_parameters", params))

        def slide_status(self):
            return state.eds_slide

        def retract_detector(self):
            state.calls.append(("retract_detector", list(state.chamber.events)))
            state.eds_slide = EdaxDetectorSlideStatus.SLIDE_OUT

    monkeypatch.setattr(edax_adapter, "EdaxClient", FakeClient)
    monkeypatch.setattr(edax_adapter, "EdaxEbsdController", FakeEbsd)
    monkeypatch.setattr(edax_adapter, "EdaxEdsController", FakeEds)

    workflow = edax_adapter.edax_workflow

    def record(name, result=True):
        def call(*args, **kwargs):
            state.calls.append((name, args))
            if isinstance(result, BaseException):
                raise result
            return result

        monkeypatch.setattr(workflow, name, call)

    for name in (
        "check_connection",
        "preflight",
        "preflight_eds",
        "insert_eds_detector",
        "retract_eds_detector",
    ):
        record(name)
    record("map_ebsd", edax_map_result())
    record("map_eds", edax_map_result(metrics={}))
    record("eds_detector_state", STATE.RETRACTED)
    state.record = record
    return state


@pytest.fixture
def ipapi(monkeypatch):
    """The fakes of `ipapi_install`, for one test."""
    return ipapi_install(monkeypatch)


def edax_map_result(tag="slice_0004", metrics=None) -> mapping.EdaxMapResult:
    """What edax.workflow returns for a completed map."""
    return mapping.EdaxMapResult(
        tag=tag,
        status=EdaxMappingStatus.MAPPING_COMPLETE,
        predicted_duration_s=60.0,
        duration_s=62.5,
        metrics={mapping.AVERAGE_CI: 0.42} if metrics is None else metrics,
    )


def commands(state):
    return [call[0] for call in state.calls]
