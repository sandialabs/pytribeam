# Development status

This page is the handoff between sessions and the source of truth for progress.
The design reasoning, math, and conventions live in [the stage-update design page](stage_update_design.md).

## Where things stand

Goal: one slice loop, with a general `stage_update_mode` (`every_slice`, `never`, `interval`).
Autofocus and template-matching alignment become optional per-step blocks.
The FIB-only minimum working example (`workflow_fib_ss.py`) folds into `workflow.py`.

| Block | Scope | Code | Tests | Simulator | Hardware |
|---|---|---|---|---|---|
| 0 | Notes, `AGENTS.md`, GUI double-call fix | done | none (one-line deletion) | not run | not run |
| 1 | Guide: YAML 1.3 spec, example file, sign conventions | not started | n/a | n/a | n/a |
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

## Open questions

1. Should `never` mode reject EBSD, EDS, and laser steps, or only warn? Current plan: warn at pre-flight.
2. What is the EDAX EBSD scan-box correction for `never` mode? The user reports drift in FIB-only runs.
   +Z handles it because the stage absorbs the advance. The math must be derived, then verified on hardware.
3. Is the WD guess "1 µm of WD per 1 µm of advance" right for the SEM view of the receding face? The user must check on hardware.
4. Is the pattern-frame projection factor 1 for the FIB views in use? See the warning on the design page.
5. The residual pattern-shift sign ($-\Delta y_\text{image}$) is unverified. It needs a deliberate known pattern shift on hardware.
6. Do existing UCSB YAML files with `sectioning_axis: FIB_SS` need a migration shim, or is a clear error message enough? Current plan: error message only.
7. Should `offset_slices` stay, or does the YAML pattern center cover it?

## Path forward

1. Block 1: write the YAML 1.3 spec in the guide. Stop for user review.
2. Blocks 2 to 6, one at a time, each ending with tests and a proposed commit.
3. After Block 6: a hardware session to check open questions 3, 4, and 5.

## Pre-1.0 cleanup (release blockers, not started)

The config format changed with each capability, and the YAML version numbers no longer track those changes.
Before the 1.0 release:

1. Tie the YAML version to the software version.
2. Make every schema reject unknown keys (`ignore_extra_keys=True` is used throughout `factory.py`).
3. Apply the `AGENTS.md` Python style repo-wide: noun module names, noun-first function names, keyword-only arguments.
4. Fix doc drift: the general page says `stage_translation_tol_um`, but the code reads `stage_translational_tol_um`. The guide says version 1.0, but the code supports 1.0 to 1.2.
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
