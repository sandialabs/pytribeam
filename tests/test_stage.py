## python standard libraries
from types import SimpleNamespace

# 3rd party libraries
import pytest
import numpy as np

# Local
import pytribeam.constants as cs
from pytribeam.constants import Conversions
import pytribeam.insertable_devices as devices
import pytribeam.factory as factory
import pytribeam.stage as stage
import pytribeam.types as tbt


class TestStagePositionEncoding:
    @pytest.mark.simulated
    def test_coordinate_system(self, microscope):
        """Test setting of default coordinate system"""
        aa = stage.coordinate_system(microscope=microscope)
        assert aa == True

        mode = tbt.StageCoordinateSystem.SPECIMEN
        with pytest.warns(UserWarning) as warning:
            bb = stage.coordinate_system(
                microscope=microscope,
                mode=mode,
            )
        assert bb == True

    @pytest.mark.simulated
    def test_encoder_to_user_position(self, microscope):
        """Tests conversion from microscope encoder position to user position"""
        encoder_pos = tbt.StagePositionEncoder(
            x=0.005,
            y=0.002,
            z=0.003,
            r=np.pi / 2,
            t=np.pi / 6,
            coordinate_system=tbt.StageCoordinateSystem.RAW.value,
        )

        user_pos = stage.encoder_to_user_position(encoder_pos)
        assert user_pos.x_mm == pytest.approx(encoder_pos.x * Conversions.M_TO_MM)
        assert user_pos.y_mm == pytest.approx(encoder_pos.y * Conversions.M_TO_MM)
        assert user_pos.z_mm == pytest.approx(encoder_pos.z * Conversions.M_TO_MM)
        assert user_pos.r_deg == pytest.approx(encoder_pos.r * Conversions.RAD_TO_DEG)
        assert user_pos.t_deg == pytest.approx(encoder_pos.t * Conversions.RAD_TO_DEG)

    @pytest.mark.simulated
    def test_user_to_encoder_position(self, microscope):
        """Tests conversion from microscope encoder position to user position"""
        user_pos = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=2.0,
            z_mm=3.0,
            r_deg=90.0,
            t_deg=30.0,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )

        encoder_pos = stage.user_to_encoder_position(user_pos)

        assert user_pos.x_mm == pytest.approx(encoder_pos.x * Conversions.M_TO_MM)
        assert user_pos.y_mm == pytest.approx(encoder_pos.y * Conversions.M_TO_MM)
        assert user_pos.z_mm == pytest.approx(encoder_pos.z * Conversions.M_TO_MM)
        assert user_pos.r_deg == pytest.approx(encoder_pos.r * Conversions.RAD_TO_DEG)
        assert user_pos.t_deg == pytest.approx(encoder_pos.t * Conversions.RAD_TO_DEG)


