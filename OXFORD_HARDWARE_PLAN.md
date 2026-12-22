Three things to know first

1. Don't run oxford_simulator_check.py config on the microscope as it stands. Its YAML uses made-up stage and beam values copied from the simulated test defaults:
   - a stage start of x 1 mm, y 2 mm, z 5 mm, r −50°, t 0°;
   - 5 kV and 6.4 nA;
   - a working distance of 4.093 mm, and a 2 µm slice.

   On the real stage, those values would drive it to a position chosen for no reason. On hardware, either edit the
   stage and beam blocks of the generated YAML to your sample's values before pytribeam_exp, or use your own validated
   experiment YAML with the Oxford steps added. The check subcommand is safe anywhere; it only reads the log.
2. Commit 2a7876b's subject line is my note "The site change and this one belong together:" followed by the real
   subject. If you haven't pushed, git commit --amend on that commit fixes it. That's your call.
3. The motion tests only run on PCs listed in microscope_machines (HPN125v-MPC, HPN276-MPC in constants.py). If the
   hardware PC has another name, they skip silently.

Checklist

Before you start

- [ ] git pull / check out external_oem_support on the PC that runs pyTriBeam. Then uv sync.
- [ ] hostname is in Constants.microscope_machines.
- [ ] .env:
  - PYTRIBEAM_TEST_OEM=oxford;
  - PYTRIBEAM_OXFORD_HOST (127.0.0.1 only if AZtec runs on this PC);
  - both profile names;
  - PYTRIBEAM_OXFORD_PROJECT_FOLDER, a folder on the AZtec PC;
  - leave PYTRIBEAM_ALLOW_DETECTOR_MOTION unset for now.
- [ ] In the AZtec profiles:
  - pattern saving is on (EBSD);
  - "Include EDS" is set as intended (EBSD);
  - the EDS element list is fixed, not auto ID. Auto ID gave different elements per map in the simulator.
  - Optionally turn off AZtec's post-acquisition electron image. pyTriBeam now takes its own.
- [ ] Electron image resolution and dwell in the profile. In the simulator, the image cost 16 s per map.
- [ ] The sample is at the EBSD position, both detectors are retracted, and someone is watching the chamber CCD.

1. Read-only (no motion)

uv run pytest tests -o tmp_path_retention_policy=failed
uv run pytest tests/oxford -m oxford_hardware -v -o tmp_path_retention_policy=failed
- [ ] The full suite passes. Paste the summary line.
- [ ] test_oxford_adapter_hardware.py passes 7 of 7: it connects, then reads the profiles and the detector states.
- [ ] test_oxford_motion_hardware.py shows skipped, because motion isn't opted in yet.

2. Detector motion (watch the CCD)

set PYTRIBEAM_ALLOW_DETECTOR_MOTION=1
uv run pytest tests/oxford/test_oxford_motion_hardware.py -v -o tmp_path_retention_policy=failed
- [ ] Both tests pass. On the CCD, the EBSD camera and the EDS detector each insert and retract.
- [ ] The collision check ran before each insert. Look for it in the pytest log.
- [ ] Afterwards, run set PYTRIBEAM_ALLOW_DETECTOR_MOTION=. Leave it unset for the rest of the session.

3. A real 2-slice run

- [ ] A YAML with your sample's stage, beam and slice values, plus the Oxford EBSD step (with concurrent EDS) and an Oxford EDS step. Use a new exp_dir.
- [ ] uv run pytribeam_exp <config>: validation passes, and you watch the first slice's detector moves on the CCD.
- [ ] uv run python scripts/oxford_simulator_check.py check --config <config>: 0 failed.
- [ ] In the AZtec tree:
  - sites slice_0001 and slice_0002, each holding its maps and its own electron image;
  - nothing new in other sites.
- [ ] Export sizes are about the same for slice 1 and slice 2. They don't grow.
- [ ] One .ebsp per EBSD map. Note its size; that sets disk use per slice.
- [ ] Note the step durations. The simulator gave 190 s (EBSD with EDS) and 76 s (EDS).

4. If AZtec runs on another PC

- [ ] check reports the files as not visible. That's expected, not a failure.
- [ ] Check on the AZtec PC that the files are in <project_folder>\<project_name>\data.

Paste back

1. The summary lines from step 1.
2. The output of step 2.
3. The full check output from step 3.
4. Any pytribeam_exp warnings or tracebacks.
5. What you saw in the AZtec tree and on the CCD.

What this session can't tell us

- Drift and registration between the electron image and the map, because there's no automated check for them.
- Behaviour over a long run (disk, timing, AZtec stability). Two slices only show it starts correctly.
