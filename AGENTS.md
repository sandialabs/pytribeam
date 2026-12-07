# pytribeam agent instructions

pytribeam automates 3D serial-sectioning experiments on ThermoFisher tri-beam (laser + FIB + SEM) microscopes.
It reads one YAML file, validates it against the live microscope, and runs a slice loop of steps through the AutoScript API.

## Start here

1. Read `docs/userguide/src/dev/status.md`: what is done, results, decisions, open questions.
2. The user guide in `docs/userguide/src/` is the specification. Code follows the guide.
   Change the guide first when behavior changes.
3. Read `docs/userguide/src/dev/stage_update_design.md` before changing stage moves, FIB pattern placement, autofocus, or template-matching alignment.

## Commands

```bash
uv run pytest tests -o tmp_path_retention_policy=failed            # all tiers this machine allows
uv run pytest tests -m detached -o tmp_path_retention_policy=failed # no AutoScript needed
uv run ruff format src tests                                        # format
uv run ruff check src tests                                         # lint
mdbook serve                                                        # guide, run from the repo root (book.toml)
pytribeam_exp <config.yml>                                          # one real run
```

Test tiers are pytest markers: `detached`, `simulated`, `hardware`, `laser_hardware`.
`tests/conftest.py` picks the tiers from the hostname in `Constants.offline_machines` and `Constants.microscope_machines`.

## Environment limits

- The sandbox has no AutoScript, no simulator, and no microscope.
  `pytribeam.types` imports AutoScript at module level, so most modules cannot be imported here.
- Only `detached` tests run in the sandbox.
  Put new pure logic (math, registries, control loops) in modules that do not import AutoScript, so detached tests cover it.
- The user runs the `simulated` tier on an offline machine and the `hardware` tier on the microscope.
  Give the exact command and say which line of output to paste back.
- The sandbox Python is 3.14 with no `uv`, `numpy`, or AutoScript. Install the pinned ruff (`pip install ruff==0.15.11`, the `uv.lock` version) and pytest, then call `python3 -m pytest`. Newer ruff versions enable extra default rules that the repo does not follow.
- Optional: `pip install numpy scikit-image pillow h5py pandas schema pyyaml matplotlib scipy opencv-python-headless` and a throwaway AutoScript stub package outside the repo (for example `/tmp/as_stub`) let `types` and `factory` import, so you can collect simulated tests and call parsers against a fake microscope. This is a smoke check only. It does not replace the simulated tier, and the stub is never committed.
- Python support is 3.8 to 3.11 (`pyproject.toml`). Do not use `match`, `X | Y` unions at run time, or 3.9+ builtins generics outside annotations.

## Layout

- `src/pytribeam/workflow.py`: pre-flight check, experiment setup, the one slice loop (`perform_step`: stage move, alignment, FIB pattern advance, operation), per-step dispatch.
- `src/pytribeam/factory.py`: YAML dictionaries to validated settings objects, one function per block.
- `src/pytribeam/types.py`: settings records (`NamedTuple`) and enums, including `YMLFormatVersion`.
- `src/pytribeam/stage.py`: stage moves and per-slice target positions.
- `src/pytribeam/image.py`, `fib.py`, `laser.py`, `insertable_devices.py`: hardware operations.
- `src/pytribeam/advance.py`: the stage/beam split of each slice's advance, the FIB pattern offset, the cut-face geometry (`face_geometry`), the `track_cut_face` settings and per-slice WD and EDAX box values (`cut_face_track`), and the laser warning rule (AutoScript-free).
- `src/pytribeam/check.py`: fits a run's h5 log against the geometry for the hardware checks (AutoScript-free; `python -m pytribeam.check`).
- `src/pytribeam/alignment.py`: the `step_general.alignment` parser, template matching, shift conversion, and the alignment loop `run` (AutoScript-free).
- `src/pytribeam/autofocus.py`: the `step_general.autofocus` parser, the `METHODS` registry, and the routines (`sobel_bounded`). AutoScript-free: it takes the microscope as an argument.
- `src/pytribeam/log.py`: the HDF5 experiment log.
- `src/pytribeam/GUI/`: the Tk GUI (configurator and runner).
- `tests/`: one file per module. `conftest.py` builds YAML configs in code.

## Rules