class TestTargetPositions:
    @pytest.mark.simulated
    def test_no_pretilt(self, microscope) -> None:
        user_pos = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=2.0,
            z_mm=3.0,
            r_deg=90.0,
            t_deg=30.0,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )
        slice_number = 11
        slice_thickness_um = 2.0

        stage_settings = tbt.StageSettings(
            microscope=microscope,
            initial_position=user_pos,
            pretilt_angle_deg=0.0,
            sectioning_axis=tbt.SectioningAxis.Z,
            rotation_side=tbt.RotationSide.FSL_MILL,
        )

        found_pos = stage.target_position(
            stage=stage_settings,
            slice_number=slice_number,
            slice_thickness_um=slice_thickness_um,
        )

        known_pos = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=2.0,
            z_mm=3.020,
            r_deg=90.0,
            t_deg=30.0,
        )

        assert known_pos.x_mm == pytest.approx(found_pos.x_mm)
        assert known_pos.y_mm == pytest.approx(found_pos.y_mm)
        assert known_pos.z_mm == pytest.approx(found_pos.z_mm)
        assert known_pos.r_deg == pytest.approx(found_pos.r_deg)
        assert known_pos.t_deg == pytest.approx(found_pos.t_deg)

    @pytest.mark.simulated
    def test_pretilt(self, microscope) -> None:
        user_pos = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=2.0,
            z_mm=3.0,
            r_deg=90.0,
            t_deg=30.0,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )
        slice_number = 11
        slice_thickness_um = 2.0

        stage_settings = tbt.StageSettings(
            microscope=microscope,
            initial_position=user_pos,
            pretilt_angle_deg=30.0,
            sectioning_axis=tbt.SectioningAxis.Z,
            rotation_side=tbt.RotationSide.FSL_MILL,
        )

        found_pos = stage.target_position(
            stage=stage_settings,
            slice_number=slice_number,
            slice_thickness_um=slice_thickness_um,
        )

        known_pos = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=1.99,
            z_mm=3.01732,
            r_deg=90.0,
            t_deg=30.0,
        )

        assert known_pos.x_mm == pytest.approx(found_pos.x_mm)
        assert known_pos.y_mm == pytest.approx(found_pos.y_mm)
        assert known_pos.z_mm == pytest.approx(found_pos.z_mm)
        assert known_pos.r_deg == pytest.approx(found_pos.r_deg)
        assert known_pos.t_deg == pytest.approx(found_pos.t_deg)

    @pytest.mark.simulated
    def test_fib_mill_rotation_side(self, microscope) -> None:
        user_pos = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=2.0,
            z_mm=3.0,
            r_deg=90.0,
            t_deg=30.0,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )
        slice_number = 11
        slice_thickness_um = 2.0

        stage_settings = tbt.StageSettings(
            microscope=microscope,
            initial_position=user_pos,
            pretilt_angle_deg=30.0,
            sectioning_axis=tbt.SectioningAxis.Z,
            rotation_side=tbt.RotationSide.FIB_MILL,
        )

        found_pos = stage.target_position(
            stage=stage_settings,
            slice_number=slice_number,
            slice_thickness_um=slice_thickness_um,
        )

        known_pos = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=2.01,
            z_mm=3.01732,
            r_deg=90.0,
            t_deg=30.0,
        )

        assert known_pos.x_mm == pytest.approx(found_pos.x_mm)
        assert known_pos.y_mm == pytest.approx(found_pos.y_mm)
        assert known_pos.z_mm == pytest.approx(found_pos.z_mm)
        assert known_pos.r_deg == pytest.approx(found_pos.r_deg)
        assert known_pos.t_deg == pytest.approx(found_pos.t_deg)

    @pytest.mark.simulated
    def test_ebeam_normal_rotation_side(self, microscope) -> None:
        """helper function for test_target_position"""

        user_pos = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=2.0,
            z_mm=3.0,
            r_deg=90.0,
            t_deg=30.0,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )
        slice_number = 11
        slice_thickness_um = 2.0

        stage_settings = tbt.StageSettings(
            microscope=microscope,
            initial_position=user_pos,
            pretilt_angle_deg=30.0,
            sectioning_axis=tbt.SectioningAxis.Z,
            rotation_side=tbt.RotationSide.EBEAM_NORMAL,
        )

        found_pos = stage.target_position(
            stage=stage_settings,
            slice_number=slice_number,
            slice_thickness_um=slice_thickness_um,
        )

        known_pos = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=2.00,
            z_mm=3.01732,
            r_deg=90.0,
            t_deg=30.0,
        )

        assert known_pos.x_mm == pytest.approx(found_pos.x_mm)
        assert known_pos.y_mm == pytest.approx(found_pos.y_mm)
        assert known_pos.z_mm == pytest.approx(found_pos.z_mm)
        assert known_pos.r_deg == pytest.approx(found_pos.r_deg)
        assert known_pos.t_deg == pytest.approx(found_pos.t_deg)


