# Development status

This page is the handoff between sessions and the source of truth for progress.
The design reasoning, math, and conventions live in [the stage-update design page](stage_update_design.md).

## Where things stand

Goal: one slice loop, with a general `stage_update_mode` (`every_slice`, `never`, `interval`).
Autofocus and template-matching alignment become optional per-step blocks.
The FIB-only minimum working example (`workflow_fib_ss.py`) folds into `workflow.py`.

| Block | Scope | Code | Tests | Simulator | Hardware |
|---|---|---|---|---|---|
| 0 | Notes, `AGENTS.md`, GUI double-call fix | done, committed (56a2817) | none (7-line deletion) | not run | not run |
| 1 | Guide: YAML 1.3 spec, example file, sign conventions | done, committed (04abeaf) | example YAML parses (PyYAML); `mdbook build` not run | n/a | n/a |
| 2 | `advance.py`: stage/beam split, pattern offset, WD factor $k$ | done, committed (672809e) | 78 detached in `tests/test_advance.py`; 8 of 8 mutations caught | n/a (pure) | n/a (pure) |
| 3 | types + factory for YAML 1.3; stage moves follow `stage_update_mode` | done, committed (9717456) | 180 detached (`test_advance`, `test_autofocus`, `test_alignment`); 17 simulated in `test_factory.py`, 3 in `test_stage.py`, 1 GUI test; 9 of 9 mutations caught | 739 of 739 pass (737 in the full run, plus the 2 fixed tests re-run: 7 of 7 matched pass) | not run |
| 4 | `autofocus.run`, `sobel_bounded` routine, h5 `Autofocus` log, `previous_plus_advance`; delete `auto_functions.py` | done, committed (c9dc1e4) | 64 detached in `test_autofocus.py` (29 new for the routine); 4 simulated (2 `TestAutofocusApply`, 2 `TestAutofocusLog`); 11 of 11 mutations caught | 773 passed, 36 skipped (full suite, 2026-12-03) | not run |
| 5 | Alignment control loop in `alignment.py`, h5 `Alignment` log; `workflow_fib_ss.py` calls it | done, not committed | 39 new detached in `test_alignment.py` (27 → 66); 1 simulated (`TestAlignmentLog`); 17 of 17 mutations of `alignment.py` caught; the `workflow_fib_ss.py` wiring has no mutation test | 813 passed, 36 skipped; `test_alignment`, `test_log`, `test_image`: 100 passed, 2 skipped (2026-12-03) | not run |
| 6 | One loop in `workflow.py`; delete `workflow_fib_ss.py` | done, committed after the simulated run | 10 orchestration tests in `test_workflow.py` with a fake microscope (they import `types`, so they run in the simulated tier); 10 new in `test_advance.py`; 3 new in `test_alignment.py`; 1 simulated end-to-end `never` run; 1 simulated autofocus-fallback test; 8 of 8 mutations caught | 833 passed, 36 skipped (2026-12-04; the end-to-end `never` run passed) | not run |
| FT | Cut-face tracking (decision 53), autofocus `save_frames`, `Working Distance` log; cmdrun removal; guide figures | done, not committed | detached 373 pass (6 files); 28 cut-face, WD-log, and autofocus-apply tests pass under the stub; 15 of 15 mutations caught | 988 passed, 36 skipped (before the `save_frames` metadata fix) | not run (checks 4, 7, 9, 10) | detached: `test_advance.py` face geometry and face-tracking parser; `test_check.py` updated. Stub: 9 of 17 face-tracking factory tests and 4 of 4 workflow tests pass (the other 8 need the simulator microscope); 9 of 9 mutations caught | not run | not run (checks 9, 10) |
| 7 | GUI configurator entries for the 1.3 keys (stage update, alignment, autofocus, pattern advance), in the repo's current parsing style | not started | | | |

Test count in the sandbox (2026-12-06, after the cut-face rewrite): 373 pass in the 6 detached files (381 after the withdrawn first build; its face-tracking parser tests were replaced by smaller `track_cut_face` tests). The breakdown below is from the EBSD derivation, when the count was 310: That is 141 `test_advance.py`, 64 `test_autofocus.py`, 69 `test_alignment.py`, 12 `test_check.py`, 4 `test_command_line.py`, and 20 `test__package_metadata.py`.
The other 23 test files fail to collect here, because the sandbox has no AutoScript.
With a throwaway AutoScript stub (see `AGENTS.md`), `tests/gui/test_gui_experiment_controller.py` passes 64 of 64, and `test_factory.py` and `test_stage.py` collect 39 and 19 tests. The stub does not stand in for the simulator.
The simulated tier first ran on Block 3 (offline machine, Python 3.8.12, 2026-12-03): 737 passed, 2 failed, 35 skipped (hardware only), 774 collected.
Both failures were test defects. After the fix, a re-run of the 7 tests matching `-k "test_fib or above_physical_limit"` passed 7 of 7.

## Results

- **Beam-shift limit on the simulator: $10^6$ µm (±1 m)**, read by `factory.beam_shift_limit_um` (offline machine, 2026-12-03). The user measured ±1 m on both electron and ion beams in the simulator, so the code reads the property correctly, and the unit is meters.
  Read on the microscope (check 2): about ±26 µm for the electron beam and ±50 µm for the ion beam. The first user report had the beams swapped (±50 µm electron, ±25 µm ion), and the guide repeated it until 2026-12-05. `TestBeamShiftLimit.test_hardware_limit_is_tens_of_microns` reads it.
  *Correction:* the agent first called 1 m "not a physical value" and suspected a placeholder or the wrong unit. The simulator reports 1 m by design.
Baseline claims carried from the code, not re-measured:

- The +Z laser stage math is verified on hardware (user, 2026-12-03).
- The FIB-only beam-shift loop converged in 2 to 3 iterations on the microscope (docstring of the deleted `workflow_fib_ss.py`). The logs are not in the repo.

## Decisions

1. **The mode key names stage-update cadence.** The difference between the two workflows is how often the stage updates: every slice for +Z laser, never for +Y FIB, every N µm for a future middle range.
   `sectioning_axis` keeps meaning a direction. The term "FIB_SS" leaves the user-facing vocabulary. (User, 2026-12-03.)
2. **Model three modes, build two.** `every_slice` and `never` run. `interval` is designed and unit-tested, and raises `NotImplementedError` at run time. (User, 2026-12-03.)
3. **The +Z laser path stays byte-for-byte.** Its math is verified on hardware. (User, 2026-12-03.)
4. **Autofocus is a per-step `step_general.autofocus` block** with a `method` key that selects a registry entry. `beam.run_autofocus` retires. (User, 2026-12-03.)
5. **Pattern advance is set per FIB step** (`mill.pattern.advance`), because the direction depends on that step's pattern and view. (User, 2026-12-03.)
6. **New YAML blocks reject unknown keys.** The rest of the schema stays permissive until the pre-1.0 cleanup. (User, 2026-12-03.)
7. **The new keys bump the YAML version to 1.3.** (User, 2026-12-03.)
8. **Stage recentering leaves `alignment`.** The `interval` mode owns periodic stage moves. The recentering stub raised `NotImplementedError`, and thin FIB slicing does not need it. (Agent proposal; the user left the choice open, 2026-12-03.)
9. **Notes live in `AGENTS.md` and `docs/userguide/src/dev/`.** (User, 2026-12-03.)
10. **No migration shim for existing UCSB YAML files.** The team writes a new 1.3 file from the guide and the example. (User, 2026-12-03.)
11. **The key names in the design page's YAML 1.3 sketch are approved.** (User, 2026-12-03.)

