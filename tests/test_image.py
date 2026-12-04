# python standard libraries
from types import SimpleNamespace

# 3rd party libraries
import pytest
from PIL import Image as pil_img

# Local
from pytribeam.constants import Conversions
import pytribeam.insertable_devices as devices
import pytribeam.factory as factory
import pytribeam.autofocus as af
import pytribeam.image as img
import pytribeam.log as log
import pytribeam.types as tbt
import pytribeam.utilities as ut


class TestBeam:
    @pytest.mark.simulated
    def test_beam_current(self, microscope):
        """Tests if beam currents can be correctly adjusted"""
        settings = tbt.BeamSettings()

        microscope.beams.electron_beam.beam_current.value = 5.0 * Conversions.NA_TO_A
        current_target_na = 40.0

        img.beam_current(
            tbt.ElectronBeam(settings=settings),
            microscope=microscope,
            current_na=current_target_na,
            current_tol_na=2.0,
            delay_s=0,
        )
        cc = microscope.beams.electron_beam.beam_current.value
        assert cc == current_target_na * Conversions.NA_TO_A

        current_target_na = 15.0  # overwrite
        microscope.beams.ion_beam.beam_current.value = 6.4 * Conversions.NA_TO_A
        img.beam_current(
            tbt.IonBeam(settings=settings),
            microscope=microscope,
            current_na=current_target_na,
            current_tol_na=2.0,
            delay_s=0,
        )
        ee = microscope.beams.ion_beam.beam_current.value
        assert ee == current_target_na * Conversions.NA_TO_A

    @pytest.mark.simulated
    def test_beam_dwell_time(self, microscope):
        """Tests if beam dwell time can be correctly adjusted"""
        settings = tbt.BeamSettings()

        e_beam = tbt.ElectronBeam(settings=settings)
        dwell_us = 0.120
        img.beam_dwell_time(
            beam=e_beam,
            microscope=microscope,
            dwell_us=dwell_us,
            delay_s=0.0,
        )
        assert (
            microscope.beams.electron_beam.scanning.dwell_time.value
            == dwell_us * Conversions.US_TO_S
        )

        i_beam = tbt.IonBeam(settings=settings)
        dwell_us = 20.2  # overwrite
        img.beam_dwell_time(
            beam=i_beam,
            microscope=microscope,
            dwell_us=dwell_us,
            delay_s=0.0,
        )

        assert (
            microscope.beams.ion_beam.scanning.dwell_time.value
            == dwell_us * Conversions.US_TO_S
        )

    @pytest.mark.simulated
    def test_beam_hfw(self, microscope):
        """Tests if beam horizontal field widths can be correctly adjusted"""
        settings = tbt.BeamSettings()

        microscope.beams.electron_beam.horizontal_field_width.value == 0.8
        e_beam = tbt.ElectronBeam(settings=settings)
        hfw_mm = 0.5
        img.beam_hfw(
            beam=e_beam,
            microscope=microscope,
            hfw_mm=hfw_mm,
            delay_s=0.0,
        )
        assert (
            microscope.beams.electron_beam.horizontal_field_width.value
            == hfw_mm * Conversions.MM_TO_M
        )

        microscope.beams.ion_beam.horizontal_field_width.value == 0.5
        i_beam = tbt.IonBeam(settings=settings)
        hfw_mm = 0.275  # overwrite
        img.beam_hfw(
            beam=i_beam,
            microscope=microscope,
            hfw_mm=hfw_mm,
            delay_s=0.0,
        )

        assert (
            microscope.beams.ion_beam.horizontal_field_width.value
            == hfw_mm * Conversions.MM_TO_M
        )

    @pytest.mark.simulated
    def test_beam_ready(self, microscope):
        """Tests if beam can be turned on and unblanked correctly"""
        settings = tbt.BeamSettings()

        microscope.imaging.set_active_device(tbt.Device.ELECTRON_BEAM.value)
        e_beam = factory.active_beam_with_settings(
            microscope=microscope,
        )  # generates beam with current settings

        microscope.beams.electron_beam.blank()
        microscope.beams.electron_beam.turn_off()
        assert (
            not microscope.beams.electron_beam.is_on
            and microscope.beams.electron_beam.is_blanked
        )

        img.beam_ready(e_beam, microscope, delay_s=0)

        assert (
            microscope.beams.electron_beam.is_on
            and not microscope.beams.electron_beam.is_blanked
        )

        # check we skip through code correctly when beam already on and unblanked
        img.beam_ready(e_beam, microscope, delay_s=0)
        assert (
            microscope.beams.electron_beam.is_on
            and not microscope.beams.electron_beam.is_blanked
        )

        i_beam = tbt.IonBeam(settings=settings)
        microscope.beams.ion_beam.blank()
        microscope.beams.ion_beam.turn_off()
        assert (
            not microscope.beams.ion_beam.is_on and microscope.beams.ion_beam.is_blanked
        )

        img.beam_ready(i_beam, microscope, delay_s=0)

        assert (
            microscope.beams.ion_beam.is_on and not microscope.beams.ion_beam.is_blanked
        )

    @pytest.mark.simulated
    def test_beam_scan_resolution(self, microscope):
        settings = tbt.BeamSettings()

        e_beam = tbt.ElectronBeam(settings=settings)
        microscope.beams.electron_beam.scanning.resolution.value = (
            tbt.PresetResolution.PRESET_1536X1024.value
        )
        img.beam_scan_resolution(
            beam=e_beam,
            microscope=microscope,
            resolution=tbt.PresetResolution.PRESET_1024X884,
        )
        current_res = microscope.beams.electron_beam.scanning.resolution.value
        assert current_res == "1024x884"

        i_beam = tbt.IonBeam(settings=settings)
        microscope.beams.ion_beam.scanning.resolution.value = (
            tbt.PresetResolution.PRESET_2048X1768.value
        )
        img.beam_scan_resolution(
            beam=i_beam,
            microscope=microscope,
            resolution=tbt.PresetResolution.PRESET_1536X1024,
        )
        current_res = microscope.beams.ion_beam.scanning.resolution.value
        assert current_res == "1536x1024"

        e_beam = tbt.ElectronBeam(settings=settings)
        microscope.beams.electron_beam.scanning.resolution.value = (
            tbt.PresetResolution.PRESET_1536X1024.value
        )
        target_res = tbt.Resolution(
            width=4,
            height=3,
        )
        with pytest.raises(ValueError) as err:
            img.beam_scan_resolution(
                beam=e_beam,
                microscope=microscope,
                resolution=target_res,
            )
        bb = 4
        assert err.type == ValueError
        assert (
            err.value.args[0]
            == "Requested a custom resolution of 4x3. Only preset resolutions allowed."
        )

    @pytest.mark.simulated
    def test_beam_scan_rotation(self, microscope):
        """Tests if beam scan rotation can be correctly adjusted"""
        settings = tbt.BeamSettings()

        e_beam = tbt.ElectronBeam(settings=settings)
        rotation_deg = 33.4
        img.beam_scan_rotation(
            beam=e_beam,
            microscope=microscope,
            rotation_deg=rotation_deg,
            delay_s=0.0,
        )
        assert (
            microscope.beams.electron_beam.scanning.rotation.value
            == rotation_deg * Conversions.DEG_TO_RAD
        )

        i_beam = tbt.IonBeam(settings=settings)
        rotation_deg = 53.1  # overwrite
        img.beam_scan_rotation(
            beam=i_beam,
            microscope=microscope,
            rotation_deg=rotation_deg,
            delay_s=0.0,
        )

        assert (
            microscope.beams.ion_beam.scanning.rotation.value
            == rotation_deg * Conversions.DEG_TO_RAD
        )

    @pytest.mark.simulated
    def test_beam_voltage(self, microscope):
        """Tests if beam voltages can be correctly adjusted"""
        settings = tbt.BeamSettings()

        microscope.beams.electron_beam.high_voltage.value = 5.0 * Conversions.KV_TO_V
        voltage_target_kv = 10.0

        img.beam_voltage(
            tbt.ElectronBeam(settings=settings),
            microscope=microscope,
            voltage_kv=voltage_target_kv,
            voltage_tol_kv=1.0,
            delay_s=0,
        )
        cc = microscope.beams.electron_beam.high_voltage.value
        assert cc == voltage_target_kv * Conversions.KV_TO_V

        microscope.beams.ion_beam.high_voltage.value = 2.0 * Conversions.KV_TO_V
        voltage_target_kv = 10.0  # overwrite

        img.beam_voltage(
            tbt.IonBeam(settings=settings),
            microscope=microscope,
            voltage_kv=voltage_target_kv,
            voltage_tol_kv=1.0,
            delay_s=0,
        )
        cc = microscope.beams.ion_beam.high_voltage.value
        assert cc == voltage_target_kv * Conversions.KV_TO_V

    @pytest.mark.simulated
    def test_beam_working_dist(self, microscope):
        """Tests if beam working distance can be correctly adjusted"""
        settings = tbt.BeamSettings()

        e_beam = tbt.ElectronBeam(settings=settings)
        wd_mm = 4.3
        img.beam_working_distance(
            beam=e_beam, microscope=microscope, wd_mm=wd_mm, delay_s=0.0
        )
        assert (
            microscope.beams.electron_beam.working_distance.value
            == wd_mm * Conversions.MM_TO_M
        )

        i_beam = tbt.IonBeam(settings=settings)
        wd_mm = 5.35  # overwrite
        img.beam_working_distance(
            beam=i_beam,
            microscope=microscope,
            wd_mm=wd_mm,
            delay_s=0.0,
        )

        assert (
            microscope.beams.ion_beam.working_distance.value
            == wd_mm * Conversions.MM_TO_M
        )