class TestStageSliceNumber:
    """stage_update_mode routing into the verified +Z target_position math."""

    @staticmethod
    def _general(mode, interval_um=None):
        # Only the three fields stage_slice_number reads.
        return SimpleNamespace(
            slice_thickness_um=2.0,
            stage_update_mode=mode,
            stage_update_interval_um=interval_um,
        )

    @staticmethod
    def _stage_settings(microscope):
        return tbt.StageSettings(
            microscope=microscope,
            initial_position=tbt.StagePositionUser(
                x_mm=5.0,
                y_mm=2.0,
                z_mm=3.0,
                r_deg=90.0,
                t_deg=30.0,
                coordinate_system=tbt.StageCoordinateSystem.RAW,
            ),
            pretilt_angle_deg=30.0,
            sectioning_axis=tbt.SectioningAxis.Z,
            rotation_side=tbt.RotationSide.FSL_MILL,
        )

    def _target(self, microscope, slice_number, general):
        return stage.target_position(
            stage=self._stage_settings(microscope),
            slice_number=stage.stage_slice_number(
                slice_number=slice_number, general_settings=general
            ),
            slice_thickness_um=general.slice_thickness_um,
        )

    @pytest.mark.simulated
    def test_every_slice_keeps_z_numbers(self, microscope) -> None:
        # Same numbers as TestTargetPositions.test_pretilt (slice 11, 2 um, 30 deg).
        found = self._target(
            microscope, 11, self._general(tbt.StageUpdateMode.EVERY_SLICE)
        )
        assert found.y_mm == pytest.approx(1.99)
        assert found.z_mm == pytest.approx(3.01732)

    @pytest.mark.simulated
    def test_never_stays_at_initial_position(self, microscope) -> None:
        found = self._target(microscope, 11, self._general(tbt.StageUpdateMode.NEVER))
        assert found.y_mm == pytest.approx(2.0)
        assert found.z_mm == pytest.approx(3.0)

    @pytest.mark.simulated
    @pytest.mark.parametrize(
        "axis", [tbt.SectioningAxis.Y_NEG, tbt.SectioningAxis.Y_POS]
    )
    def test_y_axis_never_stays_at_initial_position(self, microscope, axis) -> None:
        # Y sectioning with 'never' routes every slice to slice 1, so the stage
        # returns the initial position for slice 11 as well.
        settings = self._stage_settings(microscope)._replace(
            sectioning_axis=axis, pretilt_angle_deg=0.0
        )
        general = self._general(tbt.StageUpdateMode.NEVER)
        found = stage.target_position(
            stage=settings,
            slice_number=stage.stage_slice_number(
                slice_number=11, general_settings=general
            ),
            slice_thickness_um=general.slice_thickness_um,
        )
        assert (found.x_mm, found.y_mm, found.z_mm) == pytest.approx((5.0, 2.0, 3.0))

    @pytest.mark.simulated
    @pytest.mark.parametrize(
        "axis, side, expected_y_mm",
        [
            # Slice 11, 2 um: stage part 20 um = 0.020 mm, from y = 2.0 mm.
            # Y- follows the minimum working example: fsl_mill subtracts.
            (tbt.SectioningAxis.Y_NEG, tbt.RotationSide.FSL_MILL, 1.98),
            (tbt.SectioningAxis.Y_NEG, tbt.RotationSide.FIB_MILL, 2.02),
            (tbt.SectioningAxis.Y_POS, tbt.RotationSide.FSL_MILL, 2.02),
            (tbt.SectioningAxis.Y_POS, tbt.RotationSide.FIB_MILL, 1.98),
        ],
    )
    def test_y_axis_every_slice_moves_only_stage_y(
        self, microscope, axis, side, expected_y_mm
    ) -> None:
        settings = self._stage_settings(microscope)._replace(
            sectioning_axis=axis, pretilt_angle_deg=0.0, rotation_side=side
        )
        general = self._general(tbt.StageUpdateMode.EVERY_SLICE)
        found = stage.target_position(
            stage=settings,
            slice_number=stage.stage_slice_number(
                slice_number=11, general_settings=general
            ),
            slice_thickness_um=general.slice_thickness_um,
        )
        assert found.y_mm == pytest.approx(expected_y_mm, abs=1e-9)
        assert (found.x_mm, found.z_mm) == pytest.approx((5.0, 3.0))
        assert (found.r_deg, found.t_deg) == pytest.approx((90.0, 30.0))

    @pytest.mark.simulated
    def test_y_axis_rejects_ebeam_normal(self, microscope) -> None:
        settings = self._stage_settings(microscope)._replace(
            sectioning_axis=tbt.SectioningAxis.Y_NEG,
            pretilt_angle_deg=0.0,
            rotation_side=tbt.RotationSide.EBEAM_NORMAL,
        )
        with pytest.raises(NotImplementedError, match="has no sign"):
            stage.target_position(
                stage=settings, slice_number=2, slice_thickness_um=2.0
            )

    @pytest.mark.simulated
    def test_interval_not_yet_supported(self, microscope) -> None:
        with pytest.raises(NotImplementedError, match="interval"):
            stage.stage_slice_number(
                slice_number=11,
                general_settings=self._general(tbt.StageUpdateMode.INTERVAL, 10.0),
            )


