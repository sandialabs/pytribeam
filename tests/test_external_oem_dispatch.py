"""Routing tests for the external OEM dispatcher.

Every backend is replaced by a recording fake adapter
(`tests.external_oem.dispatch_fakes`), so these tests check which backend
handles each call, with which arguments, and in what order, without a
microscope, LaserControl, or any vendor software. The microscope-side guards
around these calls are tested in `tests/test_external_devices.py`.
"""

# python standard libraries
import os
import subprocess
import sys

# 3rd party libraries
import pytest

# The fakes build pytribeam.types records, which need AutoScript. Skip, rather
# than error at collection, on machines without it.
pytest.importorskip("autoscript_sdb_microscope_client")

# Local
import pytribeam.external_oem.dispatch as dispatch  # noqa: E402
import pytribeam.types as tbt  # noqa: E402
from pytribeam.external_oem.core.errors import (  # noqa: E402
    ConfigurationError,
    DetectorError,
)
from tests.external_oem import dispatch_fakes  # noqa: E402
from tests.external_oem.dispatch_fakes import (  # noqa: E402
    BACKEND,
    EBSD,
    EDS,
    EVERY_BACKEND,
    MICROSCOPE,
    OEM,
    STATE,
    bruker_config,
    ebsd_settings,
    edax_config,
    eds_settings,
    general_settings,
    names,
    oxford_config,
)

pytestmark = pytest.mark.simulated

#: The recording-fake fixture (see `dispatch_fakes.adapters`).
adapters = dispatch_fakes.adapters

# -----------------
# Backend selection
# -----------------


class TestBackendSelection:
    @pytest.mark.parametrize(
        "settings, expected",
        [
            (general_settings(OEM.EDAX), BACKEND.TFS_LASER),
            (
                general_settings(OEM.EDAX, EDAX_settings=edax_config()),
                BACKEND.EDAX_IPAPI,
            ),
            (general_settings(OEM.OXFORD), BACKEND.TFS_LASER),
            (
                general_settings(OEM.OXFORD, Oxford_settings=oxford_config()),
                BACKEND.OXFORD_AZTEC,
            ),
            (
                general_settings(OEM.OXFORD, EDAX_settings=edax_config()),
                BACKEND.TFS_LASER,
            ),
            (
                general_settings(OEM.BRUKER, Bruker_settings=bruker_config()),
                BACKEND.BRUKER_ESPRIT,
            ),
            (general_settings(), None),
        ],
    )
    def test_ebsd_backend(self, settings, expected):
        assert dispatch.backend(settings, EBSD) is expected

    def test_each_technique_follows_its_own_oem(self):
        settings = general_settings(OEM.NONE, OEM.EDAX, EDAX_settings=edax_config())

        assert dispatch.backend(settings, EBSD) is None
        assert dispatch.backend(settings, EDS) is BACKEND.EDAX_IPAPI

    def test_bruker_without_its_block_is_a_configuration_error(self):
        with pytest.raises(ConfigurationError, match="Bruker_settings"):
            dispatch.backend(general_settings(OEM.BRUKER), EBSD)

    def test_every_backend_has_an_adapter_module(self):
        assert set(dispatch.ADAPTER_MODULES) == set(BACKEND)
        for module in dispatch.ADAPTER_MODULES.values():
            assert module.startswith("pytribeam.external_oem.adapters.")

    def test_adapter_imports_the_backend_module(self, monkeypatch):
        imported = []
        monkeypatch.setattr(
            dispatch.importlib,
            "import_module",
            lambda name: imported.append(name) or name,
        )

        found = dispatch.adapter(BACKEND.OXFORD_AZTEC)

        assert imported == ["pytribeam.external_oem.adapters.oxford"]
        assert found == "pytribeam.external_oem.adapters.oxford"

    def test_importing_the_dispatcher_loads_no_vendor_package(self):
        """Vendor code is imported lazily, so one OEM never loads another."""
        code = (
            "import sys, pytribeam.external_oem.dispatch\n"
            "vendors = ('edax', 'oxford', 'adapters')\n"
            "loaded = [m for m in sys.modules\n"
            "          if m.split('.')[2:3] and m.split('.')[2] in vendors\n"
            "          and m.startswith('pytribeam.external_oem.')]\n"
            "print(loaded)\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)},
        )

        assert result.returncode == 0, result.stderr
        assert result.stdout.strip().splitlines()[-1] == "[]"


# -------------------------
# Forwarding, every backend
# -------------------------


