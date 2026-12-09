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

The starting position of the step on the first slice, taken in Thermo Fisher Scientific's **RAW** Stage Coordinate system. For details on this, click [here](../../../reference_frame/index.html#stage-axes). Every step logs the stage position before and after it runs, each slice (`Position Before` and `Position After` in the [experiment log](../../../logging/index.html#position-before-and-position-after)).

- **x_mm** (*float*): The starting **RAW** position of the X axis in units of millimeters, a float.

- **y_mm** (*float*): The starting **RAW** position of the Y axis in units of millimeters, a float.

- **z_mm** (*float*): The starting **RAW** position of the Z axis in units of millimeters, a float.

- **t_deg** (*float*): The starting **RAW** position of the T axis in units of degrees, a float.

- **r_deg** (*float*): The starting **RAW** position of the R axis in units of degrees, a float.

## Optional hooks (version `1.3`)

A step can run optional hooks before its operation.
The hooks are subroutines of the step. A step that **frequency** skips on a slice skips its hooks too, the same way it skips its auto contrast and brightness.
Within a step, the order is fixed:

1. Retract insertable devices.
2. Move the stage (see **stage_update_mode** in [General Settings](../../general/index.html)).
3. Set this slice's working distance and EDAX scan box from the cut-face position ([track_cut_face](#track_cut_face)). This hook has no block. It is on by default for electron-beam **image**, **ebsd**, and **eds** steps.
4. Run **alignment**, if enabled.
5. Run **autofocus**, if enabled. Its search starts from the working distance of hook 3.
6. Run the step operation.
7. Log the working distance of the step's final image (see [Working-distance log](#working-distance-log)).

Alignment and the operation use the working distance of hook 3.
Alignment runs before autofocus because the two hooks focus on different features.
Alignment images a fiducial, and autofocus focuses on the cut face.
A step that images only a fiducial on the top surface should set **track_cut_face: false**, because the top surface does not recede.

Alignment and autofocus need image settings. **image**, **fib**, **ebsd**, and **eds** steps have image settings. For a **fib**, **ebsd**, or **eds** step, the hooks use that step's `image` block. **laser** and **custom** steps cannot enable either hook.
A **fib** step cannot enable autofocus. It images and mills on the top surface, perpendicular to the ion beam, and that surface's working distance does not change. Validation rejects `autofocus.enabled: true` on a **fib** step.

The **alignment** and **autofocus** blocks reject unknown keys, so a misspelled key stops validation instead of falling back to a default.
Omitting a block turns its hook off.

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

Every run appends one row to the step's `Alignment` dataset in the h5 log, before an error stops the experiment, so a failed run leaves a record ([experiment log](../../../logging/index.html#alignment)). The row holds the slice, the number of images taken, the status (`converged`, `measured`, `not_converged`, `low_score`, or `beam_shift_limit`), the last match score, the last residual in pixels (x, y) and its magnitude in microns, and the beam shift after the last correction in microns (x, y).

- **enabled** (*bool*): Whether to run alignment on this step. Default `false`.

- **reference_image_path** (*str*): Path to the reference image, a string. Required when **enabled** is `true`. Take this image with the same image settings as the step, before the experiment starts. The file must exist at validation.

- **reference_patch_path** (*str*): Path to the fiducial patch, a string. Required when **enabled** is `true`. Crop it from the reference image around a feature that stays visible for the whole experiment. The file must exist at validation.

- **match_threshold** (*float*): The minimum normalized template-match score, from 0.0 to 1.0. Default `0.85`, the value the first FIB-only experiments used. The reference image itself must also match the patch at or above this score.

- **max_pixel_shift** (*float*): The residual, in pixels of the alignment image, at which alignment counts as converged. Must be 0.0 or greater. Default `2.0`.

- **max_iterations** (*int*): The maximum number of image-match-shift rounds per slice. Must be 1 or greater. Default `3`.

- **max_beam_shift_um** (*float*): The largest beam shift allowed on either axis, in microns. Default `null`, which uses the physical beam-shift limit of the step's beam, read from the microscope at validation. A value larger than the physical limit is a validation error. A correction whose new beam shift exceeds this limit on either axis is not applied, and the experiment stops.

  > [!WARNING]
  > The simulator reports a limit of ±1 m for both beams, so on the simulator `null` sets no practical limit. On the microscope the limit is about ±26 µm for the electron beam and ±50 µm for the ion beam (read by hardware check 2; see open question 8 on the [status page](../../../dev/status.md)).

