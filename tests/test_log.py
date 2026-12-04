## python standard libraries
import datetime
from pathlib import Path

# 3rd party libraries
import pytest
import h5py
import numpy as np
import yaml

# Local
from pytribeam.alignment import (
    AlignmentResult,
    AlignmentStatus,
    ShiftDistanceM,
    ShiftPx,
)
from pytribeam.autofocus import AutofocusMethod, AutofocusResult
import pytribeam.check as check
import pytribeam.log as log
import pytribeam.types as tbt
from pytribeam.constants import Constants
import pytribeam.factory as factory


def test_create_file(temp_dir):
    temp_file = temp_dir.joinpath(
        "temp_log.h5",
    )
    assert not temp_file.is_file()
    log.create_file(path=temp_file)
    assert temp_file.is_file()


class TestStoreLogData:
    def test_current_time(self):
        now = datetime.datetime.now()
        unix_now = int(now.timestamp())
        time = log.current_time()
        assert time.unix - unix_now < 5

    def test_experiment_settings(self, config_factory):
        yml_path = config_factory("image_config.yml")
        yml_path_out = yml_path.parent.joinpath("test_config_out.yml")
        h5_path = yml_path.parent.joinpath("temp_log.h5")
        log.create_file(path=h5_path)

        log.experiment_settings(
            slice_number=3,
            step_number=5,
            log_filepath=h5_path,
            yml_path=yml_path,
        )

        log.yml_from_log(
            log_path_h5=h5_path,
            output_path_yml=yml_path_out,
            row=0,
        )

        with open(yml_path, "r") as f:
            known = yaml.safe_load(f)
        with open(yml_path_out, "r") as f:
            found = yaml.safe_load(f)
        assert known == found

    def test_position(self, temp_dir, microscope):
        temp_file = temp_dir.joinpath(
            "temp_log.h5",
        )
        log.create_file(path=temp_file)

        known_position = factory.active_stage_position_settings(
            microscope=microscope,
        )
        step_number = 5
        step_name = "This_test"
        dataset_name = Constants.pre_position_dataset_name
        log.position(
            step_number=step_number,
            step_name=step_name,
            slice_number=7,
            log_filepath=temp_file,
            dataset_name=dataset_name,
            current_position=factory.active_stage_position_settings(
                microscope=microscope,
            ),
        )
        with h5py.File(temp_file, "r") as file:
            data = np.array(file[f"{step_number:02d}_{step_name}"][dataset_name][:])

        found_position = data[-1]
        assert found_position["X"] == pytest.approx(
            known_position.x_mm, abs=Constants.default_stage_tolerance.translational_um
        )
        assert found_position["Y"] == pytest.approx(
            known_position.y_mm, abs=Constants.default_stage_tolerance.translational_um
        )
        assert found_position["Z"] == pytest.approx(
            known_position.z_mm, abs=Constants.default_stage_tolerance.translational_um
        )
        assert found_position["T"] == pytest.approx(
            known_position.t_deg, abs=Constants.default_stage_tolerance.angular_deg
        )
        assert found_position["R"] == pytest.approx(
            known_position.r_deg, abs=Constants.default_stage_tolerance.angular_deg
        )

    def test_laser_power(self, temp_dir):
        temp_file = temp_dir.joinpath(
            "temp_log.h5",
        )
        log.create_file(path=temp_file)

        known_power_w = 0.335

        step_number = 1
        step_name = "Laser_Step"
        slice_number = 2
        dataset_name = Constants.pre_lasing_dataset_name
        log.laser_power(
            step_number=step_number,
            step_name=step_name,
            slice_number=slice_number,
            log_filepath=temp_file,
            dataset_name=dataset_name,
            power_w=known_power_w,
        )

        with h5py.File(temp_file, "r") as file:
            data_location = f"{step_number:02d}_{step_name}/{dataset_name}"
            data = np.squeeze(file[data_location])

        assert data["Power"] == known_power_w
        assert data["Slice"] == slice_number

        # add data
        slice_number_2 = slice_number + 1
        known_power_w_2 = known_power_w * 2
        log.laser_power(
            step_number=step_number,
            step_name=step_name,
            slice_number=slice_number_2,
            log_filepath=temp_file,
            dataset_name=dataset_name,
            power_w=known_power_w_2,
        )

        with h5py.File(temp_file, "r") as file:
            data_location = f"{step_number:02d}_{step_name}/{dataset_name}"
            data = np.squeeze(file[data_location])

        assert data["Power"][0] == pytest.approx(known_power_w)
        assert data["Power"][1] == pytest.approx(known_power_w_2)

        assert data["Slice"][0] == slice_number
        assert data["Slice"][1] == slice_number_2

    def test_sample_current(self, temp_dir):
        temp_file = temp_dir.joinpath(
            "temp_log.h5",
        )
        log.create_file(path=temp_file)

        known_current_na = 0.335

        step_number = 1
        step_name = "EBSD_step"
        slice_number = 2
        dataset_name = Constants.specimen_current_dataset_name
        log.specimen_current(
            step_number=step_number,
            step_name=step_name,
            slice_number=slice_number,
            log_filepath=temp_file,
            dataset_name=dataset_name,
            specimen_current_na=known_current_na,
        )

        with h5py.File(temp_file, "r") as file:
            data_location = f"{step_number:02d}_{step_name}/{dataset_name}"
            data = np.squeeze(file[data_location])

        assert data["Current"] == known_current_na
        assert data["Slice"] == slice_number

        # add data
        slice_number_2 = slice_number + 1
        known_current_na_2 = known_current_na * 2
        log.specimen_current(
            step_number=step_number,
            step_name=step_name,
            slice_number=slice_number_2,
            log_filepath=temp_file,
            dataset_name=dataset_name,
            specimen_current_na=known_current_na_2,
        )

        with h5py.File(temp_file, "r") as file:
            data_location = f"{step_number:02d}_{step_name}/{dataset_name}"
            data = np.squeeze(file[data_location])

        assert data["Current"][0] == pytest.approx(known_current_na)
        assert data["Current"][1] == pytest.approx(known_current_na_2)

        assert data["Slice"][0] == slice_number
        assert data["Slice"][1] == slice_number_2


