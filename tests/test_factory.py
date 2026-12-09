## python standard libraries
from pathlib import Path
import platform
import time
import copy
import math
from types import SimpleNamespace
import warnings

# 3rd party libraries
import pytest
from schema import SchemaError
import numpy as np

# Local
import pytribeam.advance as adv
import pytribeam.constants as cs
from pytribeam.constants import Conversions
import pytribeam.insertable_devices as devices
import pytribeam.factory as factory
import pytribeam.image as img
import pytribeam.stage as stage
import pytribeam.types as tbt
import pytribeam.utilities as ut


class TestBeamObjectType:
    @pytest.mark.simulated
    def test_beam_object_type(self):
        assert factory.beam_object_type(tbt.BeamType.ELECTRON) == tbt.ElectronBeam
        assert factory.beam_object_type(tbt.BeamType.ION) == tbt.IonBeam

    @pytest.mark.simulated
    def test_beam_object_type_invalid(self):
        with pytest.raises(ValueError):
            factory.beam_object_type("test")


class TestActiveSettings:
    @pytest.mark.laser_hardware
    def test_active_laser_settings(self, microscope):
        """tests reading of active laser settings and its component functions"""
        factory.active_laser_settings(microscope=microscope)

    @pytest.mark.simulated
    def test_active_imaging_device_electron(self, microscope):
        microscope.imaging.set_active_device(1)
        assert (
            factory.active_imaging_device(microscope=microscope).type
            == tbt.BeamType.ELECTRON
        )

    @pytest.mark.simulated
    def test_active_imaging_device_ion(self, microscope):
        microscope.imaging.set_active_device(2)
        assert (
            factory.active_imaging_device(microscope=microscope).type
            == tbt.BeamType.ION
        )

    @pytest.mark.hardware
    def test_active_imaging_device_invalid(self, microscope):
        active_device = microscope.imaging.get_active_device()
        microscope.imaging.set_active_device(3)
        with pytest.raises(ValueError):
            factory.active_imaging_device(microscope=microscope)
        microscope.imaging.set_active_device(active_device)

    @pytest.mark.simulated
    def test_zero_brightness_and_contrast_round_trip(self, microscope):
        """Detector settings read from the microscope pass validation, even at
        brightness and contrast 0, which the microscope can hold"""
        microscope.imaging.set_active_device(tbt.Device.ELECTRON_BEAM.value)
        original = (
            microscope.detector.brightness.value,
            microscope.detector.contrast.value,
        )
        try:
            microscope.detector.brightness.value = 0.0
            microscope.detector.contrast.value = 0.0
            found = factory.active_detector_settings(microscope=microscope)
            assert (found.brightness, found.contrast) == (0.0, 0.0)

            settings = {
                "type": found.type.value,
                "mode": found.mode.value,
                "brightness": float(found.brightness),
                "contrast": float(found.contrast),
                "auto_cb": {"left": None, "top": None, "width": None, "height": None},
            }
            factory.validate_detector_settings(
                microscope=microscope,
                beam_type=tbt.BeamType.ELECTRON,
                settings=settings,
                yml_format=tbt.YMLFormatVersion.V_1_0,
                step_name="round_trip",
            )
        finally:
            microscope.detector.brightness.value = original[0]
            microscope.detector.contrast.value = original[1]

    @pytest.mark.simulated
    def test_beam_settings_at_a_limit_round_trip(self):
        """Settings read at a limit pass validation: readback is not rounded.

        On a real tool the HFW was at its 3.2263976 mm maximum; rounded to six
        places it read back as 3.226398 mm, above the maximum, and the
        microscope's own setting was refused.
        """

        def reading(value, low, high):
            return SimpleNamespace(
                value=value, limits=SimpleNamespace(min=low, max=high)
            )

        hfw_max_m = 3.2263976 * Conversions.MM_TO_M
        electron_beam = SimpleNamespace(
            high_voltage=reading(5000.0, 350.0, 30000.0),
            beam_current=reading(1.6e-9, 1e-12, 4e-7),
            horizontal_field_width=reading(hfw_max_m, 1e-7, hfw_max_m),
            working_distance=reading(4.0e-3, 1e-3, 5e-2),
            angular_correction=SimpleNamespace(
                dynamic_focus=SimpleNamespace(is_on=False),
                tilt_correction=SimpleNamespace(is_on=False),
            ),
        )
        microscope = SimpleNamespace(
            beams=SimpleNamespace(electron_beam=electron_beam),
            imaging=SimpleNamespace(
                get_active_device=lambda: tbt.Device.ELECTRON_BEAM.value
            ),
        )

        found = factory.active_beam_with_settings(microscope=microscope)
        assert found.settings.hfw_mm == pytest.approx(3.2263976, rel=1e-12)
        assert found.settings.hfw_mm <= hfw_max_m * Conversions.M_TO_MM

        s = found.settings
        factory.validate_beam_settings(
            microscope=microscope,
            beam_type=tbt.BeamType.ELECTRON,
            settings={
                "type": "electron",
                "voltage_kv": s.voltage_kv,
                "voltage_tol_kv": s.voltage_tol_kv,
                "current_na": s.current_na,
                "current_tol_na": s.current_tol_na,
                "hfw_mm": s.hfw_mm,
                "working_dist_mm": s.working_dist_mm,
                "dynamic_focus": s.dynamic_focus,
                "tilt_correction": s.tilt_correction,
            },
            yml_format=tbt.YMLFormatVersion.V_1_0,
            step_name="round_trip",
        )

    @pytest.mark.simulated
    def test_hfw_at_its_maximum_round_trips_on_the_simulator(self, microscope):
        """Set the HFW to the simulator's own maximum, read the settings back,
        and validate them: the reading must not be pushed past the limit."""
        microscope.imaging.set_active_device(tbt.Device.ELECTRON_BEAM.value)
        hfw = microscope.beams.electron_beam.horizontal_field_width
        original = hfw.value
        try:
            hfw.value = hfw.limits.max
            s = factory.active_beam_with_settings(microscope=microscope).settings
            factory.validate_beam_settings(
                microscope=microscope,
                beam_type=tbt.BeamType.ELECTRON,
                settings={
                    "type": "electron",
                    "voltage_kv": s.voltage_kv,
                    "voltage_tol_kv": s.voltage_tol_kv,
                    "current_na": s.current_na,
                    "current_tol_na": s.current_tol_na,
                    "hfw_mm": s.hfw_mm,
                    "working_dist_mm": s.working_dist_mm,
                    "dynamic_focus": s.dynamic_focus,
                    "tilt_correction": s.tilt_correction,
                },
                yml_format=tbt.YMLFormatVersion.V_1_0,
                step_name="round_trip",
            )
        finally:
            hfw.value = original

    @pytest.mark.simulated
    def test_unavailable_detector_mode_is_replaced(self):
        """A mode the detector does not offer (e.g. "None") is reported as the
        detector's first available mode, with a warning"""

        def setting(value, available=()):
            return SimpleNamespace(value=value, available_values=list(available))

        microscope = SimpleNamespace(
            detector=SimpleNamespace(
                type=setting(tbt.DetectorType.TLD.value),
                mode=setting(
                    tbt.DetectorMode.NONE.value,
                    [tbt.DetectorMode.SECONDARY_ELECTRONS.value],
                ),
                brightness=setting(0.5),
                contrast=setting(0.4),
            )
        )
        with pytest.warns(UserWarning, match="is not available"):
            found = factory.active_detector_settings(microscope=microscope)
        assert found.mode == tbt.DetectorMode.SECONDARY_ELECTRONS

        # an available mode is reported as it is, without a warning
        microscope.detector.mode.value = tbt.DetectorMode.SECONDARY_ELECTRONS.value
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            assert (
                factory.active_detector_settings(microscope=microscope).mode
                == tbt.DetectorMode.SECONDARY_ELECTRONS
            )

    @pytest.mark.simulated
    def test_active_image_settings(self, microscope):
        """tests active image settings and its component functions, including:
        factory.active_beam_with_settings()
        factory.active_detector_settings()
        factory.active_scan_settings()"""

        # beam
        microscope.imaging.set_active_device(tbt.Device.ELECTRON_BEAM.value)
        microscope.beams.electron_beam.high_voltage.value = 5.0 * Conversions.KV_TO_V
        microscope.beams.electron_beam.beam_current.value = 10.0 * Conversions.NA_TO_A
        microscope.beams.electron_beam.horizontal_field_width.value = (
            0.9 * Conversions.MM_TO_M
        )
        microscope.beams.electron_beam.working_distance.value = (
            4.1 * Conversions.MM_TO_M
        )
        found_beam = factory.active_beam_with_settings(microscope=microscope)

        known_beam = tbt.ElectronBeam(
            settings=tbt.BeamSettings(
                voltage_kv=5.0,
                current_na=10.0,
                hfw_mm=0.9,
                working_dist_mm=4.1,
                voltage_tol_kv=cs.Constants().voltage_tol_ratio * 5.0,
                current_tol_na=cs.Constants().current_tol_ratio * 10.0,
            )
        )
        assert found_beam.settings.voltage_kv == pytest.approx(
            known_beam.settings.voltage_kv
        )
        assert found_beam.settings.current_na == pytest.approx(
            known_beam.settings.current_na
        )
        assert found_beam.settings.hfw_mm == pytest.approx(known_beam.settings.hfw_mm)
        assert found_beam.settings.working_dist_mm == pytest.approx(
            known_beam.settings.working_dist_mm
        )
        assert found_beam.settings.voltage_tol_kv == pytest.approx(
            known_beam.settings.voltage_tol_kv
        )
        assert found_beam.settings.current_tol_na == pytest.approx(
            known_beam.settings.current_tol_na
        )

        # detector
        microscope.detector.type.value = tbt.DetectorType.ETD.value
        microscope.detector.mode.value = tbt.DetectorMode.SECONDARY_ELECTRONS.value
        microscope.detector.brightness.value = 0.32
        microscope.detector.contrast.value = 0.21
        known_detector = tbt.Detector(
            type=tbt.DetectorType.ETD.value,
            mode=tbt.DetectorMode.SECONDARY_ELECTRONS.value,
            brightness=0.32,
            contrast=0.21,
            auto_cb_settings=tbt.ScanArea(
                left=None,
                top=None,
                width=None,
                height=None,
            ),
            custom_settings=None,
        )
        found_detector = factory.active_detector_settings(microscope=microscope)

        assert found_detector.type.value == pytest.approx(known_detector.type)
        assert found_detector.mode.value == pytest.approx(known_detector.mode)
        assert found_detector.brightness == pytest.approx(known_detector.brightness)
        assert found_detector.contrast == pytest.approx(known_detector.contrast)
        assert found_detector.auto_cb_settings.left == pytest.approx(
            known_detector.auto_cb_settings.left
        )

        # scanning
        microscope.beams.electron_beam.scanning.rotation.value = (
            30.0 * Conversions.DEG_TO_RAD
        )
        microscope.beams.electron_beam.scanning.dwell_time.value = (
            1.0 * Conversions.US_TO_S
        )
        microscope.beams.electron_beam.scanning.resolution.value = (
            tbt.PresetResolution.PRESET_1024X884.value
        )
        known_scan = tbt.Scan(
            rotation_deg=30.0,
            dwell_time_us=1.0,
            resolution="1024x884",
            # mode=mode,
        )
        found_scan = factory.active_scan_settings(microscope=microscope)

        assert found_scan.rotation_deg == pytest.approx(known_scan.rotation_deg)
        assert found_scan.dwell_time_us == pytest.approx(known_scan.dwell_time_us)
        assert found_scan.dwell_time_us == pytest.approx(known_scan.dwell_time_us)

        # all together

        found_settings = factory.active_image_settings(microscope=microscope)
        assert found_settings.bit_depth.value == tbt.ColorDepth.BITS_8

    @pytest.mark.simulated
    def test_active_stage_position(self, safe_microscope):
        """tests active stage position"""
        stage.coordinate_system(
            microscope=safe_microscope, mode=tbt.StageCoordinateSystem.RAW
        )

        x_m, y_m, z_m = 0.0011, 0.0022, 0.0033
        r_rad, t_rad = np.pi / 2, np.pi / 6
        destination = tbt.StagePositionEncoder(
            x=x_m, y=y_m, z=z_m, r=r_rad, t=t_rad, coordinate_system="Raw"
        )
        safe_microscope.specimen.stage.absolute_move(target_position=destination)

        found_pos = factory.active_stage_position_settings(microscope=safe_microscope)

        known_pos = safe_microscope.specimen.stage.current_position

        assert found_pos.x_mm == pytest.approx(known_pos.x * Conversions.M_TO_MM)
        assert found_pos.y_mm == pytest.approx(known_pos.y * Conversions.M_TO_MM)
        assert found_pos.z_mm == pytest.approx(known_pos.z * Conversions.M_TO_MM)
        assert found_pos.r_deg == pytest.approx(known_pos.r * Conversions.RAD_TO_DEG)
        assert found_pos.t_deg == pytest.approx(known_pos.t * Conversions.RAD_TO_DEG)

        large_r_pos = tbt.StagePositionUser(
            x_mm=0.0,
            y_mm=0.0,
            z_mm=0.0,
            t_deg=0.0,
            r_deg=181.0,
        )
        safe_microscope.specimen.stage.absolute_move(
            target_position=stage.user_to_encoder_position(large_r_pos)
        )
        found_pos = factory.active_stage_position_settings(microscope=safe_microscope)

        assert found_pos.r_deg == pytest.approx(-179.0)

        safe_microscope.specimen.stage.home()