class TestStageLimits:
    @pytest.mark.simulated
    def test_safe(self, microscope):
        """Test determination of safe position"""
        good_pos = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=2.0,
            z_mm=3.0,
            r_deg=90.0,
            t_deg=30.0,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )

        assert stage.safe(microscope=microscope, position=good_pos) == True

        bad_pos_x = tbt.StagePositionUser(
            x_mm=50000.0,
            y_mm=2.0,
            z_mm=5.0,
            r_deg=90.0,
            t_deg=30.0,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )

        assert stage.safe(microscope=microscope, position=bad_pos_x) == False

        bad_pos_y = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=200.0,
            z_mm=2.0,
            r_deg=90.0,
            t_deg=30.0,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )

        assert stage.safe(microscope=microscope, position=bad_pos_y) == False

        bad_pos_z = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=2.0,
            z_mm=20.1,
            r_deg=90.0,
            t_deg=30.0,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )

        assert stage.safe(microscope=microscope, position=bad_pos_z) == False

        bad_pos_r = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=2.0,
            z_mm=2.0,
            r_deg=190.0,
            t_deg=30.0,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )

        assert stage.safe(microscope=microscope, position=bad_pos_r) == False

        bad_pos_t = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=2.0,
            z_mm=2.0,
            r_deg=90.0,
            t_deg=360.1,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )

        assert stage.safe(microscope=microscope, position=bad_pos_t) == False

    @pytest.mark.simulated
    def test_axis_in_range(self, safe_microscope):
        """Tests whether axis is within stage tolerance"""

        target_position = tbt.StagePositionUser(
            x_mm=0.0,
            y_mm=0.0005,
            z_mm=-0.2,
            r_deg=0.1,
            t_deg=3,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )
        stage_tolerance = tbt.StageTolerance(
            translational_um=0.5,
            angular_deg=0.1,
        )

        assert (
            stage.axis_in_range(
                microscope=safe_microscope,
                axis=tbt.StageAxis.X,
                target_position=target_position,
                stage_tolerance=stage_tolerance,
            )
            == True
        )
        assert (
            stage.axis_in_range(
                microscope=safe_microscope,
                axis=tbt.StageAxis.Y,
                target_position=target_position,
                stage_tolerance=stage_tolerance,
            )
            == True
        )
        assert (
            stage.axis_in_range(
                microscope=safe_microscope,
                axis=tbt.StageAxis.Z,
                target_position=target_position,
                stage_tolerance=stage_tolerance,
            )
            == False
        )
        assert (
            stage.axis_in_range(
                microscope=safe_microscope,
                axis=tbt.StageAxis.R,
                target_position=target_position,
                stage_tolerance=stage_tolerance,
            )
            == True
        )
        assert (
            stage.axis_in_range(
                microscope=safe_microscope,
                axis=tbt.StageAxis.T,
                target_position=target_position,
                stage_tolerance=stage_tolerance,
            )
            == False
        )


