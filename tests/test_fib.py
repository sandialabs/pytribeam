# python standard libraries
from pathlib import Path
from types import SimpleNamespace

# 3rd party libraries
import pytest
from PIL import Image as pil_img
import numpy as np
from skimage import filters, measure

# Local
from pytribeam.constants import Conversions
import pytribeam.types as tbt
import pytribeam.fib as fib


# ----------------
# Helper functions
# ----------------


def stream_pattern(
    microscope: tbt.Microscope,
    recipe_path: Path,
    mask_path: Path,
):

    return tbt.FIBSettings(
        microscope=microscope,
        image=ion_image(microscope=microscope),
        mill_beam=mill_beam(),
        pattern=tbt.FIBPattern(
            application="Si",
            type=tbt.FIBPatternType.SELECTED_AREA,
            geometry=tbt.FIBStreamPattern(
                dwell_us=1.0,
                repeats=3,
                recipe_file=recipe_path,
                mask_file=mask_path,
            ),
        ),
    )


def rectangle_pattern(microscope: tbt.Microscope):
    return tbt.FIBSettings(
        microscope=microscope,
        image=ion_image(microscope=microscope),
        mill_beam=mill_beam(),
        pattern=tbt.FIBPattern(
            application="Si",
            type=tbt.FIBPatternType.RECTANGLE,
            geometry=tbt.FIBRectanglePattern(
                center_um=tbt.Point(
                    x=5.11,
                    y=0.0,
                ),
                width_um=500.0,
                height_um=40.0,
                depth_um=5.0,
                scan_direction=tbt.FIBPatternScanDirection.TOP_TO_BOTTOM,
                scan_type=tbt.FIBPatternScanType.RASTER,
            ),
        ),
    )


def regular_cross_section_pattern(microscope: tbt.Microscope):
    return tbt.FIBSettings(
        microscope=microscope,
        image=ion_image(microscope=microscope),
        mill_beam=mill_beam(),
        pattern=tbt.FIBPattern(
            application="Al",
            type=tbt.FIBPatternType.REGULAR_CROSS_SECTION,
            geometry=tbt.FIBRegularCrossSection(
                center_um=tbt.Point(
                    x=5.11,
                    y=0.0,
                ),
                width_um=500.0,
                height_um=40.0,
                depth_um=5.0,
                scan_direction=tbt.FIBPatternScanDirection.TOP_TO_BOTTOM,
                scan_type=tbt.FIBPatternScanType.RASTER,
            ),
        ),
    )


def cleaning_cross_section_pattern(microscope: tbt.Microscope):
    return tbt.FIBSettings(
        microscope=microscope,
        image=ion_image(microscope=microscope),
        mill_beam=mill_beam(),
        pattern=tbt.FIBPattern(
            application="Al",
            type=tbt.FIBPatternType.CLEANING_CROSS_SECTION,
            geometry=tbt.FIBCleaningCrossSection(
                center_um=tbt.Point(
                    x=5.11,
                    y=0.0,
                ),
                width_um=500.0,
                height_um=40.0,
                depth_um=5.0,
                scan_direction=tbt.FIBPatternScanDirection.TOP_TO_BOTTOM,
                scan_type=tbt.FIBPatternScanType.RASTER,
            ),
        ),
    )


def ion_image(microscope: tbt.Microscope) -> tbt.ImageSettings:
    """helper function for test image"""
    return tbt.ImageSettings(
        microscope=microscope,
        beam=tbt.IonBeam(
            settings=tbt.BeamSettings(
                voltage_kv=5.0,
                voltage_tol_kv=0.5,
                current_na=5.0,
                current_tol_na=0.5,
                hfw_mm=0.75,
                working_dist_mm=10.021,
            ),
        ),
        detector=tbt.Detector(
            type=tbt.DetectorType.ETD,
            mode=tbt.DetectorMode.SECONDARY_ELECTRONS,
            brightness=0.2,
            contrast=0.3,
        ),
        scan=tbt.Scan(
            rotation_deg=0.0,
            dwell_time_us=1.0,
            resolution=tbt.PresetResolution.PRESET_768X512,
        ),
        bit_depth=tbt.ColorDepth.BITS_8,
    )


