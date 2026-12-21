"""Tests for the microscope side of external detector control.

`pytribeam.external_devices` wraps the dispatcher with the collision check,
the live chamber CCD, the stage-motion check and metric logging. Every backend
is a recording fake (`tests.external_oem.dispatch_fakes`), and the `chamber`
fixture intercepts the CCD view and the collision check.
"""

# 3rd party libraries
import pytest

pytest.importorskip("autoscript_sdb_microscope_client")

# Local
import pytribeam.external_devices as external_devices  # noqa: E402
import pytribeam.insertable_devices as devices  # noqa: E402
import pytribeam.types as tbt  # noqa: E402
from pytribeam.constants import Constants  # noqa: E402
from pytribeam.external_oem.core.errors import DetectorError  # noqa: E402
from tests.external_oem import dispatch_fakes  # noqa: E402
from tests.external_oem.dispatch_fakes import (  # noqa: E402
    BACKEND,
    EVERY_BACKEND,
    MICROSCOPE,
    OEM,
    STATE,
    STEP,
    ebsd_settings,
    eds_settings,
    general_settings,
    names,
    oxford_config,
    step,
)

pytestmark = pytest.mark.simulated

#: The recording-fake fixture (see `dispatch_fakes.adapters`).
adapters = dispatch_fakes.adapters


def insert(function, settings):
    return function(microscope=MICROSCOPE, general_settings=settings)


# ---------
# Preflight
# ---------


class TestPreflight:
    def steps(self):
        return [
            step(ebsd_settings(), number=1),
            step(eds_settings(), number=2),
            step(ebsd_settings(enable_eds=True), number=3),
            step(object(), number=4),  # e.g. an image step
        ]

    def test_ebsd_steps_reach_the_dispatcher(self, adapters):
        settings = EVERY_BACKEND[BACKEND.OXFORD_AZTEC]()
        steps = self.steps()
        ebsd_steps = [steps[0].operation_settings, steps[2].operation_settings]

        assert external_devices.preflight_ebsd(general_settings=settings, steps=steps)

        assert (BACKEND.OXFORD_AZTEC, "preflight_ebsd", (settings, ebsd_steps)) in (
            adapters.calls
        )

    def test_eds_steps_reach_the_dispatcher(self, adapters):
        settings = EVERY_BACKEND[BACKEND.BRUKER_ESPRIT]()
        steps = self.steps()

        assert external_devices.preflight_eds(general_settings=settings, steps=steps)

        assert (
            BACKEND.BRUKER_ESPRIT,
            "preflight_eds",
            (settings, [steps[1].operation_settings]),
        ) in adapters.calls


# -------------
# Motion safety
# -------------