- **max_residual_for_pattern_shift_um** (*float*): The largest final residual, in microns, that a **fib** step may apply as a pattern shift. A larger residual stops the experiment before milling. `null` means no limit. Default `null`. The limit applies only when **use_pattern_shift** is `true`.

- **use_beam_shift** (*bool*): Whether to correct the measured shift with beam shift. Default `true`. With `false`, the hook takes one image and measures the shift without correcting it.

- **use_pattern_shift** (*bool*): Whether a **fib** step adds the final residual to its pattern center. Default `true` for **fib** steps and `false` for others. Setting `true` on a non-**fib** step is a validation error.

- **save_debug_images** (*bool*): Whether to save an overlay of each match, with the matched box drawn on the image, to `<alignment debug folder>/match_box/slice_<NNNN>_iter_<NN>_template_match.png`. Default `true`.

- **save_debug_heatmap** (*bool*): Whether to save the cross-correlation score map of each match to `<alignment debug folder>/heatmap/slice_<NNNN>_iter_<NN>_template_heatmap.png`, an 8-bit PNG. The map is the normalized cross-correlation of the patch over the image (`skimage.feature.match_template`), scaled linearly from its minimum to its maximum, so the brightest pixel is the match and the gray levels do not carry the score. The score itself is in the `Alignment` log. Default: the value of **save_debug_images**, so debugging output includes the map unless the key says `false`. A `true` here works with **save_debug_images** `false`. Each map needs a second template-match pass and has the size of the image minus the patch (about 1.5 MB uncompressed at 1536x1024); neither the time nor the compressed size is measured. Set `false` for a long run.

- **debug_dir** (*str*): The parent folder for debug output. Alignment does not write into it directly. It creates its own folder per step: `<debug_dir>/alignment/<step name>/`, with the subfolders `match_box/` and `heatmap/` inside. You never name that folder, and two steps never share one. Default `<exp_dir>/debug`, so the default alignment folder is `<exp_dir>/debug/alignment/<step name>/`. Earlier drafts of 1.3 used `<exp_dir>/alignment_debug/<step name>`.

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

The search window centers on a guess.
Let $\text{WD}_n$ be this slice's working distance from [track_cut_face](#track_cut_face): $\text{WD}_n = \text{working\_dist\_mm} + B_n\cos\alpha$ when the step tracks the cut face, and **working_dist_mm** when it does not.

- **wd_guess** (*str*): The starting point of the guess, a string. Default **nominal_plus_advance**.
    - **nominal_plus_advance**: guess $= \text{WD}_n$.
    - **previous_plus_advance**: guess $= \text{WD}_\text{prev} + (\text{WD}_n - \text{WD}_{n,\text{prev}})$, where $\text{WD}_\text{prev}$ is the working distance this step's autofocus found on its last run and $\text{WD}_{n,\text{prev}}$ is the predicted working distance at that run. The prediction supplies the change since then, and autofocus keeps the drift it found. The first run uses **nominal_plus_advance**.

    With **stage_update_mode: every_slice**, or with **track_cut_face: false**, $\text{WD}_n$ equals **working_dist_mm** on every slice.

- **search_range_mm** (*float*): The half-width of the search window around the guess, in millimeters. Must be greater than 0.0. Default `0.2`.
- **resolution_width_px** (*int*): The autofocus image width in pixels. One of `768`, `1536`, `3072`, `6144`. Default `768`.
- **hfw_mm** (*float*): The horizontal field width of the autofocus images, in millimeters. Default `0.020`.
- **dwell_us** (*float*): The dwell time of the autofocus images, in microseconds. Default `3.0`.
- **tolerance_um** (*float*): The absolute working-distance tolerance of the search, in microns. Default `1.0`.
- **max_iterations** (*int*): The maximum number of search evaluations per window. Default `15`.
- **save_frames** (*bool*): Save every frame the search reads, for debugging. Default `false`. The frames go to `<exp_dir>/<step name>_autofocus/<slice>/`, one TIF per evaluation, named by the evaluation number and the working distance in mm (for example `03_wd_4.561234mm.tif`). The two comparison frames at the end are saved as `guess_wd_<wd>mm.tif` and `result_wd_<wd>mm.tif`. Each file is the microscope's image object saved directly, so it keeps the microscope metadata, as the step images do. The frames are live-scan reads, so a frame can mix lines from two working distances (see above). Writing the files adds time to each evaluation; the amount is not measured.

