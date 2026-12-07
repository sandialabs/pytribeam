# python standard libraries
from types import SimpleNamespace

# 3rd party libraries
import pytest

# Local
import pytribeam.insertable_devices as devices
import pytribeam.factory as factory
import pytribeam.image as img
import pytribeam.types as tbt
import pytribeam.utilities as ut
import pytribeam.stage as stage


# ----------------
# Helper functions
# ----------------


def prepare_stage_test_tilt(
    microscope: tbt.Microscope,
    stage_tolerance: tbt.StageTolerance,
    degree: float,
):
    """Helper function for hardware testing that homes stage and goes to requested tilt angle in degrees"""
    assert (
        devices.retract_all_devices(
            microscope=microscope,
            enable_EBSD=True,
            enable_EDS=True,
        )
        == True
    )
    stage.home_stage(microscope=microscope, stage_tolerance=stage_tolerance)

    # safe EBSD position
    tilt_pos = tbt.StagePositionUser(
        x_mm=0.0,
        y_mm=0.0,
        z_mm=0.0,
        r_deg=0.0,
        t_deg=degree,
        coordinate_system=tbt.StageCoordinateSystem.RAW,
    )
    stage.move_to_position(
        microscope=microscope,
        target_position=tilt_pos,
        stage_tolerance=stage_tolerance,
    )
    return


# -----
# Tests
# -----


class TestEBSDEDS:
    @pytest.mark.hardware
    def test_connect_EBSD(self):
        assert devices.connect_EBSD() == tbt.RetractableDeviceState.RETRACTED

    @pytest.mark.hardware
    def test_connect_EDS(self):
        assert devices.connect_EDS() == tbt.RetractableDeviceState.RETRACTED

    @pytest.mark.hardware
    def test_insert_retract_EDS(self, safe_microscope):
        devices.device_access(microscope=safe_microscope)

        devices.retract_EDS(microscope=safe_microscope)
        assert (
            devices.external.EDS_CameraStatus()
            == tbt.RetractableDeviceState.RETRACTED.value
        )

        devices.insert_EDS(microscope=safe_microscope)
        assert (
            devices.external.EDS_CameraStatus()
            == tbt.RetractableDeviceState.INSERTED.value
        )

        devices.retract_EDS(microscope=safe_microscope)
        assert (
            devices.external.EDS_CameraStatus()
            == tbt.RetractableDeviceState.RETRACTED.value
        )

    @pytest.mark.hardware
    def test_insert_retract_EBSD(self, safe_microscope):

        stage_tolerance = tbt.StageTolerance(
            translational_um=2.0,
            angular_deg=0.5,
        )

        prepare_stage_test_tilt(
            microscope=safe_microscope,
            stage_tolerance=stage_tolerance,
            degree=30.0,
        )

        devices.device_access(microscope=safe_microscope)

        devices.retract_EBSD(microscope=safe_microscope)
        assert (
            devices.external.EBSD_CameraStatus()
            == tbt.RetractableDeviceState.RETRACTED.value
        )

        devices.insert_EBSD(microscope=safe_microscope)
        assert (
            devices.external.EBSD_CameraStatus()
            == tbt.RetractableDeviceState.INSERTED.value
        )

        devices.retract_EBSD(microscope=safe_microscope)
        assert (
            devices.external.EBSD_CameraStatus()
            == tbt.RetractableDeviceState.RETRACTED.value
        )

        stage.home_stage(microscope=safe_microscope, stage_tolerance=stage_tolerance)