class TestDetector:
    @pytest.mark.simulated
    def test_detector_cb(self, microscope):
        microscope.imaging.set_active_device(tbt.Device.ELECTRON_BEAM.value)
        e_beam = factory.active_beam_with_settings(
            microscope=microscope,
        )

        ebeam = tbt.ElectronBeam(
            settings=tbt.BeamSettings(
                voltage_kv=5.0,
                current_tol_na=92.0,
                voltage_tol_kv=0.1,
                working_dist_mm=100.0,
            )
        )

        etd = tbt.Detector(
            type=tbt.DetectorType.ETD,
            mode=tbt.DetectorMode.BACKSCATTER_ELECTRONS,
            brightness=0.48,
            contrast=0.52,
        )
        microscope.detector.type.value = tbt.DetectorType.ETD.value
        microscope.detector.brightness.value = 0.3
        microscope.detector.contrast.value = 0.2

        img.detector_cb(
            microscope=microscope,
            detector_settings=etd,
            beam=ebeam,
        )

        assert microscope.detector.brightness.value == pytest.approx(0.48)
        assert microscope.detector.contrast.value == pytest.approx(0.52)

        etd2 = tbt.Detector(
            type=tbt.DetectorType.ETD,
            mode=tbt.DetectorMode.BACKSCATTER_ELECTRONS,
            brightness=None,
            contrast=None,
            auto_cb_settings=tbt.ScanArea(
                left=0.2,
                top=0.2,
                width=0.6,
                height=0.6,
            ),
        )

        img.detector_cb(
            microscope=microscope,
            detector_settings=etd2,
            beam=ebeam,
        )

        aa = microscope.detector.brightness.value
        bb = microscope.detector.contrast.value

        assert aa == pytest.approx(0.48)
        assert bb == pytest.approx(0.52)

    @pytest.mark.simulated
    def test_detector_mode(self, microscope):
        devices.device_access(microscope=microscope)

        valid_detectors = microscope.detector.type.available_values
        for detector in valid_detectors:
            img.detector_type(
                microscope=microscope,
                detector=tbt.DetectorType(detector),
            )
            assert microscope.detector.type.value == detector
            valid_modes = microscope.detector.mode.available_values
            for mode in valid_modes:
                img.detector_mode(
                    microscope=microscope,
                    detector_mode=tbt.DetectorMode(mode),
                )
                assert microscope.detector.mode.value == mode

    @pytest.mark.simulated
    def test_detector_type(self, microscope):
        devices.device_access(microscope=microscope)

        valid_detectors = microscope.detector.type.available_values
        for detector in valid_detectors:
            img.detector_type(
                microscope=microscope,
                detector=tbt.DetectorType(detector),
            )
            # custom = detector.custom_settings
            assert microscope.detector.type.value == detector


