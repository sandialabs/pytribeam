# Design: stage-update modes, autofocus, and alignment

This page is the design record for folding the FIB-only minimum working example (`workflow_fib_ss.py`) into the main workflow.
The status page (`status.md`) tracks progress. This page holds the reasoning, the math, and the conventions.

## Problem

pytribeam has two slice loops today.

- `workflow.py` moves the stage every slice.
  The cut face returns to the same place under every beam, so working distance and field of view stay fixed.
  The +Z laser sectioning math in `stage.target_position` is verified on hardware.
- `workflow_fib_ss.py` never moves the stage.
  The FIB pattern advances into the sample by one slice thickness per slice.
  The cut face recedes, so the field of view drifts. Template matching on a fiducial measures the drift. Beam shift corrects it.
  Autofocus re-finds the working distance.

The FIB-only loop works on hardware, but it is a one-off.
Its settings are hard-coded, it is reachable only from the GUI runner, and it has no tests.

## The unifying idea: stage-update cadence

The two loops differ in one quantity: how often the stage position updates.
Every slice removes one slice thickness $t$ of material.
Before slice $n$ (1-indexed), the total advance is

$$ A_n = (n - 1)\, t . $$

This matches `increment_factor_m = slice_thickness_m * (slice_number - 1)` in `stage.target_position` (stage.py).
The advance splits into a stage part $S_n$ and a beam part $B_n$, with $A_n = S_n + B_n$.

| `stage_update_mode` | Stage part $S_n$ | Beam part $B_n$ | Status |
|---|---|---|---|
| `every_slice` | $A_n$ | $0$ | Built. Today's +Z laser path, unchanged. |
| `never` | $0$ | $A_n$ | Built. Today's FIB-only path. |
| `interval` | $I \lfloor A_n / I \rfloor$ | $A_n - S_n$ | Designed and unit-tested. Raises `NotImplementedError` at run time. |

For `interval`, $I$ is `stage_update_interval_um` and must be a whole multiple $k$ of $t$.
The code computes in slice counts to avoid floating-point floors: the stage has updated $\lfloor (n-1)/k \rfloor$ times, so $S_n = \lfloor (n-1)/k \rfloor \, k \, t$.
`every_slice` is the case $k = 1$. `never` is the case $k \to \infty$.

The stage part goes through the existing `stage.target_position` math.
The beam part goes to every step that can absorb it:

- **FIB steps** shift the pattern center by the beam part (see "Pattern advance").
- **Steps with alignment enabled** re-center the field of view with beam shift after template matching.
- **Steps with autofocus enabled** focus on the cut face. The search centers on the configured (or last found) working distance plus $k\,B_n$, where $k = \cos\theta$ is `wd_change_per_advance` and $\theta$ is the angle between the imaging beam and the cut-face normal. See "Cut-face incidence angle" below for how $\theta$ follows from pre-tilt, tilt, and rotation side. FIB steps cannot autofocus.
- **EBSD, EDS, and laser steps** do not absorb the beam part yet.
  Their scan boxes and patterns stay fixed while the face recedes.
  The user reported that the EDAX EBSD scan box drifts in FIB-only runs. +Z sectioning does not have this problem because the stage absorbs the full advance.
  The EBSD correction is not the FIB one. EBSD images the face with the electron beam at a different tilt, so the scan-box shift must account for the pre-tilt (user, 2026-12-03).
  Pre-flight warns about these steps until their compensation math is derived and verified on hardware.

## Pattern advance (FIB steps)

Each FIB step sets `mill.pattern.advance`: `axis` (`x` or `y`, in the FIB pattern frame), and `sign` ($\pm 1$). An `offset_slices` key existed in the first draft. It was removed (decision 39): the minimum working example never set it, and the pattern center does the same job.
The pattern center for slice $n$ is the YAML center plus

$$ \Delta_n = \text{sign} \cdot B_n $$