class TestAutofocusLog:
    """log.autofocus and log.autofocus_rows (no microscope needed)."""

    @staticmethod
    def _result(wd_mm, guess_wd_mm=10.0):
        return AutofocusResult(
            method=AutofocusMethod.SOBEL_BOUNDED,
            guess_wd_mm=guess_wd_mm,
            search_wd_mm=wd_mm,
            wd_mm=wd_mm,
            guess_score=1.5,
            search_score=2.5,
            evaluations=11,
            window_shifts=1,
            on_boundary=False,
        )

    @pytest.mark.simulated
    def test_round_trip(self, temp_dir):
        path = temp_dir.joinpath("af_log.h5")
        log.create_file(path=path)
        for slice_number, wd_mm, advance_um in ((1, 10.0, 0.0), (2, 10.0123, 2.0)):
            log.autofocus(
                step_number=3,
                step_name="sem",
                slice_number=slice_number,
                log_filepath=path,
                result=self._result(wd_mm),
                beam_advance_um=advance_um,
            )
        rows = log.autofocus_rows(step_number=3, step_name="sem", log_filepath=path)
        assert rows == [(1, 10.0, 0.0), (2, pytest.approx(10.0123), 2.0)]
        with h5py.File(path, "r") as file:
            data = file[f"03_sem/{Constants.autofocus_dataset_name}"][()]
            units = file[f"03_sem/{Constants.autofocus_dataset_name}"].attrs["Units"]
        assert data["Evaluations"][-1] == 11
        assert data["Window Shifts"][-1] == 1
        assert data["Guess Sharpness"][-1] == pytest.approx(1.5)
        assert b"WD [mm]" in units

    @pytest.mark.simulated
    def test_rows_missing_file_or_dataset(self, temp_dir):
        path = temp_dir.joinpath("absent.h5")
        assert log.autofocus_rows(step_number=1, step_name="x", log_filepath=path) == []
        log.create_file(path=path)
        assert log.autofocus_rows(step_number=1, step_name="x", log_filepath=path) == []


@pytest.mark.simulated
def test_check_module_dataset_names_match_constants():
    # check.py repeats the names because constants.py needs AutoScript.
    assert check.AUTOFOCUS_DATASET_NAME == Constants.autofocus_dataset_name
    assert check.ALIGNMENT_DATASET_NAME == Constants.alignment_dataset_name


class TestAlignmentLog:
    """log.alignment (no microscope needed)."""

    @staticmethod
    def _result(status=AlignmentStatus.CONVERGED):
        return AlignmentResult(
            status=status,
            iterations=2,
            final_shift_px=ShiftPx(dx=0.25, dy=-0.5),
            final_shift_m=ShiftDistanceM(dx=0.3e-6, dy=-0.4e-6),
            final_score=0.97,
            image_paths=(),
            scores=(0.97, 0.98),
            shifts_px=(),
            beam_shift_start_m=(0.0, 0.0),
            beam_shift_end_m=(-6.0e-6, 4.0e-6),
        )

    @pytest.mark.simulated
    def test_rows_hold_status_residual_and_beam_shift(self, temp_dir):
        path = temp_dir.joinpath("al_log.h5")
        log.create_file(path=path)
        for slice_number, status in (
            (1, AlignmentStatus.CONVERGED),
            (2, AlignmentStatus.LOW_SCORE),
        ):
            log.alignment(
                step_number=4,
                step_name="fib",
                slice_number=slice_number,
                log_filepath=path,
                result=self._result(status),
            )
        with h5py.File(path, "r") as file:
            dataset = file[f"04_fib/{Constants.alignment_dataset_name}"]
            data = dataset[()]
            units = dataset.attrs["Units"]
        assert list(data["Slice"]) == [1, 2]
        # h5py 3 returns variable-length strings in compound rows as bytes.
        statuses = [v.decode() if isinstance(v, bytes) else v for v in data["Status"]]
        assert statuses == ["converged", "low_score"]
        assert data["Iterations"][0] == 2
        assert data["Score"][0] == pytest.approx(0.97)
        assert data["Residual X"][0] == pytest.approx(0.25)
        assert data["Residual Y"][0] == pytest.approx(-0.5)
        assert data["Residual"][0] == pytest.approx(0.5)  # hypot(0.3, 0.4) um
        assert data["Beam Shift X"][0] == pytest.approx(-6.0)
        assert data["Beam Shift Y"][0] == pytest.approx(4.0)
        assert b"Beam Shift [um]" in units