class TestMotionSafety:
    """Collision checks and the chamber CCD are enforced here for every backend."""

    @pytest.mark.parametrize("backend", list(BACKEND))
    def test_insert_is_checked_then_runs_under_the_ccd(self, adapters, backend):
        settings = EVERY_BACKEND[backend]()
        fake = adapters.fakes[backend]
        seen = []
        original = fake.__getattr__("insert_ebsd_camera")

        def insert_camera(*args):
            seen.append(list(adapters.chamber.events))
            return original(*args)

        fake.__dict__["insert_ebsd_camera"] = insert_camera

        assert insert(external_devices.insert_ebsd_camera, settings)

        assert [d for d, _ in adapters.chamber.checked] == [tbt.DetectorType.EBSD]
        assert seen == [["ccd_on"]]  # the move ran with the CCD live
        assert adapters.chamber.events == ["ccd_on", "ccd_off"]

    @pytest.mark.parametrize(
        "function, detector",
        [
            (external_devices.insert_ebsd_camera, tbt.DetectorType.EBSD),
            (external_devices.insert_eds_detector, tbt.DetectorType.EDS),
        ],
    )
    def test_a_possible_collision_is_refused(self, adapters, function, detector):
        adapters.chamber.collide = True

        with pytest.raises(DetectorError, match=f"insert the {detector.value}"):
            insert(function, EVERY_BACKEND[BACKEND.OXFORD_AZTEC]())
        assert adapters.calls == []
        assert adapters.chamber.events == []

    def test_retract_runs_under_the_ccd(self, adapters):
        settings = EVERY_BACKEND[BACKEND.BRUKER_ESPRIT]()

        insert(external_devices.retract_ebsd_camera, settings)
        insert(external_devices.retract_eds_detector, settings)

        assert adapters.chamber.events == ["ccd_on", "ccd_off"] * 2
        assert adapters.chamber.checked == []  # retracting is the safe direction

    def test_inserts_require_the_ccd_but_retracts_do_not(self, adapters):
        """A retraction after an error must not be blocked by a missing CCD."""
        settings = EVERY_BACKEND[BACKEND.OXFORD_AZTEC]()

        insert(external_devices.insert_eds_detector, settings)
        insert(external_devices.retract_eds_detector, settings)

        assert adapters.chamber.ccd_required == [True, False]

    def test_the_ccd_closes_when_a_move_fails(self, adapters):
        settings = EVERY_BACKEND[BACKEND.EDAX_IPAPI]()
        adapters.fakes[BACKEND.EDAX_IPAPI].raises["retract_eds_detector"] = (
            DetectorError("slide stuck")
        )

        with pytest.raises(DetectorError, match="slide stuck"):
            insert(external_devices.retract_eds_detector, settings)
        assert adapters.chamber.events == ["ccd_on", "ccd_off"]

    def test_no_oem_retract_shows_no_ccd(self, adapters):
        assert insert(external_devices.retract_ebsd_camera, general_settings())
        assert adapters.chamber.events == []

    def test_external_states_only_when_a_collision_partner_is_external(
        self, adapters, monkeypatch
    ):
        """Today EBSD and EDS collide only with the CBS, so no vendor query."""
        settings = EVERY_BACKEND[BACKEND.OXFORD_AZTEC]()

        insert(external_devices.insert_eds_detector, settings)
        assert adapters.chamber.checked == [(tbt.DetectorType.EDS, None)]

        monkeypatch.setattr(
            external_devices.Constants,
            "detector_collisions",
            [[tbt.DetectorType.EBSD, tbt.DetectorType.EDS]],
        )
        adapters.chamber.checked.clear()
        insert(external_devices.insert_eds_detector, settings)

        ((detector, states),) = adapters.chamber.checked
        assert states == {
            tbt.DetectorType.EBSD: STATE.RETRACTED,
            tbt.DetectorType.EDS: STATE.RETRACTED,
        }


class TestExternalStates:
    def test_only_configured_detectors(self, adapters):
        settings = general_settings(
            OEM.NONE, OEM.OXFORD, Oxford_settings=oxford_config()
        )
        adapters.fakes[BACKEND.OXFORD_AZTEC].returns["get_eds_detector_state"] = (
            STATE.INSERTED
        )

        assert external_devices.external_detector_states(settings) == {
            tbt.DetectorType.EDS: STATE.INSERTED
        }

    def test_an_unreadable_state_counts_as_error(self, adapters, capsys):
        settings = EVERY_BACKEND[BACKEND.EDAX_IPAPI]()
        adapters.fakes[BACKEND.EDAX_IPAPI].raises["get_ebsd_camera_state"] = (
            DetectorError("IPAPI down")
        )

        states = external_devices.external_detector_states(settings)

        assert states[tbt.DetectorType.EBSD] == STATE.ERROR
        assert states[tbt.DetectorType.EDS] == STATE.RETRACTED
        assert "IPAPI down" in capsys.readouterr().out

    def test_registered_for_collision_checks(self, adapters, monkeypatch):
        monkeypatch.setattr(devices, "_external_state_source", None)
        monkeypatch.setattr(devices, "external", None)  # no LaserControl
        settings = EVERY_BACKEND[BACKEND.BRUKER_ESPRIT]()
        adapters.fakes[BACKEND.BRUKER_ESPRIT].returns["get_eds_detector_state"] = (
            STATE.INSERTED
        )

        assert devices.external_detector_state(tbt.DetectorType.EDS) is None
        external_devices.use_for_collision_checks(settings)

        assert devices.external_detector_state(tbt.DetectorType.EDS) == STATE.INSERTED
        assert devices.external_detector_state(tbt.DetectorType.EBSD) == STATE.RETRACTED