12. **Block 1 spec choices, as reviewed by the user (2026-12-03):**
    1. Alignment `reference_image_path` and `reference_patch_path` are required. The `exp_dir/templates/fib_image.tif` fallback goes away. (Accepted.)
    2. On a FIB step, the last alignment image is the slice's ion image. The step takes no second ion image, to avoid an extra ion dose. Image, EBSD, and EDS steps take their own image after alignment. (Accepted.)
    3. `use_pattern_shift` defaults to `true` on FIB steps and `false` elsewhere. `true` on a non-FIB step is a validation error. (Accepted.)
    4. **Hook order: retract, stage move, alignment, autofocus, operation.** (User reversed the agent's order.)
       Autofocus targets the cut face, which recedes every slice. The alignment fiducial sits on the top surface, and its focus should change only when the stage moves.
       This is also the order of the minimum working example. The agent's first draft had it backwards.
       Consequence: a FIB step cannot enable both hooks. *(Replaced by decision 17: a FIB step cannot enable autofocus at all.)*
    5. Autofocus never changes the FIB `mill` beam working distance. (User: milling focus should likely never change.) *(The warning is replaced by the error in decision 17.)*
    6. `mill.pattern.advance` is required for `never` and `interval`. A `selected_area` pattern is rejected in those modes, because its image processing places the pattern dynamically. (Accepted.)
    7. `stage_update_interval_um` must be a whole multiple of `slice_thickness_um`. (Accepted.)
    8. Defaults come from the minimum working example. `alignment.TemplateMatchSettings.match_threshold` moved from 0.8 to 0.85 in Block 5. (Accepted.)
    9. `sobel_bounded` shifts its window once on a boundary hit, then re-checks. (Accepted: intended behavior, not the current code.)
13. **`max_beam_shift_um: null` means the beam's physical limit, read from the microscope.** A larger value is a validation error. (User, 2026-12-03.)
14. **The autofocus WD guess follows the expected cut-face position.** `wd_guess` is `nominal_plus_advance` (default) or `previous_plus_advance`. The new key `wd_change_per_advance` (default 1.0) holds the geometry factor that the minimum working example hard-coded. `resolution` became `resolution_width_px`. (User, 2026-12-03.)
15. **FIB pattern advance and residual shift are linear only when the ion beam is perpendicular to the sample top surface.** The guide states this limit. EBSD scan-box shifts need a pre-tilt correction instead. (User, 2026-12-03.)
16. **`wd_change_per_advance` is $k = \cos\theta$, where $\theta$ is the angle between the imaging beam and the cut-face normal, and $\theta$ must come from the geometry.** (User, 2026-12-03.)
    In +Z laser runs the sample is usually rotated and tilted so the face is perpendicular to the e-beam ($k = 1$). FIB-only runs often cannot do that, so $\theta$ depends on `pre_tilt_deg`, the step's `t_deg`, and `rotation_side`.
    The agent drafted the derivation on the design page ("Cut-face incidence angle"). It reproduces the three reference-frame cases. Until the user verifies it, the YAML key is set by hand.
    *Corrections, in order:* the agent first estimated $|k| = \cos 38° = 0.788$ for an SEM at the FIB stage position. The user's first reply suggested the face is turned toward the e-beam, so the agent withdrew the estimate. The user then clarified that FIB-only runs often cannot turn the face. The draft model gives $|k| = 0.788$ again for that case ($\varphi = 36°$, `fsl_mill`, $T = 16°$), now as one row of a general formula.
17. **A FIB step cannot enable autofocus.** Validation raises an error. FIB steps image and mill on the top surface, perpendicular to the ion beam, and its working distance does not change. This replaces the earlier warning and the alignment-plus-autofocus rule. (User, 2026-12-03.)

18. **pytribeam computes $k = |\sin(s\,\varphi + T)|$ for electron-beam autofocus.** `wd_change_per_advance: null` (the default) means computed; a number overrides it. Ion-beam image steps and `ebeam_normal` steps must set a number. (User confirmed assumptions 1 to 3 and the sign, 2026-12-03.)
    Sign: the e-beam autofocus WD increases over slices with fixed stage positions, as the cut face recedes from the beam (user, hardware). This holds for any visible face, because the beam sees the face from the open trench side.
    *Superseded twice:* decision 42 made the factor axis-aware ($\lvert a_Z\rvert$), and decision 49 replaced $\lvert a_Z\rvert$ with $1/\lvert a_Z\rvert$.
19. **`stage_update_mode` is optional at 1.3 and defaults to `every_slice`.** The GUI configurator writes the newest version, `max(VERSIONS)`, without the new keys. A required key would break every file the GUI saves. (Agent, Block 3.)
20. **`sectioning_axis: FIB_SS` is rejected at every version.** The error names `config_file_version 1.3` with `stage_update_mode: never`. No released file used FIB_SS (decision 10). (Agent, Block 3.)
21. **`general.EDAX_settings` is optional unless `EBSD_OEM` or `EDS_OEM` is `EDAX`.** Before Block 3, every file at 1.1 or later went through the EDAX connection check, even with no EDAX detector. This was a pre-existing bug, and it blocked the 1.3 example file. (Agent, Block 3.)
22. **Stage moves follow `stage_update_mode` from Block 3 on.** `stage.stage_slice_number` maps slice $n$ to $m = S_n/t + 1$ and passes $m$ to the unchanged `stage.target_position`.
    `every_slice` gives $m = n$, so the verified +Z math runs exactly as before (detached test: slices 1 to 400; simulated test: the `test_pretilt` numbers). `never` gives $m = 1$. `interval` raises `NotImplementedError` (decision 2).
    Without this change, a `never` file run from the GUI would have moved the stage every slice. `workflow_fib_ss` used to skip the move through the FIB_SS branch of `target_position`, and Block 3 rejects FIB_SS. (Agent, Block 3.)
23. **Bridges until Block 6.** The CLI (`workflow.run_experiment_cli`) raises `NotImplementedError` for any mode other than `every_slice`, because only the GUI runner dispatches `never` steps to `workflow_fib_ss.perform_fibss_step`.
    *(Autofocus part resolved in Block 4: `image.autofocus_apply` passes the parsed settings to `autofocus.run`.)*
24. **Config parsing stays in two styles until the 1.0 version lock-down.** The Block 3 parsers move to `schema` then (pre-1.0 cleanup item 2). (User, 2026-12-03.)
25. **`sobel_bounded` keeps the live-scan acquisition.** The beam scans while the WD changes, and each frame is read 1.1 frame times after the change, so a frame can mix two WDs. A full `grab_frame` per evaluation was too slow on the microscope. (User, 2026-12-03.)
26. **Autofocus results go to the h5 log in Block 4, not Block 5.** Each run appends a row to `<step>/Autofocus` (guess, search result, WD used, $B_n$, both scores, evaluations, window shifts, on-boundary flag). `previous_plus_advance` reads the last row of an earlier slice, so it survives a GUI restart. (User chose the log over in-memory state, 2026-12-03.)
27. **Autofocus routine fixes in Block 4** (see the table on the design page): the guess uses $B_n$ (slice 1 at the configured WD, not one $t$ beyond it); the boundary margin is 5% of the window width; the window shifts at most once, then warns. The guess-versus-result comparison and the 0.75 shift fraction are unchanged. Unused code in `auto_functions.py` (background, prominence, FFT metrics, plot) was not ported. (Agent, Block 4.)
28. **The built-in AutoScript autofocus is a candidate second method.** `microscope.auto_functions.run_auto_focus(RunAutoFocusSettings(...))`, with `Standard` and `Volumescope` variants. It registers as a new `method` with its own keys. Not built. (User, 2026-12-03.)
29. **The alignment loop lives in `alignment.run`** and takes callables (`image_acquire`, `beam_shift_read`, `beam_shift_write`), so detached tests fake the microscope. Measurement outcomes never raise from `run`. The caller logs the result to `<step>/Alignment`, then `alignment.result_check` raises. A failed run therefore leaves a log row. Statuses: `CONVERGED`, `MEASURED` (`use_beam_shift` false), `NOT_CONVERGED`, `LOW_SCORE`, `BEAM_SHIFT_LIMIT`. (Agent, Block 5.)
30. **`max_beam_shift_um` is a per-axis limit,** matching the guide ("on either axis"). A correction that exceeds it on x or y returns `BEAM_SHIFT_LIMIT` and writes nothing. (Agent, Block 5.)
31. **`max_residual_for_pattern_shift_um` is now enforced.** It applies only with `use_pattern_shift`. The parser accepted it before, and no code read it. (Agent, Block 5.)
32. *(Replaced by decision 35.)* The last round applied its correction without verifying it. Block 6 removed that.
33. **Block 5 removed duplicate and dead code** from `workflow_fib_ss.py` (1195 → 516 lines) and `image.apply_beam_shift_delta`. `workflow_fib_ss.py` stays a bridge until Block 6. (Agent, Block 5.)
34. **`never` mode warns only for laser steps.** EBSD and EDS steps run without a warning, because the minimum working example used EBSD. Laser thin slicing is unproven. (User, 2026-12-03.)
35. **A failed alignment restores the last good beam shift.** When the loop ends `NOT_CONVERGED`, `LOW_SCORE`, or `BEAM_SHIFT_LIMIT`, it writes back the beam shift it read at the start of the run, prints that it did, and the run still stops. That value is the last known good one: the previous slice converged there, or the user set it. The last round of a non-converging run also applies no correction. Implemented in `alignment.run` during Block 6. This replaces decision 32. (User, 2026-12-03.)
36. **The residual pattern-shift sign is hardware-verified.** The minimum working example applied (+Δx, −Δy) and it worked. (User, 2026-12-03.)
37. **Block 6 behavior (User, 2026-12-03):**
    - The CLI block on `never` (decision 23) is lifted. The GUI stays the recommended entry, because it can exit the loop cleanly.
    - Alignment and autofocus are subroutines of their step. A step skipped by `frequency` skips both.
    - A FIB step that follows alignment uses the last alignment image as its ion image and saves it under the FIB step's own filename, in a directory separate from the alignment iteration folder. The alignment folder is extra data, inspected only when a problem appears.
    - `previous_plus_advance` falls back to the nominal WD with a warning when the log cannot be read.
38. **EBSD scan-box correction is derived before the hardware run, and checked on hardware.** The derivation is on the design page ("EBSD scan-box shift"). `advance.scan_box_shift_um` returns two magnitudes for the configured axis: the image-plane shift $B\lvert a_Y\rvert$ and the face-plane shift $B\lvert a_Y\rvert/\lvert a_Z\rvert$ (decision 42). The slice loop does not call it. Which magnitude the EDAX scan box needs, and the sign, come from hardware checks 7a and 7b. (User, 2026-12-04.)
39. **`offset_slices` is removed.** Every version of `workflow_fib_ss.py` (6 commits, `0e52172` to `9717456`) declared it as a dataclass default of 0, and no call site set it. The pattern center covers the same placement. Removed from `advance.py`, the guide, the example YAML, and the tests; a YAML that still sets it fails with "unknown keys". Separate commit before Block 6. (User, 2026-12-03.)
40. **The CLI may be deprecated.** The GUI is the recommended entry because it can exit the loop cleanly. Block 6 lifts the `never` block on the CLI and prints no extra notice. Deprecation is a later decision. (User, 2026-12-03.)
41. **Block 6 implementation choices (agent):**
    - The hooks live in `workflow.py` (`alignment_run`, `alignment_image_acquire`, `alignment_image_keep`, `pattern_offset_compute`). Autofocus stays inside `image.image_operation`, so it runs inside each image step's own image, as before.
    - `image_operation` lost its `perform_autofocus` kwarg. Alignment images use a copy of the step with default (disabled) autofocus, so they keep the configured WD.
    - A FIB step that ran alignment gets its ion image by copying the last alignment image to `<exp_dir>/<step>/<slice>.tif`. The alignment folder stays an audit trail (decision 37).
    - `perform_step` moves the pattern with the new `fib.pattern_shift` and passes the shifted copy to `perform_operation`. The original step stays unchanged.
    - `previous_plus_advance` warns and uses the nominal guess when the log cannot be read (`OSError`), or when slice 2 or later finds no earlier row (decision 37).
    - The pre-flight warning rule moved to `advance.mode_warning_compose`, so a detached test covers it. Only laser steps warn (decision 34).
    - The CLI no longer rejects `never`, and checks `start_step` against the step count.
    - **Defect found and fixed:** `fib.mill_operation` called `Path.join`, which `pathlib.Path` lacks. A selected-area pattern would have raised `AttributeError` on every slice. It now uses `Path(exp_dir).joinpath(...)`. A simulated test of a selected-area mill has not run.
42. **The cut-face direction follows `sectioning_axis`.** (User rule and agent derivation, 2026-12-04.)
    - `Z`: any `pre_tilt_deg` (with `rotation_side`). The face recedes along the top-surface normal $\hat a = (0,-\sin\alpha,\cos\alpha)$ with $\alpha = s\varphi + T$. $k = \lvert\cos\alpha\rvert$.
    - `Y+`/`Y-`: `pre_tilt_deg` 0.0 only, with every implemented `stage_update_mode` (decision 43). $\hat a = \pm(0,\cos T,\sin T)$, and $k = \lvert\sin T\rvert$. A pre-tilted Y cut would need a Z move too, which is not wanted for thin slices.
    - `X+`/`X-`: rejected as not implemented.
    - `advance.cut_axis_check` enforces this in `factory.general()`, at validation. The Z math is untouched.
    - The two faces are perpendicular, so sine and cosine swap at the same angle. At $\alpha = T = 20°$: $k = 0.940$ for `Z`, 0.342 for `Y-`.
    - Withdrawn: the first derivation (one in-surface face, $k = \lvert\sin\alpha\rvert$, for every axis), and the proposal to derive `rotation_side` from `r_deg`.
    - Evidence: the hardware "WD grows" measurement was a `-Y` cut, so it supports the `Y` row. The `Z` row is computed and not measured (hardware check 4, run once per axis).
    - *Corrected by decision 48:* this decision called the FIB-only EBSD setup a `Y-` cut at $T = 20°$. The MWE is a `Z` face with 36° pre-tilt. The $k$ values here are $\lvert a_Z\rvert$; decision 49 replaces them for autofocus.
43. **`Y+`/`Y-` move the stage Y, in every implemented mode.** (User, 2026-12-04; my first rule allowed only `never`, which was wrong.) The stage Y move is $-s\,S_n$ for `Y-` and $+s\,S_n$ for `Y+`, where $S_n$ is the stage part of the advance and $s$ is $+1$ for `fsl_mill`, $-1$ for `fib_mill`. `advance.y_move_um` makes the number and `stage.target_position` adds it. Evidence: the user's FIB-only branch has `NEG_Y_FIB` with `FSL_MILL` at $y_0 - A$ and `FIB_MILL` at $y_0 + A$, the same signs. `Y+` is the mirror image and has no hardware check (check 8). The Z math is untouched, and `ebeam_normal` raises for Y cuts.
    - Validation owns every rejection: pre-tilt other than 0.0 for `Y±`, `X±`, and now `interval` (`advance.mode_support_check`). The `NotImplementedError` in `stage.stage_slice_number` stays as a backstop only.
    - The advance math for `interval` is unchanged and tested. The mode has no hardware check, so validation rejects it until one exists.
44. **The EBSD scan-box shift uses the image plane only.** (User, 2026-12-04: the EBSD step is viewed without tilt correction.) `scan_box_shift_um` returns $B\lvert a_Y\rvert$ as a float and no longer computes the tilt-corrected value. The corrected value also had a flaw: its factor $1/\lvert a_Z\rvert$ is for a distance inside the viewed plane, and the edge moves along the face normal. Check 7b still asks whether EDAX applies its own correction. Withdrawn: decision 38's two magnitudes, and assumption 4.
    *Withdrawn by decision 50:* the sample-frame value $\tan\alpha$ is the one the EDAX box needs, and slide 7 of the MWE matches it to within 6%. My argument that the edge moves out of the face plane was wrong.
45. **A signed `pre_tilt_deg` with a reference R replaces `rotation_side` (agreed, DEFERRED).** (User, 2026-12-04.) The user holds this until the other 1.3 changes are verified on hardware (checks 1 to 8). Do not start it before then. `pre_tilt_deg` becomes signed, measured at a general reference R, typically the R of the first cutting step. Each step's `r_deg` must equal the reference or the reference plus 180°, within `stage_angular_tol_deg`, and validation rejects any other value. The step's sign $s$ follows from which of the two it is. `ebeam_normal` is deprecated (a holdover, never implemented). `rotation_side` stays as a deprecated alias during migration. The guide is written first, as a new block.
46. **One definition per concept (DRY), 2026-12-04.** (User.) `advance.SectioningAxis` is the only sectioning-axis enum, and `types` re-exports it as it does `StageUpdateMode`. `advance.CutAxis` is removed. `stage.rotation_side_sign` is the only `RotationSide` to sign map for the face geometry and Y cuts. Known duplication left: `stage.rotation_side_adjustment` keeps its own branches (verified +Z path), and the Z move lives in `stage.target_position` (block in path forward 1b).
47. **Hardware tests stop at the first failure.** (User preference.) `pytest` had no `-x`; only `scripts/local_ci.py` passed it in hardware mode. `tests/conftest.py` now sets `session.shouldstop` after any failed `hardware` or `laser_hardware` test. A throwaway project confirmed it stops on a hardware failure and not on a detached one. No test in the repo covers the hook.
48. **The FIB-only minimum working example is a `Z` face with 36° pre-tilt.** (Agent, from `dev/fib_mwe/log.h5` and `config.yml`, 2026-12-06.) The stage stays fixed over slices 104 to 304. The FIB step sits at $T = -1.99°$, `fib_mill`, so $\alpha = -38°$: the ion beam, 52° from the electron beam, runs parallel to the pre-tilted plane. The EBSD step sits at $T = 34°$, $R = R_\text{FIB} + 180°$, `fsl_mill`, so $\alpha = 70°$. The SEM steps at $T = 36°$ and $R_\text{FIB}$ are face-on. The guide's `Z` description now covers this static FIB geometry. Replaces the `Y-` reading in decisions 42 and 44.
49. *(Withdrawn 2026-12-06.)* I claimed autofocus at a fixed image position needs $k = 1/\cos\alpha$, and changed the factory to compute it. That tracked the beam ray through the image center, which lands on different material every slice. The user corrected it: we follow the material (slide 4), so the WD changes $B\cos\alpha$. The old computed $k = \cos\alpha$ was right. Decision 53 replaces this.
50. *(Withdrawn 2026-12-06.)* The first build of `step_general.face_tracking` with `wd_reference` (`image_center`, `scan_box`) and `scan_box_sign`, and the rule that autofocus and a `wd_reference` exclude each other. The user rejected the exposed settings and the exclusion. Decision 53 replaces this. The code of this build is in the working tree and is being rewritten.
51. *(Withdrawn 2026-12-06.)* "`scan_box_sign` has no default." The sign is $-1$ (user and email): without a shift the box drifts down the face, and EDAX $-y$ moves it back. My reading of slide 7 as $+1$ was wrong.
52. **The guide no longer uses mdbook-cmdrun.** (Agent, 2026-12-06.) The user's `mdbook serve` warned that cmdrun was built against mdbook 0.4.43 and ran on 0.4.45. Four pages used it 5 times to print a file. They now use `{{#include}}`, and `book.toml` drops the preprocessor. `scripts/cli_docs_generate.py` writes the CLI help text that the CLI page includes; `scripts/local_ci.py` calls it before `mdbook build`. The `.gitignore` entry for `generated/cli/` had a trailing comment on the same line, so git never matched it; the comment now sits on its own line.
53. **Cut-face tracking: one backend rule, an opt-out key, autofocus on top.** (User, 2026-12-06; spec on the steps/general guide page.)
    - Concept: stage moves (`every_slice`, thick slices) and WD changes (`never`, thin slices, where the stage is not accurate enough) are the same correction. Every electron-beam image, EBSD, and EDS step that looks at the cut face keeps it in focus.
    - Rule, trig of the configured angles only: $\text{WD}_n = \text{working\_dist\_mm} + B_n\cos\alpha$; EDAX `y_start_um` $- B_n\tan\alpha$ on EBSD steps with an EDAX scan box. Sign fixed at $-1$. At $\alpha = 70°$, $t = 0.1$ µm: +34.2 nm and −274.7 nm per slice. `every_slice` gives $B_n = 0$, so both stay constant.
    - Dynamic focus does not change the WD. The WD always refers to the image center; dynamic focus tilts the focal plane with the configured tilt.
    - YAML: `step_general.track_cut_face` (bool), default `true` for electron-beam image, EBSD, and EDS steps; `false` or absent elsewhere. With `false`, the step keeps `working_dist_mm` and its box. With `every_slice`, the key changes nothing.
    - Autofocus is optional on top and starts from $\text{WD}_n$. `autofocus.wd_change_per_advance` is removed (1.3 is unreleased). `previous_plus_advance` adds the predicted change since the last run to the last autofocus result. New `sobel_bounded.save_frames` (default `false`) writes each evaluated frame to `<exp_dir>/<step>_autofocus/<slice>/`.
    - Log: a `Working Distance` dataset for every step with image settings, either beam: slice, $B_n$, configured, predicted, and read-back WD, face angle, EDAX `y_start_um`. One row per slice, for the final image only.
    - Validation: a tracked EBSD box with $\cos\alpha < 10^{-3}$, with $\alpha < 0$, or a tracked step with `ebeam_normal` on `Z`, is rejected with a message naming `track_cut_face: false`.
    - Pre-flight prints each step's face angle and per-slice WD and box change.
    - Built 2026-12-06: `advance.face_geometry` (`wd_per_advance` $= \cos\alpha$, `image_shift_per_advance` $= \sin\alpha$, `box_y_per_advance` $= -\tan\alpha$, signed `face_angle_deg`), `CutFaceSettings`, `cut_face_track`, `cut_face_summary_compose`, `track_cut_face_parse`; `factory.cut_face_settings`; `workflow.cut_face_apply` and `workflow.working_distance_log`; `log.working_distance`; `autofocus.frame_save`. The geometry checks apply only when the stage does not take up the advance, so `every_slice` files that ran before keep running (for example an `ebeam_normal` step).
    - The `Y±` face angle is $90° - T$, as the guide states. Its sign has no hardware check.

## Open questions

1. *(Resolved: decision 34.)*
2. *(Specified: decision 53; sign $-1$.)* Open part: that EDAX places the box in a tilt-corrected frame (check 7b). The history below predates decision 48.
   *Original question (2026-12-04):* What is the EDAX EBSD scan-box correction for `never` mode? The user reports drift in FIB-only runs. Open parts: the EDAX frame (check 7b), the slope and sign in the image (check 7a), and whether the tilt correction equals $1/\lvert\sin\alpha\rvert$ (assumption 4 on the design page). The text below is the original starting point.
   +Z handles it because the stage absorbs the advance. The correction must account for the pre-tilt, because EBSD images the face with the electron beam at another tilt (decision 15). The math must be derived, then verified on hardware.
   Starting point, **unverified**: at the EBSD setup ($\theta = 70°$), a face recession $B$ moves the face $B \sin 70° = 0.940\,B$ in the image plane and $B \cos 70° = 0.342\,B$ along the beam.
   The scan-box shift therefore starts from $0.940\,B$ along the tilt direction, before any tilt-correction foreshortening. The sign and the image axis still have to be derived.
3. *(Resolved: decision 18.)* Still open: compare the computed $k$ with the slope of the logged autofocus WD versus slice. The `Autofocus` log dataset exists since Block 4.
4. *(Resolved: decision 15. Projection factor 1 holds when the ion beam is perpendicular to the top surface.)*
5. *(Resolved: decision 36. The residual pattern-shift sign worked on hardware in the minimum working example.)*
6. *(Resolved: decision 10.)*
7. *(Resolved: decision 39.)*
8. *(Resolved by check 2: about 26 µm electron, 50 µm ion; exact decimals pending the pasted `beam_shift limits:` line.)* The unit (meters) and the simulator value (±1 m) are confirmed. On the simulator, `max_beam_shift_um: null` sets no practical limit.
9. Does Block 4's `sobel_bounded` match the minimum working example on the microscope? Compare the WD found and the time per run. Expected changes: slice 1 guesses $t$ lower (off-by-one fix), and a peak within 20 µm of a bound now shifts the window (it shifted only within about 0.8 µm before). The run time is computed from the code at about 42 s for 15 evaluations; it has not been measured.
10. *(Resolved: decision 35.)*
11. *(Resolved.)* `tests/test_fib.py` did not cover the selected-area `input_image_path` branch. `TestMillOperationImagePath` (3 simulated tests, microscope calls faked) now does. Re-introducing the `Path.join` bug fails 2 of the 3 under the stub. They have not run on the simulator yet.
12. *(Resolved: decision 42.)* Where does the cut face lie? The first derivation assumed one face for every axis. The user flagged this on 2026-12-04, and decision 42 replaces it.
13. *(Decided: decision 45.)* `rotation_side` becomes a derived sign. Open sub-questions: the config version for the new key; how the GUI configurator shows the reference R; what a file with `rotation_side` and a signed `pre_tilt_deg` together does.
14. *(Resolved: decision 43.)* `Y±` runs with stage moves.
15. **Is the `Y+` stage sign right, and is `interval` worth building?** Check 8 measures the `Y+` sign. `interval` has no hardware check.
16. *(Resolved by the user, 2026-12-06: decision 53.)* Dynamic focus does not change the WD rule.
17. **Should pytribeam enforce xT tilt correction off for EBSD steps?** The email says it is off for EBSD and asks whether to enforce it. The box rule assumes EDAX applies the tilt correction to the box, not xT. Not built.
18. *(Withdrawn with decision 49.)* The question rested on my wrong $1/\cos\alpha$ rule.
19. **The MWE config labels step 3 (`ebeam_mag_nomove`) `fsl_mill` at the FIB rotation.** That gives $\alpha = 72°$ and a WD change of 0.31 in place of 1.00 per µm of advance (face-on, `fib_mill`). The MWE did not use the side for that step. A 1.3 file with the same label gets the wrong face tracking. Path forward 1c's consistency check would catch it.

## Path forward

1. The user runs the simulated tier and commits the axis-aware face change and the `Y±` stage move (decisions 42 to 44).
1b. After hardware checks 3 and 8 pass: Block 9, one home for the advance-to-displacement math. Move the Z move (and its pre-tilt Y part) from `stage.target_position` into `advance`, next to `y_move_um`, so stage moves, FIB pattern offsets, and EBSD box shifts share it. Regression numbers to keep: slice 11, 2 µm, 30° pre-tilt, `fsl_mill` gives Y 1.99 mm and Z 3.01732 mm. Until then the Z math has two homes, which is known duplication.
1c. Deferred (decision 45): the signed `pre_tilt_deg` with a reference R. The guide comes first, after the hardware checks. Footprint today: `rotation_side` appears in 5 source modules (`stage` 18 lines, `advance` 19, `factory` 9, `check` 7, `types` 4) plus the GUI lookup. Plan (2026-12-06), in build order:
   1. **Consistency check first, no YAML change.** At validation, group the steps by `r_deg` within `stage_angular_tol_deg`. Steps at the same R must share a `rotation_side`. Steps 180° apart must have opposite sides. Any other R difference is an error for `Z` with a pre-tilt. This catches open question 19 today, and it is the rule the reference R enforces later. It can ship as a warning first, to avoid breaking existing files.
   2. **Guide spec.** A general key for the reference R (name to choose, for example `pre_tilt_reference_r_deg`), and a signed `pre_tilt_deg` measured at that R. Each step's $s$ is $+1$ at the reference and $-1$ at the reference plus 180°. Write the sign convention once, on the general page and the reference-frame page.
   3. **Code.** One function in `advance` maps (`r_deg`, reference R, tolerance) to $s$, next to `rotation_side_sign`. `stage.rotation_side_sign` and `face_geometry` take $s$ from it. The verified +Z math in `stage.target_position` keeps its numbers; a regression test asserts slice 11, 2 µm, 30°, `fsl_mill`: Y 1.99 mm, Z 3.01732 mm.
   4. **Migration.** `rotation_side` stays as a deprecated alias: a file that sets it and no reference R runs as today. A file that sets both must agree, or validation fails. `ebeam_normal` raises with a message naming the reference R. Open: whether this needs version 1.4, or fits in 1.3 because 1.3 is unreleased (open question 13).
   5. **GUI.** The configurator shows the reference R in the general block and drops `rotation_side` from new steps (Block 7).
   6. **Hardware.** Re-run check 3 (the +Z path) and check 10 (face tracking) with a file that uses the reference R. The numbers must equal the `rotation_side` run.
2. The user runs the hardware checks on [the Hardware Checks page](hardware_checks.md) (10 checks) and pastes back the outputs. The first four settle open questions 3, 8, and 9 and the +Z regression.
3. *Done 2026-12-06:* cut-face tracking rebuilt to decision 53. Next: the simulated tier, then hardware checks 7b and 10. Then a logging guide page (requested 2026-12-06), the GUI key list, and the rotation-side reference plan.
4. Block 7: GUI configurator entries for the 1.3 keys, in the parsing style the repo uses today (decision 24). Key list (2026-12-06), from `GUI/config_ui/lookup.py` against the 1.3 parsers. The configurator writes `max(VERSIONS)` (1.3) today, so every key below is missing from files it saves, and the defaults apply.
   - **Edit, general:**
     - `sectioning_axis`: the menu offers `X`, `Y`, `Z` and is disabled. The code accepts `Z`, `Y+`, `Y-` (decision 42), so the menu needs those three values, enabled.
     - `pre_tilt_deg`: the help text says "pre-tilt sample holder"; it needs the glancing-angle convention and the 0.0 rule for `Y±`.
   - **Add, general:**
     - `stage_update_mode`: menu `every_slice` (default), `never`. `interval` stays hidden, because validation rejects it.
     - `stage_update_interval_um`: hidden until `interval` is built.
   - **Add, every step's `step_general`:**
     - `track_cut_face` (bool): shown for image, EBSD, and EDS steps with the electron beam. Leave it unset to get the default (true).
     - `alignment` block, 12 keys: `enabled`, `reference_image_path`, `reference_patch_path` (file pickers), `match_threshold`, `max_pixel_shift`, `max_iterations`, `max_beam_shift_um` (null = physical limit), `max_residual_for_pattern_shift_um`, `use_beam_shift`, `use_pattern_shift` (fib steps only), `save_debug_images`, `debug_dir`. Shown for image, fib, EBSD, and EDS steps. The configurator already has a "Take FIB alignment image" menu item that can fill the two paths.
     - `autofocus` block: `enabled`, `method` (menu: `sobel_bounded`), then the method's 8 keys: `wd_guess` (menu), `search_range_mm`, `resolution_width_px` (menu: 768, 1536, 3072, 6144), `hfw_mm`, `dwell_us`, `tolerance_um`, `max_iterations`, `save_frames`. Shown for image, EBSD, and EDS steps, not fib.
   - **Add, fib step `mill.pattern`:**
     - `advance` block: `axis` (menu `x`, `y`), `sign` (menu 1, -1). Required with `never`; rejected for `selected_area` patterns.
   - **Fix while there:** `ebsd_lut` adds `edax_settings.scan_box` twice (`lookup.py:1114-1115`). `common_lut` is constructed as `LUT("stage")` (`lookup.py:572`), which looks like a copy-paste name.
   - **Cross-field rules the configurator should show, not enforce** (validation enforces them): `pattern.advance` required with `never`; `track_cut_face` only on electron-beam image/EBSD/EDS steps; autofocus not on fib steps; `use_pattern_shift` only on fib steps.
   - Unchanged keys: every other general, step, image, laser, fib, EBSD/EDS, and custom key already has an entry.
5. A hardware session runs the check list. Each finding goes into the results section.
6. Pre-1.0 cleanup (below). It includes the module-docstring item (11).

## Pre-1.0 cleanup (release blockers, not started)

The config format changed with each capability, and the YAML version numbers no longer track those changes.
Before the 1.0 release:

1. Tie the YAML version to the software version.
2. Make every schema reject unknown keys (`ignore_extra_keys=True` is used throughout `factory.py`).
   **Unify config parsing in the same pass.** Today two styles coexist:
   - `factory.py` validates with the `schema` package (`Schema(..., ignore_extra_keys=True)`, 19 places). The package exists to avoid hand-written checks and to keep one consistent approach.
   - The Block 3 parsers check by hand: `advance.stage_update_parse`, `advance.pattern_advance_parse`, `alignment.settings_parse`, and `autofocus.settings_parse`. The agent chose this for specific error messages, without flagging that it departs from the repo pattern.
   Plan: rewrite the Block 3 parsers with `Schema(..., ignore_extra_keys=False)`. Keep them in the AutoScript-free modules, so detached tests still cover them (62 tests in `test_alignment.py` and `test_autofocus.py`, plus the parse tests in `test_advance.py`). Keep the microscope- and step-dependent checks in `factory.py`.
   Deferred to the version lock-down for 1.0 (user, 2026-12-03). New YAML blocks added before then follow the Block 3 style, so only one pass converts them.
3. Apply the `AGENTS.md` Python style repo-wide: noun module names, noun-first function names, keyword-only arguments.
4. Fix doc drift. *Done in Block 1:* the general page now says `stage_translational_tol_um`, and the configuration page lists versions 1.0 to 1.3. *Done in Block 3:* the general page documents `EDAX_settings`.
   *Still open:* the general page describes a non-Z pre-tilt limit (`pre_tilt_limit_deg_non_Z_sectioning`) that the code no longer enforces (factory.py:2346-2353 is commented out).
5. Fix the `"EDS_OEMexp_dir"` merged-key typo in `YMLFormatVersion.V_1_1` (types.py:2244).
6. Remove the duplicate `get_available_detector_*` and `get_available_insertable_*` functions in image.py (defined at :150-302 and again at :409-526).
7. Remove the unused `Constants.yml_schema_version = "1.0"` (constants.py:136), or make it the single source of the version.
8. Retire the `SectioningAxis` values `X+`, `X-`, `Y+`, `Y-` or implement them. Today `stage.target_position` raises for all four.
9. *Done in Block 4:* `alignment.py` imports `matplotlib.pyplot` at the top of the module (`AGENTS.md` style rule 9).
10. *Done in Block 4:* `pyproject.toml` declares `scipy` (used by `autofocus.py`) and `matplotlib` (used by `alignment.py`). Before this, `scipy` came only through `scikit-image`, and `matplotlib` was absent from `uv.lock`; the microscope had it from the AutoScript environment.
11. Revisit module docstrings. Several list every function, which duplicates the API pages that `pdoc` builds from `__all__` and the function docstrings. PEP 257 does recommend a summary list for modules, but the tool-generated reference makes it redundant and it drifts. Plan: one-paragraph purpose, the conventions the module owns (for example sign conventions), and no function inventory. (User note, 2026-12-03.)
12. **Auto contrast and brightness as a guess plus a correction** (user, 2026-12-06). Today a step uses static contrast and brightness or `auto_cb`, not both. Allow the static values as the starting point, with ACB run from there if enabled. This follows the WD pattern (computed guess, optional autofocus on top). It needs wiring, guide pages, and validation changes. After the cut-face work; before 1.0.
13. **Rename the guide's `README.md` landing pages to their section names.** Links to `.../README.md` do not resolve in the rendered HTML, so the guide links to `.../index.html` today (GitHub issue on markdown linking in the user guide). The sweep renames every landing page, updates `SUMMARY.md`, and rewrites every link. (User, 2026-12-06; before 1.0.)

How to stage this cleanup is still open. It needs its own discussion.

## Session log

### 2026-12-03

- Read the guide, `workflow.py`, `workflow_fib_ss.py`, and the alignment and autofocus parts of `factory.py`, `types.py`, `image.py`, `auto_functions.py`, and `alignment.py`. Recorded the inventory on the design page.
- Settled decisions 1 to 9 with the user.
- Added `AGENTS.md`, `CLAUDE.md`, this page, and the design page.
- Fixed the GUI runner: `experiment_controller._execute_step` called `workflow_fib_ss.perform_fibss_step` twice per step when `sectioning_axis` was `FIB_SS`. It now calls it once.
- Found that the working tree has CRLF line endings, while HEAD has LF. 139 files show as modified with no content change (`git diff --ignore-cr-at-eol --stat` is empty).
- Block 1: wrote the YAML 1.3 spec. Pages changed: configuration overview (version table), general settings (stage-update keys), general step settings (hook order, `alignment`, `autofocus`), FIB settings (`advance`), reference frame (sign table), example (`no_stage_update.yml`).
- Found two autofocus defects while documenting `sobel_bounded`: the boundary check uses `rel_tol=0.05 * lower_bound`, and the expansion loop shifts twice without re-checking. Both are recorded on the design page.
- Applied the user's Block 1 review. The hook order is now alignment before autofocus, which matches the minimum working example; the first draft had them reversed.
  Added `wd_change_per_advance`, the `previous_plus_advance` guess, the physical beam-shift limit as the default, the FIB-step autofocus warning, the FIB alignment-plus-autofocus rejection, and the perpendicular-ion-beam limit on pattern advance.
- Block 2: added `src/pytribeam/advance.py` (stage/beam split, pattern offset) and `tests/test_advance.py` (60 detached tests).
  The tests assert analytic values for all three modes, exact equality with the `stage.target_position` increment $t\,(n-1)$ for slices 1 to 400, and agreement with `workflow_fib_ss.nominal_fib_pattern_advance_um` for slices 1 to 50.
  Four deliberate mutations (interval floor, off-by-one slice, stage moving in `never`, ignored `offset_slices`) each failed 3 to 22 tests.
- The user noted that `wd_change_per_advance` depends on the beam and the stage tilt, including the pre-tilt. Updated the guide and open question 3.
- Linting uses ruff 0.15.11, the `uv.lock` pin. Ruff 0.17.6 enables more default rules: it reports 33 findings in `workflow.py` and `alignment.py`, which CI does not check.
- The user corrected the WD geometry: FIB steps keep a fixed WD on the top surface, and the WD changes only for e-beam images of the milled face ($k = 1.0$ face-on, $0.342$ for EBSD). Recorded as decision 16, with a table in the guide. This replaces the agent's 0.788 estimate.
- The user clarified that FIB-only runs often cannot tilt the face toward the e-beam. Drafted the cut-face incidence derivation from the verified +Z stage move, and checked it numerically against the three reference-frame cases. Recorded as decision 16, with open question 3 asking for review.
- Made autofocus on a FIB step a validation error (decision 17).
- The user confirmed the cut-face assumptions and the sign ($k > 0$: the e-beam WD increases over slices). Added `advance.wd_change_per_advance` with 18 detached tests. Four mutations (rotation side ignored, cos for sin, tilt sign flipped, abs dropped) each failed 2 to 9 tests. The guide default is now `null`, which means computed (decision 18).
- Block 3: wired YAML 1.3 into `types.py` and `factory.py`.
  New parsers: `advance.stage_update_parse`, `advance.pattern_advance_parse`, `alignment.settings_parse`, and `autofocus.settings_parse` (new module `autofocus.py`). Each one rejects unknown keys.
  `factory.alignment_settings` and `factory.autofocus_settings` add the step-type rules, the physical beam-shift limit, and the computed $k$. `StepAlignmentSettings` and the old validators are gone.
  Fixed the EDAX check (decision 21). `alignment.py` dropped its `constants` import. Before that, `AGENTS.md` wrongly called it AutoScript-free.
  Routed stage moves through `stage.stage_slice_number` (decision 22) and blocked `never` on the CLI (decision 23).
  Tests: 102 new detached tests (`test_advance` 78 → 118, plus 35 `test_autofocus` and 27 `test_alignment`), 17 simulated in `TestConfigVersion13`, 3 simulated in `TestStageSliceNumber`, and 1 GUI test.
  Mutations: 6 in the parsers, 2 in `stage_slice_number`, and 1 in the GUI plan. Each failed 1 to 10 tests.
  The AutoScript `beam_shift.limits` call in `factory.beam_shift_limit_um` reads ±1 m on the simulator, which matches the user's measurement. The microscope value is still unread (open question 8).
- Simulated tier, first Block 3 run: 2 of 774 tests failed. Both were test defects.
  `TestStepFactory.test_fib` compared `factory.fib` output (no advance) with `factory.step` output (default `PatternAdvance()` attached). The test now asserts the default advance, then compares the rest.
  `test_image_alignment_above_physical_limit` used a fixed 1e6 µm, which equals the simulator's limit. The test now reads the limit, accepts the limit itself, and rejects 1.01 times the limit.
  Correction: the Block 3 report called the `test_factory.py` lint findings "4 F401". There are 7 (4 F401, 1 E711, 2 E712), all present in HEAD.
  Re-run after the fix: 7 of 7 passed. The filter matched 7 tests, not the 3 the agent predicted, because `test_fib` is also a prefix of `test_fib_ss_*` and `test_fib_never_*`.
- Block 4: added the `sobel_bounded` routine to `autofocus.py` (`run`, `search_bounded`, `wd_guess_mm`, `previous_select`, `sobel_variance`, `frame_at_wd`) and the `run` field of `MethodEntry`.
  `image.autofocus_apply` replaced the hard-coded block in `image_operation`. It logs each run with the new `log.autofocus` and reads back with `log.autofocus_rows`.
  Deleted `auto_functions.py`. Nothing imported it except `image.py`.
  The user kept the live-scan acquisition (decision 25) and chose the h5 log for `previous_plus_advance` (decision 26).
  Tests: 29 new detached tests in `test_autofocus.py` (guess, previous selection, search with an analytic Gaussian peak, Sobel score, the routine against a fake microscope), and 4 simulated tests. Mutations: 8 in `autofocus.py` and 3 in `image.autofocus_apply`, each caught by 1 to 4 tests.
  The first draft of the keep-the-guess test asserted conditionally, so it would not fail reliably. It now forces the search result and asserts the guess wins.
  The simulated tests ran here only through the AutoScript stub with the skip removed. They have not run on the simulator.
- Block 4 review: the user asked for module-level imports. `autofocus.py` had imported `numpy` and `scipy` inside functions, and the tests used function-level imports and `pytest.importorskip`. All imports now sit at the top of each module, and `AGENTS.md` gained style rule 9.
  Simulated tier on Block 4, before this change (offline machine, 2026-12-03): the three changed test files gave 97 passed, 2 skipped; the full suite gave 773 passed, 36 skipped. The import move changes no behavior; the re-run is pending.
  Also moved `import matplotlib.pyplot` in `alignment.py` to the top, and declared `scipy` and `matplotlib` in `pyproject.toml`. The user regenerates `uv.lock` with `uv lock`; the sandbox has no `uv`.
- Block 5: added the alignment loop to `alignment.py` (`run`, `result_check`, `pattern_shift_compute`, `beam_shift_compute`, `beam_shift_within`, `pixel_size_compute`, `baseline_measure`, `AlignmentResult`, `AlignmentStatus`), `log.alignment`, and the `Alignment` dataset dtype in `constants.py`.
  Rewired `workflow_fib_ss.perform_step_alignment`: `alignment.run`, then `log.alignment`, then `alignment.result_check`.
  Tests: 39 new detached tests in `test_alignment.py`, using a fake scope with the verified physics (content moves by $d_x = \text{drift}_x + g\,b_x/p$ and $d_y = \text{drift}_y - g\,b_y/p$). They check the code against that physics, not the microscope. Template matching on a synthetic 300×300 scene recovers shifts within 0.15 px (largest error measured: 0.035 px over 5 fractional shifts). 1 simulated test in `test_log.py`.
  Mutations: 17 in `alignment.py` (sign flips, magnitude versus per-axis limit, score check, measure-only, limit check, `result_check`, residual limit, pattern-shift gate, pixel size, never converges, last-round write, baseline check, start shift). Each failed at least 1 test.
  Two defects in my own work: a float tolerance I added to `beam_shift_within` could not be tested, so I removed it and compare in µm; the log test failed on bytes from h5py 3 vlen strings, so it decodes them.
  Not covered at the time: the simulator (log test), the microscope (convergence), the `workflow_fib_ss.py` wiring (stub import check only; Block 6 deleted that module and tests the new wiring). The pattern-shift sign was confirmed on hardware later the same day (decision 36).
  Stub run: one error at `tests/conftest.py:96` (`Microscope` has no `connect`). HEAD gives the same error, so it comes from the stub.
  Simulated tier on Block 5 (offline machine, 2026-12-03): `test_alignment`, `test_log`, `test_image` gave 100 passed, 2 skipped; the full suite gave 813 passed, 36 skipped. Before Block 5 it was 773 passed, 36 skipped (+40: 39 detached, 1 simulated). Block 4 and Block 5 import changes are covered by this run.
- `offset_slices` removal (separate commit before Block 6, decision 39): removed the key from `PatternAdvance`, `pattern_offset_um`, `pattern_advance_parse`, `workflow_fib_ss.py`, the FIB guide page, the design page, and `no_stage_update.yml`. Tests: 5 removed, 1 added (a YAML that still sets the key fails with "unknown keys"); 267 detached pass. Two mutations (`+1` slice on the beam part, key re-allowed) failed 6 and 1 tests. Not run: the simulated tier (`test_factory.py` changed one constructor call).
- Block 6: `workflow.perform_step` is the one slice loop: retract, stage move, alignment, FIB pattern advance, operation, retract. The GUI runner and the CLI both call it. `workflow_fib_ss.py` is deleted.
  `alignment.run` now restores the starting beam shift on a failed run and applies no correction in the last round (decision 35).
  `advance.pattern_offset_add` and `advance.mode_warning_compose` carry the pure logic. `fib.pattern_shift` replaces the shifting code from the deleted module.
  Tests: `test_workflow.py` gained 10 orchestration tests with a fake microscope (call order, pattern-center numbers, the ion image copy, frequency skipping, interval stop) and 1 simulated end-to-end `never` run that spies on `stage.target_position`. `test_advance.py` +10, `test_alignment.py` +3, `test_image.py` +1.
  Mutations: 2 in `alignment.run` (restore skipped, last-round correction kept), 6 in `workflow.perform_step` (alignment skipped, second ion image always taken, residual dropped, image copy removed, nominal advance dropped, FIB branch skipped). Each failed 1 to 4 tests.
  Not covered: the simulator (the `never` end-to-end test, the autofocus fallback test, and everything in `test_factory.py` and `test_log.py`), the microscope, EBSD and EDS steps under `never`, and `interval`.
  Simulated tier on Block 6 (offline machine, 2026-12-04): 833 passed, 36 skipped. Block 5 gave 813. The change of +20 is -5 (`offset_slices` removal), +10 `test_advance.py`, +3 `test_alignment.py`, +11 `test_workflow.py`, +1 `test_image.py`. The earlier estimate of "about 13 new" was wrong, and the first report listed `test_advance.py` as +8 and `test_alignment.py` as +4 in the table. The counts above are the measured ones.
- 2026-12-04: derived the EBSD scan-box shift (design page, "EBSD scan-box shift"). At the 70° EBSD geometry, 50 µm of advance moves the top edge 46.98 µm in the image plane and 137.4 µm in the face plane. The two differ by $1/\lvert\sin 20°\rvert = 2.92$, so the wrong frame misplaces the box by 66% of the shift.
  Added `advance.scan_box_shift_um` and `advance.line_fit`, and a new AutoScript-free module `check.py` (`python -m pytribeam.check autofocus|alignment <log.h5> ...`) that fits a run's `Autofocus` or `Alignment` log against the prediction. Added `docs/userguide/src/dev/hardware_checks.md`, 7 checks.
  Tests: `test_advance.py` +18 (12 for the shift, 6 for the fit), `test_check.py` 12 new, `test_log.py` +1 simulated (dataset names match `Constants`), `test_fib.py` +3 simulated (selected-area image path). Mutations: 4 in `scan_box_shift_um`, 2 in `line_fit`, 5 in `check.py`. Each failed at least 1 test. One mutation (`slice - 1` in `check.py`) first survived, because a constant x offset changes only the intercept. The report now prints the intercept, and a test fails without the rule.
  Two of my own mistakes: a hand-computed least-squares example had the wrong sum (4.5, not 3.75), so the test failed on correct code; I recomputed it independently. The first hardware-page draft said 5 printout lines where the report prints 6, and the `On Boundary` bullet had no way to read that column. Both are fixed.
  Not covered: the simulator for the 4 new simulated tests, and the microscope for every check on the page. Assumption 4 (tilt correction equals $1/\lvert\sin\alpha\rvert$) is unverified.
  Simulated tier on the EBSD derivation commit (offline machine, 2026-12-04): 867 passed, 36 skipped. That matches the predicted 833 + 18 + 12 + 1 + 3.
- 2026-12-04 (later): made the cut face explicit and derived from `sectioning_axis` (decision 42). Added `advance.CutAxis`, `cut_axis_check`, axis-aware `wd_change_per_advance` and `scan_box_shift_um`; `factory.general()` calls the check; `check.py` takes `--axis-cut {Z,Y+,Y-}`; `stage.py` handles Y± (no move on slice 1, error after). Updated the general, steps/general, reference-frame, hardware-checks, and design pages and `no_stage_update.yml` (`sectioning_axis: Y-`).
  Own mistake: I hard-coded one in-surface face for every axis (decision 38 and open question 12 as first written). The user caught it. Hardware checks 4 and 7 now name the axis.
  Detached run in the sandbox: 333 passed, 12 deselected (`test_advance`, `test_autofocus`, `test_alignment`, `test_check`, `test_command_line`, `test__package_metadata`). `ruff format` clean. `ruff check` reports 336 errors, the same count as at HEAD, so this change adds none. Mutations M1 to M5 on the axis logic each failed at least 1 test.
  Not covered: the simulated tier (factory, stage, and the other `types`-importing tests, which one stub-limited factory test cannot run here), and the microscope. The simulated-tier count after this change is not yet measured.
- 2026-12-04 (third pass): the user corrected three points. (1) `Y±` is not limited to `never`; thick cuts use stage moves. (2) An unsupported combination must fail at validation. (3) The EBSD scan box is viewed without tilt correction.
  Built: `advance.y_move_um` and `stage.target_position` for `Y±` (decision 43); `advance.cut_axis_check` lost its `mode` argument; `advance.mode_support_check` rejects `interval` at validation; `scan_box_shift_um` returns the image-plane float only (decision 44); the general, CLI, design, and hardware-checks pages follow (new check 8). Fixed an invalid escape sequence in an `image.py` docstring from Block 4 (`$n\,t$` in a non-raw string, a `SyntaxWarning`).
  Own mistakes: my `never`-only rule came from over-reading "whether never or periodic stage updates". The tilt-corrected scan-box magnitude was unfounded: the edge moves out of the face plane, so the in-plane factor does not apply.
  Detached run in the sandbox: 340 passed, 12 deselected (`test_advance`, `test_autofocus`, `test_alignment`, `test_check`, `test_command_line`, `test__package_metadata`). Before this pass it was 333. `ruff format` clean; `ruff check` clean on the touched detached files (the repo-wide 336 errors predate this work).
  Under the throwaway AutoScript stub: `TestStageSliceNumber` 10 passed (6 new Y-move and `ebeam_normal` cases among them), and `-k "interval or y_axis"` in `test_factory.py` 7 passed, 1 failed (`test_y_axis_never_uses_the_stage_y_face_for_k`, which needs `specimen` that the stub lacks). Mutations: `slice_number - 1` to `slice_number` in the Y move failed 6 tests, equal side signs failed 2, the sign in `y_move_um` failed 2 (`test_advance.py` after the mutation: 2 failed, 181 passed), and removing `mode_support_check` from the factory failed 1.
  Not covered: the real simulator and microscope for every stage and factory test, the `Y+` sign, and the `interval` mode.
- 2026-12-04 (fourth pass): the user answered the third pass. Simulated tier on the third pass: 922 passed, 36 skipped (offline machine; 867 before, +55).
  Built: decisions 46 and 47 (above). Recorded the deferral of decision 45.
  Own mistake: I ran `git stash` to compare lint against HEAD. The stash failed partway on a staged-new-file tree ("File exists"), and my first recovery command was blocked. The user restored the stash with `git checkout -- <README>`, `git rm --cached` on the 3 new files, and `git stash pop`. Nothing was lost. Next time I compare against HEAD with `git show HEAD:<file>`, not a stash.
- 2026-12-05: hardware tier (check 1) passed, run in pieces, so there is no single count. Check 2 read about ±26 µm (electron) and ±50 µm (ion), the reverse of the earlier expectation. The user confirmed the original report had the beams swapped. Corrected on 5 pages (hardware checks, status decision and open question 8, steps/general, design). The exact decimals are not recorded; the `beam_shift limits:` line is still wanted.
- 2026-12-06: face tracking and the docs sweep. The user supplied the FIB-only MWE log and config (`dev/fib_mwe/`, gitignored), slides (`dev/FIB_SS_EBSD_movement.pdf`), and an email from the FIB-only team.
  Built: decisions 48 to 52. `advance.face_geometry` replaced `wd_change_per_advance` and `scan_box_shift_um`; `advance.rotation_side_sign` is the one side map (`stage` and `check` call it). New `step_general.face_tracking` block (parser in `advance`, checks in `factory.face_tracking_settings`, hook `workflow.face_tracking_apply`, log dataset `Face Tracking`). New example `fib_only_ebsd.yml`. Hardware checks 4 and 7 rewritten; checks 9 and 10 added.
  Docs: cmdrun replaced by `{{#include}}`; `scripts/cli_docs_generate.py` added; `.gitignore` fixed. A script checked every include, relative link, and anchor under `docs/userguide/src`: 0 problems. `mdbook build` did not run in the sandbox.
  Own mistakes: decision 42 called the MWE a `Y-` cut; it is `Z` (decision 48). Decision 44 withdrew the $\tan\alpha$ box value, which EDAX needs (decision 50). Decision 18's computed $k$ was the column factor, not the fixed-image factor (decision 49). I wrote the code before the guide in this block; the guide now matches it.
  Tests: detached 381 passed (6 files). `ruff format` clean; `ruff check` clean on the touched detached files; the 336 repo-wide errors are unchanged, and `log.py`, `workflow.py`, `factory.py` have the same counts as at HEAD. Under the stub: 9 of 17 `TestFaceTracking*` and 4 of 4 workflow face-tracking tests pass. Mutations M1 to M9 (sign, factor, reference, mode, parser) each failed 1 to 10 tests.
  Not covered: the simulator (8 factory tests need its microscope), the microscope, the EDAX frame and sign, and real samples.
- 2026-12-06 (later): the user corrected the cut-face design (decisions 49 to 51 withdrawn, decision 53 added).
  Guide rewritten first: the steps/general page (`track_cut_face`, autofocus guess, `save_frames`, the `Working Distance` log), the example page and `fib_only_ebsd.yml`, the general and reference-frame pages, the design page, and hardware checks 4, 7, 9, and 10.
  New figures, generated by `scripts/guide_figures_generate.py` (matplotlib, SVG): `reference_frame/face_angle.svg` (pre-tilt, stage tilt, and $\alpha$ for the three MWE steps), `config_file/steps/general/cut_face_tracking.svg` (one slice at 70°, the triangle of slide 4), and `config_file/steps/general/stage_update_modes.svg` (WD and box change over 200 slices for both modes). Colors are the validated reference palette of the dataviz skill.
  Own mistakes: the $1/\cos\alpha$ WD rule (decision 49), the exposed `wd_reference` and `scan_box_sign` keys (decision 50), and the $+1$ sign reading of slide 7 (decision 51).
  Simulated tier on the rewrite (offline machine): 988 passed, 36 skipped (922 before, +66).
  Follow-up (user): `save_frames` saves the AutoScript image object with its own `save`, so each frame keeps the microscope metadata, as `image.collect_single_image` does. `frame_at_wd` now returns the image object, and the score reads `.data`. A mutation that writes the pixels through PIL instead fails 1 test.
  Code rewritten to decision 53 in the same session, after the user approved the guide. Detached: 373 passed (6 files). Under the stub: 28 tests of the cut-face hook, the WD log, autofocus apply, and `factory.cut_face_settings` pass; 9 `TestTrackCutFace`/`TestConfigVersion13` tests need the simulator microscope. Mutations N1 to N14 (box sign, $1/\cos$ for $\cos$, box without tilt correction, $\alpha$ sign, previous guess, frame numbering, negative-angle box, opt-out, hidden face, mm conversion, box not applied, hook order, log skipped, read-back) each failed 1 to 12 tests. `ruff check` counts per touched file equal HEAD. Not covered: the simulator, the microscope, EDAX, real samples.
  Recorded for pre-1.0: auto contrast and brightness as a static guess plus ACB on top (cleanup item 12).
- 2026-12-06 (after the cut-face commit): new guide page `logging/README.md` (Experiment Log): file layout, the 12 datasets with columns, units, and when each is written, and an `h5py` example. Linked from SUMMARY and from the general, step general, image, laser, and EBSD/EDS pages. Link check: 0 problems. Wrote the Block 7 GUI key list (path forward 4) and sized the decision 45 footprint (path forward 1c). No code change.
