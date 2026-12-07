## python standard libraries
import math
from types import SimpleNamespace

# 3rd party libraries
import pytest

import h5py

# Local
import pytribeam.advance as advance
import pytribeam.alignment as alignment
import pytribeam.types as tbt
import pytribeam.workflow as workflow


@pytest.mark.simulated
def test_run_image_experiment(monkeypatch, config_factory):
    """tests main experimental loop"""
    start_slice = 1
    start_step = 1
    test_yml = config_factory("image_test_exp.yml")

    # say yes to the continue question
    monkeypatch.setattr("builtins.input", lambda _: "y")

    workflow.run_experiment_cli(
        start_slice=start_slice,
        start_step=start_step,
        yml_path=test_yml,
    )


@pytest.mark.simulated
def test_run_custom_script(monkeypatch, config_factory, tmp_path):
    """tests main experimental loop"""
    start_slice = 1
    start_step = 1
    custom_script_path = tmp_path / "custom_script.py"
    custom_script_path.write_text(
        'if __name__ == "__main__":\n\tprint("Hello World!")\n', encoding="utf-8"
    )
    test_yml = config_factory(
        "custom_config.yml",
        overrides={"steps": {"custom_test": {"script_path": str(custom_script_path)}}},
    )

    # say yes to the continue question
    monkeypatch.setattr("builtins.input", lambda _: "y")

    workflow.run_experiment_cli(
        start_slice=start_slice,
        start_step=start_step,
        yml_path=test_yml,
    )


@pytest.mark.simulated
def test_run_never_mode_keeps_the_stage_at_its_initial_position(
    monkeypatch, config_factory
):
    """Two image steps, two slices, stage_update_mode never, no hooks.

    Every stage move must target slice 1 (the initial position), for both
    slices. This runs the real loop on the simulator, so it needs the
    simulated tier.
    """
    targeted = []
    real_target = workflow.stage.target_position

    def spy(*args, **kwargs):
        targeted.append(kwargs["slice_number"])
        return real_target(*args, **kwargs)

    monkeypatch.setattr(workflow.stage, "target_position", spy)
    test_yml = config_factory(
        "image_test_exp.yml",
        overrides={
            "config_file_version": 1.3,
            "general": {"stage_update_mode": "never"},
        },
    )
    monkeypatch.setattr("builtins.input", lambda _: "y")
    workflow.run_experiment_cli(start_slice=1, start_step=1, yml_path=test_yml)
    assert targeted == [1, 1, 1, 1]  # 2 slices x 2 steps


# --- one slice loop: hooks, stage mode, FIB pattern advance --------------------
#
# These tests fake the microscope. They check the order of the calls and the
# numbers, not the hardware. They import AutoScript through `types`, so they run
# in the simulated tier.

THICKNESS_UM = 0.05


def _image_settings():
    return tbt.ImageSettings(
        microscope=None,
        beam=tbt.IonBeam(settings=tbt.BeamSettings(hfw_mm=0.5, working_dist_mm=16.5)),
        detector=None,
        scan=None,
        bit_depth=None,
    )


def _fib_settings(advance_block=advance.PatternAdvance(advance.PatternAxis.Y, 1)):
    geometry = tbt.FIBRectanglePattern(
        center_um=tbt.Point(x=1.0, y=2.0),
        width_um=10.0,
        height_um=5.0,
        depth_um=1.0,
        scan_direction=tbt.FIBPatternScanDirection.TOP_TO_BOTTOM,
        scan_type=tbt.FIBPatternScanType.RASTER,
    )
    return tbt.FIBSettings(
        microscope=None,
        image=_image_settings(),
        mill_beam=tbt.IonBeam(settings=tbt.BeamSettings()),
        pattern=tbt.FIBPattern(
            application="Si",
            type=tbt.FIBPatternType.RECTANGLE,
            geometry=geometry,
            advance=advance_block,
        ),
    )


def _step(operation_settings, *, step_type, frequency=1, align=False, **overrides):
    alignment_settings = alignment.AlignmentSettings(
        enabled=align, use_pattern_shift=step_type is tbt.StepType.FIB, **overrides
    )
    return tbt.Step(
        type=step_type,
        name="cut",
        number=1,
        frequency=frequency,
        stage=None,
        operation_settings=operation_settings,
        alignment_settings=alignment_settings,
    )


