# Development status

This page is the handoff between sessions and the source of truth for progress.
The design reasoning, math, and conventions live in [the stage-update design page](stage_update_design.md).

## Where things stand

Goal: one slice loop, with a general `stage_update_mode` (`every_slice`, `never`, `interval`).
Autofocus and template-matching alignment become optional per-step blocks.
The FIB-only minimum working example (`workflow_fib_ss.py`) folds into `workflow.py`.

| Block | Scope | Code | Tests | Simulator | Hardware |
|---|---|---|---|---|---|
| 0 | Notes, `AGENTS.md`, GUI double-call fix | done | none (7-line deletion) | not run | not run |
| 1 | Guide: YAML 1.3 spec, example file, sign conventions | done; user review applied (decisions 12-15) | example YAML parses (PyYAML); `mdbook build` not run | n/a | n/a |
| 2 | `advance.py`: stage/beam split, pattern offset | not started | | | |
| 3 | types + factory for YAML 1.3 | not started | | | |
| 4 | `autofocus.py` registry and `sobel_bounded` | not started | | | |
| 5 | Alignment control loop in `alignment.py`, h5 logging | not started | | | |
| 6 | One loop in `workflow.py`; delete `workflow_fib_ss.py` | not started | | | |

Test count: not measured yet. The sandbox has no `uv`, `pytest`, `ruff`, or AutoScript.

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
       Consequence: a FIB step cannot enable both hooks, because its only ion image is the last alignment image. Validation rejects the combination.
    5. Autofocus never changes the FIB `mill` beam working distance. Validation warns when a FIB step enables autofocus. (User: milling focus should likely never change.)
    6. `mill.pattern.advance` is required for `never` and `interval`. A `selected_area` pattern is rejected in those modes, because its image processing places the pattern dynamically. (Accepted.)
    7. `stage_update_interval_um` must be a whole multiple of `slice_thickness_um`. (Accepted.)
    8. Defaults come from the minimum working example. `alignment.TemplateMatchSettings` (default 0.8) moves to 0.85 in Block 5. (Accepted.)
    9. `sobel_bounded` shifts its window once on a boundary hit, then re-checks. (Accepted: intended behavior, not the current code.)
13. **`max_beam_shift_um: null` means the beam's physical limit, read from the microscope.** A larger value is a validation error. (User, 2026-12-03.)
14. **The autofocus WD guess follows the expected cut-face position.** `wd_guess` is `nominal_plus_advance` (default) or `previous_plus_advance`. The new key `wd_change_per_advance` (default 1.0) holds the geometry factor that the minimum working example hard-coded. `resolution` became `resolution_width_px`. (User, 2026-12-03.)
15. **FIB pattern advance and residual shift are linear only when the ion beam is perpendicular to the sample top surface.** The guide states this limit. EBSD scan-box shifts need a pre-tilt correction instead. (User, 2026-12-03.)

## Open questions

1. Should `never` mode reject EBSD, EDS, and laser steps, or only warn? Current plan: warn at pre-flight.
2. What is the EDAX EBSD scan-box correction for `never` mode? The user reports drift in FIB-only runs.
   +Z handles it because the stage absorbs the advance. The correction must account for the pre-tilt, because EBSD images the face with the electron beam at another tilt (decision 15). The math must be derived, then verified on hardware.
3. What is the right `wd_change_per_advance` for the SEM view of the receding face? The default 1.0 comes from the minimum working example. The user must check on hardware.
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
