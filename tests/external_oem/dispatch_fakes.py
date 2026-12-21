"""Recording fake adapters, shared by the dispatcher and external_devices tests.

`adapters` replaces every backend's adapter with a `FakeAdapter`, so tests see
which backend handled each call, with which arguments and in what order,
without a microscope, LaserControl, or any vendor software. It also records the
metric log calls and, through the `chamber` fixture, the CCD view and the
collision check.
"""

# python standard libraries
from types import SimpleNamespace

# 3rd party libraries
import pytest

# Local
import pytribeam.external_devices as external_devices
import pytribeam.types as tbt
from pytribeam.external_oem import dispatch

OEM = tbt.ExternalDeviceOEM
BACKEND = tbt.ExternalBackend
STATE = tbt.RetractableDeviceState
EBSD = tbt.ExternalTechnique.EBSD
EDS = tbt.ExternalTechnique.EDS

MICROSCOPE = object()
STEP = SimpleNamespace(number=3, name="ebsd_map")


def edax_config() -> tbt.EDAXConfig:
    return tbt.EDAXConfig(
        save_directory="D:/EDAX Data/exp1",
        project_name="exp1",
        connection=tbt.MicroscopeConnection(host="edax-pc", port=8301),
    )


def oxford_config() -> tbt.OxfordConfig:
    return tbt.OxfordConfig(
        connection=tbt.MicroscopeConnection(host="aztec-pc", port=22201),
    )


def bruker_config() -> tbt.BrukerConfig:
    return tbt.BrukerConfig(dll_dir="C:/Program Files/Bruker/Esprit API")


def general_settings(ebsd_oem=OEM.NONE, eds_oem=OEM.NONE, **blocks):
    """Build minimal GeneralSettings for dispatcher tests."""
    return tbt.GeneralSettings(
        yml_version=1.2,
        slice_thickness_um=1.0,
        max_slice_number=1,
        pre_tilt_deg=0.0,
        sectioning_axis=tbt.SectioningAxis.Z,
        stage_tolerance=tbt.StageTolerance(translational_um=1.0, angular_deg=1.0),
        connection=tbt.MicroscopeConnection(host="localhost"),
        EBSD_OEM=ebsd_oem,
        EDS_OEM=eds_oem,
        exp_dir=".",
        h5_log_name="log",
        step_count=1,
        **blocks,
    )


def ebsd_settings(enable_eds=False) -> tbt.EBSDSettings:
    return tbt.EBSDSettings(image=None, enable_eds=enable_eds)


def eds_settings() -> tbt.EDSSettings:
    return tbt.EDSSettings(image=None)


def step(operation_settings, number=1):
    return tbt.Step(
        type=None,
        name=f"step_{number}",
        number=number,
        frequency=1,
        stage=None,
        operation_settings=operation_settings,
    )


class FakeAdapter:
    """Stand-in adapter that records every call into a shared list."""

    FUNCTIONS = (
        "test_connection",
        "preflight_ebsd",
        "preflight_eds",
        "get_ebsd_camera_state",
        "get_eds_detector_state",
        "insert_ebsd_camera",
        "insert_eds_detector",
        "retract_ebsd_camera",
        "retract_eds_detector",
        "set_ebsd_parameters",
        "set_eds_parameters",
        "map_ebsd",
        "map_eds",
    )

    def __init__(self, backend, calls):
        self.__name__ = f"fake.{backend.value}"
        self.backend = backend
        self.calls = calls
        self.returns = {name: True for name in self.FUNCTIONS}
        self.returns["get_ebsd_camera_state"] = STATE.RETRACTED
        self.returns["get_eds_detector_state"] = STATE.RETRACTED
        self.raises = {}
        self.metrics = {}  # name -> value, returned in each map's MapResult

    def __getattr__(self, name):
        if name not in self.FUNCTIONS:
            raise AttributeError(name)

        def record(*args):
            self.calls.append((self.backend, name, args))
            if name in self.raises:
                raise self.raises[name]
            result = self.returns[name]
            if name.startswith("map_") and result is True:
                # Default map result; set returns[name] to return something else.
                return tbt.MapResult(name=f"{name}_{args[2]}", metrics=self.metrics)
            return result

        return record


@pytest.fixture
def adapters(monkeypatch, chamber):
    """Replace every adapter with a FakeAdapter; record calls, metric logs, and
    External Map rows (``maps``).

    The chamber CCD and collision check are intercepted too (``chamber``).
    """
    calls = []
    logged = []
    fakes = {backend: FakeAdapter(backend, calls) for backend in BACKEND}
    monkeypatch.setattr(dispatch, "adapter", lambda backend: fakes[backend])
    monkeypatch.setattr(
        external_devices.log,
        "ebsd_camera_saturation",
        lambda **kwargs: logged.append((tbt.CAMERA_SATURATION, kwargs)),
    )
    monkeypatch.setattr(
        external_devices.log,
        "ebsd_average_ci",
        lambda **kwargs: logged.append((tbt.AVERAGE_CI, kwargs)),
    )
    maps = []
    monkeypatch.setattr(
        external_devices.log, "external_map", lambda **kwargs: maps.append(kwargs)
    )
    return SimpleNamespace(
        fakes=fakes, calls=calls, logged=logged, maps=maps, chamber=chamber
    )


def names(calls):
    """Return just (backend, function) from recorded calls."""
    return [(backend, name) for backend, name, _ in calls]


# Settings for each backend, both techniques on the same OEM.
EVERY_BACKEND = {
    BACKEND.TFS_LASER: lambda: general_settings(OEM.EDAX, OEM.EDAX),
    BACKEND.EDAX_IPAPI: lambda: general_settings(
        OEM.EDAX, OEM.EDAX, EDAX_settings=edax_config()
    ),
    BACKEND.OXFORD_AZTEC: lambda: general_settings(
        OEM.OXFORD, OEM.OXFORD, Oxford_settings=oxford_config()
    ),
    BACKEND.BRUKER_ESPRIT: lambda: general_settings(
        OEM.BRUKER, OEM.BRUKER, Bruker_settings=bruker_config()
    ),
}