def _experiment(step, tmp_path, mode):
    general = SimpleNamespace(
        slice_thickness_um=THICKNESS_UM,
        stage_update_mode=mode,
        stage_update_interval_um=None,
        exp_dir=tmp_path,
        log_filepath=tmp_path / "log.h5",
        step_count=1,
    )
    return tbt.ExperimentSettings(
        microscope=None,
        general_settings=general,
        step_sequence=[step],
        enable_EBSD=False,
        enable_EDS=False,
    )


def _alignment_result(tmp_path, *, dx_um=0.0, dy_um=0.0):
    image = tmp_path / "cut_alignment" / "0003_02.tif"
    image.parent.mkdir(parents=True, exist_ok=True)
    image.write_bytes(b"alignment image")
    return alignment.AlignmentResult(
        status=alignment.AlignmentStatus.CONVERGED,
        iterations=2,
        final_shift_px=alignment.ShiftPx(dx=0.0, dy=0.0),
        final_shift_m=alignment.ShiftDistanceM(dx=dx_um * 1e-6, dy=dy_um * 1e-6),
        final_score=1.0,
        image_paths=(tmp_path / "cut_alignment" / "0003_01.tif", image),
        scores=(1.0, 1.0),
        shifts_px=(),
        beam_shift_start_m=(0.0, 0.0),
        beam_shift_end_m=(0.0, 0.0),
    )


def _center(fib_settings):
    center = fib_settings.pattern.geometry.center_um
    return (center.x, center.y)


@pytest.fixture
def events(monkeypatch):
    """Replace every microscope-facing call in `perform_step` with a recorder."""
    record = []
    monkeypatch.setattr(workflow.log, "position", lambda **kw: None)
    monkeypatch.setattr(
        workflow.factory, "active_stage_position_settings", lambda **kw: None
    )
    monkeypatch.setattr(workflow.devices, "retract_all_devices", lambda **kw: None)
    monkeypatch.setattr(
        workflow.stage,
        "step_start_position",
        lambda **kw: record.append(("stage", kw["slice_number"])),
    )
    monkeypatch.setattr(
        workflow.img,
        "image_operation",
        lambda **kw: record.append(("image", kw["step"].name)) or True,
    )
    monkeypatch.setattr(
        workflow.fib,
        "mill_operation",
        lambda **kw: record.append(("mill", _center(kw["fib_settings"]))) or True,
    )
    # The WD log goes to a recorder; the WD tests below write the real file.
    monkeypatch.setattr(
        workflow,
        "working_distance_log",
        lambda **kw: record.append(("wd_log", kw["slice_number"])) or True,
    )
    # The WD read-back after the operation returns the WD the step was given.
    monkeypatch.setattr(
        workflow,
        "_wd_read_back_mm",
        lambda *, step: (
            workflow.factory.operation_image_settings(
                step.operation_settings
            ).beam.settings.working_dist_mm
        ),
    )
    return record


def _alignment_fake(monkeypatch, record, result):
    def fake(**kw):
        record.append(("alignment", kw["slice_number"]))
        return result

    monkeypatch.setattr(workflow, "alignment_run", fake)


def test_every_slice_fib_step_images_then_mills_at_the_configured_center(
    events, tmp_path
):
    step = _step(_fib_settings(), step_type=tbt.StepType.FIB)
    experiment = _experiment(step, tmp_path, advance.StageUpdateMode.EVERY_SLICE)
    workflow.perform_step(7, 1, experiment)
    assert events == [
        ("stage", 7),
        ("image", "cut"),
        ("mill", (1.0, 2.0)),
        ("wd_log", 7),
    ]


def test_never_fib_step_without_alignment_images_then_mills_advanced(events, tmp_path):
    # Slice 3: B = 2 * 0.05 = 0.10 um along +y, so y = 2.0 + 0.10.
    step = _step(_fib_settings(), step_type=tbt.StepType.FIB)
    experiment = _experiment(step, tmp_path, advance.StageUpdateMode.NEVER)
    workflow.perform_step(3, 1, experiment)
    assert [e[0] for e in events] == ["stage", "image", "mill", "wd_log"]
    assert events[-2][1] == pytest.approx((1.0, 2.10), abs=1e-9)