class TestDeviceMovement:
    @pytest.mark.hardware
    def test_detector_state(self, microscope):
        devices.device_access(microscope=microscope)
        detector = tbt.DetectorType.CBS
        val = devices.detector_state(microscope=microscope, detector=detector)
        assert val != tbt.RetractableDeviceState.STATIONARY

        detector_2 = tbt.DetectorType.ETD
        val_2 = devices.detector_state(microscope=microscope, detector=detector_2)
        assert val_2 == tbt.RetractableDeviceState.STATIONARY

    @pytest.mark.simulated
    def test_stationary_detector_insertable(self, microscope):
        devices.device_access(microscope=microscope)
        valid_detectors = img.get_available_detector_types(
            microscope=microscope, device=tbt.Device.ELECTRON_BEAM
        )
        for detector in valid_detectors:
            detector = tbt.DetectorType(detector)  # overwrite
            img.detector_type(
                microscope=microscope,
                detector=detector,
            )
            insertable = devices.detector_insertable(
                microscope=microscope,
                detector=detector,
            )
            state = devices.detector_state(
                microscope=microscope,
                detector=detector,
            )
            if detector == tbt.DetectorType.ETD:
                assert insertable == False
                state = devices.detector_state(
                    microscope=microscope,
                    detector=detector,
                )
                assert state == tbt.RetractableDeviceState.STATIONARY
            elif detector == tbt.DetectorType.TLD:
                assert insertable == False
                state = devices.detector_state(
                    microscope=microscope,
                    detector=detector,
                )
                assert state == tbt.RetractableDeviceState.STATIONARY
            elif detector == tbt.DetectorType.EXTERNAL:
                assert insertable == False
                state = devices.detector_state(
                    microscope=microscope,
                    detector=detector,
                )
                assert state == tbt.RetractableDeviceState.STATIONARY

    @pytest.mark.hardware
    def test_retractable_detector_insertable(self, microscope):
        devices.device_access(microscope=microscope)
        valid_detectors = img.get_available_detector_types(
            microscope=microscope, device=tbt.Device.ELECTRON_BEAM
        )
        for detector in valid_detectors:
            detector = tbt.DetectorType(detector)  # overwrite
            img.detector_type(
                microscope=microscope,
                detector=detector,
            )
            insertable = devices.detector_insertable(
                microscope=microscope,
                detector=detector,
            )
            state = devices.detector_state(
                microscope=microscope,
                detector=detector,
            )
            if detector == tbt.DetectorType.CBS:
                assert insertable == True
                assert state == tbt.RetractableDeviceState.RETRACTED

    @staticmethod
    def _electron_detector_settings(microscope):
        """Detector type, mode, brightness, and contrast on the electron beam."""
        return (
            microscope.detector.type.value,
            microscope.detector.mode.value,
            round(microscope.detector.brightness.value, 3),
            round(microscope.detector.contrast.value, 3),
        )

    def _check_retract_restores_detector_settings(self, microscope, detector):
        """Leave *detector* active on the electron beam (upper-left quad) with
        unusual brightness/contrast, retract all devices from another quad, and
        check the view, that quad's device, and the electron beam's detector
        settings are all as they were. Each quad has its own active device."""
        img.set_view(microscope=microscope, quad=tbt.ViewQuad.UPPER_LEFT)
        img.set_beam_device(microscope=microscope, device=tbt.Device.ELECTRON_BEAM)
        img.detector_type(microscope=microscope, detector=detector)
        img.detector_brightness(microscope=microscope, brightness=0.137)
        img.detector_contrast(microscope=microscope, contrast=0.291)
        before = self._electron_detector_settings(microscope)
        # retract from another quad, whose view and device must also come back
        img.set_view(microscope=microscope, quad=tbt.ViewQuad.UPPER_RIGHT)
        other_quad_device = microscope.imaging.get_active_device()

        assert devices.retract_all_devices(
            microscope=microscope, enable_EBSD=False, enable_EDS=False
        )

        assert microscope.imaging.get_active_view() == tbt.ViewQuad.UPPER_RIGHT.value
        assert microscope.imaging.get_active_device() == other_quad_device
        img.set_view(microscope=microscope, quad=tbt.ViewQuad.UPPER_LEFT)
        assert microscope.imaging.get_active_device() == tbt.Device.ELECTRON_BEAM.value
        assert self._electron_detector_settings(microscope) == before

    @pytest.mark.simulated
    def test_retract_all_devices_restores_detector_settings_simulated(self, microscope):
        """The simulator has nothing to retract, but checking each detector
        still switches between them."""
        img.set_beam_device(microscope=microscope, device=tbt.Device.ELECTRON_BEAM)
        types = microscope.detector.type.available_values
        assert len(types) > 1, "needs more than one detector to switch between"
        self._check_retract_restores_detector_settings(
            microscope, tbt.DetectorType(types[0])
        )

    @pytest.mark.hardware
    def test_retract_all_devices_restores_detector_settings(self, microscope):
        """T1 with its own brightness/contrast comes back after a retract, as
        it must after every MCP stage move."""
        self._check_retract_restores_detector_settings(microscope, tbt.DetectorType.T1)

    @pytest.mark.simulated
    def test_retract_all_devices_retracts_when_settings_unreadable(self):
        """If the current detector cannot be read, the retract still runs and
        warns that the settings were not put back."""
        retracted = []

        class Type:
            """Settable, but unreadable until a detector has been selected."""

            available_values = [tbt.DetectorType.CBS.value]
            selected = None

            @property
            def value(self):
                if self.selected is None:
                    raise RuntimeError("cannot read the External detector")
                return self.selected

            @value.setter
            def value(self, new):
                self.selected = new

        def retract():
            retracted.append(detector.type.value)
            detector.state = tbt.RetractableDeviceState.RETRACTED.value

        detector = SimpleNamespace(
            type=Type(),
            state=tbt.RetractableDeviceState.INSERTED.value,
            retract=retract,
        )
        device = {"active": tbt.Device.ELECTRON_BEAM.value}
        microscope = SimpleNamespace(
            detector=detector,
            imaging=SimpleNamespace(
                get_active_view=lambda: tbt.ViewQuad.UPPER_LEFT.value,
                set_active_view=lambda quad: None,
                get_active_device=lambda: device["active"],
                set_active_device=lambda d: device.update(active=int(d)),
                start_acquisition=lambda: None,  # the CCD view during a retract
                stop_acquisition=lambda: None,
            ),
        )
        with pytest.warns(UserWarning, match="Could not read the detector settings"):
            assert devices.retract_all_devices(
                microscope=microscope, enable_EBSD=False, enable_EDS=False
            )
        assert retracted == [tbt.DetectorType.CBS.value]

    @pytest.mark.hardware
    def test_retract_all_devices(self, microscope):
        img.set_view(
            microscope=microscope,
            quad=tbt.ViewQuad.LOWER_RIGHT,
        )
        assert devices.retract_all_devices(
            microscope=microscope,
            enable_EBSD=True,
            enable_EDS=True,
        )

    @pytest.mark.hardware
    def test_insert_detector(self, safe_microscope):
        devices.device_access(microscope=safe_microscope)

        stage_tolerance = tbt.StageTolerance(
            translational_um=2.0,
            angular_deg=0.5,
        )

        # go to 30 degrees to ensure CBS stage restrictions are off
        tilt_angle_deg = 30.0
        prepare_stage_test_tilt(
            microscope=safe_microscope,
            stage_tolerance=stage_tolerance,
            degree=tilt_angle_deg,
        )

        with pytest.raises(ValueError) as err:
            devices.insert_detector(
                microscope=safe_microscope,
                detector=tbt.DetectorType.ETD,
            )
        assert err.type == ValueError
        assert err.value.args[0] == "ETD detector is not insertable."

        devices.insert_detector(
            microscope=safe_microscope,
            detector=tbt.DetectorType.CBS,
        )
        assert (
            safe_microscope.detector.state == tbt.RetractableDeviceState.INSERTED.value
        )

        current_t_deg = factory.active_stage_position_settings(
            microscope=safe_microscope
        ).t_deg
        assert ut.in_interval(
            val=current_t_deg,
            limit=tbt.Limit(
                tilt_angle_deg - stage_tolerance.angular_deg,
                max=tilt_angle_deg + stage_tolerance.angular_deg,
            ),
            type=tbt.IntervalType.CLOSED,
        ), (
            f"Stage should be at tilt of {tilt_angle_deg} +/-{stage_tolerance.angular_deg} degrees but is at a tilt of {current_t_deg} degrees. Please ensure stage restrictions are turned off for CBS insert, otherwise microscope will automatically tilt down to 0.5 degrees."
        )

        devices.retract_device(
            microscope=safe_microscope, detector=tbt.DetectorType.CBS
        )
        assert (
            safe_microscope.detector.state == tbt.RetractableDeviceState.RETRACTED.value
        )

        stage.home_stage(
            microscope=safe_microscope,
            stage_tolerance=stage_tolerance,
        )