along `axis`.
Slice 1 mills at the YAML center. To start beyond it, move the YAML center.
This reproduces `nominal_fib_pattern_advance_um` (workflow_fib_ss.py:743) in `never` mode, where $B_n = (n-1)\,t$.

> [!WARNING]
> The advance is a linear shift in the patterning frame. This is valid only when the ion beam is perpendicular to the sample top surface.
> In that geometry the FIB looks down on the top surface, which holds the fiducial, and cuts perpendicular to it (user, 2026-12-03).

## Cut-face incidence angle

The autofocus guess (`wd_change_per_advance`, $k$) and any EBSD scan-box shift both depend on the angle $\theta$ between the electron beam and the receding cut face.
In FIB-only runs, the stage often cannot turn the face toward the electron beam, so $\theta$ must come from the pre-tilt, the step's stage tilt, and its rotation side.
This section derives $\theta$. The user confirmed assumptions 1 to 3 and the sign (2026-12-03). The $|k|$ values have not been measured against logged autofocus results.

### Frames and anchors

- Chamber frame: RAW axes as in [Reference Frame Conventions](../reference_frame/README.md). +X out of the door, +Y toward the laser, +Z toward the electron column. The electron beam travels along $\hat{b} = (0, 0, -1)$.
- Stage frame: the translation axes tilt with T. The reference-frame page states this ("the rotation of the tilt axis T rotates the Z and Y axes as well"). It is why the verified +Z stage move does not depend on the step's tilt.
- Tilt: $+T$ is a right-hand rotation about +X. The guide says +T is counterclockwise seen from the front door, where +X points at the viewer.
- Rotation side: $s = +1$ for `fsl_mill` and $s = -1$ for `fib_mill`. `fib_mill` is the sample rotated 180° in R, which flips stage Y.

**Anchor (verified on hardware).** The +Z stage move is $t\,(0, -s\sin\varphi, \cos\varphi)$ in the stage frame (stage.py:384-393). This move brings the new cut face back to the old one, so it points along the top-surface normal:

$$ \hat{n}_\text{top} = (0,\; -s\sin\varphi,\; \cos\varphi) \quad \text{(stage frame).} $$

In the chamber frame at tilt $T$, $\hat{n}_\text{top}$ makes a signed angle $\alpha = s\,\varphi + T$ with +Z, measured toward $-Y$:

$$ \hat{n}_\text{top} = (0,\; -\sin\alpha,\; \cos\alpha) \quad \text{(chamber frame).} $$

A numerical check reproduces the three cases on the reference-frame page:

| Case | Inputs | Model result | Guide |
|---|---|---|---|
| Laser milling | `fsl_mill`, $\varphi = 30°$, $T = 0°$ | top surface ∥ laser (90.0° to the normal) | ∥ laser |
| Laser milling | `fsl_mill`, $\varphi = 36°$, $T = -6°$ | 90.0° | ∥ laser |
| Electron imaging | `fib_mill`, $\varphi = 30°$, $T = +30°$ | $\hat{n}_\text{top} = (0, 0, 1)$ | face ⟂ e-beam |

The laser travels along $(0, -\sin 60°, -\cos 60°)$, from the +Y side at 60° to the electron column.

### FIB-only cut face

Assumptions (confirmed by the user, 2026-12-03):

1. The ion column sits 52° from the electron column, on the −Y side, so the ion beam travels along $(0, \sin 52°, -\cos 52°)$.
   Normal incidence needs $\alpha = 52°$. For $\varphi = 36°$ this is `fsl_mill` with $T = 16°$. `fib_mill` would need $T = 88°$, beyond the stage range.
2. The cut face is perpendicular to the top surface. Its normal (the advance direction $\hat{a}$) lies in the top surface and in the plane perpendicular to the tilt axis X. In other words, the trench runs along X, and the pattern advances along the FIB image y axis with zero scan rotation.
3. Steps differ in R only by 0° or 180° (the two rotation sides). Other R values would turn $\hat{a}$ out of the YZ plane, and the model does not cover them.