The defaults are the values the first FIB-only experiments used. They are a starting point, not a tuned optimum.

Every run appends one row to the step's `Autofocus` dataset in the [experiment log](../../../logging/index.html#autofocus): the slice, the guess, the search result, the WD used, the beam-side advance $B_n$, both sharpness scores, the evaluation count, the window-shift count, and whether the result stayed on a bound.
**previous_plus_advance** reads $\text{WD}_\text{prev}$ and $\text{WD}_{n,\text{prev}}$ from the last rows of an earlier slice. Re-running a slice after a restart therefore uses the same previous run.

## track_cut_face

The cut face recedes by the slice thickness $t$ every slice.
Steps that image or map the cut face with the electron beam must keep it in focus, and an EBSD map must stay on the same material.
pytribeam does this in one of two ways, set by **stage_update_mode** in [General Settings](../../general/index.html):

- **every_slice**: the stage moves the new face back to where the old face was. The working distance and the EDAX scan box stay at their configured values for the whole experiment. Use this for slices thick enough for the stage to place accurately.
- **never**: the stage stays put, because it does not place thin slices accurately. pytribeam changes the working distance and moves the EDAX scan box every slice instead.

The two are the same correction. In the YAML, the only setting is whether a step takes part.

![Working distance and scan box over slices for both modes](stage_update_modes.svg)
*Change from the configured values over 200 slices of 0.1 µm. With **every_slice** the stage takes up the advance, so both stay at 0. With **never** the working distance grows $(n-1)\,t\cos\alpha$ and the EDAX box moves $-(n-1)\,t\tan\alpha$. At $\alpha = 0°$ the box does not move.*

- **track_cut_face** (*bool*): Whether this step follows the receding cut face. Version `1.3` only.
  Default `true` for **image**, **ebsd**, and **eds** steps that image with the electron beam. Set `false` for a step that images something other than the cut face, such as a fiducial on the top surface. Such a step keeps **working_dist_mm** and its scan box on every slice.
  Other steps (ion-beam images, **fib**, **laser**, **custom**) do not track the face. On those steps the key must be omitted or `false`.
  With **every_slice**, the key changes nothing, because the correction is zero.
- **edax_box_sign** (*int*): **Temporary hardware toggle**, on **ebsd** steps only. Version `1.3` only. Allowed values `1` (default) and `-1`.
  It multiplies the EDAX scan-box shift. `1` gives $y_\text{start} = \text{y\_start\_um} - B_n\tan\alpha$ (toward $-y$). `-1` gives $+B_n\tan\alpha$ (toward $+y$). It does not change the working-distance change. Hardware testing on 2026-12-08 suggested the derived direction is flipped, so set `-1` and report whether the box then follows the material. Once hardware confirms a direction, the derivation changes and this key goes away.

### Working distance and scan box

