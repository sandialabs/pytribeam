# Step General Settings

General settings required for each step, independent of the specific step type.

- **step_type** (*str*): The type of operation to be completed, a string which must be a member of the **StepType** enum in the `types` module. The available enumerations are

    - **image**: A step to collect a micrograph with either the electron or ion beams.

    - **laser**: A step to ablate material with the femtosecond laser.

    - **fib**: A step to mill material with the ion beam, will also collect an image of the surface.

    - **ebsd**: A step to initiate an EBSD scan that has been preset by the user on the EBSD-controlled computer. Users must utilize a EBSD OEM supported by Thermo Fisher to utilize this functionality.

    - **eds**: A step to initiate an EDS scan that has been preset by the user on the EBSD-controlled computer. Users must utilize a EDS OEM supported by Thermo Fisher to utilize this functionality.

    - **custom**: A step to run a custom script as a subprocess.

- **step_number** (*int*): The total number of steps in the experiment, an integer. This parameter must be greater than 0.

- **frequency** (*int*): How often to perform a specific step, an integer. For some frequency $f$, the step will be performed every $f^{th}$ slice. Useful for intermittent collection of some data types that can take longer to collect, such as EDS. This parameter must be greater than 0, and a frequency of 1 will perform this step on every slice.

## stage

Information on location of the stage and how the stage should be moved.