class TestAvailableDetectors:
    @staticmethod
    def _imaging_state(microscope):
        """Snapshot of the active device, detector type, and detector mode"""
        return (
            microscope.imaging.get_active_device(),
            microscope.detector.type.value,
            microscope.detector.mode.value,
        )

    @pytest.mark.simulated
    def test_get_available_detector_types(self, microscope):
        """Tests that available detector types are settable and state is restored"""
        img.set_beam_device(microscope=microscope, device=tbt.Device.ELECTRON_BEAM)
        original_state = self._imaging_state(microscope)

        for device in [tbt.Device.ELECTRON_BEAM, tbt.Device.ION_BEAM]:
            available_types = img.get_available_detector_types(
                microscope=microscope, device=device
            )
            assert self._imaging_state(microscope) == original_state

            assert len(available_types) > 0
            assert all(isinstance(dt, tbt.DetectorType) for dt in available_types)

            # every returned detector must actually be settable on that device
            img.set_beam_device(microscope=microscope, device=device)
            for dt in available_types:
                assert dt.value in microscope.detector.type.available_values
                assert img.detector_type(microscope=microscope, detector=dt)
            img.set_beam_device(microscope=microscope, device=tbt.Device.ELECTRON_BEAM)
            img.detector_type(
                microscope=microscope, detector=tbt.DetectorType(original_state[1])
            )
            img.detector_mode(
                microscope=microscope,
                detector_mode=tbt.DetectorMode(original_state[2]),
            )

        # no device given defaults to the active device
        assert img.get_available_detector_types(
            microscope=microscope
        ) == img.get_available_detector_types(
            microscope=microscope, device=tbt.Device.ELECTRON_BEAM
        )

    @pytest.mark.simulated
    def test_get_available_detector_modes(self, microscope):
        """Tests that available detector modes match each detector and state is restored"""
        img.set_beam_device(microscope=microscope, device=tbt.Device.ELECTRON_BEAM)
        original_state = self._imaging_state(microscope)

        # no detector given defaults to the active detector
        default_modes = img.get_available_detector_modes(microscope=microscope)
        assert self._imaging_state(microscope) == original_state
        assert default_modes == [
            tbt.DetectorMode(dm) for dm in microscope.detector.mode.available_values
        ]

        for dt in img.get_available_detector_types(
            microscope=microscope, device=tbt.Device.ELECTRON_BEAM
        ):
            modes = img.get_available_detector_modes(
                microscope=microscope,
                device=tbt.Device.ELECTRON_BEAM,
                detector=dt,
            )
            assert self._imaging_state(microscope) == original_state

            assert len(modes) > 0
            assert all(isinstance(dm, tbt.DetectorMode) for dm in modes)

            # every returned mode must actually be settable on that detector
            img.detector_type(microscope=microscope, detector=dt)
            for dm in modes:
                assert img.detector_mode(microscope=microscope, detector_mode=dm)
            img.detector_type(
                microscope=microscope, detector=tbt.DetectorType(original_state[1])
            )
            img.detector_mode(
                microscope=microscope,
                detector_mode=tbt.DetectorMode(original_state[2]),
            )

    @pytest.mark.simulated
    def test_get_available_insertable_detectors(self, microscope):
        """Tests that insertable detectors and their states are consistent"""
        devices.device_access(microscope=microscope)
        original_state = self._imaging_state(microscope)

        insertable = img.get_available_insertable_detectors(microscope=microscope)
        assert self._imaging_state(microscope) == original_state
        insertable_states = img.get_available_insertable_detector_states(
            microscope=microscope
        )
        assert self._imaging_state(microscope) == original_state

        available_types = img.get_available_detector_types(
            microscope=microscope, device=tbt.Device.ELECTRON_BEAM
        )
        for dt in insertable:
            assert isinstance(dt, tbt.DetectorType)
            assert dt in available_types
        assert tbt.DetectorType.ETD not in insertable

        # the states function reports on the same detectors, in the same order
        assert [dt for dt, _ in insertable_states] == insertable
        for _, state in insertable_states:
            assert isinstance(state, tbt.RetractableDeviceState)
            assert state != tbt.RetractableDeviceState.STATIONARY

    @pytest.mark.simulated
    def test_detector_settings_restored_after_a_failure(self, microscope):
        """The device and detector are restored even when the probe raises"""
        img.set_beam_device(microscope=microscope, device=tbt.Device.ELECTRON_BEAM)
        original_state = self._imaging_state(microscope)

        with pytest.raises(RuntimeError, match="probe failed"):
            with img.detector_settings_restored(microscope, tbt.Device.ION_BEAM):
                # change what a probe changes, then fail part way through
                ion_types = microscope.detector.type.available_values
                img.detector_type(
                    microscope=microscope, detector=tbt.DetectorType(ion_types[-1])
                )
                raise RuntimeError("probe failed")

        assert self._imaging_state(microscope) == original_state

    @pytest.mark.simulated
    def test_detector_settings_restored_reports_a_failed_restore(
        self, microscope, monkeypatch
    ):
        """A restore that fails raises RestoreError instead of passing silently"""
        img.set_beam_device(microscope=microscope, device=tbt.Device.ELECTRON_BEAM)
        original_state = self._imaging_state(microscope)
        real_set_beam_device = img.set_beam_device
        calls = {"n": 0}

        def fail_on_restore(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 2:  # the first call switches; the second restores
                raise RuntimeError("device busy")
            return real_set_beam_device(*args, **kwargs)

        monkeypatch.setattr(img, "set_beam_device", fail_on_restore)
        with pytest.raises(img.RestoreError, match="device busy"):
            with img.detector_settings_restored(microscope, tbt.Device.ION_BEAM):
                pass
        monkeypatch.setattr(img, "set_beam_device", real_set_beam_device)
        real_set_beam_device(microscope, tbt.Device(original_state[0]))

    @pytest.mark.simulated
    def test_detector_settings_restored_keeps_the_probe_error(
        self, microscope, monkeypatch
    ):
        """If the probe and the restore both fail, the probe's error is raised
        and the restore failure is warned about"""
        img.set_beam_device(microscope=microscope, device=tbt.Device.ELECTRON_BEAM)
        original_state = self._imaging_state(microscope)
        real_set_beam_device = img.set_beam_device
        calls = {"n": 0}

        def fail_on_restore(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("device busy")
            return real_set_beam_device(*args, **kwargs)

        monkeypatch.setattr(img, "set_beam_device", fail_on_restore)
        with pytest.warns(UserWarning, match="Could not restore the device"):
            with pytest.raises(RuntimeError, match="probe failed"):
                with img.detector_settings_restored(microscope, tbt.Device.ION_BEAM):
                    raise RuntimeError("probe failed")
        monkeypatch.setattr(img, "set_beam_device", real_set_beam_device)
        real_set_beam_device(microscope, tbt.Device(original_state[0]))

    @pytest.mark.hardware
    def test_get_available_insertable_detectors_cbs(self, microscope):
        """Tests that the CBS detector is reported as insertable on hardware"""
        devices.device_access(microscope=microscope)

        insertable = img.get_available_insertable_detectors(microscope=microscope)
        assert tbt.DetectorType.CBS in insertable

        insertable_states = dict(
            img.get_available_insertable_detector_states(microscope=microscope)
        )
        assert tbt.DetectorType.CBS in insertable_states


class TestSetImagingDevice:
    @pytest.mark.simulated
    def test_set_beam_device(self, microscope):
        devices.device_access(microscope=microscope)
        microscope.imaging.set_active_device(tbt.Device.ELECTRON_BEAM.value)
        assert microscope.imaging.get_active_device() == tbt.Device.ELECTRON_BEAM.value

        img.set_beam_device(
            microscope=microscope,
            device=tbt.Device.ION_BEAM,
        )
        assert microscope.imaging.get_active_device() == tbt.Device.ION_BEAM.value

    @pytest.mark.simulated
    def test_set_view(self, microscope):
        settings = tbt.BeamSettings()

        microscope.imaging.set_active_view(2)

        e_beam = tbt.ElectronBeam(settings=settings)
        img.set_view(microscope=microscope, quad=e_beam.default_view)
        assert microscope.imaging.get_active_view() == tbt.ElectronBeam.default_view

        i_beam = tbt.IonBeam(settings=settings)
        img.set_view(microscope=microscope, quad=i_beam.default_view)
        assert microscope.imaging.get_active_view() == tbt.IonBeam.default_view

        img.set_view(microscope=microscope, quad=tbt.ViewQuad.LOWER_RIGHT)
        assert microscope.imaging.get_active_view() == 4

    @pytest.mark.simulated
    def test_set_device(self, microscope):
        devices.device_access(microscope=microscope)
        img.set_beam_device(microscope=microscope, device=tbt.Device.ELECTRON_BEAM)
        assert microscope.imaging.get_active_device() == tbt.Device.ELECTRON_BEAM.value

        img.set_beam_device(microscope=microscope, device=tbt.Device.ION_BEAM)
        assert microscope.imaging.get_active_device() == tbt.Device.ION_BEAM.value


class TestCollectImage:
    @pytest.mark.simulated
    def test_collect_single_image(self, config_factory, microscope):
        ## Preset resolution

        # read config
        test_file = config_factory("image_config.yml")
        temp_image_path = test_file.parent.joinpath("test_image.tif")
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

        # create image object
        image_object = factory.image(
            microscope=microscope,
            step_settings=image_step_settings,
            yml_format=yml_format,
            step_name=image_step_name,
        )

        # call the function
        img.collect_single_image(
            save_path=temp_image_path,
            img_settings=image_object,
        )

        # get dims of image to check
        assert microscope.detector.type.value == tbt.DetectorType.ETD.value
        assert (
            microscope.detector.mode.value == tbt.DetectorMode.SECONDARY_ELECTRONS.value
        )
        assert microscope.beams.electron_beam.scanning.rotation.value == pytest.approx(
            180.0 * Conversions.DEG_TO_RAD
        )

        with pil_img.open(str(temp_image_path)) as stnd_img:
            assert stnd_img.width == 768
            assert stnd_img.height == 512

    def test_collect_single_image_custom_resolution(self, config_factory, microscope):
        # read config
        test_file = config_factory("image_config_custom_resolution.yml")
        temp_image_path = test_file.parent.joinpath("test_image_custom_resolution.tif")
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

        # create image object
        image_object = factory.image(
            microscope=microscope,
            step_settings=image_step_settings,
            yml_format=yml_format,
            step_name=image_step_name,
        )

        # call the function
        img.collect_single_image(
            save_path=temp_image_path,
            img_settings=image_object,
        )

        # get dims of image to check
        assert microscope.detector.type.value == tbt.DetectorType.ETD.value
        assert (
            microscope.detector.mode.value == tbt.DetectorMode.SECONDARY_ELECTRONS.value
        )
        assert microscope.beams.electron_beam.scanning.rotation.value == pytest.approx(
            180.0 * Conversions.DEG_TO_RAD
        )

        with pil_img.open(str(temp_image_path)) as stnd_img:
            assert stnd_img.width == 400
            assert stnd_img.height == 800

    ### the main methods of the file
    @pytest.mark.hardware
    def test_collect_single_image_insertable(self, config_factory, microscope):
        # read config
        test_file = config_factory("image_insertable_config.yml")
        temp_image_path = test_file.parent.joinpath("test_image_insertable.tif")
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

        # create image object
        image_object = factory.image(
            microscope=microscope,
            step_settings=image_step_settings,
            step_name=image_step_name,
            yml_format=yml_format,
        )
        # check test_file doesn't exist

        devices.retract_all_devices(
            microscope=microscope, enable_EBSD=False, enable_EDS=False
        )

        # call the function
        img.collect_single_image(
            save_path=temp_image_path,
            img_settings=image_object,
        )

        # check correct detector settings were used
        assert microscope.detector.type.value == tbt.DetectorType.CBS.value
        assert microscope.detector.mode.value == tbt.DetectorMode.ALL.value
        assert microscope.beams.electron_beam.scanning.rotation.value == pytest.approx(
            0.0 * Conversions.DEG_TO_RAD
        )
        devices.retract_all_devices(
            microscope=microscope, enable_EBSD=False, enable_EDS=False
        )

        # get dims of image to check
        with pil_img.open(str(temp_image_path)) as stnd_img:
            assert stnd_img.width == 3072
            assert stnd_img.height == 2048

    # TODO this test
    def test_collect_multiple_images(self):
        pass


class TestAutofocusApply:
    """image.autofocus_apply: guess, log, and WD hand-off (autofocus.run faked).

    t = 0.05 um, stage_update_mode never, k = 0.5, configured WD 4.0 mm.
    The fake routine reports guess + 0.004 mm. Slice n has B_n = (n - 1) t.
    """

    @staticmethod
    def _run(monkeypatch, temp_dir, wd_guess):
        guesses = []

        def fake_run(**kwargs):
            guess = kwargs["guess_wd_mm"]
            guesses.append(guess)
            assert kwargs["beam_name"] == "electron"
            return af.AutofocusResult(
                af.AutofocusMethod.SOBEL_BOUNDED,
                guess,
                guess + 0.004,
                guess + 0.004,
                1.0,
                2.0,
                9,
                0,
                False,
            )

        monkeypatch.setattr(img.autofocus, "run", fake_run)
        monkeypatch.setattr(img, "set_view", lambda **kwargs: None)
        monkeypatch.setattr(img, "prepare_imaging", lambda **kwargs: None)
        general = SimpleNamespace(
            slice_thickness_um=0.05,
            stage_update_mode=tbt.StageUpdateMode.NEVER,
            stage_update_interval_um=None,
            log_filepath=temp_dir.joinpath("af.h5"),
        )
        log.create_file(general.log_filepath)
        step = SimpleNamespace(
            number=2,
            name="sem",
            autofocus_settings=af.AutofocusSettings(
                True,
                af.AutofocusMethod.SOBEL_BOUNDED,
                af.SobelBoundedSettings(wd_guess=wd_guess, wd_change_per_advance=0.5),
            ),
        )
        settings = tbt.ImageSettings(
            microscope=None,
            beam=tbt.ElectronBeam(settings=tbt.BeamSettings(working_dist_mm=4.0)),
            detector=None,
            scan=None,
            bit_depth=None,
        )
        found = [
            img.autofocus_apply(
                step=step,
                image_settings=settings,
                general_settings=general,
                slice_number=n,
            ).beam.settings.working_dist_mm
            for n in (1, 2, 3)
        ]
        return guesses, found

    @pytest.mark.simulated
    def test_nominal_plus_advance(self, monkeypatch, temp_dir):
        guesses, found = self._run(
            monkeypatch, temp_dir, af.WDGuess.NOMINAL_PLUS_ADVANCE
        )
        # Slice 1 guesses the configured WD (the old block added one t here).
        assert guesses == pytest.approx([4.0, 4.000025, 4.00005], abs=1e-12)
        assert found == pytest.approx([4.004, 4.004025, 4.00405], abs=1e-12)

    @pytest.mark.simulated
    def test_previous_plus_advance_warns_and_uses_nominal_without_a_log(
        self, monkeypatch, temp_dir
    ):
        def unreadable(**kwargs):
            raise OSError("log is locked")

        monkeypatch.setattr(img.log, "autofocus_rows", unreadable)
        with pytest.warns(UserWarning, match="Using nominal_plus_advance"):
            guesses, _ = self._run(
                monkeypatch, temp_dir, af.WDGuess.PREVIOUS_PLUS_ADVANCE
            )
        # Every guess is nominal + k * B_n: 4.0, 4.000025, 4.00005 mm.
        assert guesses == pytest.approx([4.0, 4.000025, 4.00005], abs=1e-12)

    @pytest.mark.simulated
    def test_previous_plus_advance_reads_the_log(self, monkeypatch, temp_dir):
        guesses, _ = self._run(monkeypatch, temp_dir, af.WDGuess.PREVIOUS_PLUS_ADVANCE)
        # Each guess is the last logged WD plus k * 0.05 um = 0.000025 mm.
        assert guesses == pytest.approx([4.0, 4.004025, 4.00805], abs=1e-12)