class TestStageGuard:
    def test_all_retracted(self, adapters):
        assert external_devices.check_safe_for_stage_motion(
            EVERY_BACKEND[BACKEND.TFS_LASER]()
        )

    def test_no_oem_has_nothing_to_check(self, adapters):
        assert external_devices.check_safe_for_stage_motion(general_settings())
        assert adapters.calls == []

    @pytest.mark.parametrize("state", [STATE.INSERTED, STATE.BUSY, STATE.ERROR])
    def test_blocking_states_refuse_the_move(self, adapters, state):
        settings = EVERY_BACKEND[BACKEND.OXFORD_AZTEC]()
        adapters.fakes[BACKEND.OXFORD_AZTEC].returns["get_eds_detector_state"] = state

        with pytest.raises(DetectorError, match=f"EDS is {state.name}"):
            external_devices.check_safe_for_stage_motion(settings)

    def test_indeterminate_warns_but_allows(self, adapters, capsys):
        settings = EVERY_BACKEND[BACKEND.EDAX_IPAPI]()
        adapters.fakes[BACKEND.EDAX_IPAPI].returns["get_eds_detector_state"] = (
            STATE.INDERTERMINATE
        )

        assert external_devices.check_safe_for_stage_motion(settings)
        assert "INDERTERMINATE" in capsys.readouterr().out


class TestRetractAll:
    def test_retracts_both_detectors(self, adapters):
        settings = EVERY_BACKEND[BACKEND.EDAX_IPAPI]()

        assert insert(external_devices.retract_all_external_devices, settings)

        assert names(adapters.calls) == [
            (BACKEND.EDAX_IPAPI, "retract_ebsd_camera"),
            (BACKEND.EDAX_IPAPI, "retract_eds_detector"),
        ]

    def test_no_oem_is_a_no_op(self, adapters):
        assert insert(external_devices.retract_all_external_devices, general_settings())
        assert adapters.calls == []

    def test_skips_a_technique_with_no_oem(self, adapters):
        settings = general_settings(
            OEM.NONE, OEM.OXFORD, Oxford_settings=oxford_config()
        )

        assert insert(external_devices.retract_all_external_devices, settings)
        assert names(adapters.calls) == [(BACKEND.OXFORD_AZTEC, "retract_eds_detector")]

    def test_attempts_every_retraction_before_raising(self, adapters):
        """An abort must still retract the EDS detector if the camera fails."""
        settings = EVERY_BACKEND[BACKEND.OXFORD_AZTEC]()
        adapters.fakes[BACKEND.OXFORD_AZTEC].raises["retract_ebsd_camera"] = (
            DetectorError("camera touched")
        )

        with pytest.raises(DetectorError, match="EBSD camera.*camera touched"):
            insert(external_devices.retract_all_external_devices, settings)
        assert names(adapters.calls) == [
            (BACKEND.OXFORD_AZTEC, "retract_ebsd_camera"),
            (BACKEND.OXFORD_AZTEC, "retract_eds_detector"),
        ]

    def test_a_reported_failure_is_raised(self, adapters):
        settings = EVERY_BACKEND[BACKEND.TFS_LASER]()
        adapters.fakes[BACKEND.TFS_LASER].returns["retract_eds_detector"] = False

        with pytest.raises(DetectorError, match="EDS detector"):
            insert(external_devices.retract_all_external_devices, settings)


# ---------------------------
# Maps and metric logging
# ---------------------------


def map_ebsd(settings, step_settings, slice_number=7):
    return external_devices.map_ebsd(
        general_settings=settings,
        step_settings=step_settings,
        slice_number=slice_number,
        step=STEP,
    )


def map_eds(settings, step_settings, slice_number=7):
    return external_devices.map_eds(
        general_settings=settings,
        step_settings=step_settings,
        slice_number=slice_number,
        step=STEP,
    )