@pytest.mark.parametrize("backend", list(BACKEND))
class TestForwarding:
    """Each public call reaches the selected backend with the same arguments."""

    def test_detector_motion_and_state(self, adapters, backend):
        settings = EVERY_BACKEND[backend]()

        assert dispatch.insert_ebsd_camera(MICROSCOPE, settings)
        assert dispatch.insert_eds_detector(MICROSCOPE, settings)
        assert dispatch.get_ebsd_camera_state(settings) == STATE.RETRACTED
        assert dispatch.get_eds_detector_state(settings) == STATE.RETRACTED
        assert dispatch.retract_ebsd_camera(MICROSCOPE, settings)
        assert dispatch.retract_eds_detector(MICROSCOPE, settings)

        # The dispatcher neither checks collisions nor shows the CCD.
        assert adapters.chamber.checked == []
        assert adapters.chamber.events == []
        assert adapters.calls == [
            (backend, "insert_ebsd_camera", (MICROSCOPE, settings)),
            (backend, "insert_eds_detector", (MICROSCOPE, settings)),
            (backend, "get_ebsd_camera_state", (settings,)),
            (backend, "get_eds_detector_state", (settings,)),
            (backend, "retract_ebsd_camera", (MICROSCOPE, settings)),
            (backend, "retract_eds_detector", (MICROSCOPE, settings)),
        ]

    def test_connection(self, adapters, backend):
        settings = EVERY_BACKEND[backend]()

        assert dispatch.test_connection(settings, EBSD)
        assert dispatch.test_connection(settings, EDS)

        assert adapters.calls == [
            (backend, "test_connection", (settings, EBSD)),
            (backend, "test_connection", (settings, EDS)),
        ]

    def test_parameters(self, adapters, backend):
        settings = EVERY_BACKEND[backend]()
        ebsd, eds = ebsd_settings(), eds_settings()

        assert dispatch.set_ebsd_parameters(settings, ebsd)
        assert dispatch.set_eds_parameters(settings, eds)

        assert adapters.calls == [
            (backend, "set_ebsd_parameters", (settings, ebsd)),
            (backend, "set_eds_parameters", (settings, eds)),
        ]

    def test_maps_apply_the_step_parameters_first(self, adapters, backend):
        settings = EVERY_BACKEND[backend]()
        ebsd, eds = ebsd_settings(), eds_settings()

        ebsd_result = dispatch.map_ebsd(settings, ebsd, 7)
        eds_result = dispatch.map_eds(settings, eds, 8)

        assert names(adapters.calls) == [
            (backend, "set_ebsd_parameters"),
            (backend, "map_ebsd"),
            (backend, "set_eds_parameters"),
            (backend, "map_eds"),
        ]
        assert adapters.calls[1][2] == (settings, ebsd, 7)
        assert adapters.calls[3][2] == (settings, eds, 8)
        assert ebsd_result == tbt.MapResult(name="map_ebsd_7")
        assert eds_result == tbt.MapResult(name="map_eds_8")

    def test_adapter_results_are_passed_back(self, adapters, backend):
        settings = EVERY_BACKEND[backend]()
        adapters.fakes[backend].returns["insert_ebsd_camera"] = False
        adapters.fakes[backend].returns["get_eds_detector_state"] = STATE.INSERTED

        assert dispatch.insert_ebsd_camera(MICROSCOPE, settings) is False
        assert dispatch.get_eds_detector_state(settings) == STATE.INSERTED


# ------------------
# No OEM configured
# ------------------


class TestNoOemConfigured:
    @pytest.mark.parametrize(
        "call",
        [
            lambda s: dispatch.test_connection(s, EBSD),
            lambda s: dispatch.get_ebsd_camera_state(s),
            lambda s: dispatch.get_eds_detector_state(s),
            lambda s: dispatch.insert_ebsd_camera(MICROSCOPE, s),
            lambda s: dispatch.insert_eds_detector(MICROSCOPE, s),
            lambda s: dispatch.set_ebsd_parameters(s, ebsd_settings()),
            lambda s: dispatch.set_eds_parameters(s, eds_settings()),
            lambda s: dispatch.map_ebsd(s, ebsd_settings(), 1),
            lambda s: dispatch.map_eds(s, eds_settings(), 1),
        ],
    )
    def test_device_operations_are_refused(self, adapters, call):
        with pytest.raises(ConfigurationError, match="OEM is configured"):
            call(general_settings())
        assert adapters.calls == []

    def test_retraction_is_a_no_op(self, adapters):
        settings = general_settings()

        assert dispatch.retract_ebsd_camera(MICROSCOPE, settings)
        assert dispatch.retract_eds_detector(MICROSCOPE, settings)
        assert adapters.calls == []

    def test_concurrent_eds_needs_an_eds_oem(self, adapters):
        """Detector motion follows the detector's OEM, not the EBSD step's."""
        settings = general_settings(OEM.EDAX, OEM.NONE, EDAX_settings=edax_config())

        with pytest.raises(ConfigurationError, match="EDS OEM"):
            dispatch.insert_eds_detector(MICROSCOPE, settings)


# ---------------
# Input checking
# ---------------


class TestInputChecking:
    def test_vendor_states_are_rejected(self, adapters):
        """Adapters must translate vendor states; a raw value is a bug."""
        settings = EVERY_BACKEND[BACKEND.OXFORD_AZTEC]()
        adapters.fakes[BACKEND.OXFORD_AZTEC].returns["get_ebsd_camera_state"] = "IN"

        with pytest.raises(TypeError, match="RetractableDeviceState"):
            dispatch.get_ebsd_camera_state(settings)

    @pytest.mark.parametrize("map_name", ["map_ebsd", "map_eds"])
    def test_maps_must_return_a_map_result(self, adapters, map_name):
        """Adapters report maps as MapResult; a bare True is a bug."""
        settings = EVERY_BACKEND[BACKEND.OXFORD_AZTEC]()
        adapters.fakes[BACKEND.OXFORD_AZTEC].returns[map_name] = False
        call = getattr(dispatch, map_name)

        with pytest.raises(TypeError, match="MapResult"):
            call(settings, ebsd_settings(), 1)

    def test_unknown_technique(self):
        with pytest.raises(TypeError):
            dispatch.oem(general_settings(), "EBSD")