class TestStepFactory:
    @pytest.fixture
    def general_settings(self, config_factory):
        # read config
        test_file = config_factory("general_config.yml")
        yml_version = 1.0
        yml_format = ut.yml_format(version=yml_version)
        db = ut.yml_to_dict(
            yml_path_file=test_file,
            version=yml_version,
            required_keys=(
                "general",
                "config_file_version",
            ),
        )

        general_db = ut.general_settings(db, yml_format=yml_format)

        general_settings = factory.general(
            general_db=general_db,
            yml_format=yml_format,
        )
        return general_settings

    @pytest.mark.simulated
    def test_general(self, general_settings):
        known_settings = tbt.GeneralSettings(
            yml_version=1.0,
            slice_thickness_um=2.0,
            max_slice_number=400,
            pre_tilt_deg=36.0,
            sectioning_axis=tbt.SectioningAxis.Z,
            stage_tolerance=tbt.StageTolerance(
                translational_um=0.5,
                angular_deg=0.02,
            ),
            connection=tbt.MicroscopeConnection(
                host="localhost",
                # port=None,
            ),
            EBSD_OEM=tbt.ExternalDeviceOEM.NONE,
            EDS_OEM=tbt.ExternalDeviceOEM.NONE,
            exp_dir=general_settings.exp_dir,
            h5_log_name="log",
            step_count=1,
        )

        assert general_settings.slice_thickness_um == pytest.approx(
            known_settings.slice_thickness_um
        )
        assert general_settings.max_slice_number == known_settings.max_slice_number
        assert general_settings.pre_tilt_deg == pytest.approx(
            known_settings.pre_tilt_deg
        )
        assert general_settings.sectioning_axis == known_settings.sectioning_axis
        assert general_settings.stage_tolerance.translational_um == pytest.approx(
            known_settings.stage_tolerance.translational_um
        )
        assert general_settings.stage_tolerance.angular_deg == pytest.approx(
            known_settings.stage_tolerance.angular_deg
        )
        assert general_settings.connection.host == known_settings.connection.host
        assert general_settings.connection.port == known_settings.connection.port
        assert general_settings.EBSD_OEM == known_settings.EBSD_OEM
        assert general_settings.EDS_OEM == known_settings.EDS_OEM
        assert general_settings.exp_dir == known_settings.exp_dir
        assert general_settings.h5_log_name == known_settings.h5_log_name
        assert general_settings.step_count == known_settings.step_count

    @pytest.mark.simulated
    def test_image(self, config_factory, general_settings, microscope):
        # read config
        test_file = config_factory("image_config.yml")
        yml_version = 1.0
        yml_format = ut.yml_format(version=yml_version)
        db = ut.yml_to_dict(
            yml_path_file=test_file,
            version=yml_version,
            required_keys=(
                "general",
                "config_file_version",
            ),
        )
        # get image step settings
        image_step_name, image_step_settings = ut.step_settings(
            db,
            step_number_key="step_number",
            step_number_val=1,
            yml_format=yml_format,
        )

        ## create image object
        image_object = factory.image(
            microscope=microscope,
            step_settings=image_step_settings,
            step_name=image_step_name,
            yml_format=yml_format,
        )

        assert image_object.beam.type == tbt.BeamType.ELECTRON
        assert image_object.beam.settings.current_na == pytest.approx(6.4)
        assert image_object.beam.settings.current_tol_na == pytest.approx(0.3)
        assert image_object.bit_depth == tbt.ColorDepth.BITS_8
        assert image_object.bit_depth == 8
        assert image_object.detector.auto_cb_settings.height == None
        assert image_object.scan.resolution.value == "768x512"
        assert image_object.scan.resolution == tbt.PresetResolution.PRESET_768X512

        # Make sure the Step function matched the above object
        step_image_object = factory.step(
            microscope=microscope,
            step_name=image_step_name,
            step_settings=image_step_settings,
            general_settings=general_settings,
            yml_format=yml_format,
        )
        assert image_object == step_image_object.operation_settings

        new_db = copy.deepcopy(image_step_settings)
        new_db["beam"]["voltage_kv"] = 900.0
        new_db["beam"]["voltage_tol_kv"] = -10

        with pytest.raises(SchemaError) as err:
            image_object = factory.image(
                microscope=microscope,
                step_settings=new_db,
                yml_format=yml_format,
                step_name=image_step_name,
            )
        assert err.type == SchemaError
        assert (
            err.value.args[0]
            == f"In step '{image_step_name}', requested voltage of '900.0' kV not within limits of 0.0 kV and 30.0 kV."
        )
        # overwrite
        voltage_tol_vals = [-10.0, 10, "str"]
        for val in voltage_tol_vals:
            new_db = copy.deepcopy(image_step_settings)
            new_db["beam"]["voltage_tol_kv"] = val
            with pytest.raises(SchemaError) as err:
                image_object = factory.image(
                    microscope=microscope,
                    step_settings=new_db,
                    yml_format=yml_format,
                    step_name=image_step_name,
                )
            assert err.type == SchemaError
            assert (
                err.value.args[0]
                == f"In step '{image_step_name}', requested voltage tolerance of '{val}' kV must be a positive float (greater than 0)."
            )

    @pytest.mark.simulated
    def test_ebsd(self, config_factory, general_settings, microscope):
        # read config
        test_file = config_factory("ebsd_config.yml")
        yml_version = 1.0
        yml_format = ut.yml_format(version=yml_version)
        db = ut.yml_to_dict(
            yml_path_file=test_file,
            version=yml_version,
            required_keys=(
                "general",
                "config_file_version",
            ),
        )
        # get image step settings
        ebsd_step_name, ebsd_step_settings = ut.step_settings(
            db,
            step_number_key="step_number",
            step_number_val=1,
            yml_format=yml_format,
        )

        ## create image object
        ebsd_object = factory.ebsd(
            microscope=microscope,
            step_settings=ebsd_step_settings,
            step_name=ebsd_step_name,
            yml_format=yml_format,
        )

        assert ebsd_object.image.beam.settings.tilt_correction == True

        # Make sure the Step function matched the above object
        step_ebsd_object = factory.step(
            microscope=microscope,
            step_name=ebsd_step_name,
            step_settings=ebsd_step_settings,
            general_settings=general_settings,
            yml_format=yml_format,
        )
        assert ebsd_object == step_ebsd_object.operation_settings

    @pytest.mark.simulated
    def test_eds(self, config_factory, general_settings, microscope):
        # read config
        test_file = config_factory("eds_config.yml")
        yml_version = 1.0
        yml_format = ut.yml_format(version=yml_version)
        db = ut.yml_to_dict(
            yml_path_file=test_file,
            version=yml_version,
            required_keys=(
                "general",
                "config_file_version",
            ),
        )
        # get image step settings
        eds_step_name, eds_step_settings = ut.step_settings(
            db,
            step_number_key="step_number",
            step_number_val=1,
            yml_format=yml_format,
        )

        ## create image object
        eds_object = factory.eds(
            microscope=microscope,
            step_settings=eds_step_settings,
            step_name=eds_step_name,
            yml_format=yml_format,
        )

        assert eds_object.enable_eds == True

        # Make sure the Step function matched the above object
        step_eds_object = factory.step(
            microscope=microscope,
            step_name=eds_step_name,
            step_settings=eds_step_settings,
            general_settings=general_settings,
            yml_format=yml_format,
        )
        assert eds_object == step_eds_object.operation_settings

    @pytest.mark.simulated
    def test_laser(self, config_factory, general_settings, microscope):
        # read config
        test_file = config_factory("laser_config.yml")
        yml_version = 1.0
        yml_format = ut.yml_format(version=yml_version)
        db = ut.yml_to_dict(
            yml_path_file=test_file,
            version=yml_version,
            required_keys=(
                "general",
                "config_file_version",
            ),
        )
        # get image step settings
        laser_step_name, laser_step_settings = ut.step_settings(
            db,
            step_number_key="step_number",
            step_number_val=1,
            yml_format=yml_format,
        )

        ## create image object
        found_laser = factory.laser(
            microscope=microscope,
            step_settings=laser_step_settings,
            step_name=laser_step_name,
            yml_format=yml_format,
        )

        known_laser = tbt.LaserSettings(
            microscope=microscope,
            pulse=tbt.LaserPulse(
                wavelength_nm=tbt.LaserWavelength.NM_515,
                divider=2,
                energy_uj=5.0,
                polarization=tbt.LaserPolarization.VERTICAL,
            ),
            objective_position_mm=2.5,
            beam_shift_um=tbt.Point(
                x=0.0,
                y=0.0,
            ),
            pattern=tbt.LaserPattern(
                mode=tbt.LaserPatternMode.FINE,
                rotation_deg=0.0,
                pulses_per_pixel=2,
                geometry=tbt.LaserBoxPattern(
                    passes=3,
                    size_x_um=200.0,
                    size_y_um=100.0,
                    pitch_x_um=2.0,
                    pitch_y_um=3.0,
                    scan_type=tbt.LaserScanType.SERPENTINE,
                    coordinate_ref=tbt.CoordinateReference.UPPER_CENTER,
                ),
            ),
        )

        # test pulse
        assert found_laser.pulse.wavelength_nm == known_laser.pulse.wavelength_nm
        assert found_laser.pulse.divider == known_laser.pulse.divider
        assert found_laser.pulse.energy_uj == pytest.approx(known_laser.pulse.energy_uj)
        assert found_laser.pulse.polarization == known_laser.pulse.polarization

        # test optics
        assert found_laser.objective_position_mm == pytest.approx(
            known_laser.objective_position_mm
        )
        assert found_laser.beam_shift_um.x == pytest.approx(known_laser.beam_shift_um.x)
        assert found_laser.beam_shift_um.y == pytest.approx(known_laser.beam_shift_um.y)

        # test pattern
        # general
        assert found_laser.pattern.rotation_deg == pytest.approx(
            known_laser.pattern.rotation_deg
        )
        assert found_laser.pattern.mode == known_laser.pattern.mode
        assert found_laser.pattern.pulses_per_pixel == pytest.approx(
            known_laser.pattern.pulses_per_pixel
        )
        assert found_laser.pattern.pixel_dwell_ms == pytest.approx(
            known_laser.pattern.pixel_dwell_ms
        )

        # box
        assert (
            found_laser.pattern.geometry.passes == known_laser.pattern.geometry.passes
        )
        assert found_laser.pattern.geometry.size_x_um == pytest.approx(
            known_laser.pattern.geometry.size_x_um
        )
        assert found_laser.pattern.geometry.size_y_um == pytest.approx(
            known_laser.pattern.geometry.size_y_um
        )
        assert found_laser.pattern.geometry.pitch_x_um == pytest.approx(
            known_laser.pattern.geometry.pitch_x_um
        )
        assert found_laser.pattern.geometry.pitch_y_um == pytest.approx(
            known_laser.pattern.geometry.pitch_y_um
        )
        assert (
            found_laser.pattern.geometry.scan_type
            == known_laser.pattern.geometry.scan_type
        )
        assert (
            found_laser.pattern.geometry.coordinate_ref
            == known_laser.pattern.geometry.coordinate_ref
        )

        # Make sure the Step function matched the above object
        step_laser_object = factory.step(
            microscope=microscope,
            step_name=laser_step_name,
            step_settings=laser_step_settings,
            general_settings=general_settings,
            yml_format=yml_format,
        )
        assert found_laser == step_laser_object.operation_settings

    @pytest.mark.simulated
    def test_fib(self, config_factory, general_settings, microscope):
        # read config
        test_file = config_factory("fib_config.yml")
        yml_version = 1.0
        yml_format = ut.yml_format(version=yml_version)
        db = ut.yml_to_dict(
            yml_path_file=test_file,
            version=yml_version,
            required_keys=(
                "general",
                "config_file_version",
            ),
        )
        # get image step settings
        fib_step_name, fib_step_settings = ut.step_settings(
            db,
            step_number_key="step_number",
            step_number_val=1,
            yml_format=yml_format,
        )

        ## create image object
        found_fib = factory.fib(
            microscope=microscope,
            step_settings=fib_step_settings,
            step_name=fib_step_name,
            yml_format=yml_format,
        )

        known_fib = tbt.FIBSettings(
            microscope=microscope,
            image=tbt.ImageSettings(
                microscope=microscope,
                beam=tbt.IonBeam(
                    settings=tbt.BeamSettings(
                        voltage_kv=5.0,
                        voltage_tol_kv=0.5,
                        current_na=6.4,
                        current_tol_na=0.3,
                        hfw_mm=0.75,
                        working_dist_mm=10.021,
                        dynamic_focus=False,
                        tilt_correction=False,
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
            ),
            mill_beam=tbt.IonBeam(
                settings=tbt.BeamSettings(
                    voltage_kv=10.0,
                    voltage_tol_kv=1.0,
                    current_na=0.03,
                    current_tol_na=1.0,
                    hfw_mm=0.75,
                    working_dist_mm=15.001,
                    dynamic_focus=False,
                    tilt_correction=False,
                ),
            ),
            pattern=tbt.FIBPattern(
                application="Al",
                type=tbt.FIBPatternType.RECTANGLE,
                geometry=tbt.FIBRectanglePattern(
                    center_um=tbt.Point(x=5.11, y=0.0),
                    width_um=500.0,
                    height_um=40.0,
                    depth_um=1.0,
                    scan_direction=tbt.FIBPatternScanDirection.BOTTOM_TO_TOP,
                    scan_type=tbt.FIBPatternScanType.SERPENTINE,
                ),
            ),
        )

        # image beam check
        assert found_fib.image.beam.settings.voltage_kv == pytest.approx(
            known_fib.image.beam.settings.voltage_kv
        )
        assert found_fib.image.beam.settings.voltage_tol_kv == pytest.approx(
            known_fib.image.beam.settings.voltage_tol_kv
        )
        assert found_fib.image.beam.settings.current_na == pytest.approx(
            known_fib.image.beam.settings.current_na
        )
        assert found_fib.image.beam.settings.current_tol_na == pytest.approx(
            known_fib.image.beam.settings.current_tol_na
        )

        # image scan scheck
        assert found_fib.image.scan.rotation_deg == pytest.approx(
            known_fib.image.scan.rotation_deg
        )
        assert found_fib.image.scan.dwell_time_us == pytest.approx(
            known_fib.image.scan.dwell_time_us
        )
        assert found_fib.image.scan.resolution == known_fib.image.scan.resolution

        # image detector check
        assert found_fib.image.detector.mode == pytest.approx(
            known_fib.image.detector.mode
        )
        assert found_fib.image.detector.type == pytest.approx(
            known_fib.image.detector.type
        )
        assert found_fib.image.detector.contrast == pytest.approx(
            known_fib.image.detector.contrast
        )
        assert found_fib.image.detector.brightness == pytest.approx(
            known_fib.image.detector.brightness
        )

        # mill beam check
        assert found_fib.mill_beam.settings.voltage_kv == pytest.approx(
            known_fib.mill_beam.settings.voltage_kv
        )
        assert found_fib.mill_beam.settings.voltage_tol_kv == pytest.approx(
            known_fib.mill_beam.settings.voltage_tol_kv
        )
        assert found_fib.mill_beam.settings.current_na == pytest.approx(
            known_fib.mill_beam.settings.current_na
        )
        assert found_fib.mill_beam.settings.current_tol_na == pytest.approx(
            known_fib.mill_beam.settings.current_tol_na
        )

        # pattern check
        assert found_fib.pattern.application == known_fib.pattern.application
        assert found_fib.pattern.type == known_fib.pattern.type
        assert found_fib.pattern.geometry.center_um.x == pytest.approx(
            known_fib.pattern.geometry.center_um.x
        )
        assert found_fib.pattern.geometry.center_um.y == pytest.approx(
            known_fib.pattern.geometry.center_um.y
        )
        assert found_fib.pattern.geometry.width_um == pytest.approx(
            known_fib.pattern.geometry.width_um
        )
        assert found_fib.pattern.geometry.height_um == pytest.approx(
            known_fib.pattern.geometry.height_um
        )
        assert found_fib.pattern.geometry.depth_um == pytest.approx(
            known_fib.pattern.geometry.depth_um
        )
        assert (
            found_fib.pattern.geometry.scan_direction
            == known_fib.pattern.geometry.scan_direction
        )
        assert (
            found_fib.pattern.geometry.scan_type == known_fib.pattern.geometry.scan_type
        )

        # Make sure the Step function matched the above object
        step_fib_object = factory.step(
            microscope=microscope,
            step_name=fib_step_name,
            step_settings=fib_step_settings,
            general_settings=general_settings,
            yml_format=yml_format,
        )
        # factory.step attaches mill.pattern.advance; a 1.0 file with
        # every_slice gets the default PatternAdvance() (y, +1, 0 slices).
        assert step_fib_object.operation_settings.pattern.advance == (
            tbt.PatternAdvance()
        )
        assert found_fib == step_fib_object.operation_settings._replace(
            pattern=step_fib_object.operation_settings.pattern._replace(advance=None)
        )

    @pytest.mark.simulated
    def test_custom(self, config_factory, tmp_path, general_settings, microscope):
        # read config
        custom_script_path = tmp_path / "custom_script.py"
        custom_script_path.write_text(
            'if __name__ == "__main__":\n\tprint("Hello World!")\n', encoding="utf-8"
        )
        test_file = config_factory(
            "custom_config.yml",
            overrides={
                "steps": {"custom_test": {"script_path": str(custom_script_path)}}
            },
        )
        yml_version = 1.0
        yml_format = ut.yml_format(version=yml_version)
        db = ut.yml_to_dict(
            yml_path_file=test_file,
            version=yml_version,
            required_keys=(
                "general",
                "config_file_version",
            ),
        )

        custom_step_name, custom_step_settings = ut.step_settings(
            db, step_number_key="step_number", step_number_val=1, yml_format=yml_format
        )

        ## create custom object
        custom_object = factory.custom(
            microscope=microscope,
            step_settings=custom_step_settings,
            step_name=custom_step_name,
            yml_format=yml_format,
        )

        custom_object.executable_path == Path(
            "C:/Program Files/Enthought/Python/envs/AutoScript/python.exe"
        )
        custom_object.script_path == custom_script_path

        # Make sure the Step function matched the above object
        step_custom_object = factory.step(
            microscope=microscope,
            step_name=custom_step_name,
            step_settings=custom_step_settings,
            general_settings=general_settings,
            yml_format=yml_format,
        )
        assert custom_object == step_custom_object.operation_settings


class TestLimits:
    @pytest.mark.simulated
    def test_stage_limits(self, microscope):
        assert factory.stage_limits(microscope)

    @pytest.mark.simulated
    def test_beam_limits_ion(self, microscope):
        specified_beam = factory.beam_object_type(tbt.BeamType.ION)(
            settings=tbt.BeamSettings()
        )
        selected_beam = ut.beam_type(specified_beam, microscope)
        assert factory.beam_limits(selected_beam, tbt.BeamType.ION)

    @pytest.mark.simulated
    def test_beam_limits_electron(self, microscope):
        specified_beam = factory.beam_object_type(tbt.BeamType.ELECTRON)(
            settings=tbt.BeamSettings()
        )
        selected_beam = ut.beam_type(specified_beam, microscope)
        assert factory.beam_limits(selected_beam, tbt.BeamType.ELECTRON)

    @pytest.mark.simulated
    def test_scan_limits_electron(self, microscope):
        specified_beam = factory.beam_object_type(tbt.BeamType.ELECTRON)(
            settings=tbt.BeamSettings()
        )
        selected_beam = ut.beam_type(specified_beam, microscope)
        assert factory.scan_limits(selected_beam)

    @pytest.mark.simulated
    def test_scan_limits_ion(self, microscope):
        specified_beam = factory.beam_object_type(tbt.BeamType.ION)(
            settings=tbt.BeamSettings()
        )
        selected_beam = ut.beam_type(specified_beam, microscope)
        assert factory.scan_limits(selected_beam)


# ----------------------------------------------------------------------
# config_file_version 1.3: stage update modes, alignment, autofocus, advance
# ----------------------------------------------------------------------


def _v13_load(config_factory, name, overrides, version=1.3):
    """Write a named config with overrides and parse its general section."""
    overrides = copy.deepcopy(overrides)
    overrides.setdefault("config_file_version", version)
    path = config_factory(name, overrides=overrides)
    yml_format = ut.yml_format(version=version)
    db = ut.yml_to_dict(
        yml_path_file=path,
        version=version,
        required_keys=("general", "config_file_version"),
    )
    general_db = ut.general_settings(db, yml_format=yml_format)
    general_settings = factory.general(general_db=general_db, yml_format=yml_format)
    return db, yml_format, general_settings


def _v13_step(microscope, db, yml_format, general_settings, step_number=1):
    step_name, step_settings = ut.step_settings(
        db,
        step_number_key="step_number",
        step_number_val=step_number,
        yml_format=yml_format,
    )
    return factory.step(
        microscope=microscope,
        step_name=step_name,
        step_settings=step_settings,
        general_settings=general_settings,
        yml_format=yml_format,
    )


def _v13_refs(tmp_path):
    image_path = tmp_path / "ref.tif"
    patch_path = tmp_path / "patch.tif"
    image_path.write_bytes(b"x")
    patch_path.write_bytes(b"x")
    return {
        "enabled": True,
        "reference_image_path": str(image_path),
        "reference_patch_path": str(patch_path),
    }


class TestBeamShiftLimit:
    """factory.beam_shift_limit_um reads AutoScript beam_shift.limits (meters)."""

    @staticmethod
    def _limits_um(microscope):
        return {
            name: factory.beam_shift_limit_um(
                microscope=microscope, beam=beam_type(settings=None)
            )
            for name, beam_type in (
                ("electron", tbt.ElectronBeam),
                ("ion", tbt.IonBeam),
            )
        }

    @pytest.mark.simulated
    def test_simulator_limit_is_one_meter(self, microscope):
        # The simulator reports +/- 1 m on both axes of both beams (user, 2026-12-03).
        for name, limit_um in self._limits_um(microscope).items():
            assert limit_um == pytest.approx(1.0e6, rel=1e-9), name

    @pytest.mark.hardware
    def test_hardware_limit_is_tens_of_microns(self, microscope):
        # User-reported values: about +/- 50 um (electron), +/- 25 um (ion).
        # Paste this line back to record the measured values.
        limits_um = self._limits_um(microscope)
        print(f"beam_shift limits: {limits_um} um")
        for name, limit_um in limits_um.items():
            assert 1.0 <= limit_um <= 1000.0, name


class TestConfigVersion13:
    @pytest.mark.simulated
    def test_general_default_mode_is_every_slice(self, config_factory):
        _, _, gs = _v13_load(config_factory, "general_config.yml", {})
        assert gs.yml_version == 1.3
        assert gs.stage_update_mode == tbt.StageUpdateMode.EVERY_SLICE
        assert gs.stage_update_interval_um is None
        assert gs.EDAX_settings is None  # omitted block: no EDAX connection

    @pytest.mark.simulated
    def test_general_never(self, config_factory):
        _, _, gs = _v13_load(
            config_factory,
            "general_config.yml",
            {"general": {"stage_update_mode": "never"}},
        )
        assert gs.stage_update_mode == tbt.StageUpdateMode.NEVER

    @pytest.mark.simulated
    def test_general_interval_is_rejected_at_validation(self, config_factory):
        # slice_thickness_um is 2.0 in the base config; 10 um is 5 slices. The
        # value parses, but no stage move exists for it, so validation stops it
        # before any slice runs.
        with pytest.raises(ValueError, match="'interval' is not supported yet"):
            _v13_load(
                config_factory,
                "general_config.yml",
                {
                    "general": {
                        "stage_update_mode": "interval",
                        "stage_update_interval_um": 10.0,
                    }
                },
            )

    @pytest.mark.simulated
    def test_general_interval_not_multiple(self, config_factory):
        with pytest.raises(ValueError, match="whole multiple"):
            _v13_load(
                config_factory,
                "general_config.yml",
                {
                    "general": {
                        "stage_update_mode": "interval",
                        "stage_update_interval_um": 3.0,
                    }
                },
            )

    @pytest.mark.simulated
    @pytest.mark.parametrize("version", [1.0, 1.3])
    def test_fib_ss_axis_rejected(self, config_factory, version):
        with pytest.raises(ValueError, match="FIB_SS"):
            _v13_load(
                config_factory,
                "general_config.yml",
                {"general": {"sectioning_axis": "FIB_SS"}},
                version=version,
            )

    @pytest.mark.simulated
    def test_pre_1_3_file_rejects_new_general_keys(self, config_factory):
        with pytest.raises(ValueError, match="require config_file_version 1.3"):
            _v13_load(
                config_factory,
                "general_config.yml",
                {"general": {"stage_update_mode": "never"}},
                version=1.2,
            )

    @pytest.mark.simulated
    def test_edax_oem_requires_edax_settings(self, config_factory):
        with pytest.raises(ValueError, match="EDAX_settings is required"):
            _v13_load(
                config_factory,
                "general_config.yml",
                {"general": {"EBSD_OEM": "EDAX"}},
            )

    @pytest.mark.simulated
    def test_image_run_autofocus_rejected(self, config_factory, microscope):
        db, fmt, gs = _v13_load(
            config_factory,
            "general_config.yml",
            {"steps": {"image_test": {"beam": {"run_autofocus": True}}}},
        )
        with pytest.raises(ValueError, match="step_general.autofocus"):
            _v13_step(microscope, db, fmt, gs)

    @pytest.mark.simulated
    def test_image_hooks_default_disabled(self, config_factory, microscope):
        db, fmt, gs = _v13_load(config_factory, "general_config.yml", {})
        step = _v13_step(microscope, db, fmt, gs)
        assert step.alignment_settings.enabled is False
        assert step.autofocus_settings.enabled is False

    @pytest.mark.simulated
    def test_image_autofocus_rejects_removed_wd_change_per_advance(
        self, config_factory, microscope
    ):
        # Removed in 1.3 (decision 53): the predicted cut-face WD is the guess.
        db, fmt, gs = _v13_load(
            config_factory,
            "general_config.yml",
            {
                "steps": {
                    "image_test": {
                        "step_general": {
                            "autofocus": {
                                "enabled": True,
                                "method": "sobel_bounded",
                                "wd_change_per_advance": 1.0,
                            }
                        }
                    }
                }
            },
        )
        with pytest.raises(ValueError, match="unknown keys"):
            _v13_step(microscope, db, fmt, gs)

    @pytest.mark.simulated
    def test_y_axis_never_tracks_the_stage_y_face(self, config_factory, microscope):
        # Y- with zero pre-tilt and T = 20 deg: alpha = 70 deg, cos 70 = 0.34202.
        db, fmt, gs = _v13_load(
            config_factory,
            "general_config.yml",
            {
                "general": {
                    "sectioning_axis": "Y-",
                    "pre_tilt_deg": 0.0,
                    "stage_update_mode": "never",
                },
                "steps": {
                    "image_test": {
                        "step_general": {
                            "stage": {"initial_position": {"t_deg": 20.0}},
                            "autofocus": {"enabled": True, "method": "sobel_bounded"},
                        }
                    }
                },
            },
        )
        step = _v13_step(microscope, db, fmt, gs)
        assert step.autofocus_settings.enabled is True
        assert step.cut_face_settings.wd_per_advance == pytest.approx(
            0.3420201433, abs=1e-9
        )

    @pytest.mark.simulated
    @pytest.mark.parametrize(
        "general, match",
        [
            (
                {"sectioning_axis": "Y-", "stage_update_mode": "never"},
                "needs pre_tilt_deg 0.0",
            ),
            (
                {"sectioning_axis": "Y-", "stage_update_mode": "every_slice"},
                "needs pre_tilt_deg 0.0",
            ),
            (
                {"sectioning_axis": "X+", "stage_update_mode": "never"},
                "not implemented",
            ),
        ],
    )
    def test_y_axis_rules_reject_bad_combinations(self, config_factory, general, match):
        with pytest.raises(ValueError, match=match):
            _v13_load(config_factory, "general_config.yml", {"general": general})

    @pytest.mark.simulated
    @pytest.mark.parametrize("mode", ["every_slice", "never"])
    def test_y_neg_axis_is_accepted_with_zero_pre_tilt_in_every_mode(
        self, config_factory, mode
    ):
        _, _, gs = _v13_load(
            config_factory,
            "general_config.yml",
            {
                "general": {
                    "sectioning_axis": "Y-",
                    "pre_tilt_deg": 0.0,
                    "stage_update_mode": mode,
                }
            },
        )
        assert gs.sectioning_axis == tbt.SectioningAxis.Y_NEG
        assert gs.stage_update_mode.value == mode

    @pytest.mark.simulated
    def test_y_pos_axis_is_not_implemented(self, config_factory):
        with pytest.raises(ValueError, match="'Y\\+' is not implemented"):
            _v13_load(
                config_factory,
                "general_config.yml",
                {"general": {"sectioning_axis": "Y+", "pre_tilt_deg": 0.0}},
            )

    @pytest.mark.simulated
    def test_image_alignment_uses_physical_beam_shift_limit(
        self, config_factory, microscope, tmp_path
    ):
        db, fmt, gs = _v13_load(
            config_factory,
            "general_config.yml",
            {
                "steps": {
                    "image_test": {"step_general": {"alignment": _v13_refs(tmp_path)}}
                }
            },
        )
        step = _v13_step(microscope, db, fmt, gs)
        limit_um = step.alignment_settings.max_beam_shift_um
        # Paste this line back: it reports the simulator's electron beam-shift limit.
        print(f"electron beam_shift limit: {limit_um:.6g} um")
        assert limit_um > 0
        assert step.alignment_settings.use_pattern_shift is False

    @pytest.mark.simulated
    def test_image_alignment_above_physical_limit(
        self, config_factory, microscope, tmp_path
    ):
        # Read the limit first: the simulator reports 1e6 um, so no fixed
        # number is safely above it on every machine.
        db, fmt, gs = _v13_load(
            config_factory,
            "general_config.yml",
            {
                "steps": {
                    "image_test": {"step_general": {"alignment": _v13_refs(tmp_path)}}
                }
            },
        )
        limit_um = _v13_step(
            microscope, db, fmt, gs
        ).alignment_settings.max_beam_shift_um

        def _with_limit(value_um):
            refs = dict(_v13_refs(tmp_path), max_beam_shift_um=value_um)
            return _v13_load(
                config_factory,
                "general_config.yml",
                {"steps": {"image_test": {"step_general": {"alignment": refs}}}},
            )

        # Equal to the limit is allowed; 1 percent above it is an error.
        step = _v13_step(microscope, *_with_limit(limit_um))
        assert step.alignment_settings.max_beam_shift_um == pytest.approx(limit_um)
        with pytest.raises(ValueError, match="physical beam-shift limit"):
            _v13_step(microscope, *_with_limit(limit_um * 1.01))

    @pytest.mark.simulated
    def test_fib_never_requires_advance(self, config_factory, microscope):
        db, fmt, gs = _v13_load(
            config_factory,
            "fib_config.yml",
            {"general": {"stage_update_mode": "never"}},
        )
        with pytest.raises(ValueError, match="advance is required"):
            _v13_step(microscope, db, fmt, gs)

    @pytest.mark.simulated
    def test_fib_never_with_advance(self, config_factory, microscope):
        db, fmt, gs = _v13_load(
            config_factory,
            "fib_config.yml",
            {
                "general": {"stage_update_mode": "never"},
                "steps": {
                    "fib_test": {
                        "mill": {"pattern": {"advance": {"axis": "y", "sign": -1}}}
                    }
                },
            },
        )
        step = _v13_step(microscope, db, fmt, gs)
        assert step.operation_settings.pattern.advance == tbt.PatternAdvance(
            axis=tbt.PatternAxis.Y, sign=-1
        )

    @pytest.mark.simulated
    def test_fib_autofocus_rejected(self, config_factory, microscope):
        db, fmt, gs = _v13_load(
            config_factory,
            "fib_config.yml",
            {
                "steps": {
                    "fib_test": {
                        "step_general": {
                            "autofocus": {"enabled": True, "method": "sobel_bounded"}
                        }
                    }
                }
            },
        )
        with pytest.raises(ValueError, match="autofocus is enabled on a fib step"):
            _v13_step(microscope, db, fmt, gs)

    @pytest.mark.simulated
    def test_pre_1_3_fib_rejects_advance(self, config_factory, microscope):
        db, fmt, gs = _v13_load(
            config_factory,
            "fib_config.yml",
            {"steps": {"fib_test": {"mill": {"pattern": {"advance": {"axis": "y"}}}}}},
            version=1.0,
        )
        with pytest.raises(ValueError, match="require config_file_version 1.3"):
            _v13_step(microscope, db, fmt, gs)


# --- step_general.track_cut_face (config 1.3) -----------------------------------


def _cut_face_image(value, **general):
    step_general = {} if value is _ABSENT else {"track_cut_face": value}
    return {
        "general": general,
        "steps": {"image_test": {"step_general": step_general}},
    }


_ABSENT = object()


class TestTrackCutFace:
    @pytest.mark.simulated
    def test_electron_image_step_tracks_by_default(self, config_factory, microscope):
        # Base: Z, pre-tilt 36, T 0, fsl_mill: alpha = 36 deg, cos 36 = 0.80902.
        db, fmt, gs = _v13_load(
            config_factory,
            "general_config.yml",
            _cut_face_image(_ABSENT, stage_update_mode="never"),
        )
        settings = _v13_step(microscope, db, fmt, gs).cut_face_settings
        assert settings.enabled is True
        assert settings.face_angle_deg == pytest.approx(36.0, abs=1e-9)
        assert settings.wd_per_advance == pytest.approx(0.8090169944, abs=1e-9)
        assert settings.box_y_per_advance is None

    @pytest.mark.simulated
    def test_opt_out(self, config_factory, microscope):
        db, fmt, gs = _v13_load(
            config_factory,
            "general_config.yml",
            _cut_face_image(False, stage_update_mode="never"),
        )
        settings = _v13_step(microscope, db, fmt, gs).cut_face_settings
        assert settings.enabled is False
        assert settings.wd_per_advance == 0.0

    @pytest.mark.simulated
    def test_every_slice_tracks_with_zero_correction(self, config_factory, microscope):
        db, fmt, gs = _v13_load(config_factory, "general_config.yml", {})
        settings = _v13_step(microscope, db, fmt, gs).cut_face_settings
        assert settings.enabled is True
        assert settings.wd_per_advance == 0.0

    @pytest.mark.simulated
    @pytest.mark.parametrize("value", [1, "yes"])
    def test_bad_value_fails_validation(self, config_factory, microscope, value):
        db, fmt, gs = _v13_load(
            config_factory, "general_config.yml", _cut_face_image(value)
        )
        with pytest.raises(ValueError, match="track_cut_face must be true or false"):
            _v13_step(microscope, db, fmt, gs)

    @pytest.mark.simulated
    def test_autofocus_runs_on_top_of_the_prediction(self, config_factory, microscope):
        overrides = _cut_face_image(_ABSENT, stage_update_mode="never")
        overrides["steps"]["image_test"]["step_general"]["autofocus"] = {
            "enabled": True,
            "method": "sobel_bounded",
        }
        db, fmt, gs = _v13_load(config_factory, "general_config.yml", overrides)
        step = _v13_step(microscope, db, fmt, gs)
        assert step.autofocus_settings.enabled is True
        assert step.cut_face_settings.enabled is True

    @pytest.mark.simulated
    def test_version_1_2_rejects_the_key(self, config_factory):
        overrides = _cut_face_image(True)
        overrides["config_file_version"] = 1.2
        path = config_factory("general_config.yml", overrides=overrides)
        yml_format = ut.yml_format(version=1.2)
        db = ut.yml_to_dict(
            yml_path_file=path,
            version=1.2,
            required_keys=("general", "config_file_version"),
        )
        general_settings = factory.general(
            general_db=ut.general_settings(db, yml_format=yml_format),
            yml_format=yml_format,
        )
        step_name, step_settings = ut.step_settings(
            db, step_number_key="step_number", step_number_val=1, yml_format=yml_format
        )
        with pytest.raises(ValueError, match="require config_file_version 1.3"):
            factory.step(
                microscope=None,
                step_name=step_name,
                step_settings=step_settings,
                general_settings=general_settings,
                yml_format=yml_format,
            )


def _mwe_general(oem=tbt.ExternalDeviceOEM.EDAX, mode=adv.StageUpdateMode.NEVER):
    # The fields `cut_face_settings` reads, as in fib_mwe/config.yml.
    return SimpleNamespace(
        sectioning_axis=tbt.SectioningAxis.Z,
        pre_tilt_deg=36.0,
        EBSD_OEM=oem,
        stage_update_mode=mode,
    )


def _mwe_ebsd(beam=None):
    image = tbt.ImageSettings(
        microscope=None,
        beam=beam or tbt.ElectronBeam(settings=tbt.BeamSettings(working_dist_mm=4.56)),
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


def _mwe_stage(t_deg=34.0, side=tbt.RotationSide.FSL_MILL):
    return tbt.StageSettings(
        microscope=None,
        initial_position=tbt.StagePositionUser(
            x_mm=-5.251425, y_mm=5.19408, z_mm=5.79025, r_deg=65.100861, t_deg=t_deg
        ),
        pretilt_angle_deg=36.0,
        sectioning_axis=tbt.SectioningAxis.Z,
        rotation_side=side,
    )


def _mwe_cut_face(value=None, **overrides):
    values = dict(
        value=value,
        general_settings=_mwe_general(),
        step_name="ebsd_1",
        step_type=tbt.StepType.EBSD,
        operation_settings=_mwe_ebsd(),
        stage_settings=_mwe_stage(),
    )
    values.update(overrides)
    return factory.cut_face_settings(**values)


class TestCutFaceGeometry:
    """`factory.cut_face_settings` against the minimum working example."""

    @pytest.mark.simulated
    def test_mwe_ebsd_step_matches_the_email_numbers(self):
        # alpha = 36 + 34 = 70 deg: WD cos 70 = 0.34202, box -tan 70 = -2.74748.
        got = _mwe_cut_face()
        assert got.enabled is True
        assert got.face_angle_deg == pytest.approx(70.0, abs=1e-9)
        assert got.wd_per_advance == pytest.approx(0.3420201433, abs=1e-9)
        assert got.box_y_per_advance == pytest.approx(-2.7474774195, abs=1e-9)

    @pytest.mark.simulated
    def test_box_sign_minus_one_flips_the_box_shift(self):
        # Temporary hardware toggle: -1 moves the box toward +y.
        got = _mwe_cut_face(box_sign=-1)
        assert got.box_y_per_advance == pytest.approx(2.7474774195, abs=1e-9)
        assert got.wd_per_advance == _mwe_cut_face().wd_per_advance

    def test_bad_box_sign_is_rejected(self):
        with pytest.raises(ValueError, match="edax_box_sign must be 1 or -1"):
            _mwe_cut_face(box_sign=2)

    def test_oxford_tracks_the_wd_without_a_box(self):
        got = _mwe_cut_face(general_settings=_mwe_general(tbt.ExternalDeviceOEM.OXFORD))
        assert got.wd_per_advance == pytest.approx(0.3420201433, abs=1e-9)
        assert got.box_y_per_advance is None

    @pytest.mark.simulated
    def test_ion_beam_is_not_tracked_by_default(self):
        ion = _mwe_ebsd(
            beam=tbt.IonBeam(settings=tbt.BeamSettings(working_dist_mm=16.5))
        )
        assert _mwe_cut_face(operation_settings=ion).enabled is False

    @pytest.mark.simulated
    def test_ion_beam_cannot_opt_in(self):
        ion = _mwe_ebsd(
            beam=tbt.IonBeam(settings=tbt.BeamSettings(working_dist_mm=16.5))
        )
        with pytest.raises(ValueError, match="image with the electron beam"):
            _mwe_cut_face(True, operation_settings=ion)

    @pytest.mark.simulated
    @pytest.mark.parametrize("step_type", [tbt.StepType.FIB, tbt.StepType.CUSTOM])
    def test_other_steps_are_not_tracked_and_cannot_opt_in(self, step_type):
        assert _mwe_cut_face(step_type=step_type).enabled is False
        with pytest.raises(ValueError, match="look at the cut face"):
            _mwe_cut_face(True, step_type=step_type)

    @pytest.mark.simulated
    def test_ebeam_normal_has_no_geometry(self):
        with pytest.raises(ValueError, match="track_cut_face: false"):
            _mwe_cut_face(stage_settings=_mwe_stage(side=tbt.RotationSide.EBEAM_NORMAL))

    @pytest.mark.simulated
    def test_ebeam_normal_is_fine_with_every_slice(self):
        got = _mwe_cut_face(
            general_settings=_mwe_general(mode=adv.StageUpdateMode.EVERY_SLICE),
            stage_settings=_mwe_stage(side=tbt.RotationSide.EBEAM_NORMAL),
        )
        assert got.enabled is True
        assert got.wd_per_advance == 0.0

    @pytest.mark.simulated
    def test_edge_on_box_is_rejected(self):
        # alpha = 36 + 54 = 90 deg: the face plane contains the beam.
        with pytest.raises(ValueError, match="edge-on|cannot see"):
            _mwe_cut_face(stage_settings=_mwe_stage(t_deg=54.0))

    @pytest.mark.simulated
    def test_hidden_face_is_rejected(self):
        # alpha = 36 + 60 = 96 deg.
        with pytest.raises(ValueError, match="cannot see the cut face"):
            _mwe_cut_face(stage_settings=_mwe_stage(t_deg=60.0))

    @pytest.mark.simulated
    def test_negative_angle_box_is_rejected(self):
        # fib_mill at T = 34: alpha = -36 + 34 = -2 deg.
        with pytest.raises(ValueError, match="positive face angle"):
            _mwe_cut_face(stage_settings=_mwe_stage(side=tbt.RotationSide.FIB_MILL))

    @pytest.mark.simulated
    def test_negative_angle_without_a_box_tracks_the_wd(self):
        got = _mwe_cut_face(
            general_settings=_mwe_general(tbt.ExternalDeviceOEM.OXFORD),
            stage_settings=_mwe_stage(side=tbt.RotationSide.FIB_MILL),
        )
        assert got.face_angle_deg == pytest.approx(-2.0, abs=1e-9)
        assert got.wd_per_advance == pytest.approx(
            math.cos(math.radians(2.0)), abs=1e-12
        )

    @pytest.mark.simulated
    def test_opt_out_returns_off(self):
        assert _mwe_cut_face(False) == adv.CutFaceSettings()
