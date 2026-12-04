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
| 2 | `advance.py`: stage/beam split, pattern offset, WD factor $k$ | done, not wired in (Blocks 4 and 6) | 78 detached in `tests/test_advance.py`; 8 of 8 mutations caught | n/a (pure) | n/a (pure) |
| 3 | types + factory for YAML 1.3 | not started | | | |
| 4 | `autofocus.py` registry and `sobel_bounded` | not started | | | |
| 5 | Alignment control loop in `alignment.py`, h5 logging | not started | | | |
| 6 | One loop in `workflow.py`; delete `workflow_fib_ss.py` | not started | | | |

Test count in the sandbox: 102 pass (78 `test_advance.py`, plus `test_command_line.py` and `test__package_metadata.py`). The other 23 test files fail to collect here, because the sandbox has no `numpy` or AutoScript. The simulated tier has not run for Blocks 0 to 2.

## Results

No new measurements yet.
Baseline claims carried from the code, not re-measured:

- The +Z laser stage math is verified on hardware (user, 2026-12-03).
- The FIB-only beam-shift loop converged in 2 to 3 iterations on the microscope (docstring, workflow_fib_ss.py:386). The logs are not in the repo.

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
    8. Defaults come from the minimum working example. `alignment.TemplateMatchSettings` (default 0.8) moves to 0.85 in Block 5. (Accepted.)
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

## Open questions

1. Should `never` mode reject EBSD, EDS, and laser steps, or only warn? Current plan: warn at pre-flight.
2. What is the EDAX EBSD scan-box correction for `never` mode? The user reports drift in FIB-only runs.
   +Z handles it because the stage absorbs the advance. The correction must account for the pre-tilt, because EBSD images the face with the electron beam at another tilt (decision 15). The math must be derived, then verified on hardware.
   Starting point, **unverified**: at the EBSD setup ($\theta = 70°$), a face recession $B$ moves the face $B \sin 70° = 0.940\,B$ in the image plane and $B \cos 70° = 0.342\,B$ along the beam.
   The scan-box shift therefore starts from $0.940\,B$ along the tilt direction, before any tilt-correction foreshortening. The sign and the image axis still have to be derived.
3. *(Resolved: decision 18.)* Still open: compare the computed $k$ with the slope of logged autofocus WD versus slice, once Block 5 logs it.
4. *(Resolved: decision 15. Projection factor 1 holds when the ion beam is perpendicular to the top surface.)*
5. The residual pattern-shift sign ($-\Delta y_\text{image}$) is unverified. It needs a deliberate known pattern shift on hardware.
6. *(Resolved: decision 10.)*
7. Should `offset_slices` stay, or does the YAML pattern center cover it?

## Path forward

1. Block 1 review is applied (decisions 12 to 15). The user commits Block 0 and Block 1.
2. Blocks 2 to 6, one at a time, each ending with tests and a proposed commit.
3. After Block 6: a hardware session to check open questions 3 and 5.

## Pre-1.0 cleanup (release blockers, not started)

The config format changed with each capability, and the YAML version numbers no longer track those changes.
Before the 1.0 release:

1. Tie the YAML version to the software version.
2. Make every schema reject unknown keys (`ignore_extra_keys=True` is used throughout `factory.py`).
3. Apply the `AGENTS.md` Python style repo-wide: noun module names, noun-first function names, keyword-only arguments.
4. Fix doc drift. *Done in Block 1:* the general page now says `stage_translational_tol_um`, and the configuration page lists versions 1.0 to 1.3.
   *Still open:* the general page describes a non-Z pre-tilt limit (`pre_tilt_limit_deg_non_Z_sectioning`) that the code no longer enforces (factory.py:2346-2353 is commented out).
5. Fix the `"EDS_OEMexp_dir"` merged-key typo in `YMLFormatVersion.V_1_1` (types.py:2244).
6. Remove the duplicate `get_available_detector_*` and `get_available_insertable_*` functions in image.py (defined at :150-302 and again at :409-526).
7. Remove the unused `Constants.yml_schema_version = "1.0"` (constants.py:136), or make it the single source of the version.
8. Retire the `SectioningAxis` values `X+`, `X-`, `Y+`, `Y-` or implement them. Today `stage.target_position` raises for all four.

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