- **rotation_side** (*str*): The side on the R axis on which the step should be completed, a string which must be a member of the **RotationSide** enum in the `types` module. Primarily controls how the Y axis will move (positive or negative direction) when the sample is pretilted. More details can be found [here](../../../reference_frame/index.html#rotation-side). The available enumerations are

    - **fsl_mill**: Typically used for laser machining and EBSD operations.
    - **fib_mill**: Typically used for FIB milling and imaging operations.
    - **ebeam_normal**: A special case currently utilized only in custom scripts. Not recommended for normal operations.

### initial_position

The starting position of the step on the first slice, taken in Thermo Fisher Scientific's **RAW** Stage Coordinate system. For details on this, click [here](../../../reference_frame/index.html#stage-axes).

- **x_mm** (*float*): The starting **RAW** position of the X axis in units of millimeters, a float.

- **y_mm** (*float*): The starting **RAW** position of the Y axis in units of millimeters, a float.

- **z_mm** (*float*): The starting **RAW** position of the Z axis in units of millimeters, a float.

- **t_deg** (*float*): The starting **RAW** position of the T axis in units of degrees, a float.

- **r_deg** (*float*): The starting **RAW** position of the R axis in units of degrees, a float.

## Optional hooks (version `1.3`)

A step can run two optional hooks before its operation.
The hooks are subroutines of the step. A step that **frequency** skips on a slice skips its hooks too, the same way it skips its auto contrast and brightness.
Within a step, the order is fixed:

1. Retract insertable devices.
2. Move the stage (see **stage_update_mode** in [General Settings](../../general/index.html)).
3. Run **alignment**, if enabled.
4. Run **autofocus**, if enabled.
5. Run the step operation.

Alignment runs before autofocus because the two hooks focus on different features.
Alignment images a fiducial on the top surface, which does not move when the stage stays put. Alignment images use the step's configured **working_dist_mm**, which changes only when the stage moves.
Autofocus focuses on the cut face, which recedes every slice.

Both hooks need image settings. **image**, **fib**, **ebsd**, and **eds** steps have image settings. For a **fib**, **ebsd**, or **eds** step, the hooks use that step's `image` block. **laser** and **custom** steps cannot enable either hook.
A **fib** step cannot enable autofocus. It images and mills on the top surface, perpendicular to the ion beam, and that surface's working distance does not change. Validation rejects `autofocus.enabled: true` on a **fib** step.

Both blocks reject unknown keys, so a misspelled key stops validation instead of falling back to a default.
Omitting a block is the same as `enabled: false`.

## alignment

Template-matching alignment holds the field of view in place while the cut face recedes.
The hook takes an alignment image with the step's image settings and finds a fiducial patch in it.
It compares the match position with the patch position in a reference image, then applies a beam shift to cancel the difference.
It repeats until the residual is within **max_pixel_shift** or **max_iterations** is reached.
Beam shift persists from slice to slice, so each slice starts from the previous slice's correction.

The hook saves every alignment image to `<exp_dir>/<step name>_alignment/<slice>_<iteration>.tif`, for example `0007_02.tif`.
These files are an audit trail. Ignore the folder unless a problem appears.
For a **fib** step, the last alignment image is the slice's ion image. The step does not take a second ion image, to avoid an extra ion dose. The hook copies that image to `<exp_dir>/<step name>/<slice>.tif`, the name an ordinary ion image gets, so the step's own folder looks the same with or without alignment.
For an **image**, **ebsd**, or **eds** step, the operation takes its own image after alignment, as usual.

The experiment stops with an error when a match score falls below **match_threshold**, when the residual has not converged after **max_iterations**, or when a limit below is exceeded.
Before it stops, the hook restores the beam shift to the value it read at the start of the run, and prints a line saying so. That value is the last good one: the previous slice converged there, or you set it. A run that ends this way leaves no correction from its own rounds on the beam.
The last round of a run that does not converge applies no correction, because the hook cannot check it with another image.

Every run appends one row to the step's `Alignment` dataset in the h5 log, before an error stops the experiment, so a failed run leaves a record. The row holds the slice, the number of images taken, the status (`converged`, `measured`, `not_converged`, `low_score`, or `beam_shift_limit`), the last match score, the last residual in pixels (x, y) and its magnitude in microns, and the beam shift after the last correction in microns (x, y).

- **enabled** (*bool*): Whether to run alignment on this step. Default `false`.

- **reference_image_path** (*str*): Path to the reference image, a string. Required when **enabled** is `true`. Take this image with the same image settings as the step, before the experiment starts. The file must exist at validation.

- **reference_patch_path** (*str*): Path to the fiducial patch, a string. Required when **enabled** is `true`. Crop it from the reference image around a feature that stays visible for the whole experiment. The file must exist at validation.

- **match_threshold** (*float*): The minimum normalized template-match score, from 0.0 to 1.0. Default `0.85`, the value the first FIB-only experiments used. The reference image itself must also match the patch at or above this score.

- **max_pixel_shift** (*float*): The residual, in pixels of the alignment image, at which alignment counts as converged. Must be 0.0 or greater. Default `2.0`.

- **max_iterations** (*int*): The maximum number of image-match-shift rounds per slice. Must be 1 or greater. Default `3`.

- **max_beam_shift_um** (*float*): The largest beam shift allowed on either axis, in microns. Default `null`, which uses the physical beam-shift limit of the step's beam, read from the microscope at validation. A value larger than the physical limit is a validation error. A correction whose new beam shift exceeds this limit on either axis is not applied, and the experiment stops.

  > [!WARNING]
  > The simulator reports a limit of ±1 m for both beams, so on the simulator `null` sets no practical limit. On the microscope the limit is about ±50 µm for the electron beam and ±25 µm for the ion beam (user report; see open question 8 on the [status page](../../../dev/status.md)).

- **max_residual_for_pattern_shift_um** (*float*): The largest final residual, in microns, that a **fib** step may apply as a pattern shift. A larger residual stops the experiment before milling. `null` means no limit. Default `null`. The limit applies only when **use_pattern_shift** is `true`.

- **use_beam_shift** (*bool*): Whether to correct the measured shift with beam shift. Default `true`. With `false`, the hook takes one image and measures the shift without correcting it.

- **use_pattern_shift** (*bool*): Whether a **fib** step adds the final residual to its pattern center. Default `true` for **fib** steps and `false` for others. Setting `true` on a non-**fib** step is a validation error.

- **save_debug_images** (*bool*): Whether to save an overlay of each match. Default `true`.

- **debug_dir** (*str*): The folder for overlay images. Default `<exp_dir>/alignment_debug/<step name>`.

The sign conventions for the shift, the beam-shift correction, and the pattern shift are on the [Reference Frame Conventions](../../../reference_frame/index.html#alignment-sign-conventions) page.

## autofocus

Autofocus is meant for the cut face, which recedes from the beam as material is removed.
It finds the working distance that gives the sharpest image, then uses it for this step's image on this slice.
Alignment images keep the configured working distance (see [Optional hooks](#optional-hooks-version-13)).

Autofocus never changes a milling beam's working distance. **fib** steps cannot enable autofocus (see [Optional hooks](#optional-hooks-version-13)).

The **method** key selects a routine by name. Every other key belongs to that method and is validated against its list. New routines register under new names.

- **enabled** (*bool*): Whether to run autofocus on this step. Default `false`.

- **method** (*str*): The routine to run. Required when **enabled** is `true`. Available methods: **sobel_bounded**.

### method: sobel_bounded

This routine scores sharpness as the variance of the Sobel gradient magnitude.
It takes one image per working distance and runs a bounded scalar search for the highest score (`scipy.optimize.minimize_scalar`, method `bounded`).
If the best working distance lies within 5% of the window width from a search bound, the window shifts by 75% of its width toward that bound, once, and the search repeats.
If the second result is still on a bound, the routine prints a warning and does not shift again. A larger **search_range_mm** helps in that case.
At the end, it takes one more image at the guess and one at the search result. It keeps the search result only if it scores strictly higher; a tie keeps the guess.

The beam scans live during the search. For each working distance, the routine sets the WD, dwell, field width, and resolution, then waits 1.1 frame times and reads the current image.
A frame can therefore mix lines scanned before and after the WD change. This is a known trade-off: a separate full frame per working distance was too slow.
At the defaults (768 × 512 px, 3 µs), one frame takes 1.18 s, so one evaluation takes about 2.5 s including the 1.2 s of fixed delays. A run with 15 evaluations plus the two comparison frames takes about 42 s. These are computed from the delays in the code, not measured.

The search window centers on a guess that follows the expected cut-face position.
Let $B_n$ be the beam-side advance before slice $n$ (see **stage_update_mode** in [General Settings](../../general/index.html)), and let $k$ be **wd_change_per_advance**.

- **wd_guess** (*str*): The starting point of the guess, a string. Default **nominal_plus_advance**.
    - **nominal_plus_advance**: guess $= \text{working\_dist\_mm} + k\,B_n$.
    - **previous_plus_advance**: guess $= \text{WD}_\text{prev} + k\,(B_n - B_\text{prev})$, where $\text{WD}_\text{prev}$ is the working distance this step's autofocus found on its last run, and $B_\text{prev}$ is the beam-side advance at that run. The first run uses **nominal_plus_advance**. This option tracks slow drift that the advance alone does not predict.

    With **stage_update_mode: every_slice**, $B_n = 0$, so the guess stays at the configured (or previous) working distance.
- **wd_change_per_advance** (*float*): The working-distance change per unit of beam-side advance, unitless (mm per mm). It is never negative: the beam sees the cut face only from the open trench side, so the face always recedes away from the beam. Measured on hardware, the electron-beam WD increases over slices with fixed stage positions.

  Geometrically, $k = \lvert\hat a\cdot\hat b\rvert$, where $\hat a$ is the direction the cut face recedes and $\hat b$ is the imaging beam. The face direction follows the general **sectioning_axis**.
  Default `null`, which computes $k$ for electron-beam steps. $T$ is the step's **t_deg**:

  - **Z** (face along the top-surface normal): $k = \lvert\cos(s\,\varphi + T)\rvert$, with **pre_tilt_deg** $\varphi$ and **rotation_side** $s = +1$ for **fsl_mill** and $-1$ for **fib_mill**.
  - **Y+** or **Y-** (face along stage Y, **pre_tilt_deg** 0): $k = \lvert\sin T\rvert$. The rotation side does not enter.

  | Example | axis | $\varphi$ | $T$ | side | $k$ |
  |---|---|---|---|---|---|
  | EBSD setup, face normal 70° from the beam | Y- | 0° | 20° | any | 0.342 |
  | Cut face perpendicular to the electron beam | Y- | 0° | 90° | any | 1.000 |
  | SEM image at the FIB normal-incidence position | Z | 36° | 16° | fsl_mill | 0.616 |
  | SEM image at zero stage tilt | Z | 36° | 0° | fsl_mill | 0.809 |
  | Top surface faces the electron beam | Z | 36° | -36° | fsl_mill | 1.000 |

  The two axes swap sine and cosine: at the same angle $\alpha = T = 20°$, a **Z** face gives $k = 0.940$ and a **Y-** face gives 0.342.
  The **Y** value was measured on hardware to be positive (the working distance grows over slices). The numbers in the table are computed, not measured. The [stage-update design page](../../../dev/stage_update_design.md) has the derivation.
  Set a number to override the computed value. A number is required for ion-beam image steps, and for **Z** with **rotation_side: ebeam_normal**, where the formula does not apply.

- **search_range_mm** (*float*): The half-width of the search window around the guess, in millimeters. Must be greater than 0.0. Default `0.2`.
- **resolution_width_px** (*int*): The autofocus image width in pixels. One of `768`, `1536`, `3072`, `6144`. Default `768`.
- **hfw_mm** (*float*): The horizontal field width of the autofocus images, in millimeters. Default `0.020`.
- **dwell_us** (*float*): The dwell time of the autofocus images, in microseconds. Default `3.0`.
- **tolerance_um** (*float*): The absolute working-distance tolerance of the search, in microns. Default `1.0`.
- **max_iterations** (*int*): The maximum number of search evaluations per window. Default `15`.

The defaults are the values the first FIB-only experiments used. They are a starting point, not a tuned optimum.

Every run appends one row to the step's `Autofocus` dataset in the h5 log: the slice, the guess, the search result, the WD used, the beam-side advance $B_n$, both sharpness scores, the evaluation count, the window-shift count, and whether the result stayed on a bound.
**previous_plus_advance** reads $\text{WD}_\text{prev}$ and $B_\text{prev}$ from the last row of an earlier slice. Re-running a slice after a restart therefore uses the same previous run.