class TestMaps:
    def test_a_map_moves_no_detector(self, adapters):
        """Insert and retract are the workflow's, each under the CCD."""
        settings = EVERY_BACKEND[BACKEND.EDAX_IPAPI]()

        map_ebsd(settings, ebsd_settings())

        assert names(adapters.calls) == [
            (BACKEND.EDAX_IPAPI, "set_ebsd_parameters"),
            (BACKEND.EDAX_IPAPI, "map_ebsd"),
        ]
        assert adapters.chamber.events == []

    def test_the_map_result_is_returned(self, adapters):
        settings = EVERY_BACKEND[BACKEND.OXFORD_AZTEC]()

        result = external_devices.map_eds(
            general_settings=settings,
            step_settings=eds_settings(),
            slice_number=4,
            step=STEP,
        )

        assert result == tbt.MapResult(name="map_eds_4")

    @pytest.mark.parametrize(
        "function, wrong",
        [
            (external_devices.map_ebsd, eds_settings),
            (external_devices.map_eds, ebsd_settings),
        ],
    )
    def test_step_settings_must_match_the_technique(self, adapters, function, wrong):
        with pytest.raises(TypeError):
            function(
                general_settings=EVERY_BACKEND[BACKEND.EDAX_IPAPI](),
                step_settings=wrong(),
                slice_number=1,
                step=STEP,
            )
        assert adapters.calls == []


class TestMetricLogging:
    def test_each_metric_in_the_result_is_logged(self, adapters):
        settings = EVERY_BACKEND[BACKEND.EDAX_IPAPI]()
        adapters.fakes[BACKEND.EDAX_IPAPI].metrics = {
            tbt.CAMERA_SATURATION: 0.6,
            tbt.AVERAGE_CI: 0.85,
        }

        map_ebsd(settings, ebsd_settings())

        assert [name for name, _ in adapters.logged] == [
            tbt.CAMERA_SATURATION,
            tbt.AVERAGE_CI,
        ]
        saturation = adapters.logged[0][1]
        assert saturation["cam_sat_p"] == 0.6
        assert saturation["step_number"] == 3
        assert saturation["step_name"] == "ebsd_map"
        assert saturation["slice_number"] == 7
        assert saturation["log_filepath"] == settings.log_filepath
        assert adapters.logged[1][1]["avg_ci_p"] == 0.85

    def test_unknown_metric_is_reported_not_raised(self, adapters, capsys):
        """A vendor reporting something new must not abort an experiment."""
        settings = EVERY_BACKEND[BACKEND.OXFORD_AZTEC]()
        adapters.fakes[BACKEND.OXFORD_AZTEC].metrics = {"pattern_quality": 0.4}

        assert map_ebsd(settings, ebsd_settings())

        assert adapters.logged == []
        assert "pattern_quality" in capsys.readouterr().out

    @pytest.mark.parametrize("map_function", [map_ebsd, map_eds])
    def test_every_map_writes_one_external_map_row(self, adapters, map_function):
        settings = EVERY_BACKEND[BACKEND.OXFORD_AZTEC]()
        technique = map_function.__name__[len("map_") :]
        result = tbt.MapResult(
            name="m_slice_7",
            metrics={"pattern_quality": 0.4},
            duration_s=31.0,
            files=("D:/data/m.h5oina",),
            messages=("note",),
        )
        adapters.fakes[BACKEND.OXFORD_AZTEC].returns[f"map_{technique}"] = result
        settings_factory = ebsd_settings if technique == "ebsd" else eds_settings

        assert map_function(settings, settings_factory()) == result

        assert adapters.maps == [
            {
                "step_number": 3,
                "step_name": "ebsd_map",
                "slice_number": 7,
                "log_filepath": settings.log_filepath,
                "dataset_name": Constants.external_map_dataset_name,
                "result": result,
            }
        ]

    def test_files_and_messages_are_shown(self, adapters, capsys):
        settings = EVERY_BACKEND[BACKEND.BRUKER_ESPRIT]()
        adapters.fakes[BACKEND.BRUKER_ESPRIT].returns["map_ebsd"] = tbt.MapResult(
            name="ebsd_slice_7",
            files=("D:/data/ebsd_slice_7.bcf",),
            messages=("WARNING: no .bmp",),
        )

        map_ebsd(settings, ebsd_settings())

        out = capsys.readouterr().out
        assert "ebsd_slice_7: wrote D:/data/ebsd_slice_7.bcf" in out
        assert "ebsd_slice_7: WARNING: no .bmp" in out