Let $B_n$ be the advance the stage has not taken up before slice $n$. It is $(n-1)\,t$ with **never** and 0 with **every_slice**.
Let $\alpha$ be the angle between the cut-face normal and the electron beam (see [Face angle](#face-angle)).
Each slice a point on the face moves $B_n$ along the face normal: $B_n\cos\alpha$ along the beam, and $B_n\sin\alpha$ across the image.

![One slice at alpha = 70 degrees](cut_face_tracking.svg)
*One slice at the EBSD step of the FIB-only example. The red vector follows one point of the material from face $n$ to face $n+1$, a distance $t$ along the face normal. Its part along the beam (blue) is the working-distance change. Its part across the image (green) is the scan-box shift before the EDAX tilt correction.*

- Working distance: $\text{WD}_n = \text{working\_dist\_mm} + B_n\cos\alpha$. It grows as the face moves away from the beam.
- EDAX scan box, on **ebsd** steps with **EBSD_OEM: EDAX** and an `edax_settings.scan_box`: $y_\text{start} = \text{y\_start\_um} - B_n\tan\alpha$. Without the shift the box drifts down the face. A shift toward $-y$ (up in EDAX) moves it back onto the same material. EDAX places the box in its tilt-corrected sample frame, so the shift is the image shift $B_n\sin\alpha$ divided by $\cos\alpha$. The shift along $x$ is zero.

The formulas use the configured angles and **slice_thickness_um** only. Nothing in them is fitted to measured runs.
Dynamic focus does not enter. The working distance always refers to the image center. Dynamic focus tilts the focal plane about that center, using the tilt of the sample.
For the FIB-only example ($\alpha = 70°$, $t = 0.1$ µm): the working distance grows 34.2 nm per slice, and the scan box moves 274.7 nm per slice. Face-on ($\alpha = 0°$), the working distance grows 0.1 µm per slice.

[Autofocus](#autofocus), if enabled, starts its search from $\text{WD}_n$. It corrects drift that the geometry does not predict.

Validation rejects a tracked **ebsd** step with a scan box when the face is edge-on ($\cos\alpha < 10^{-3}$, within 0.06° of 90°), where the box shift diverges. It also rejects a tracked step with **rotation_side: ebeam_normal** on **sectioning_axis: Z**, where $\alpha$ cannot be computed. Set **track_cut_face: false** on such a step.
A tracked scan box with $\alpha < 0$ is rejected too. The face then tilts the other way in the image, and the box direction for that case has not been derived.

> [!WARNING]
> The values are only as good as **pre_tilt_deg**, the step's **t_deg**, and its **rotation_side**. In the FIB-only example, a face-on step at the FIB rotation labeled **fsl_mill** in place of **fib_mill** gives $\alpha = 72°$ in place of $0°$. Its working distance would grow 0.31 in place of 1.00 µm per µm of advance. Pre-flight prints each step's face angle. Check it before the run.

### Face angle

$\alpha$ follows the general **sectioning_axis**. $T$ is the step's **t_deg**. The [Reference Frame Conventions](../../../reference_frame/index.html#face-angle) page draws $\alpha$ for the three steps of the FIB-only example.

- **Z**: the face is the pre-tilted surface, receding along its normal. $\alpha = s\,\varphi + T$, with **pre_tilt_deg** $\varphi$ and $s = +1$ for **fsl_mill**, $-1$ for **fib_mill**. This covers laser sectioning, and the static FIB geometry where the ion beam runs parallel to the pre-tilted surface.
- **Y-**: the face recedes along stage $-Y$, with **pre_tilt_deg** 0. $\alpha = 90° - T$. The rotation side does not enter.

| Example | axis | $\varphi$ | $T$ | side | $\alpha$ | WD per µm of advance | Box per µm of advance |
|---|---|---|---|---|---|---|---|
| SEM image of the face, face-on | Z | 36° | 36° | fib_mill | 0° | 1.000 µm | 0 |
| SEM image at zero stage tilt | Z | 36° | 0° | fsl_mill | 36° | 0.809 µm | 0.727 µm |
| EBSD position of the FIB-only example | Z | 36° | 34° | fsl_mill | 70° | 0.342 µm | 2.747 µm |
| EBSD setup, zero pre-tilt, face along stage Y | Y- | 0° | 20° | any | 70° | 0.342 µm | 2.747 µm |

Pre-flight prints one line per step: the face angle, and the working-distance and box change per slice. With **every_slice** it notes that the stage takes up the advance.

### Working-distance log

Every step with image settings (**image**, **fib**, **ebsd**, **eds**, either beam) appends one row per slice to its `Working Distance` dataset in the h5 log. The [experiment log](../../../logging/index.html#working-distance) page lists the columns with their units.
The row describes the step's final image or map only, not the alignment or autofocus images:

- the slice and $B_n$ (µm);
- the configured working distance, $\text{WD}_n$, and the working distance read back from the microscope after the operation (mm);
- the face angle (deg), `NaN` for a step that does not track the face;
- the EDAX `y_start_um` sent, `NaN` without a tracked scan box.

The read-back value is the working distance of the step's imaging beam (electron or ion), read after the operation. Minus $\text{WD}_n$, it is what autofocus changed. On an untracked step without autofocus, the three working distances should agree. A difference there means the microscope did not hold the value pytribeam set.
