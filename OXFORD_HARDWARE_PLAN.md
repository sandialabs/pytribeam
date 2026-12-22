# Oxford hardware test plan (AZtec only, no AutoScript)

This session tests pyTriBeam's Oxford code path against real AZtec and real
detectors. The microscope has no AutoScript server, so nothing in this plan
connects to the TriBeam.

## What this session covers, and what it does not

Covered:

- connection, profiles, detector states and the AZtec project, through the
  same `dispatch` and `adapters.oxford` calls that `pytribeam_exp` makes;
- EBSD camera and EDS detector insertion and retraction through AZtec;
- 2 slices of EBSD (optionally with concurrent EDS) and EDS maps: one AZtec
  site per slice, one electron image per map, `.h5oina` exports and `.ebsp`
  patterns.

Not covered, because each needs AutoScript:

- **The collision check before every insert, and the chamber CCD view.**
  The detectors move on AZtec's own interlocks only. Someone must watch the
  chamber.
- **Stage moves.** Every slice maps the same area.
- **The SEM image step, specimen current and beam settings.** Set the beam,
  working distance and field of view in xT by hand.
- **The pyTriBeam h5 log.** The script writes `oxford_results.json` instead.
- `pytribeam_exp` and `test_oxford_motion_hardware.py`. Both need AutoScript.

## Before you start

- [ ] Check out `external_oem_support` on the PC that runs pyTriBeam, then
      run `uv sync`. AutoScript does not need to be installed.
- [ ] `.env` in the repo root:
  - `PYTRIBEAM_TEST_OEM=oxford`;
  - `PYTRIBEAM_OXFORD_HOST` (`127.0.0.1` only if AZtec runs on this PC);
  - `PYTRIBEAM_OXFORD_EBSD_PROFILE` and `PYTRIBEAM_OXFORD_EDS_PROFILE`;
  - `PYTRIBEAM_OXFORD_PROJECT_FOLDER`, a folder on the AZtec PC;
  - optional: `PYTRIBEAM_OXFORD_PROJECT_NAME` (the script defaults to
    `pytribeam_hardware_check`).
- [ ] In the AZtec profiles:
  - pattern saving is on (EBSD);
  - "Include EDS" is set as intended (EBSD);
  - the EDS element list is fixed, not auto ID. Auto ID gave different
    elements per map in the simulator;
  - optional: turn off AZtec's post-acquisition electron image. pyTriBeam
    takes its own, and the AZtec one adds 6.3 MB to some exports.
- [ ] Electron image resolution and dwell in the profile. In the AZtec
      simulator, the image cost 16 s per map.
- [ ] In xT: the sample at the EBSD position, the beam on, and the working
      distance and field of view set for the maps.
- [ ] Both detectors retracted, the stage clear of both, and someone watching
      the chamber.

## 1. Read-only: connection, profiles, detector states

```bash
uv run pytest tests/oxford -m oxford_hardware -v -o tmp_path_retention_policy=failed
```

- [ ] `test_oxford_adapter_hardware.py` passes 7 of 7. It connects, reads
      the profiles and the detector states, and moves nothing.
- [ ] `test_oxford_motion_hardware.py` shows skipped. It needs AutoScript.

Do not run the full `uv run pytest tests`. Without AutoScript, every file
that imports `pytribeam.types` fails to collect, so its summary line tells us
nothing.

## 2. Preflight (no motion)

```bash
uv run python scripts/oxford_hardware_check.py --exp-dir C:/pytribeam_runs/oxford_hw_1
```

- [ ] It prints `Preflight passed`. Preflight tests the connection, checks
      AZtec is idle and the EDS detector cold, creates or reopens the AZtec
      project, and loads both profiles once.
- [ ] It prints `Detector states: EBSD Retracted, EDS Retracted`.
- [ ] In AZtec: the project `<project_folder>\<project_name>` is open.

## 3. Two slices with detector motion (watch the chamber)

**First run, 2026-12-22:** the EBSD camera stopped at INTERMEDIATE after its
fast first move. pyTriBeam read that as a failed insert and retracted, then
the script froze and the AZtec GUI crashed. The EBSD insert now sends a
second DriveIn for the slow move in. Before rerunning step 3:

- [ ] Restart AZtec, and check in its GUI that the EBSD camera is fully out.
- [ ] Optional: record one GUI-driven insert and retract with the read-only
      watcher, `uv run python scripts/oxford_motion_watch.py --out
      C:/pytribeam_runs/watch_1.txt`. Stop it with Ctrl+C before step 3:
      AZtec allows one plugin session at a time.
- [ ] Step 3 now writes `oxford_debug.log` in the `--exp-dir`, with every
      insertion state read during each move. Send it back with the output.

Use a new `--exp-dir`; the script refuses a folder that already holds results.

```bash
uv run python scripts/oxford_hardware_check.py --exp-dir C:/pytribeam_runs/oxford_hw_2 --allow-motion --concurrent-eds
```

Per slice, the script runs the EBSD step, then the EDS step, each as
insert, map, retract, which is the order `pytribeam_exp` uses. On any error,
including Ctrl+C, it retracts both detectors before it exits.

- [ ] In the chamber, each detector inserts before its map and retracts after.
- [ ] The report ends with `0 failed`.
- [ ] Both detectors end retracted. The script prints a `FAIL  retract:` line
      if either did not.
- [ ] In the AZtec tree:
  - sites `slice_0001` and `slice_0002`, each holding its maps and its own
    electron image;
  - nothing new in other sites.
- [ ] Export sizes are about the same for slice 1 and slice 2. They do not grow.
- [ ] One `.ebsp` per EBSD map. Note its size; that sets disk use per slice.
- [ ] Note the durations the script prints for each map. The AZtec simulator
      gave 190 s (EBSD with concurrent EDS) and 76 s (EDS).

Optional: run once more without `--concurrent-eds`, into a new `--exp-dir`.

## 4. If AZtec runs on another PC

- [ ] The report warns that the AZtec data folder is not visible. That is
      expected, not a failure; the script then skips the file checks.
- [ ] On the AZtec PC, check that the files are in
      `<project_folder>\<project_name>\data`.

## Paste back

1. The pytest summary from step 1.
2. The full output of step 2.
3. The full output of step 3, including the report.
4. Any tracebacks.
5. What you saw in the AZtec tree and in the chamber.

## What this session cannot tell us

- Whether the collision check and CCD view work around the Oxford moves.
  That needs a session with AutoScript.
- Drift and registration between the electron image and the map. There is no
  automated check for them.
- Behaviour over a long run (disk, timing, AZtec stability). Two slices only
  show that the run starts correctly.