def test_never_fib_step_with_alignment_uses_its_image_and_adds_the_residual(
    events, monkeypatch, tmp_path
):
    # Residual (dx, dy) = (0.02, 0.01) um in image axes moves the pattern by
    # (+0.02, -0.01) um (patterning frame, +y up). Nominal slice 3: +0.10 in y.
    result = _alignment_result(tmp_path, dx_um=0.02, dy_um=0.01)
    _alignment_fake(monkeypatch, events, result)
    step = _step(_fib_settings(), step_type=tbt.StepType.FIB, align=True)
    experiment = _experiment(step, tmp_path, advance.StageUpdateMode.NEVER)
    workflow.perform_step(3, 1, experiment)

    # Alignment follows the stage move. No second ion image is taken.
    assert [e[0] for e in events] == ["stage", "alignment", "mill", "wd_log"]
    assert events[-2][1] == pytest.approx((1.02, 2.0 + 0.10 - 0.01), abs=1e-9)
    # The last alignment image is the slice's ion image, under its own name.
    kept = tmp_path / "cut" / "0003.tif"
    assert kept.read_bytes() == b"alignment image"


def test_a_failed_alignment_stops_before_any_milling(events, monkeypatch, tmp_path):
    def failing(**kw):
        events.append(("alignment", kw["slice_number"]))
        raise ValueError("Alignment failed")

    monkeypatch.setattr(workflow, "alignment_run", failing)
    step = _step(_fib_settings(), step_type=tbt.StepType.FIB, align=True)
    experiment = _experiment(step, tmp_path, advance.StageUpdateMode.NEVER)
    with pytest.raises(ValueError, match="Alignment failed"):
        workflow.perform_step(2, 1, experiment)
    assert [e[0] for e in events] == ["stage", "alignment"]


def test_a_step_skipped_by_frequency_skips_its_hooks(events, monkeypatch, tmp_path):
    _alignment_fake(monkeypatch, events, _alignment_result(tmp_path))
    step = _step(_fib_settings(), step_type=tbt.StepType.FIB, frequency=2, align=True)
    experiment = _experiment(step, tmp_path, advance.StageUpdateMode.NEVER)
    workflow.perform_step(2, 1, experiment)  # runs on slices 1, 3, 5, ...
    assert events == []
    workflow.perform_step(3, 1, experiment)
    assert [e[0] for e in events] == ["stage", "alignment", "mill", "wd_log"]


def test_an_image_step_runs_alignment_then_its_own_image(events, monkeypatch, tmp_path):
    _alignment_fake(monkeypatch, events, _alignment_result(tmp_path))
    step = _step(_image_settings(), step_type=tbt.StepType.IMAGE, align=True)
    experiment = _experiment(step, tmp_path, advance.StageUpdateMode.NEVER)
    workflow.perform_step(3, 1, experiment)
    assert events == [
        ("stage", 3),
        ("alignment", 3),
        ("image", "cut"),
        ("wd_log", 3),
    ]
    assert not (tmp_path / "cut" / "0003.tif").exists()


def test_pattern_offset_compute_is_zero_without_an_advance_block(tmp_path):
    step = _step(_fib_settings(advance_block=None), step_type=tbt.StepType.FIB)
    experiment = _experiment(step, tmp_path, advance.StageUpdateMode.EVERY_SLICE)
    got = workflow.pattern_offset_compute(
        step=step,
        general_settings=experiment.general_settings,
        slice_number=9,
        alignment_result=None,
    )
    assert got == (0.0, 0.0)


def test_pattern_offset_compute_every_slice_is_zero(tmp_path):
    # The stage takes the whole advance, so the pattern stays put.
    step = _step(_fib_settings(), step_type=tbt.StepType.FIB)
    experiment = _experiment(step, tmp_path, advance.StageUpdateMode.EVERY_SLICE)
    got = workflow.pattern_offset_compute(
        step=step,
        general_settings=experiment.general_settings,
        slice_number=9,
        alignment_result=None,
    )
    assert got == (0.0, 0.0)


def test_alignment_run_returns_none_when_disabled(tmp_path):
    step = _step(_fib_settings(), step_type=tbt.StepType.FIB)
    experiment = _experiment(step, tmp_path, advance.StageUpdateMode.NEVER)
    got = workflow.alignment_run(
        step=step,
        general_settings=experiment.general_settings,
        microscope=None,
        slice_number=1,
    )
    assert got is None


def test_interval_mode_stops_at_the_first_stage_move(tmp_path):
    # No monkeypatching: the real stage routing raises before any motion.
    step = _step(_fib_settings(), step_type=tbt.StepType.FIB)
    experiment = _experiment(step, tmp_path, advance.StageUpdateMode.INTERVAL)
    with pytest.raises(NotImplementedError, match="interval"):
        workflow.stage.stage_slice_number(
            slice_number=2, general_settings=experiment.general_settings
        )