class TestPreventCollisions:
    @pytest.mark.hardware
    def test_detectors_will_collide(self, safe_microscope):
        # TODO enable no stage restrictions first
        devices.device_access(microscope=safe_microscope)

        devices.retract_EDS(microscope=safe_microscope)
        cbs = tbt.DetectorType.CBS
        devices.insert_detector(microscope=safe_microscope, detector=cbs)
        val = devices.detectors_will_collide(
            microscope=safe_microscope, detector_to_insert=tbt.DetectorType.EDS
        )
        devices.retract_device(microscope=safe_microscope, detector=cbs)
        assert val == True

        devices.insert_EDS(microscope=safe_microscope)
        val2 = devices.detectors_will_collide(
            microscope=safe_microscope, detector_to_insert=tbt.DetectorType.CBS
        )
        assert val2 == True
        devices.retract_EDS(microscope=safe_microscope)
        assert (
            devices.external.EDS_CameraStatus()
            == tbt.RetractableDeviceState.RETRACTED.value
        )

    @pytest.mark.hardware
    def test_no_CBS_insert(self, safe_microscope):
        """Test that CBS detector won't insert if EDS is in"""
        stage_tolerance = tbt.StageTolerance(
            translational_um=2.0,
            angular_deg=0.5,
        )

        devices.retract_EDS(microscope=safe_microscope)
        assert (
            devices.external.EDS_CameraStatus()
            == tbt.RetractableDeviceState.RETRACTED.value
        )
        devices.insert_EDS(microscope=safe_microscope)
        assert (
            devices.external.EDS_CameraStatus()
            == tbt.RetractableDeviceState.INSERTED.value
        )

        devices.device_access(microscope=safe_microscope)
        with pytest.raises(SystemError) as err:
            devices.insert_detector(
                microscope=safe_microscope,
                detector=tbt.DetectorType.CBS,
            )
        assert err.type == SystemError
        msg = "Error. Cannot insert CBS which may collide with another detector.\n                Disallowed detector combinations are: [[<DetectorType.CBS: 'CBS'>, <DetectorType.EDS: 'EDS'>], [<DetectorType.CBS: 'CBS'>, <DetectorType.EBSD: 'EBSD'>]]"
        assert err.value.args[0] == msg

        devices.retract_EDS(microscope=safe_microscope)

    @pytest.mark.hardware
    def test_no_EDS_insert(self, safe_microscope):
        """EDS detector should not insert on this"""

        devices.device_access(microscope=safe_microscope)
        devices.insert_detector(
            microscope=safe_microscope,
            detector=tbt.DetectorType.CBS,
        )

        with pytest.raises(SystemError) as err:
            devices.insert_EDS(microscope=safe_microscope)
        assert err.type == SystemError
        assert (
            err.value.args[0]
            == 'Error. Cannot insert EDS while CBS not in "Retracted" state.\n            CBS detector currently in "Inserted" state.'
        )
        devices.retract_device(
            microscope=safe_microscope,
            detector=tbt.DetectorType.CBS,
        )


@pytest.mark.hardware
def test_specimen_current(microscope):
    devices.device_access(microscope=microscope)
    current_na = devices.specimen_current(microscope=microscope)

    assert current_na != pytest.approx(0.0)