class TestMoveStage:
    @pytest.mark.simulated
    def test_stop_movement(self):
        """Test stopping of microscope stage"""
        # TODO asynchronous calls....
        microscope = tbt.Microscope()
        microscope.connect("localhost")
        with pytest.raises(SystemError) as err:
            stage.stop(microscope=microscope)
        assert err.type == SystemError
        assert err.value.args[0] == "Microscope stage movement was halted."

    @pytest.mark.simulated
    def test_home_stage(self, microscope):
        """tests move to home position"""

        stage_tolerance = tbt.StageTolerance(
            translational_um=0.5,
            angular_deg=0.02,
        )

        stage.home_stage(microscope=microscope, stage_tolerance=stage_tolerance)
        found_pos = factory.active_stage_position_settings(microscope=microscope)
        assert found_pos.x_mm == pytest.approx(
            cs.Constants.home_position.x_mm, abs=stage_tolerance.translational_um
        )
        assert found_pos.y_mm == pytest.approx(
            cs.Constants.home_position.y_mm, abs=stage_tolerance.translational_um
        )
        assert found_pos.z_mm == pytest.approx(
            cs.Constants.home_position.z_mm, abs=stage_tolerance.translational_um
        )
        assert found_pos.r_deg == pytest.approx(
            cs.Constants.home_position.r_deg, abs=stage_tolerance.angular_deg
        )
        assert found_pos.t_deg == pytest.approx(
            cs.Constants.home_position.t_deg, abs=stage_tolerance.angular_deg
        )

    @pytest.mark.simulated
    def test_move_axis(self, safe_microscope):
        """Tests single axis movement"""
        position = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=2.0,
            z_mm=3.0,
            r_deg=90.0,
            t_deg=30.0,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )
        stage_tolerance = tbt.StageTolerance(
            translational_um=0.5,
            angular_deg=0.02,
        )

        stage.move_axis(
            microscope=safe_microscope,
            axis=tbt.StageAxis.X,
            target_position=position,
            num_attempts=1,
            stage_delay_s=0.0,
        )
        found_pos = factory.active_stage_position_settings(microscope=safe_microscope)
        assert found_pos.x_mm == pytest.approx(position.x_mm)

        stage.move_axis(
            microscope=safe_microscope,
            axis=tbt.StageAxis.Y,
            target_position=position,
            num_attempts=1,
            stage_delay_s=0.0,
        )
        found_pos = factory.active_stage_position_settings(microscope=safe_microscope)
        assert found_pos.y_mm == pytest.approx(position.y_mm)

        stage.move_axis(
            microscope=safe_microscope,
            axis=tbt.StageAxis.Z,
            target_position=position,
            num_attempts=1,
            stage_delay_s=0.0,
        )
        found_pos = factory.active_stage_position_settings(microscope=safe_microscope)
        assert found_pos.z_mm == pytest.approx(position.z_mm)

        stage.move_axis(
            microscope=safe_microscope,
            axis=tbt.StageAxis.R,
            target_position=position,
            num_attempts=1,
            stage_delay_s=0.0,
        )
        found_pos = factory.active_stage_position_settings(microscope=safe_microscope)
        assert found_pos.r_deg == pytest.approx(position.r_deg)

        stage.move_axis(
            microscope=safe_microscope,
            axis=tbt.StageAxis.T,
            target_position=position,
            num_attempts=1,
            stage_delay_s=0.0,
        )
        found_pos = factory.active_stage_position_settings(microscope=safe_microscope)
        assert found_pos.t_deg == pytest.approx(position.t_deg)

    @pytest.mark.simulated
    def test_move_stage(self, safe_microscope):
        """Tests movement of stage to requested position"""

        found_pos_0 = factory.active_stage_position_settings(microscope=safe_microscope)
        assert found_pos_0.x_mm == pytest.approx(0.0)
        assert found_pos_0.y_mm == pytest.approx(0.0)
        assert found_pos_0.z_mm == pytest.approx(0.0)
        assert found_pos_0.r_deg == pytest.approx(0.0)
        assert found_pos_0.t_deg == pytest.approx(0.0)

        position = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=2.0,
            z_mm=3.0,
            r_deg=90.0,
            t_deg=30.0,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )

        stage_tolerance = tbt.StageTolerance(
            translational_um=0.5,
            angular_deg=0.02,
        )

        stage.move_stage(
            microscope=safe_microscope,
            target_position=position,
            stage_tolerance=stage_tolerance,
        )
        found_pos = factory.active_stage_position_settings(microscope=safe_microscope)
        assert found_pos.x_mm == pytest.approx(position.x_mm)
        assert found_pos.y_mm == pytest.approx(position.y_mm)
        assert found_pos.z_mm == pytest.approx(position.z_mm)
        assert found_pos.r_deg == pytest.approx(position.r_deg)
        assert found_pos.t_deg == pytest.approx(position.t_deg)

    @pytest.mark.simulated
    def test_move_completed(self, safe_microscope):
        """tests move_completed function"""

        position = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=2.0,
            z_mm=3.0,
            r_deg=90.0,
            t_deg=30.0,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )
        stage_tolerance = tbt.StageTolerance(
            translational_um=0.75,
            angular_deg=0.02,
        )

        assert not stage.move_completed(
            microscope=safe_microscope,
            target_position=position,
            stage_tolerance=stage_tolerance,
        )

    @pytest.mark.simulated
    def test_move_to_position_simulator(self, safe_microscope):

        # catch unsafe position error
        position = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=2.0,
            z_mm=22.0,
            r_deg=10.0,
            t_deg=3.0,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )
        stage_tolerance = tbt.StageTolerance(
            translational_um=0.5,
            angular_deg=0.02,
        )
        with pytest.raises(ValueError) as err:
            stage.move_to_position(
                microscope=safe_microscope,
                target_position=position,
                stage_tolerance=stage_tolerance,
            )
        assert err.type == ValueError
        err_msg = "Destination position of StagePositionUser(x_mm=5.0, y_mm=2.0, z_mm=22.0, r_deg=10.0, t_deg=3.0, coordinate_system=<StageCoordinateSystem.RAW: 'Raw'>) is unsafe. Stage limits are:\n\tStageLimits(x_mm=Limit(min=-55.0, max=55.0), y_mm=Limit(min=-55.0, max=55.0), z_mm=Limit(min=0.0, max=20.0), r_deg=Limit(min=-180.0, max=180.0), t_deg=Limit(min=0.0, max=360.0)). \nExiting now"
        assert err.value.args[0] == err_msg

        # good position
        position = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=2.0,
            z_mm=2.0,
            r_deg=10.0,
            t_deg=3.0,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )
        stage_tolerance = tbt.StageTolerance(
            translational_um=0.5,
            angular_deg=0.02,
        )
        stage.move_to_position(
            microscope=safe_microscope,
            target_position=position,
            stage_tolerance=stage_tolerance,
        )
        found_pos = factory.active_stage_position_settings(microscope=safe_microscope)
        assert found_pos.x_mm == pytest.approx(position.x_mm)
        assert found_pos.y_mm == pytest.approx(position.y_mm)
        assert found_pos.z_mm == pytest.approx(position.z_mm)
        assert found_pos.r_deg == pytest.approx(position.r_deg)
        assert found_pos.t_deg == pytest.approx(position.t_deg)

    @pytest.mark.hardware
    def test_move_to_position_hardware(self, safe_microscope):
        """tests move_to_position() on physical instrument"""

        # retract all devices
        devices.retract_all_devices(
            microscope=safe_microscope,
            enable_EBSD=True,
            enable_EDS=True,
        )
        stage.home_stage(microscope=safe_microscope)

        position_1 = tbt.StagePositionUser(
            x_mm=5.0,
            y_mm=2.0,
            z_mm=3.0,
            r_deg=10.0,
            t_deg=3.0,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )
        stage_tolerance = tbt.StageTolerance(
            translational_um=0.75,
            angular_deg=0.02,
        )
        stage.move_to_position(
            microscope=safe_microscope,
            target_position=position_1,
            stage_tolerance=stage_tolerance,
        )
        found_pos = factory.active_stage_position_settings(microscope=safe_microscope)
        assert found_pos.x_mm == pytest.approx(
            position_1.x_mm, abs=stage_tolerance.translational_um
        )
        assert found_pos.y_mm == pytest.approx(
            position_1.y_mm, abs=stage_tolerance.translational_um
        )
        assert found_pos.z_mm == pytest.approx(
            position_1.z_mm, abs=stage_tolerance.translational_um
        )
        assert found_pos.r_deg == pytest.approx(
            position_1.r_deg, abs=stage_tolerance.angular_deg
        )
        assert found_pos.t_deg == pytest.approx(
            position_1.t_deg, abs=stage_tolerance.angular_deg
        )

        # ensure it tilts down first for change in r-axis
        # should then only move tilt axis back up after r-axis
        position_2 = tbt.StagePositionUser(
            x_mm=position_1.x_mm,
            y_mm=position_1.y_mm,
            z_mm=position_1.z_mm,
            r_deg=5.0,
            t_deg=3.0,
            coordinate_system=tbt.StageCoordinateSystem.RAW,
        )
        stage_tolerance = tbt.StageTolerance(
            translational_um=0.75,
            angular_deg=0.02,
        )
        stage.move_to_position(
            microscope=safe_microscope,
            target_position=position_2,
            stage_tolerance=stage_tolerance,
        )
        found_pos = factory.active_stage_position_settings(microscope=safe_microscope)
        assert found_pos.x_mm == pytest.approx(
            position_2.x_mm, abs=stage_tolerance.translational_um
        )
        assert found_pos.y_mm == pytest.approx(
            position_2.y_mm, abs=stage_tolerance.translational_um
        )
        assert found_pos.z_mm == pytest.approx(
            position_2.z_mm, abs=stage_tolerance.translational_um
        )
        assert found_pos.r_deg == pytest.approx(
            position_2.r_deg, abs=stage_tolerance.angular_deg
        )
        assert found_pos.t_deg == pytest.approx(
            position_2.t_deg, abs=stage_tolerance.angular_deg
        )

        stage.home_stage(microscope=safe_microscope)
