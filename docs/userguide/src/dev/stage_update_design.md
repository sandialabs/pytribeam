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
- **Steps with autofocus enabled** focus on the cut face. The search centers on the configured (or last found) working distance plus $k\,B_n$, where $k$ is `wd_change_per_advance` (default 1.0, from the minimum working example, unverified).
- **EBSD, EDS, and laser steps** do not absorb the beam part yet.
  Their scan boxes and patterns stay fixed while the face recedes.
  The user reported that the EDAX EBSD scan box drifts in FIB-only runs. +Z sectioning does not have this problem because the stage absorbs the full advance.
  The EBSD correction is not the FIB one. EBSD images the face with the electron beam at a different tilt, so the scan-box shift must account for the pre-tilt (user, 2026-12-03).
  Pre-flight warns about these steps until their compensation math is derived and verified on hardware.

## Pattern advance (FIB steps)

Each FIB step sets `mill.pattern.advance`: `axis` (`x` or `y`, in the FIB pattern frame), `sign` ($\pm 1$), and `offset_slices` (an integer $o \ge 0$).
The pattern center for slice $n$ is the YAML center plus

$$ \Delta_n = \text{sign} \cdot \left( B_n + o\, t \right) $$

along `axis`.
With $o = 0$, slice 1 mills at the YAML center. With $o = 1$, slice 1 mills one slice thickness beyond it.
This reproduces `nominal_fib_pattern_advance_um` (workflow_fib_ss.py:743) in `never` mode, where $B_n = (n-1)\,t$.

> [!WARNING]
> The advance is a linear shift in the patterning frame. This is valid only when the ion beam is perpendicular to the sample top surface.
> In that geometry the FIB looks down on the top surface, which holds the fiducial, and cuts perpendicular to it (user, 2026-12-03).

## Sign conventions

These are the conventions in the code today. Each one also goes on the guide page that describes its YAML key.

| Quantity | Frame | Convention | Where it is made |
|---|---|---|---|
| Template-match position | image pixels | upper-left corner of the matched patch; +x right, +y down | `alignment.template_match`, `alignment.template_match_subpixel` |
| Template-match shift | image pixels | current minus baseline | `alignment.relative_shift_px` |
| Shift in meters | image plane | pixel shift times $\text{HFW} / \text{width}_\text{px}$ (square pixels, full frame) | `workflow_fib_ss.compute_image_pixel_size_m`, `alignment.px_to_dist_m` |
| Beam-shift correction | beam-shift frame | new $= (x - \Delta x,\; y + \Delta y)$ | `image.apply_beam_shift_delta` (image.py:839) and a duplicate at workflow_fib_ss.py:377 |
| Residual pattern shift | pattern frame, +y up | pattern $\Delta = (+\Delta x_\text{image},\; -\Delta y_\text{image})$ | `workflow_fib_ss.pattern_shift_from_image_shift_m` |

The beam-shift sign converged in 2 to 3 iterations on the microscope (docstring of workflow_fib_ss.py:377; the iteration logs are not in the repo).
The residual pattern-shift sign is marked "TODO validate" in the code. Hardware has not checked it.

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

### `workflow_fib_ss.py`

- `FIBSSControlSettings` (line 87) duplicates `tbt.StepAlignmentSettings` (types.py:1168).
  `perform_fibss_step` copies one into the other on every step (line 1026).
- Pattern advance `axis="y"`, `sign=1.0`, `offset_slices=0` exist only as `FIBSSControlSettings` defaults (lines 126-128).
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
- `GUI/runner.py:20` imports `workflow_fib_ss` and never uses it.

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
        advance: {axis: y, sign: 1, offset_slices: 0}
  sem_image:                        # a FIB step cannot enable both alignment and autofocus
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

- `advance.py` (new, AutoScript-free): the stage/beam split and the pattern offset.
- `autofocus.py` (new): the `METHODS` registry, `autofocus.run`, and `sobel_bounded` ported from `auto_functions.py`.
  A new routine registers by name and declares its own parameter schema.
- `alignment.py`: gains the beam-shift control loop. Image acquisition and beam-shift I/O are passed in as callables, so detached tests can fake them.
- `workflow.py`: one `perform_step` with optional hooks in a fixed order:
  retract → stage move (mode-aware) → alignment → autofocus → operation.
  This is the order of the minimum working example: alignment images are taken with autofocus off, at the configured WD, and autofocus runs inside the step's own image.
- `workflow_fib_ss.py`: deleted once Block 6 lands.

### Stage recentering

Stage recentering leaves the `alignment` block.
Periodic stage moves belong to the `interval` stage-update mode, which moves the stage on a schedule and hands the remainder to the beam.

### Beam-shift limits

`alignment.max_beam_shift_um: null` means the physical limit of the step's beam. Validation reads that limit from the microscope, and rejects any configured value above it.
The plan is to read the AutoScript `beam_shift.limits` property of the electron or ion beam. It reports a range per axis.
**Unverified:** the sandbox has no AutoScript. Confirm the property name and units on the simulator in Block 3.