# --- cut face: WD and EDAX scan box follow the receding face --------------------
#
# Numbers follow the FIB-only minimum working example: t = 0.1 um, EBSD step at
# alpha = 70 deg, scan box y_start_um = -51, WD 4.56 mm. Slice 201 under `never`
# has B = 200 * 0.1 = 20 um. cos 70 = 0.3420201433, tan 70 = 2.7474774195.

COS70 = 0.3420201433
TAN70 = 2.7474774195


def _ebsd_settings():
    image = tbt.ImageSettings(
        microscope=None,
        beam=tbt.ElectronBeam(
            settings=tbt.BeamSettings(hfw_mm=0.3, working_dist_mm=4.56)
        ),
        detector=None,
        scan=None,
        bit_depth=None,
    )
    return tbt.EBSDSettings(
        image=image,
        enable_eds=False,
        scan_box=tbt.EBSDScanBox(
            x_start_um=-45.0,
            y_start_um=-51.0,
            x_size_um=80.0,
            y_size_um=89.0,
            step_size_um=0.1,
        ),
    )


def _tracked_step(operation_settings, *, step_type, box=True):
    settings = advance.CutFaceSettings(
        enabled=True,
        face_angle_deg=70.0,
        wd_per_advance=COS70,
        box_y_per_advance=-TAN70 if box else None,
    )
    return _step(operation_settings, step_type=step_type)._replace(
        name="ebsd_1", cut_face_settings=settings
    )


def _general(tmp_path, mode):
    workflow.log.create_file(tmp_path / "log.h5")
    return SimpleNamespace(
        slice_thickness_um=0.1,
        stage_update_mode=mode,
        stage_update_interval_um=None,
        exp_dir=tmp_path,
        log_filepath=tmp_path / "log.h5",
        step_count=1,
    )


def _wd_rows(tmp_path, group="01_ebsd_1"):
    with h5py.File(tmp_path / "log.h5", "r") as file:
        return file[f"{group}/Working Distance"][()]


def test_cut_face_apply_never_moves_wd_and_box(tmp_path):
    step = _tracked_step(_ebsd_settings(), step_type=tbt.StepType.EBSD)
    general = _general(tmp_path, advance.StageUpdateMode.NEVER)
    got = workflow.cut_face_apply(step=step, general_settings=general, slice_number=201)
    settings = got.step.operation_settings
    # WD +20 * cos 70 = 6.8404 um = 0.0068404 mm; box -20 * tan 70 = -54.9495 um.
    assert settings.image.beam.settings.working_dist_mm == pytest.approx(
        4.56 + 20 * COS70 * 1e-3, abs=1e-12
    )
    assert settings.scan_box.y_start_um == pytest.approx(-51.0 - 20 * TAN70, abs=1e-9)
    assert settings.scan_box.x_start_um == -45.0
    assert got.beam_advance_um == pytest.approx(20.0, abs=1e-9)
    assert got.wd_configured_mm == 4.56
    assert got.wd_predicted_mm == pytest.approx(4.56 + 20 * COS70 * 1e-3, abs=1e-12)
    assert got.box_y_start_um == pytest.approx(-51.0 - 20 * TAN70, abs=1e-9)
    # The configured step is unchanged.
    assert step.operation_settings.scan_box.y_start_um == -51.0
    assert step.operation_settings.image.beam.settings.working_dist_mm == 4.56


def test_cut_face_apply_every_slice_keeps_the_configured_values(tmp_path):
    step = _tracked_step(_ebsd_settings(), step_type=tbt.StepType.EBSD)
    general = _general(tmp_path, advance.StageUpdateMode.EVERY_SLICE)
    got = workflow.cut_face_apply(step=step, general_settings=general, slice_number=201)
    assert got.step.operation_settings.image.beam.settings.working_dist_mm == 4.56
    assert got.step.operation_settings.scan_box.y_start_um == -51.0
    assert got.beam_advance_um == 0.0
    assert got.wd_predicted_mm == 4.56


def test_cut_face_apply_face_on_image_step_moves_the_wd_one_to_one(tmp_path):
    image = _ebsd_settings().image
    step = _step(image, step_type=tbt.StepType.IMAGE)._replace(
        cut_face_settings=advance.CutFaceSettings(
            enabled=True, face_angle_deg=0.0, wd_per_advance=1.0
        )
    )
    general = _general(tmp_path, advance.StageUpdateMode.NEVER)
    got = workflow.cut_face_apply(step=step, general_settings=general, slice_number=201)
    # Face-on: +20 um of WD for 20 um of advance.
    assert got.step.operation_settings.beam.settings.working_dist_mm == pytest.approx(
        4.56 + 0.020, abs=1e-12
    )
    assert got.box_y_start_um is None


