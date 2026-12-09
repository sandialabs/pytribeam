# Hardware checks

Run these on the microscope before a full experiment that uses the 1.3 features.
Every check names what it settles, what to run, and which output to paste back.
The sandbox and the simulator cannot run any of them.

> [!CAUTION]
> These checks move the stage, scan the beams, and (check 6) mill. Run them only with a sample you can lose, and only if you know the machine.
> The checks that mill say so. Stop at any prompt you do not expect.

`tests/conftest.py` stops the pytest session after the first failed `hardware` or `laser_hardware` test, so no later test starts from an unknown stage or beam state. The hook does not move the stage back. Check the stage before another run.

The checks are in the order to run them. Checks 1 to 3 need no sample change from the standard hardware test run.
Check 4 and check 5 need a FIB-only sample with a fiducial.
Check 7 confirms the EDAX scan-box frame and needs the EDAX software.
Check 9 needs no microscope: it reads working distances from the minimum working example's images.
Check 10 is the first face-tracking run.
Check 8 settles the sign of the stage Y move and needs a fiducial you can see on the cut face or the top surface.

| # | Settles | Needs | Time (estimate, not measured) |
|---|---|---|---|
| 1 | Hardware tier still passes | empty chamber, standard preparation | 20 min |
| 2 | Beam-shift limits (open question 8) | check 1 setup | 1 min |
| 3 | `every_slice` +Z path unchanged | a sample, 3 slices | 15 min |
| 4 | Autofocus: WD and time per run (open questions 3, 9) | FIB-only sample, 20 slices | 1 h |
| 5 | Alignment: iterations, restore on failure (decision 35) | fiducial, reference image | 30 min |
| 6 | FIB pattern placement under `never` (decisions 36, 39) | sample you can mill | 30 min |
| 7 | EDAX scan-box frame (open question 2) | EBSD sample, EDAX software | 1 h |
| 8 | Stage Y move direction for `Y-` (decision 43) | a sample, 3 slices | 15 min |
| 9 | WD rule against the minimum working example (decision 53) | the MWE images, no microscope | 15 min |
| 10 | Cut-face tracking on a short run (decision 53) | FIB-only EBSD sample, EDAX software | 1 h |

## Check 1: the hardware test tier

Prepare the microscope as in [Running Hardware Tests](../installation/running_tests.md). Then run:

```sh
python -m pytest tests -m "hardware or laser_hardware" -o tmp_path_retention_policy=failed
```

Paste back the last line (the counts), and the name of any failure.
Before Block 6, the machine ran the tier through `scripts/local_ci.py`, which also passes `-x`. Either route stops at the first failure.

## Check 2: beam-shift limits

This settles [open question 8](status.md). It reads two numbers and moves nothing.

```sh
python -m pytest tests/test_factory.py -k "test_hardware_limit_is_tens_of_microns" -s -o tmp_path_retention_policy=failed
```

Paste back the line that starts `beam_shift limits:`.
Read on the microscope (2026-12-05, by the user): about ±26 µm for the electron beam and ±50 µm for the ion beam. The first report had the two beams swapped. The simulator reads ±1,000,000 µm.
A value near these (about 26 and 50) means `alignment.max_beam_shift_um: null` is a real limit on the microscope. A value near 1,000,000 µm means the property reads the simulator default, and `null` sets no limit.

## Check 3: the +Z laser path is unchanged

The +Z stage math is hardware-verified, and Blocks 3 and 6 routed stage moves through `stage.stage_slice_number`.
This check confirms that `every_slice` moves the stage to the same positions as before.

1. Take a config you have already run on hardware. Set `config_file_version: 1.3` and `general.stage_update_mode: every_slice` (or leave the key out).
2. Set `max_slice_num: 3`. Run it from the [GUI](../gui/index.html).
3. Dump the logged positions:

```python
import h5py

with h5py.File("<exp_dir>/<h5_log_name>.h5", "r") as f:
    for name in f:
        if name[:2].isdigit():  # step groups look like "01_image_test"
            for dataset in ("Position Before", "Position After"):
                for row in f[f"{name}/{dataset}"][()]:
                    print(name, dataset, int(row["Slice"]), row["X"], row["Y"], row["Z"], row["T"], row["R"])
```

Paste back the output. Compare the Z column with the same slices from an older log of the same file: each slice should differ by the same amount as before.
Without an older log, use the formula in `stage.target_position`. For slice $n$ the stage Z equals the slice 1 value plus $(n-1)\,t\cos\varphi$ (always positive). The stage Y moves by $(n-1)\,t\sin\varphi$, with the direction set by the step's `rotation_side`. Here $\varphi$ is `pre_tilt_deg` and $t$ is `slice_thickness_um`. Slices 1 to 3 are enough.

## Check 4: autofocus on the cut face

This settles open questions 3 (the factor $k$) and 9 (does `sobel_bounded` match the minimum working example).

The predicted slope is $\cos\alpha$, where $\alpha$ is the face angle (see the [design page](stage_update_design.md#cut-face-tracking-working-distance-and-scan-box)). For `Y-` (pre-tilt 0), $\cos\alpha = \lvert\sin T\rvert$. For `Z`, $\cos\alpha = \lvert\cos(s\varphi + T)\rvert$.
Examples: 0.342 at $\alpha = 70°$; 1.000 face-on.
Set `track_cut_face: false` on the step for this check, so autofocus starts from the configured WD each slice and measures the whole change.
The `Y-` sign has a hardware check behind it. Neither magnitude has been measured, so run this check once with each axis if you use both.

Use a sample with the electron beam able to see the cut face (the EBSD position is fine).
Write a `never` config with `sectioning_axis: Y-`, `pre_tilt_deg: 0.0`, and an **image** step at that position, `track_cut_face: false`, `autofocus.enabled: true`, `method: sobel_bounded`, `wd_guess: nominal_plus_advance`, and `search_range_mm` wide enough for 20 slices. Set `max_slice_num: 20`.
Run it from the GUI and let it finish.

Then compare the logged WD with the predicted slope:

```sh
python -m pytribeam.check autofocus <exp_dir>/<h5_log_name>.h5 --step <n> --name <step name> --axis-cut <Y-|Z> --pre-tilt-deg <pre_tilt_deg> --tilt-deg <step T> --side <fsl_mill|fib_mill>
```

Paste back the whole printout (6 lines).
Also paste back the time one autofocus run takes. The code prints no elapsed time, so time one slice with a stopwatch from the line `Autofocus (sobel_bounded): guess ...` to the line `Autofocus: search ...`. The code predicts about 42 s for 15 evaluations. That figure comes from the code, not from a measurement.

How to read it:
- `|measured| / predicted` near 1.000: the geometry of decision 18 holds.
- A ratio near 0.5 or 2: the factor is wrong by that amount. Do not run a long experiment until it is understood.
- `worst miss of the line` above 0.05 µm per slice of WD noise: autofocus is not stable enough to trust over many slices. Raise `tolerance_um` or inspect the images.
- `On Boundary`: read the `Autofocus` rows with the snippet below. A row with `On Boundary` equal to 1 means the search ended at the edge of its window.

```python
import h5py

with h5py.File("<exp_dir>/<h5_log_name>.h5", "r") as f:
    for row in f["<NN>_<step name>/Autofocus"][()]:
        print(int(row["Slice"]), row["Guess WD"], row["Search WD"], row["WD"], row["Window Shifts"], row["On Boundary"])
```

Also run the same file with `wd_guess: previous_plus_advance` for 10 slices, and paste back the printout. This checks that the h5 read-back works on the microscope.

## Check 5: alignment

This confirms the loop converges, and that a failed run restores the beam shift (decision 35).

**5a, convergence.** Take a reference image and crop a fiducial patch (see the [alignment guide](../config_file/steps/general/index.html#alignment)).
Run a `never` config with alignment enabled on an image step, `use_beam_shift: true`, `max_iterations: 3`, for 5 slices.
Paste back the `Alignment` rows:

```python
import h5py

with h5py.File("<exp_dir>/<h5_log_name>.h5", "r") as f:
    for row in f["<NN>_<step name>/Alignment"][()]:
        print(int(row["Slice"]), int(row["Iterations"]), row["Status"], row["Score"], row["Residual"], row["Beam Shift X"], row["Beam Shift Y"])
```

Expected: `Status` of `converged` and 2 to 3 `Iterations`, as in the first FIB-only runs.

**5b, restore on failure.** Read the beam shift in the microscope UI. Then rerun with `match_threshold: 0.999`, which no real image reaches. The run must stop on slice 1 with a `low_score` error.
Read the beam shift again. It must equal the value before the run. Paste back both readings.
A `low_score` run writes no correction, so it restores nothing. To exercise the restore itself, set `max_pixel_shift: 0.0` and `max_iterations: 2`. The run ends `not_converged` after one correction, and the beam shift must return to its starting value.

## Check 6: FIB pattern placement under `never`

This confirms decisions 36 and 39 on the new loop: the pattern advances by $(n-1)\,t$ and the residual sign places it.
**This check mills.** Use a sample you can lose, and a pattern that is shallow (`depth_um` of 0.1 or less).

Write a `never` config with one **fib** step, a rectangle pattern, `advance: {axis: y, sign: 1}`, and alignment with `use_pattern_shift: true`. Set `max_slice_num: 5` and `slice_thickness_um` large enough to see in the ion image (for example 1.0).
After the run, read the ion images in `<exp_dir>/<step name>/` (one per slice) and measure the distance between the milled rectangles.
Paste back the five images, or the five measured centers. Each center should move 1.0 µm from the last along the advance axis, to within the alignment residual.
*Partial result, 2026-12-08 (user):* with `advance: {axis: y, sign: -1}` the pattern moved down in the ion image, so patterning +y is up and `sign: 1` moves it up. The distance per slice and the residual placement are not yet reported.

The run prints one line per slice: `FIB pattern center for slice N: (x, y) um -> (x, y) um`. Paste back those lines too.

## Check 7: the EBSD scan box

This settles [open question 2](status.md). The derivation is on the [design page](stage_update_design.md#cut-face-tracking-working-distance-and-scan-box).
`track_cut_face` moves the EDAX box by $-B_n\tan\alpha$ along EDAX $y$. The sign comes from the user and the FIB-only team: without a shift the box drifts down the face, and $-y$ moves it back. The magnitude assumes EDAX places the box in a tilt-corrected frame. These checks confirm that frame.

**7a, image-plane slope.** At the EBSD stage position, run a `never` config with `sectioning_axis: Y-` and `pre_tilt_deg: 0.0`, and an **image** step, alignment enabled with `use_beam_shift: false` (measure only), and a fiducial on the cut face. Set `max_slice_num: 20`, with `slice_thickness_um` as in your EBSD run. `Y-` requires `pre_tilt_deg: 0.0`, so use the EBSD stage tilt $T$ and no pre-tilt. A FIB step cuts the face between images, so include one.

```sh
python -m pytribeam.check alignment <exp_dir>/<h5_log_name>.h5 --step <n> --name <step name> --axis-cut <Y-|Z> --pre-tilt-deg <pre_tilt_deg> --tilt-deg <step T> --side <fsl_mill|fib_mill> --thickness-um <t> --hfw-mm <hfw> --width-px <width>
```

Paste back the printout. Expected at a face angle of 70° (`Z`, pre-tilt 36°, $T = 34°$, `fsl_mill`, as in the minimum working example): predicted 0.9397, so a measured magnitude near 0.94.
The sign of the slope is the image direction. Record it. Run once with `--axis x` too: the slope should be near 0.

Use a second fiducial on the top surface. If it also moves, the stage drifts, and the drift must come out of the face number.

**7b, the EDAX frame.** With the EDAX software open and the electron image live, set the scan box through the existing socket commands with `y_start_um` of 0, then of 10.
Read where EDAX draws the box. pytribeam assumes EDAX applies its own tilt correction: a 10 µm move of `y_start_um` moves the box 3.4 µm (10 × cos 70°) in the image. If it moves 10 µm instead, EDAX uses the image frame, and $\tan\alpha$ is too large by $1/\cos\alpha$ (2.92 at 70°).
Paste back both readings and the image origin.

## Check 8: stage Y move for `Y-`

This settles the direction of the stage Y move for a thick cut with `stage_update_mode: every_slice` (decision 43). The code adds $-s\,S_n$ to the stage Y for `Y-`, with $s = +1$ for `fsl_mill` and $s = -1$ for `fib_mill`. The `Y-` sign comes from the minimum working example.

Use a sample you can lose. Write a config with `sectioning_axis: Y-`, `pre_tilt_deg: 0.0`, `stage_update_mode: every_slice`, `slice_thickness_um: 10` or more, and `max_slice_num: 3`. Use an **image** step only, so nothing mills.
Run it from the GUI, then dump the logged positions with the snippet from check 3.
Expected: X, Z, R, and T stay at the initial values. Y changes by $10\,\text{µm}$ per slice, to lower Y for `fsl_mill` and to higher Y for `fib_mill`.
`Y+` is not implemented (validation rejects it), so it has no check. Its code stays in `advance.y_move_um` for the day a check is run.

Paste back the printouts for `fsl_mill` and `fib_mill`. If a sign differs from the expectation, do not run a long experiment. The sign lives in `advance.y_move_um`.

## Check 9: working distance in the minimum working example

This compares the WD rule with data that already exist, if the WD was recorded. It needs no microscope.
The minimum working example ran `never` from slice 104 to 304 ($B = 20$ µm at $t = 0.1$ µm), with autofocus on `ebsd_1` (face angle 70°) and `ebeam_mag_nomove` (face-on). Its h5 log holds no working distances.
If the ThermoFisher TIF metadata of each step's images holds `WD` (the `[EBeam]` section, in meters), read it for slices 104 and 304. Paste back the four values.

| Step | Face angle | Predicted change over 200 slices ($B\cos\alpha$) |
|---|---|---|
| `ebsd_1` | 70° | 6.8 µm |
| `ebeam_mag_nomove` | 0° | 20.0 µm |

Autofocus also corrects drift, so the difference from the prediction is the drift over the run, not an error in the rule.

## Check 10: face tracking on a short run

This is the first run of `track_cut_face` (decision 53).
Start from `docs/userguide/src/config_file/example/fib_only_ebsd.yml`. Fill in the EDAX settings and the stage positions of your sample. Set `max_slice_num: 10`.
Run it from the GUI. The pre-flight printout gives one face-tracking line per step. Paste them back. The `ebsd_map` line must read a face angle of 70 deg.

Each slice prints `Cut face, slice N: ...`. After the run, dump the rows:

```python
import h5py

with h5py.File("<exp_dir>/<h5_log_name>.h5", "r") as f:
    for row in f["<NN>_<step name>/Working Distance"][()]:
        print(int(row["Slice"]), row["Beam Advance"], row["WD Configured"], row["WD Predicted"], row["WD Read Back"], row["Face Angle"], row["Box Y Start"])
```

Paste back the rows, and the EBSD map of slices 1 and 10.
Expected for `ebsd_map` at $t = 0.1$ µm: `WD Predicted` grows 0.0342 µm per slice, and `Box Y Start` falls 0.2747 µm per slice.
The map of slice 10 must show the same region as slice 1. A region that moved by about 2.5 µm (9 slices of 0.2747 µm) means the EDAX frame assumption (check 7b) is wrong.