def mill_beam() -> tbt.Beam:
    return tbt.IonBeam(
        settings=tbt.BeamSettings(
            voltage_kv=30.0,
            voltage_tol_kv=1.5,
            current_na=51.0,
            current_tol_na=1.0,
            hfw_mm=0.75,
            working_dist_mm=15.001,
        ),
    )


def validate_box_pattern(pattern: tbt.FIBBoxPattern, fib_settings: tbt.FIBSettings):
    assert pattern.scan_direction == fib_settings.pattern.geometry.scan_direction.value
    assert pattern.scan_type == fib_settings.pattern.geometry.scan_type.value
    assert pattern.application_file == fib_settings.pattern.application
    assert pattern.center_x == pytest.approx(
        fib_settings.pattern.geometry.center_um.x * Conversions.UM_TO_M,
        abs=0.005,
    )
    assert pattern.center_y == pytest.approx(
        fib_settings.pattern.geometry.center_um.y * Conversions.UM_TO_M,
        abs=0.005,
    )
    assert pattern.depth == pytest.approx(
        fib_settings.pattern.geometry.depth_um * Conversions.UM_TO_M,
        abs=0.005,
    )
    assert pattern.width == pytest.approx(
        fib_settings.pattern.geometry.width_um * Conversions.UM_TO_M,
        abs=0.005,
    )
    assert pattern.height == pytest.approx(
        fib_settings.pattern.geometry.height_um * Conversions.UM_TO_M,
        abs=0.005,
    )
    return


# -----
# Tests
# -----

# TODO should any of these be hardware?


@pytest.mark.simulated
def test_shutter_mode(microscope):
    shutter = microscope.beams.electron_beam.protective_shutter
    shutter.mode.value = tbt.ProtectiveShutterMode.OFF
    status = shutter.mode.value
    assert status == tbt.ProtectiveShutterMode.OFF == "Off"

    fib.shutter_control(microscope=microscope)
    new_status = shutter.mode.value
    assert new_status == tbt.ProtectiveShutterMode.AUTOMATIC == "Automatic"


@pytest.mark.simulated
def test_prepare_milling(microscope):
    fib_settings = rectangle_pattern(microscope=microscope)
    fib.prepare_milling(
        microscope=microscope,
        application=fib_settings.pattern.application,
    )

    with pytest.raises(ValueError) as err:
        fib.prepare_milling(microscope=microscope, application="invalid")
    assert err.type == ValueError
    assert (
        err.value.args[0]
        == f"Invalid application file on this system, there is no patterning application with name: 'invalid'."
    )
    microscope.patterning.clear_patterns()


