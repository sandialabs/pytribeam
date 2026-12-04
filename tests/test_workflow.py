## python standard libraries
from types import SimpleNamespace

# 3rd party libraries
import pytest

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
    ]


def test_never_fib_step_without_alignment_images_then_mills_advanced(events, tmp_path):
    # Slice 3: B = 2 * 0.05 = 0.10 um along +y, so y = 2.0 + 0.10.
    step = _step(_fib_settings(), step_type=tbt.StepType.FIB)
    experiment = _experiment(step, tmp_path, advance.StageUpdateMode.NEVER)
    workflow.perform_step(3, 1, experiment)
    assert [e[0] for e in events] == ["stage", "image", "mill"]
    assert events[-1][1] == pytest.approx((1.0, 2.10), abs=1e-9)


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
    assert [e[0] for e in events] == ["stage", "alignment", "mill"]
    assert events[-1][1] == pytest.approx((1.02, 2.0 + 0.10 - 0.01), abs=1e-9)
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
    assert [e[0] for e in events] == ["stage", "alignment", "mill"]


def test_an_image_step_runs_alignment_then_its_own_image(events, monkeypatch, tmp_path):
    _alignment_fake(monkeypatch, events, _alignment_result(tmp_path))
    step = _step(_image_settings(), step_type=tbt.StepType.IMAGE, align=True)
    experiment = _experiment(step, tmp_path, advance.StageUpdateMode.NEVER)
    workflow.perform_step(3, 1, experiment)
    assert events == [("stage", 3), ("alignment", 3), ("image", "cut")]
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
