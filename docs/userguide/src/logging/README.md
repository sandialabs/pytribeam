# Experiment Log (.h5)

Every experiment writes one log file in HDF5 format: `<exp_dir>/<h5_log_name>.h5` (see **exp_dir** and **h5_log_name** in [General Experiment Settings](../config_file/general/index.html)).
The log records the configuration of each run and what each step measured or set on each slice.
Images and EBSD maps are not in the log. They go to `<exp_dir>/<step name>/` as one file per slice (`0001.tif` for slice 1).

pytribeam opens the log, appends one row, and closes it again for every record. A crash therefore loses at most the row being written. Each run that starts or restarts an experiment appends to the same file. It does not overwrite earlier rows.

## Layout

```text
Experiment Settings                     one row per run (start or restart)
<NN>_<step name>/<dataset>              one dataset per measured quantity
```

`<NN>` is the step's **step_number** with two digits, for example `01_fib_slice` or `03_ebsd_map`.
Each dataset is a table: one row per slice on which the step ran. A step that **frequency** skips on a slice writes no rows for that slice.

Every row has three common columns:

| Column | Meaning |
|---|---|
| `Slice` | The slice number, starting at 1 |
| `Timestamp` | Local date and time when the row was written, as text |
| `UNIX time` | The same time in seconds since 1970-01-01 UTC |

Datasets with physical values carry their units in a dataset attribute (`Units`, or `X Units` and so on for positions).

## Datasets

### Experiment Settings

Top level, written once at the start of every run from the GUI or the command line.

| Column | Meaning |
|---|---|
| `Slice`, `Step` | Where the run started |
| `Config File` | The full text of the `.yml` file used for the run |

Recover the configuration of a run (row 0 is the first run):

```python
from pathlib import Path
from pytribeam import log

log.yml_from_log(log_path_h5=Path("<exp_dir>/<h5_log_name>.h5"), output_path_yml=Path("run0.yml"), row=0)
```

### Position Before and Position After

Every step, every slice it runs. `Position Before` is read before the step moves the stage; `Position After` after the step's operation.
Columns `X`, `Y`, `Z` in mm and `T`, `R` in degrees, in the RAW stage frame ([Reference Frame Conventions](../reference_frame/index.html)).
With **stage_update_mode: never**, both stay at the step's initial position on every slice (within the stage tolerance).

### Working Distance

Every step with image settings (**image**, **fib**, **ebsd**, **eds**, either beam), every slice it runs. Version `1.3` and later.
The row describes the step's final image or map, not the alignment or autofocus images.

| Column | Unit | Meaning |
|---|---|---|
| `Beam Advance` | µm | $B_n$, the advance the stage did not take up (0 with **every_slice**) |
| `WD Configured` | mm | **working_dist_mm** from the `.yml` |
| `WD Predicted` | mm | The cut-face prediction, $\text{working\_dist\_mm} + B_n\cos\alpha$ ([track_cut_face](../config_file/steps/general/index.html#track_cut_face)); equal to `WD Configured` for an untracked step |
| `WD Read Back` | mm | The imaging beam's working distance read from the microscope after the operation; includes autofocus |
| `Face Angle` | deg | $\alpha$ for a tracked step; `NaN` otherwise |
| `Box Y Start` | µm | The EDAX `y_start_um` sent for the map; `NaN` without a tracked scan box |

### Alignment

Steps with **alignment.enabled: true**, every slice they run. Version `1.3` and later. The row is written before an alignment failure stops the experiment, so a failed slice still leaves its record.
Columns: `Iterations`, `Status` (`converged`, `measured`, `not_converged`, `low_score`, `beam_shift_limit`), `Score` (template-match score, 0 to 1), `Residual X` and `Residual Y` (px), `Residual` (µm), `Beam Shift X` and `Beam Shift Y` (µm).
See [alignment](../config_file/steps/general/index.html#alignment).

### Autofocus

Steps with **autofocus.enabled: true**, every slice they run. Version `1.3` and later.
Columns: `Guess WD`, `Search WD`, and `WD` (the one used) in mm; `Beam Advance` in µm; `Guess Sharpness` and `Search Sharpness` (Sobel variance); `Evaluations`; `Window Shifts`; `On Boundary` (1 if the search ended at the edge of its window).
**wd_guess: previous_plus_advance** reads this dataset back. See [autofocus](../config_file/steps/general/index.html#autofocus).
With **save_frames: true** the frames themselves go to `<exp_dir>/<step name>_autofocus/<slice>/`, not to the log.

### Laser Power Before and Laser Power After

**laser** steps, every slice they run: the laser power meter reading before and after the pattern, in W.
See [Laser Settings](../config_file/steps/laser/index.html).

### Specimen Current

**ebsd** and **eds** steps, every slice they run: the specimen current measured before the map, in nA.

### Camera Saturation and Average CI

**ebsd** steps with **EBSD_OEM: EDAX** (version `1.1` and later), every slice they run.
`Camera Saturation` is the value EDAX reports for `get_camera_saturation` before the map, with the beam at a fixed field width. `Average CI` is the map's average confidence index, read from EDAX after the map. Both are stored as EDAX returns them; the dataset attribute marks them unitless.
See [EBSD and EDS Settings](../config_file/steps/ebsd_eds/index.html).

## Reading the log

Any HDF5 reader works ([HDFView](https://www.hdfgroup.org/downloads/hdfview/), `h5py`, MATLAB `h5read`). With `h5py`:

```python
import h5py

with h5py.File("<exp_dir>/<h5_log_name>.h5", "r") as f:
    f.visit(print)  # list every group and dataset
    rows = f["03_ebsd_map/Working Distance"][()]
    for row in rows:
        print(int(row["Slice"]), row["WD Predicted"], row["WD Read Back"])
```

`pytribeam.check` fits the `Autofocus` and `Alignment` datasets against the geometry for the [hardware checks](../dev/hardware_checks.md).
