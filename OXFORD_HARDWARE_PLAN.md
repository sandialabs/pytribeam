# Oxford hardware test plan (AZtec only, no AutoScript)

This session tests pyTriBeam's Oxford code path against real AZtec and real
detectors. The microscope has no AutoScript server, so nothing in this plan
connects to the TriBeam.

## Open: AZtec crashes during the slow insert stage (on hold, 2026-12-23)

**Observed.** On 2026-12-22, step 3 crashed AZtec on every try. The best-logged
run, from the AZtec log (`log-file.txt`) and `oxford_debug.log`:

| Event | AZtec clock | pyTriBeam clock |
|---|---|---|
| First `DriveIn`, fast stage | 12:40:07.9 | 12:41:48.0 |
| Camera stops at INTERMEDIATE, 150.84 mm | 12:40:22.2 | ~12:42:02 |
| Second `DriveIn`, slow stage (~0.7 mm/s) | 12:40:24.5 | 12:42:04.8 |
| AZtec terminates / last state, 159.3 mm | 12:40:36.7 | 12:42:16.9 |

The AZtec PC clock runs about 100 s behind the pyTriBeam PC.

**Where AZtec dies.** AZtec's own timer
`SaturnInsertionControlHelper.PositionUpdateTimerCallback` reads
`Insertion/Position` and gets `FaultException: Failed to get object id`. The
exception is not caught, so AZtec terminates (`IsTerminating = True`). Ten
threads fail within 23 ms. pyTriBeam made no server call in the 12 s before the
crash: reading `InsertionControl.State` returns a cached value.

**Ruled out.** Inserting from the AZtec GUI never fails. The read-only watcher
(`oxford_motion_watch.py`, one plugin session) watched a GUI insert without a
failure. Only `oxford_hardware_check.py` has crashed AZtec.

**Hypothesis (unconfirmed): AZtec leaks helpers from closed plugin sessions.**
The adapter opens one plugin session per call. The AZtec log shows 11 sessions
before the insert, each setting up AZtec's detector connections (4 named-pipe
proxies, 5 EBSD interlock resets). Every proximity transition during the insert
is then logged 12 times (11 sessions + the GUI), not once.

**Next test on hardware (no motion from pyTriBeam).** Restart AZtec first.

1. Insert and retract from the GUI. Count `UpdateProximityStateTransition
   AutoOnStart` lines per move in the AZtec log. Expect 1.
2. Open and close 10 read-only sessions:
   ```
   python -c "from pytribeam.external_oem.oxford.session import AztecSession as S
   for i in range(10):
       with S(host='192.168.0.3', port=22201, dll_dir='C:/Users/apolon/Oxford_plugin') as az: print(i, az.ebsd.insertion_state().state)"
   ```
3. Insert from the GUI and count again. About 11 per move confirms the leak.
   Retract during the fast first stage: every crash so far was in the slow stage.

**If confirmed.** Keep one `AztecSession` for the whole run in
`adapters/oxford.py`, reconnecting only after a fault. Report to Oxford:
AZtec 6.4.9690.6, plugin client 6.1.8451.1, and the uncaught exception above.
Ask whether a 6.4 plugin client exists.

**Done since.** A motion wait now raises `ConnectionLostError` on the next poll
when the WCF channel faults, instead of waiting out the 120 s timeout (the
crash run waited 93 s, then `Stop` failed). Unverified on hardware: if the
channel state cannot be read, the old timeout applies. On the next crash,
check that the error comes within 0.25 s of the last state line in
`oxford_debug.log`.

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