Under these assumptions, $\hat{a} = \sigma\,(0, \cos\alpha, \sin\alpha)$ in the chamber frame. $\sigma = \pm 1$ says which way the material is removed. For an imaging step at tilt $T_\text{img}$ with rotation side $s_\text{img}$, let $\alpha = s_\text{img}\varphi + T_\text{img}$. Then

$$ k = \hat{a}\cdot\hat{b} = -\sigma \sin\alpha, \qquad \text{in-image component} = |\cos\alpha| . $$

Example values for $\varphi = 36°$, `fsl_mill` (numerical check):

| Imaging tilt $T$ | $\alpha$ | $\lvert k \rvert$ (WD change per unit advance) | In-image shift per unit advance |
|---|---|---|---|
| 16° (the FIB position) | 52° | 0.788 | 0.616 |
| 0° | 36° | 0.588 | 0.809 |
| 54° | 90° | 1.000 | 0.000 |

For the EBSD setup, the face normal sits 70° from the beam, so $|\sin\alpha| = \cos 70°$. That gives $|k| = 0.342$ and an in-image shift of $0.940$ per unit advance.

### Sign of $k$

$k > 0$ whenever the electron beam can see the cut face. The beam sees the face only from the open trench side, so removing material moves the face away from the beam and the WD grows.
The user measured this on hardware: with fixed stage positions, the electron-beam autofocus WD increases over slices (2026-12-03).
So $k = |\sin\alpha|$, implemented as `advance.wd_change_per_advance(*, pre_tilt_deg, stage_tilt_deg, rotation_side_sign)`.
When $\alpha$ is near 0°, the top surface faces the beam, the cut face is edge-on, and $k \to 0$.

### Not yet determined

- **The in-image direction**, and how tilt correction foreshortens it. This is needed for the EBSD scan box.
- **The 52° column angle.** It is an instrument fact the user supplied, not a value in the code. `constants.py` has no column angles.

## Sign conventions

These are the conventions in the code today. Each one also goes on the guide page that describes its YAML key.

| Quantity | Frame | Convention | Where it is made |
|---|---|---|---|
| Template-match position | image pixels | upper-left corner of the matched patch; +x right, +y down | `alignment.template_match`, `alignment.template_match_subpixel` |
| Template-match shift | image pixels | current minus baseline | `alignment.relative_shift_px` |
| Shift in meters | image plane | pixel shift times $\text{HFW} / \text{width}_\text{px}$ (square pixels, full frame) | `alignment.pixel_size_compute`, `alignment.px_to_dist_m` |
| Beam-shift correction | beam-shift frame | new $= (x - \Delta x,\; y + \Delta y)$ | `alignment.beam_shift_compute` (Block 5 removed the two older copies) |
| Residual pattern shift | pattern frame, +y up | pattern $\Delta = (+\Delta x_\text{image},\; -\Delta y_\text{image})$ | `alignment.pattern_shift_compute` |

The beam-shift sign converged in 2 to 3 iterations on the microscope (docstring of workflow_fib_ss.py:377; the iteration logs are not in the repo).
The residual pattern-shift sign was marked "TODO validate" in the code. The user confirmed on 2026-12-03 that it worked as intended on hardware (decision 36).

## Inventory of the minimum working example (state on 2026-12-03, before refactor)

### Hard-coded autofocus in `image.image_operation` (image.py:2002-2064)

- It runs only when `beam.run_autofocus` is true, `sectioning_axis == FIB_SS`, and the `perform_autofocus` kwarg is true.
- WD guess: YAML WD $+ \; n \, t$. This uses $n$, while the pattern advance uses $n - 1$. That is an off-by-one of one slice thickness.
- Search window: guess $\pm 0.2$ mm.
- Routine settings: 768 px wide, HFW 20 µm, dwell 3 µs, tolerance 1 µm, `testing=False`, `gaussian_fit=False`.
- No YAML key reaches any of these values.