# ---------
# Preflight
# ---------


class TestPreflight:
    def ebsd_steps(self):
        return [ebsd_settings(), ebsd_settings(enable_eds=True)]

    def test_ebsd_sequence(self, adapters):
        settings = EVERY_BACKEND[BACKEND.OXFORD_AZTEC]()
        ebsd_steps = self.ebsd_steps()
        backend = BACKEND.OXFORD_AZTEC

        assert dispatch.preflight_ebsd(settings, ebsd_steps)

        assert adapters.calls == [
            (backend, "test_connection", (settings, EBSD)),
            (backend, "get_ebsd_camera_state", (settings,)),
            (backend, "preflight_ebsd", (settings, ebsd_steps)),
            (backend, "set_ebsd_parameters", (settings, ebsd_steps[0])),
            (backend, "set_ebsd_parameters", (settings, ebsd_steps[1])),
        ]

    def test_eds_sequence(self, adapters):
        settings = EVERY_BACKEND[BACKEND.BRUKER_ESPRIT]()
        eds_steps = [eds_settings()]
        backend = BACKEND.BRUKER_ESPRIT

        assert dispatch.preflight_eds(settings, eds_steps)

        assert adapters.calls == [
            (backend, "test_connection", (settings, EDS)),
            (backend, "get_eds_detector_state", (settings,)),
            (backend, "preflight_eds", (settings, eds_steps)),
            (backend, "set_eds_parameters", (settings, eds_steps[0])),
        ]

    def test_without_steps_still_checks_the_detector(self, adapters):
        settings = EVERY_BACKEND[BACKEND.EDAX_IPAPI]()

        assert dispatch.preflight_eds(settings, [])

        assert names(adapters.calls) == [
            (BACKEND.EDAX_IPAPI, "test_connection"),
            (BACKEND.EDAX_IPAPI, "get_eds_detector_state"),
            (BACKEND.EDAX_IPAPI, "preflight_eds"),
        ]

    def test_failed_connection_stops_preflight(self, adapters):
        settings = EVERY_BACKEND[BACKEND.EDAX_IPAPI]()
        adapters.fakes[BACKEND.EDAX_IPAPI].returns["test_connection"] = False

        with pytest.raises(DetectorError, match="connection test failed"):
            dispatch.preflight_ebsd(settings, self.ebsd_steps())
        assert names(adapters.calls) == [(BACKEND.EDAX_IPAPI, "test_connection")]

    def test_detector_in_error_stops_preflight(self, adapters):
        settings = EVERY_BACKEND[BACKEND.EDAX_IPAPI]()
        adapters.fakes[BACKEND.EDAX_IPAPI].returns["get_ebsd_camera_state"] = (
            STATE.ERROR
        )

        with pytest.raises(DetectorError, match="error state"):
            dispatch.preflight_ebsd(settings, self.ebsd_steps())
        assert (BACKEND.EDAX_IPAPI, "preflight_ebsd") not in names(adapters.calls)

    def test_parameter_failure_is_raised_before_the_experiment(self, adapters):
        settings = EVERY_BACKEND[BACKEND.OXFORD_AZTEC]()
        adapters.fakes[BACKEND.OXFORD_AZTEC].raises["set_ebsd_parameters"] = (
            ConfigurationError("profile 'ebsd' not found")
        )

        with pytest.raises(ConfigurationError, match="profile"):
            dispatch.preflight_ebsd(settings, self.ebsd_steps())

    def test_no_oem_and_no_steps_has_nothing_to_check(self, adapters):
        assert dispatch.preflight_ebsd(general_settings(), [])
        assert adapters.calls == []

    def test_steps_without_an_oem_are_refused(self, adapters):
        with pytest.raises(ConfigurationError, match="EBSD steps"):
            dispatch.preflight_ebsd(general_settings(), self.ebsd_steps())

    def test_concurrent_eds_without_an_eds_oem_is_refused(self, adapters):
        """Caught before the experiment, not at the first slice's insert."""
        settings = general_settings(
            OEM.OXFORD, OEM.NONE, Oxford_settings=oxford_config()
        )

        with pytest.raises(ConfigurationError, match="concurrent EDS"):
            dispatch.preflight_ebsd(settings, [ebsd_settings(enable_eds=True)])
        assert adapters.calls == []

    def test_ebsd_only_steps_need_no_eds_oem(self, adapters):
        settings = general_settings(
            OEM.OXFORD, OEM.NONE, Oxford_settings=oxford_config()
        )

        assert dispatch.preflight_ebsd(settings, [ebsd_settings()])