class TestMillOperationImagePath:
    """fib.mill_operation builds the selected-area ion image path from exp_dir.

    The microscope calls are replaced by recorders, so these tests check the
    path logic only. They import AutoScript through `types`, so they run in the
    simulated tier, not on a live microscope.
    """

    @staticmethod
    def _patch(monkeypatch):
        seen = {}
        monkeypatch.setattr(fib, "shutter_control", lambda **kw: None)
        monkeypatch.setattr(fib.img, "imaging_device", lambda **kw: None)
        monkeypatch.setattr(fib, "prepare_milling", lambda **kw: None)

        def fake_create(geometry, microscope, kwargs):
            seen["input_image_path"] = kwargs["input_image_path"]

        monkeypatch.setattr(fib, "create_pattern", fake_create)
        return seen

    @staticmethod
    def _settings(fib_settings):
        microscope = SimpleNamespace(patterning=SimpleNamespace(run=lambda: None))
        return fib_settings._replace(microscope=microscope)

    @pytest.mark.simulated
    def test_selected_area_reads_the_slice_image_from_the_step_folder(
        self, monkeypatch, tmp_path
    ):
        seen = self._patch(monkeypatch)
        step_dir = tmp_path / "mill"
        step_dir.mkdir()
        (step_dir / "0003.tif").write_bytes(b"ion image")
        fib_settings = self._settings(
            stream_pattern(None, tmp_path / "recipe.py", tmp_path / "mask.tif")
        )
        step = SimpleNamespace(name="mill")
        general = SimpleNamespace(exp_dir=tmp_path)

        fib.mill_operation(
            step=step,
            fib_settings=fib_settings,
            general_settings=general,
            slice_number=3,
        )
        assert seen["input_image_path"] == step_dir / "0003.tif"

    @pytest.mark.simulated
    def test_selected_area_without_the_image_raises(self, monkeypatch, tmp_path):
        self._patch(monkeypatch)
        fib_settings = self._settings(
            stream_pattern(None, tmp_path / "recipe.py", tmp_path / "mask.tif")
        )
        with pytest.raises(ValueError, match="was not found"):
            fib.mill_operation(
                step=SimpleNamespace(name="mill"),
                fib_settings=fib_settings,
                general_settings=SimpleNamespace(exp_dir=tmp_path),
                slice_number=3,
            )

    @pytest.mark.simulated
    def test_box_pattern_needs_no_image(self, monkeypatch, tmp_path):
        seen = self._patch(monkeypatch)
        fib_settings = self._settings(rectangle_pattern(None))
        fib.mill_operation(
            step=SimpleNamespace(name="mill"),
            fib_settings=fib_settings,
            general_settings=SimpleNamespace(exp_dir=tmp_path),
            slice_number=1,
        )
        assert seen["input_image_path"] is None


class TestPatterns:
    @pytest.mark.simulated
    def test_create_rectangle_pattern(self, microscope):
        # rectangle pattern
        fib_settings = rectangle_pattern(microscope=microscope)
        fib.prepare_milling(
            microscope=microscope,
            application=fib_settings.pattern.application,
        )
        pattern = fib.create_pattern(
            fib_settings.pattern.geometry,
            microscope=microscope,
        )
        assert isinstance(pattern, tbt.as_dynamics.RectanglePattern)
        validate_box_pattern(pattern, fib_settings)
        microscope.patterning.clear_patterns()

    @pytest.mark.simulated
    def test_create_regular_cross_section_pattern(self, microscope):
        # pattern
        fib_settings = regular_cross_section_pattern(microscope=microscope)
        fib.prepare_milling(
            microscope=microscope,
            application=fib_settings.pattern.application,
        )
        pattern = fib.create_pattern(
            fib_settings.pattern.geometry,
            microscope=microscope,
        )
        assert isinstance(pattern, tbt.as_dynamics.RegularCrossSectionPattern)
        validate_box_pattern(pattern, fib_settings)
        microscope.patterning.clear_patterns()

    @pytest.mark.simulated
    def test_create_cleaning_cross_section_pattern(self, microscope):
        # pattern
        fib_settings = cleaning_cross_section_pattern(microscope=microscope)
        fib.prepare_milling(
            microscope=microscope,
            application=fib_settings.pattern.application,
        )
        pattern = fib.create_pattern(
            fib_settings.pattern.geometry,
            microscope=microscope,
            # input_image_path=None,
        )
        assert isinstance(pattern, tbt.as_dynamics.CleaningCrossSectionPattern)
        validate_box_pattern(pattern, fib_settings)
        microscope.patterning.clear_patterns()

    @pytest.mark.simulated
    def test_create_stream_pattern(self, fib_stream_assets, microscope):
        mask_path = fib_stream_assets["mask"]
        recipe_path = fib_stream_assets["recipe"]
        img_path = fib_stream_assets["input_image"]

        # pattern
        fib_settings = stream_pattern(
            microscope=microscope, recipe_path=recipe_path, mask_path=mask_path
        )
        fib.prepare_milling(
            microscope=microscope,
            application=fib_settings.pattern.application,
        )
        pattern = fib.create_pattern(
            fib_settings.pattern.geometry,
            microscope=microscope,
            kwargs={"input_image_path": img_path},
        )
        assert isinstance(pattern, tbt.as_dynamics.StreamPattern)

        mask_path.unlink()

        microscope.patterning.clear_patterns()