### `auto_functions.py`

- `run_autofocus` always passes `simulating=True` (auto_functions.py:431). In `find_optimal_wd`, that flag skips one of two `set_wd` calls; the second call runs anyway.
- `run_autofocus` compares the guess WD with the optimum and returns whichever scores higher.
- There is one routine (Sobel-variance sharpness, bounded scalar minimization, up to one bounds expansion). There is no registry.
- The "result on the boundary" check passes `rel_tol=0.05 * lower_bound` to `math.isclose` (auto_functions.py:250-251).
  The bound is in meters, near 4e-3, so the effective relative tolerance is near 2e-4, or 0.8 µm at 4 mm.
  The intent was probably 5% of the window width. Block 4 fixes it and states the threshold.
- The expansion loop (auto_functions.py:254-296) computes `lbd` and `upd` once, before the loop, and runs while `count <= 1`.
  A boundary hit therefore shifts the window twice in the same direction, whatever the second search finds. The comment says "Only expand the bounds once".
  The guide specifies the intended behavior: shift once, then re-check.

**Block 4 status of each item above** (`auto_functions.py` is deleted; `autofocus.py` replaces it):

| Item | Block 4 |
|---|---|
| `simulating=True` | Gone. The routine sets the WD on every evaluation, and the caller applies the result to its own image settings. |
| WD guess off-by-one ($n\,t$) | Fixed. The guess uses $B_n$ from `advance.split`, so slice 1 centers on the configured WD. |
| Hard-coded routine values | Gone. `image.autofocus_apply` passes the parsed `SobelBoundedSettings`. |
| Boundary check `rel_tol=0.05 * lower_bound` | Fixed. `BOUNDARY_FRACTION = 0.05` of the window width. |
| Double shift | Fixed. One shift, then a warning if the result is still on a bound. |
| Guess-versus-result comparison | Kept. Strict `<`, so a tie keeps the guess. |
| Live-scan frame (WD changes during scanning) | Kept by user decision: `grab_frame` per evaluation was too slow (2026-12-03). |
| Unused code (`get_background`, `prominence_metric`, `FFT_power_above_thresh`, `std`, the testing plot, `n_points_*`, `do_gaussian_fit`, `hfw_small`) | Not ported. Git history keeps it. |

### `workflow_fib_ss.py`

**Block 5 status:** the alignment items below are resolved.

| Item | Block 5 |
|---|---|
| `FIBSSControlSettings` duplicates the alignment settings | Reduced to the three pattern-advance fields. `step.alignment_settings` is the only alignment record. |
| `_get_optional_attr`, `_coalesce_none`, `step_alignment_policy`, `alignment_settings_for_step`, `control_settings_for_step` | Deleted. |
| `move_stage_for_alignment_placeholder`, `stage_move_required`, `stage_move_from_image_shift_m`, the recenter branch | Deleted (decision 8). |
| `apply_beam_shift_delta` in two places (this file and `image.py`) | Both deleted. `alignment.beam_shift_compute` makes the number once. |
| `pattern_shift_allowed_for_step` never called, so `max_residual_for_pattern_shift_um` had no effect | Enforced in `alignment.pattern_shift_compute`. |
| Beam-shift limit checked on the magnitude | Checked per axis, as the guide states and as `beam_shift.limits` is defined. |
| `TypeError` fallback for an `image_operation` without `suffix` | Deleted. `image_operation` accepts `suffix`. |
| `TemplateMatchSettings.match_threshold` default 0.8 | 0.85, the guide default (decision 12.8). |
| Alignment results not logged | Logged to the `Alignment` dataset, before `result_check`. |
| Last round applies a correction it never verifies | Changed in Block 6 (decision 35): the last round applies none, and a failed run restores the beam shift it read at the start. |
| A FIB step with alignment disabled skips its ion image | Fixed in Block 6: `perform_step` takes the ion image unless alignment already did. |