def test_cut_face_apply_untracked_step_is_unchanged(tmp_path):
    step = _step(_ebsd_settings(), step_type=tbt.StepType.EBSD)
    general = _general(tmp_path, advance.StageUpdateMode.NEVER)
    got = workflow.cut_face_apply(step=step, general_settings=general, slice_number=201)
    assert got.step is step
    assert got.wd_configured_mm == got.wd_predicted_mm == 4.56


def test_working_distance_log_writes_one_row(tmp_path):
    step = _tracked_step(_ebsd_settings(), step_type=tbt.StepType.EBSD)
    general = _general(tmp_path, advance.StageUpdateMode.NEVER)
    applied = workflow.cut_face_apply(
        step=step, general_settings=general, slice_number=201
    )
    assert workflow.working_distance_log(
        step=applied.step,
        applied=applied,
        general_settings=general,
        slice_number=201,
        wd_read_back_mm=4.5672,
    )
    (row,) = _wd_rows(tmp_path)
    assert int(row["Slice"]) == 201
    assert row["Beam Advance"] == pytest.approx(20.0, abs=1e-9)
    assert row["WD Configured"] == 4.56
    assert row["WD Predicted"] == pytest.approx(4.56 + 20 * COS70 * 1e-3, abs=1e-12)
    assert row["WD Read Back"] == 4.5672
    assert row["Face Angle"] == pytest.approx(70.0, abs=1e-12)
    assert row["Box Y Start"] == pytest.approx(-51.0 - 20 * TAN70, abs=1e-9)


def test_working_distance_log_untracked_step_has_nan_angle_and_box(tmp_path):
    step = _step(_ebsd_settings().image, step_type=tbt.StepType.IMAGE)
    general = _general(tmp_path, advance.StageUpdateMode.NEVER)
    applied = workflow.cut_face_apply(
        step=step, general_settings=general, slice_number=3
    )
    workflow.working_distance_log(
        step=step,
        applied=applied,
        general_settings=general,
        slice_number=3,
        wd_read_back_mm=4.56,
    )
    (row,) = _wd_rows(tmp_path, group="01_cut")
    assert row["WD Configured"] == row["WD Predicted"] == row["WD Read Back"] == 4.56
    assert math.isnan(row["Face Angle"])
    assert math.isnan(row["Box Y Start"])


def test_working_distance_log_skips_steps_without_image_settings(tmp_path):
    step = _step(object(), step_type=tbt.StepType.CUSTOM)
    general = _general(tmp_path, advance.StageUpdateMode.NEVER)
    applied = workflow.cut_face_apply(
        step=step, general_settings=general, slice_number=3
    )
    assert applied.wd_configured_mm is None
    assert not workflow.working_distance_log(
        step=step,
        applied=applied,
        general_settings=general,
        slice_number=3,
        wd_read_back_mm=4.56,
    )


def test_perform_step_tracks_before_alignment_and_the_map(
    events, monkeypatch, tmp_path
):
    seen = {}

    def fake_alignment(**kw):
        image = kw["step"].operation_settings.image
        seen["alignment_wd_mm"] = image.beam.settings.working_dist_mm
        events.append(("alignment", kw["slice_number"]))
        return None

    def fake_operation(operation_settings, **kw):
        seen["map_y_start_um"] = operation_settings.scan_box.y_start_um
        events.append(("operation", kw["slice_number"]))
        return True

    monkeypatch.setattr(workflow, "alignment_run", fake_alignment)
    monkeypatch.setattr(workflow, "perform_operation", fake_operation)
    step = _tracked_step(_ebsd_settings(), step_type=tbt.StepType.EBSD)
    general = _general(tmp_path, advance.StageUpdateMode.NEVER)
    experiment = tbt.ExperimentSettings(
        microscope=None,
        general_settings=general,
        step_sequence=[step],
        enable_EBSD=False,
        enable_EDS=False,
    )
    workflow.perform_step(201, 1, experiment)
    assert events == [
        ("stage", 201),
        ("alignment", 201),
        ("operation", 201),
        ("wd_log", 201),
    ]
    assert seen["alignment_wd_mm"] == pytest.approx(4.56 + 20 * COS70 * 1e-3)
    assert seen["map_y_start_um"] == pytest.approx(-51.0 - 20 * TAN70, abs=1e-9)