- Do not commit. The user commits.
- At the end of each finished block (code, tests, and guide agree, tests pass), propose a commit and a short message.
- **Guide first.** Update the guide pages for commands, workflow, outputs, and YAML keys in the same session as the code change.
  Update the status page at the end of every session.
- **The +Z laser sectioning math is verified on hardware.** Do not change `stage.target_position` for the Z axis.
  Any refactor near it needs a regression test that asserts the same numbers.
- **Never delete or overwrite the user's data or run folders.** Give the exact `rm` or `mv` command and let the user run it.
- **Hardware is not reachable from the sandbox.** Ask the user for outputs.
- **Model policy:** default to Sonnet. Ask the user for explicit permission before switching to Opus.
- **Verify before claiming.** Read the code or run the check, then state the result.
  Mark anything you could not check as unverified, and say which program or person can check it.
- **Own mistakes in the open.** When an earlier statement turns out wrong, say which one, why, and what replaces it.
- **Line endings.** Files in HEAD use LF. Some checkouts convert to CRLF. Keep the line ending a file already has.

## Python style

These rules apply to new and touched code. The pre-1.0 cleanup brings the rest of the repo in line (see the status page).

1. **Module names are nouns.** Name a module after the type its functions operate on (`autofocus`, not `auto_functions`).
   Call sites then read `module.verb(...)`.
2. **Compound function names put the noun first and the verb last**: `pattern_offset_compute`, not `compute_pattern_offset`.
   Drop a noun that the module already implies (`autofocus.run`, not `autofocus.run_autofocus`).
3. **Keyword-only arguments.** Put a bare `*` in every new signature: `def split(*, slice_number, slice_thickness_um)`.
4. **Rename completely.** When a rename touches a function, update every call site in the same pass: source, tests, GUI, guide.
5. **Units and conventions go in names and docstrings.** Use `_px`, `_um`, `_mm`, `_m`, `_deg` suffixes.
   State every sign convention once, where the number is made, and once in the guide.
6. **New YAML blocks reject unknown keys,** so a typo cannot fall back to a default.
7. **Records are `NamedTuple`.** Logic lives in modules. The CLI and GUI stay thin.
8. Keep lines at 88 characters (`ruff`).
9. **Imports go at the top of the module,** in source and tests. Do not import inside functions, and do not use `pytest.importorskip` for packages the project depends on.

## Testing

- `tests/` has one file per module.
- **A test must fail without the fix.** After writing a test for a fix, disable the fix and confirm the test fails.
- Fake the microscope in detached tests. Detached tests never import AutoScript.
- Test a convention by asserting the sign and the number. Compare against an analytic value with a stated tolerance.
- Run pytest with `-o tmp_path_retention_policy=failed`.
- Run `ruff format` and `ruff check`, then pytest, before reporting a block as done.
- Record the test count on the status page.
- State what a passing suite does not cover: the simulator, the microscope, real samples.

## Documentation

- The guide is an mdbook in `docs/userguide/src/` (config in `book.toml` at the repo root).
  It uses mdbook-katex and mdbook-alerts. Math uses `$s$`. Files enter pages with `{{#include}}`, not cmdrun.
  `python scripts/cli_docs_generate.py` writes the CLI help pages to `docs/userguide/src/generated/cli/` (gitignored); run it before `mdbook serve`. `scripts/local_ci.py` runs it before `mdbook build`.
- `docs/userguide/src/dev/status.md` is the handoff. It holds, in this order:
  where things stand, results with numbers, decisions (numbered, with evidence), open questions, path forward, pre-1.0 cleanup, session log.
  Write the session log as the final state, not as the debugging path.
- Report measured numbers with their baseline.
  When a finding changes, re-read every sentence that summarizes it, on every page.

## Prose style

This applies to documentation, chat replies, commit messages, and code comments.

1. **Short, discrete sentences.** One idea per sentence.
2. **Active voice.**
3. **Specific and concrete.** Name the method, give the numbers, and name the baseline.
   Every parameter has its reason. If the choice was arbitrary, say so.

Before presenting prose, search new sentences for vague words (most, some, several, many, better, improve, clean, small, large, similar, significant, mainly).
Replace each hit with the number and its baseline, or name the specific thing.
Do not rewrite prose the user has just edited.

## Working with the user

- Lead with the result and the number. Then say what it means and what to do next.
- When the user reports an output, read it for what it shows beyond the question asked, and say so.
- Keep a change reviewable in one sitting: one block of work, with the files changed and the tests added listed at the end.