- `FIBSSControlSettings` (line 87) duplicates `tbt.StepAlignmentSettings` (types.py:1168).
  `perform_fibss_step` copies one into the other on every step (line 1026).
- Pattern advance `axis="y"` and `sign=1.0` exist only as `FIBSSControlSettings` defaults (lines 126-128).
- `_get_optional_attr` (line 151) tolerates fields that may not exist. The fields do exist, so the shim only hides typos.
- `move_stage_for_alignment_placeholder` (line 463) raises `NotImplementedError("Don't move the stage yet!")`.
  `use_stage_recenter` still defaults to true (factory.py:3612).
- A FIB step with alignment disabled skips its ion image.
  `perform_fibss_operation` (line 953) calls `fib.mill_operation` directly. `workflow._perform_fib_operation` takes the image first.
- `run_fib_ss_experiment_cli` (line 1121) has no CLI entry point and does not call `log.experiment_settings`.

### Configuration (`factory.py`)

- `validate_alignment_settings` (factory.py:3466) uses `ignore_extra_keys=True` and has no version gate.
- `alignment_settings` (factory.py:3549) calls `Path(settings.get("reference_image_path"))`. An omitted path raises `TypeError` instead of a message.
- `beam.run_autofocus` defaults through `setdefault(..., False)` (factory.py:1087).

### GUI

- `experiment_controller._execute_step` ran `perform_fibss_step` twice per step in FIB_SS mode. **Fixed in Block 0.**
- `GUI/runner.py:20` imported `workflow_fib_ss` and never used it. **Removed in Block 6**, with the module.

## Target design

### YAML 1.3

```yaml
config_file_version: 1.3
general:
  sectioning_axis: Z                # a direction; FIB_SS is rejected in 1.3
  stage_update_mode: every_slice    # every_slice | never | interval
  stage_update_interval_um: null    # required only for interval
steps:
  fib_mill:
    step_general:
      alignment:                    # optional; strict keys; runs before autofocus
        enabled: true
        reference_image_path: ...
        reference_patch_path: ...
        match_threshold: 0.85
        max_pixel_shift: 2.0
        max_iterations: 3
        max_beam_shift_um: null     # null = the beam's physical limit, read from the microscope
        max_residual_for_pattern_shift_um: null
        use_beam_shift: true
        use_pattern_shift: true
        save_debug_images: true
        debug_dir: null
    mill:
      pattern:
        advance: {axis: y, sign: 1}
  sem_image:                        # FIB steps cannot enable autofocus
    step_general:
      autofocus:                    # optional; strict keys; method selects a registry entry
        enabled: true
        method: sobel_bounded
        wd_guess: nominal_plus_advance   # nominal_plus_advance | previous_plus_advance
        wd_change_per_advance: 1.0
        search_range_mm: 0.2
        resolution_width_px: 768
        hfw_mm: 0.020
        dwell_us: 3.0
        tolerance_um: 1.0
        max_iterations: 15
```

Files at versions 1.0 to 1.2 parse as before and run as `every_slice`.
The user approved these key names on 2026-12-03, then renamed `resolution` to `resolution_width_px` and replaced the `wd_guess` options.
The guide pages are now the specification for every key, default, and error:

- [General Settings](../config_file/general/README.md): `stage_update_mode`, `stage_update_interval_um`.
- [General Step Settings](../config_file/steps/general/README.md): hook order, `alignment`, `autofocus`.
- [FIB Settings](../config_file/steps/fib/README.md): `mill.pattern.advance`.
- [Reference Frame Conventions](../reference_frame/README.md#alignment-sign-conventions): the sign table.
- [Example](../config_file/example/README.md): `no_stage_update.yml`.

### Modules

- `advance.py` (new, AutoScript-free; **built in Block 2**): the stage/beam split and the pattern offset.
  - `StageUpdateMode` (`every_slice`, `never`, `interval`) and `PatternAxis` (`x`, `y`) enums.
  - `AdvanceSplit(total_um, stage_um, beam_um, stage_slices, beam_slices)` and `PatternAdvance(axis, sign)` records, plus `PatternOffset(dx_um, dy_um)`.
  - `advance.interval_slices(*, slice_thickness_um, interval_um) -> int` returns $k$. It rejects an interval that is not a whole multiple within a relative tolerance of $10^{-9}$, which absorbs YAML float rounding (0.3 / 0.1 = 2.9999999999999996).
  - `advance.split(*, slice_number, slice_thickness_um, mode, interval_um=None) -> AdvanceSplit`.
  - `advance.pattern_offset_um(*, advance_split, slice_thickness_um, pattern_advance) -> PatternOffset`, the nominal offset without the alignment residual.
  - `advance.wd_change_per_advance(*, pre_tilt_deg, stage_tilt_deg, rotation_side_sign) -> float`, $k = |\sin(s\varphi + T)|$.
  - **Block 3:** `advance.stage_update_parse(*, mode_value, interval_um, slice_thickness_um)` and `advance.pattern_advance_parse(*, settings, mode, pattern_is_box, step_name)`, the strict YAML parsers for the general keys and `mill.pattern.advance`.
  - **Block 3:** `advance.stage_slice_number(*, slice_number, slice_thickness_um, mode, interval_um=None) -> int` returns $m = S_n/t + 1$. `stage.stage_slice_number(*, slice_number, general_settings)` passes $m$ to the unchanged `stage.target_position`, so `every_slice` keeps $m = n$ and `never` uses $m = 1$. It raises `NotImplementedError` for `interval`. `stage.step_start_position` and the GUI stage-move planner call it.
  - **Block 6:** wired in. `workflow.pattern_offset_compute` calls `pattern_offset_um`, then `advance.pattern_offset_add(*, nominal, residual)` adds the alignment residual. `test_advance.py` still checks the offset against a copy of the deleted `nominal_fib_pattern_advance_um` for slices 1 to 50.
  - **Block 6:** `advance.mode_warning_compose(*, mode, step_name, step_type) -> Optional[str]` returns the pre-flight warning. Only laser steps warn, and only when the stage does not follow the advance (decision 34).
- `autofocus.py` (new; **parser built in Block 3**): `AutofocusMethod`, `WDGuess`, `SobelBoundedSettings`, `AutofocusSettings`, the `METHODS` registry (method → settings record and parser), and `autofocus.settings_parse(*, settings, step_name)`.
  A new routine registers by name and declares its own parameter parser. **Block 4** added the routine:
  - `MethodEntry` gained `run`. `autofocus.run(*, settings, microscope, beam_name, guess_wd_mm, sleep)` dispatches to it and returns `AutofocusResult` (guess, search result, WD used, both scores, evaluations, window shifts, on-boundary flag; WDs in mm).
  - `autofocus.wd_guess_mm(*, wd_guess, nominal_wd_mm, wd_change_per_advance, beam_advance_um, previous)` and `autofocus.previous_select(*, rows, slice_number)`.
  - `autofocus.search_bounded(*, score, bounds_m, tolerance_m, max_iterations) -> SearchResult`, the window-shift logic with a score callable, so detached tests drive it with an analytic peak.
  - `autofocus.sobel_variance(*, image)` and `autofocus.frame_at_wd(*, scan, wd_m)`. The routine reaches the microscope only by attribute, so the module still does not import AutoScript.
  - `image.autofocus_apply(*, step, image_settings, general_settings, slice_number)` computes the guess, runs the method, logs the row with `log.autofocus`, and returns image settings with the new WD.
  - A second method, for example the built-in `microscope.auto_functions.run_auto_focus(RunAutoFocusSettings(...))`, adds one enum value, one settings record, one parser, and one `run`. The user named it as a candidate (2026-12-03). It is not built.
- `alignment.py`: **Block 3** dropped its `constants` import, so it no longer pulls in AutoScript through `types`. Before Block 3, `AGENTS.md` called it AutoScript-free, and that was wrong.
  It gained `AlignmentSettings` and `alignment.settings_parse(*, settings, exp_dir, step_name, step_is_fib)`.
  **Block 5** added the loop. Image acquisition and beam-shift I/O are passed in as callables, so detached tests fake them:
  - `alignment.run(*, settings, image_acquire, beam_shift_read, beam_shift_write, pixel_size_m, slice_number) -> AlignmentResult`. `image_acquire(iteration) -> Path`; `beam_shift_read() -> (x_m, y_m)`; `beam_shift_write(x_m, y_m)`.
  - `AlignmentResult.status` is an `AlignmentStatus`: `converged`, `measured` (`use_beam_shift: false`), `not_converged`, `low_score`, `beam_shift_limit`. Measurement outcomes never raise, so the caller logs the result and then calls `alignment.result_check(*, result, step_name, slice_number)`, which raises for the three failures. The reference image failing to match its own patch raises from `alignment.baseline_measure` before the loop.
  - The sign helpers: `alignment.beam_shift_compute(*, current_m, shift_m)` ($(x - \Delta x,\; y + \Delta y)$), `alignment.pattern_shift_compute(*, settings, result)` ($(+\Delta x,\; -\Delta y)$, zero unless `use_pattern_shift`, raises above `max_residual_for_pattern_shift_um`), `alignment.beam_shift_within(*, shift_m, limit_um)` (per axis), `alignment.pixel_size_compute(*, hfw_mm, width_px)`.
  - `log.alignment(*, step_number, step_name, slice_number, log_filepath, result)` appends to the step's `Alignment` dataset.
- `workflow.py`: one `perform_step` with optional hooks in a fixed order:
  retract → stage move (mode-aware) → alignment → autofocus → operation.
  This is the order of the minimum working example: alignment images are taken with autofocus off, at the configured WD, and autofocus runs inside the step's own image.
- `factory.py` (**Block 3**): `alignment_settings`, `autofocus_settings`, and `beam_shift_limit_um` add the microscope- and step-dependent checks on top of the pure parsers: the step-type rules, the physical beam-shift limit, and the computed $k$.
- `workflow_fib_ss.py`: **deleted in Block 6.** `workflow.perform_step` is the only loop. The GUI runner and the CLI both call it.
  - `workflow.alignment_run(*, step, general_settings, microscope, slice_number)` builds the callables, calls `alignment.run`, logs with `log.alignment`, then `alignment.result_check`.
  - `workflow.alignment_image_acquire` takes one alignment image into `<exp_dir>/<step>_alignment/`.
  - `workflow.alignment_image_keep` copies the last alignment image to `<exp_dir>/<step>/<slice>.tif`, the ion image of a FIB step.
  - `workflow.pattern_offset_compute` adds `advance.pattern_offset_um` and the alignment residual. `fib.pattern_shift` applies it.
  - `advance.mode_warning_compose` is the pre-flight warning rule (laser steps only).

### Stage recentering

Stage recentering leaves the `alignment` block.
Periodic stage moves belong to the `interval` stage-update mode, which moves the stage on a schedule and hands the remainder to the beam.

### Beam-shift limits

`alignment.max_beam_shift_um: null` means the physical limit of the step's beam. Validation reads that limit from the microscope, and rejects any configured value above it.
The plan is to read the AutoScript `beam_shift.limits` property of the electron or ion beam. It reports a range per axis.
`factory.beam_shift_limit_um` returns the smallest absolute bound over both axes, in µm. The bounds are in meters. The simulator reports ±1 m for both beams (Block 3, confirmed by the user). The microscope is expected to report about ±50 µm (electron) and ±25 µm (ion); a hardware test checks it.
