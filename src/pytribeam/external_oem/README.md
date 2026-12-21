# External OEM support — plan

> **Status: plan / draft.** This file describes the target design for the
> vendor-neutral dispatcher in `dispatch.py`. It replaces the README for the
> previous dispatcher (still available in git history). Decisions taken so far
> are recorded in section 8.

pyTriBeam drives EBSD and EDS detectors from three external OEMs: EDAX, Oxford
and Bruker. `pytribeam.external_oem` is a standalone package: no module in it
imports AutoScript or an AutoScript-bound pyTriBeam module, and pyTriBeam calls
it, never the reverse. Its entry point, `external_oem.dispatch`, chooses a
*backend* and forwards each generic call, such as `map_ebsd(...)`, to that
backend's API.

pyTriBeam's side is `pytribeam.external_devices`, which experiment code calls.
It does the microscope work around each dispatcher call. For one EBSD or EDS
step the order is:

1. collision check for the detector (`insertable_devices.detectors_will_collide`);
2. insert under the live chamber CCD;
3. map: the dispatcher returns a `MapResult`, and no detector moves;
4. log the result to the experiment HDF5 (one `External Map` row per slice,
   plus each metric's own dataset), and print its files and messages;
5. retract under the live chamber CCD.

A map that fails raises; the experiment's abort path then retracts every
external detector (`external_devices.retract_all_external_devices`).

---

## 1. Public API

### `external_oem.dispatch` (no AutoScript)

| Function | Signature (sketch) | Returns |
|---|---|---|
| `test_connection` | `(general_settings, technique)` | `bool` (raises `DetectorError` with the reason) |
| `preflight_ebsd` / `preflight_eds` | `(general_settings, step_settings)` | `bool` — see "Preflight" below |
| `get_ebsd_camera_state` / `get_eds_detector_state` | `(general_settings)` | `RetractableDeviceState` |
| `insert_ebsd_camera` / `insert_eds_detector` | `(microscope, general_settings)` | `bool`; no collision check, no CCD |
| `retract_ebsd_camera` / `retract_eds_detector` | `(microscope, general_settings)` | `bool`; no CCD |
| `set_ebsd_parameters` / `set_eds_parameters` | `(general_settings, step_settings)` | `bool` |
| `map_ebsd` / `map_eds` | `(general_settings, step_settings, slice_number)` | `MapResult` |
| `resolve_backend`, `backend`, `adapter` | | backend selection (section 2) |

`microscope` is passed through untouched; no adapter uses it today.
`preflight_*` takes the operation settings of the technique's steps.

### `pytribeam.external_devices` (pyTriBeam side, keyword arguments)

| Function | What it adds to the dispatcher |
|---|---|
| `preflight_ebsd` / `preflight_eds` `(general_settings, steps)` | picks the technique's steps out of the experiment |
| `insert_ebsd_camera` / `insert_eds_detector` | collision check, then the move under the chamber CCD |
| `retract_ebsd_camera` / `retract_eds_detector` | the move under the chamber CCD (`required=False`) |
| `retract_all_external_devices` | both retracts, every one attempted before failures are raised |
| `map_ebsd` / `map_eds` `(general_settings, step_settings, slice_number, step)` | step-type check; logs the `MapResult` |
| `external_detector_states`, `use_for_collision_checks`, `check_safe_for_stage_motion` | collision and stage-motion checks |

### `MapResult` (`core/types.py`)

`name`, `metrics` (`{metric name: value}`), `duration_s`,
`predicted_duration_s`, `files` (paths on the vendor PC) and `messages`. A
failed map raises `DetectorError` instead of returning, so there is no success
flag. Metric names are `CAMERA_SATURATION` and `AVERAGE_CI`; pyTriBeam logs
each name it has a dataset for and warns about any other.

| Backend | `metrics` | `files` | other |
|---|---|---|---|
| EDAX | `AVERAGE_CI` (EBSD) | none (EDAX stores maps under its tag) | `duration_s`, `predicted_duration_s` |
| Oxford | none | `.h5oina` exports and `.ebsp` patterns | `duration_s`; AZtec's acquisition and export messages; a message when an EBSD export was checked and has no `.ebsp` |
| Bruker | none | `.bcf` and `.bmp` | a message when the `.bcf` is missing |
| LaserControl | none | none | |

Rules every backend follows:

- **States** always come back as `tbt.RetractableDeviceState`, never as a
  vendor enum. Each adapter owns the mapping, e.g. EDAX `slidein` → `INSERTED`,
  Oxford `FAULT` → `ERROR`, Oxford `MOVING_IN` → `BUSY`, Bruker `park` →
  `RETRACTED`.
- **Errors** are raised as subclasses of `core.errors.DetectorError`. EDAX and
  Bruker already do this. Oxford's `AztecError` will be re-parented onto
  `DetectorError`; that is a one-line change in `oxford/errors.py`.
- **Parameters for vendors that can't set them**: `set_*_parameters` checks
  the current state and raises `ConfigurationError` that tells the operator
  what to change in the vendor GUI.
- **Metrics** such as average CI come back in the map's `MapResult`.
  `external_devices` writes every `MapResult` as one row of
  `{step}/External Map` in the experiment HDF5: name, duration and predicted
  duration in s (NaN when not reported), files and messages
  (newline-separated), and all metrics as JSON. Metrics with their own dataset
  (`Camera Saturation`, `Average CI`) are also written there.
- **Maps never move a detector.** EDAX EBSD maps used to retract the camera at
  the end of the map; they now leave it in (`EbsdMapPlan.retract_after=False`),
  and pyTriBeam retracts it under the CCD.
- **Connections** are opened and closed inside each call with a context
  manager. This is the EDAX pattern, and it means a crash can never leave the
  vendor service with a request still outstanding. A fresh session per call is
  acceptable at per-slice cadence.
- **Native backends are completely separate from LaserControl.** When a
  native backend is selected, no call (motion, state, or mapping) reaches
  `laser.py` or the LaserControl functions in `insertable_devices.py`.
  LaserControl is used only by the `TFS_LASER` fallback.

### Preflight

Preflight runs once, before the first slice. It checks everything that will
happen during the experiment, stopping just short of collecting data. For the
technique, and for every EBSD/EDS step in the experiment, it:

1. tests the connection and sets up the session (project, save folder,
   headless mode);
2. checks the detector is ready (state readable and not `ERROR`; EDS cooled);
3. applies each step's parameters through `set_*_parameters`, and confirms
   them by reading them back where the API allows;
4. checks inputs that only fail at map time, such as Oxford profile names,
   Bruker scan regions in bounds, and save paths that are writable.

Any failure raises before the experiment starts. Because steps can differ,
`map_*` calls `set_*_parameters` again before each map. Preflight proves those
calls will succeed; the per-map call makes sure the right step's values are
active.

## 2. Backend selection

A backend is chosen per technique (EBSD or EDS) from the OEM plus the
presence of that vendor's settings block. This extends the rule EDAX already
uses.

| `*_OEM` | Vendor block present | Backend |
|---|---|---|
| EDAX   | `EDAX_settings`   | `EDAX_IPAPI` (native) |
| EDAX   | absent            | `TFS_LASER` (LaserControl fallback) |
| Oxford | `Oxford_settings` | `OXFORD_AZTEC` (native) |
| Oxford | absent            | `TFS_LASER` (LaserControl fallback) |
| Bruker | `Bruker_settings` | `BRUKER_ESPRIT` (native; there is no fallback) |
| Bruker | absent            | configuration error |
| None   | —                 | retracts are no-ops; any other call raises `ConfigurationError` |

A v1.0 configuration with no vendor block therefore behaves exactly as it does
today. Having different OEMs for EBSD and EDS stays forbidden, as
`factory.validate_EBSD_EDS_settings` enforces now.

## 3. Layout

```
external_oem/
├── dispatch.py          # public API: resolve backend, forward, return MapResult
├── core/                # imports no AutoScript
│   ├── vendor.py        # (existing) DetectorVendor enum
│   ├── errors.py        # (existing) DetectorError, APICallError, ConfigurationError
│   ├── types.py         # external OEM enums and records; pytribeam.types re-exports them
│   └── constants.py     # OemConstants; pytribeam.constants reads shared values from it
├── adapters/            # one thin module per backend, same function set
│   ├── edax.py          #   wraps edax/workflow.py
│   ├── oxford.py        #   wraps oxford.AztecSession
│   ├── bruker.py        #   wraps bruker session / eds / ebsd / detector_motion
│   └── tfs_laser.py     #   calls ThermoFisher LaserControl (Laser.PythonControl)
├── edax/                # (existing) vendor wrapper — minimal changes
├── oxford/              # (existing) vendor wrapper — minimal changes
└── bruker/              # (existing) vendor wrapper — changes to drop the second YAML

src/pytribeam/           # pyTriBeam side (AutoScript)
└── external_devices.py  # collision check, chamber CCD, stage check, metric logging
```

- **Adapters are plain modules, not classes.** Each one exposes the
  dispatcher's function names. The full contract is in the comment block at
  the top of `dispatch.py`. The dispatcher looks up the `ExternalBackend` in
  `ADAPTER_MODULES` and imports that module lazily, so selecting Oxford never
  imports Bruker's ctypes code or EDAX's sockets.
- **The dispatcher owns the generic sequencing**: preflight's connection test,
  state check and per-step parameter calls, and applying parameters before
  each map. Adapters own only what differs by vendor.
- **Motion safety is pyTriBeam's job** (`pytribeam.external_devices`),
  enforced in one place for every backend: a collision check before every
  insert, and the live chamber CCD (`insertable_devices.ccd_live_view`) around
  every insert and retract. Adapter motion functions only move the detector,
  refusing unsafe vendor states (an unknown slide position, a running map).
  See "Integration with the rest of pyTriBeam" below.
- **Adapters are the only translation layer.** pyTriBeam types go in and
  pyTriBeam types come out. Vendor packages keep their own types.
- **The adapter is the only code that imports a vendor package's internals.**
  Vendor packages stay usable and testable on their own.

## 4. Types (`external_oem/core/types.py`, re-exported by `src/pytribeam/types.py`)

The external OEM enums and records live in `core/types.py`, which imports no
AutoScript. `pytribeam.types` re-exports each one, so `tbt.OxfordConfig` and
`core.types.OxfordConfig` are the same class, and callers keep using `tbt.`.
`RetractableDeviceState` lives there too. Its first five values are
AutoScript's state strings (`"Busy"`, `"Error"`, `"Inserted"`, `"Other"`,
`"Retracted"`), written out rather than read from AutoScript.
`tests/test_types.py` checks them against AutoScript on the simulated tier.
`GeneralSettings`, `EBSDSettings`, `EDSSettings` and `Step` stay in
`pytribeam.types`; the dispatcher and adapters name them in annotations only.

### Importing without AutoScript

Every module in `external_oem` imports on a computer without AutoScript:
`core`, `dispatch`, the three native adapters, and the `oxford`, `bruker` and
`edax` vendor packages (including `edax/workflow.py`).
`tests/external_oem/test_standalone_imports.py` checks each one in a fresh
interpreter that blocks AutoScript, and checks that none loads
`pytribeam.types`, `constants`, `log`, `insertable_devices`, `image` or
`laser`. Annotations that name pyTriBeam records (`tbt.GeneralSettings`,
`tbt.EBSDSettings`) are imported under `TYPE_CHECKING` only. The adapters read
those records by attribute, so any object with the same fields works.

New:

- `ExternalBackend(Enum)`: `TFS_LASER`, `EDAX_IPAPI`, `OXFORD_AZTEC`,
  `BRUKER_ESPRIT`.
- `ExternalTechnique(Enum)`: `EBSD`, `EDS`.
- `OxfordConfig(NamedTuple)`: `connection` (host, default port 22201),
  `project_folder` and `project_name` (the experiment's AZtec project,
  `<project_folder>/<project_name>/<project_name>.oipx`) and
  `dll_dir = None`. The AZtec profile is per step: `OxfordStepSettings(profile)`
  on `EBSDSettings.oxford` and `EDSSettings.oxford`.
- `BrukerConfig(NamedTuple)`: instrument-level Bruker settings only:
  `dll_dir`, `mode` (`BrukerConnectionMode`: `LOCAL` / `TCP`), `host`, `port`,
  `detector_index` (1-4), `move_detector` (False unless set), and the EBSD
  camera's `ebsd_inserted_position_mm` / `ebsd_retracted_position_mm`
  (required for Bruker EBSD).
- Per-step Bruker settings: `BrukerMapSettings(width_px, height_px, dwell_us)`,
  `BrukerEDSStepSettings(output_path, map, run_name)` on `EDSSettings.bruker`,
  and `BrukerEBSDStepSettings(output_path, profile_name, map, save_patterns,
  run_name)` on `EBSDSettings.bruker`. `run_name` is the step name.
- `GeneralSettings` gains `Oxford_settings: OxfordConfig = None` and
  `Bruker_settings: BrukerConfig = None`, next to the existing `EDAX_settings`.

The YAML format moves to **v1.2**, adding the two optional blocks. `factory.py`
parses and validates them the same way it handles `EDAX_settings` today.
Validation itself never connects. Once the settings are built,
`factory.general()` calls `factory.test_external_connections()`, which runs the
dispatcher's `test_connection` for every natively driven technique, so an
unreachable vendor fails at configuration time (including in the GUI
validator). LaserControl fallbacks are covered by the existing Laser API check.

`workflow.pre_flight_check` runs the dispatcher's `preflight_ebsd` /
`preflight_eds` after it has built the step list, since preflight needs the
steps. EBSD preflight also refuses concurrent EDS when no EDS OEM is
configured.

## 5. Per-backend behaviour

Implemented in `adapters/`. Every native adapter refuses to insert from an
unknown or intermediate position and retracts from any state; the dispatcher
adds the collision check and the chamber CCD around both. None of them uses
LaserControl.

### EDAX (`EDAX_IPAPI`, `adapters/edax.py`)
- **Reuses `edax/workflow.py`** for preflight, EDS motion and state, and both
  maps.
- **EBSD camera motion and state now run over the IPAPI** (`EdaxEbsdController`).
  The previous dispatcher inserted the camera through LaserControl even on the
  native path. All 18 EDAX slide states map to a pyTriBeam state; insertion is
  also refused while a map is running.
- **Parameters:** `set_ebsd_parameters` applies the step's scan box, grid,
  pattern and spectra settings (`mapping.ebsd_map_params`). EDS steps' optional
  `edax_settings` (resolution preset, frames, dwell) are applied by
  `set_eds_parameters` and passed to the map; blank fields keep APEX's.
- **The EBSD map leaves the camera inserted** (`retract_after=False`), and
  pyTriBeam retracts it under the CCD. Until this change the map retracted the
  camera itself, which was proven on hardware; the new order is not yet run on
  hardware.
- **No camera saturation.** The reading needs the beam on the sample, which
  was set up through AutoScript (ETD, small field width, scan). Until the IPAPI
  is shown to place the beam and turn emission on, EDAX maps report average CI
  only. A TODO in `edax/workflow.map_ebsd` marks where to add the reading;
  `mapping.run_ebsd_map` already takes a `measure_saturation` callable and
  reports it as `CAMERA_SATURATION`, which pyTriBeam logs.
- **EDS motion** (`edax/workflow.insert_eds_detector`) keeps its own refusals
  (a running map, an unreadable position); its collision check and CCD view
  moved to `external_devices`.
- **Preflight** also checks the EDS detector reports ready, for EDS steps and
  for EBSD steps with concurrent EDS.

### Oxford (`OXFORD_AZTEC`, `adapters/oxford.py`)
- **Every call opens its own `AztecSession`** and disconnects afterwards.
- **Parameters are profile-based, per step.** `set_*_parameters` loads the
  step's `oxford_settings.profile`, and raises `ConfigurationError` listing the
  available profiles if it doesn't exist; preflight refuses a step that names
  none. Loading a profile replaces AZtec's current settings, including unsaved
  GUI changes. A config still carrying `ebsd_profile` / `eds_profile` in
  `Oxford_settings` fails validation with a message pointing to the steps.
- **Readiness is checked at map time, not in preflight.** AZtec only reports a
  technique ready once its detector is inserted (and EDS is cold), so preflight
  checks what doesn't depend on insertion (no acquisition running, EDS
  cooled), and each map checks AZtec's readiness per technique just before
  collecting.
- **Concurrent EDS during EBSD** sets both acquisition-type flags. *Include
  EDS* must still be enabled in AZtec or in the EBSD profile.
- **Data:** one AZtec project per experiment, `<project_folder>/<project_name>/`
  (`Oxford_settings.project_folder` and `project_name`, on the AZtec PC;
  the name must be a valid Windows folder name), created by
  preflight or reopened (already open, or on disk) so validating, starting and
  resuming never duplicate it. Each map, named `<step>_slice_NNNN`, is acquired
  into that project (explicit project and specimen ids) and exported with
  `AztecSession.scan` to `.h5oina` in the project's `data` folder, next to the
  `.ebsp` pattern file AZtec writes for EBSD maps when pattern saving is on in
  the profile; AZtecCrystal pairs them. Status images are requested so AZtec
  reports the map ids the export needs. A failed export stops the experiment
  (the map stays in the AZtec project).
- **Any PC can run pyTriBeam.** The AZtec PC holds the data, and it may be a
  different PC from the one running pyTriBeam. `MapResult` comes only from
  what AZtec reports over the plugin API: the acquisition's message, error and
  duration, a note when a map id was recovered from the data tree, and each
  export's message. The adapter never reads the exported files. The plugin
  API reports no quality metrics, so `metrics` is empty.
- **Pattern files are checked only when visible.** When this PC can see the
  project folder, the wrapper checks each `.ebsp` and the result notes a
  missing one. When it cannot, EBSD preflight prints one notice to confirm
  "save patterns" in each EBSD profile.
- **Export contents are AZtec's choice.** `ExportToH5OINA(id, type, path)`
  takes no options. Whether an EBSD `.h5oina` holds processed patterns, and
  whether an EDS `.h5oina` holds the per-pixel spectra, depends on AZtec's
  export settings. Neither is verified on real AZtec yet.
- **States:** a touching or faulted detector reads `ERROR`; moving reads
  `BUSY`; auto-retracted reads `RETRACTED`.

### Bruker (`BRUKER_ESPRIT`, `adapters/bruker.py`)
- **Only what varies is configured**, as in the custom-step version that
  preceded this adapter. `Bruker_settings` (once per instrument): `dll_dir`,
  `mode`, `host`, `port`, `detector_index`, `move_detector`, and the EBSD
  camera positions. Each Bruker
  EDS/EBSD step's `bruker_settings`: `output_path` and `map` (`width_px`,
  `height_px`, `dwell_us`), plus `profile_name` and `save_patterns` for EBSD.
- **Everything else is a fixed default** in the adapter: server, user and
  password (`Lokaler Server` / `edx` / `edx`), timeouts and polling, the SPU
  (the detector index), `.bcf` + `.bmp` output, profile mode with a single
  placeholder element, no element readback. The adapter builds the vendor's
  full EDS settings from these and parses them with
  `bruker/config.parse_bruker_eds_config`, so vendor validation still applies.
  The map time limit is the larger of 600 s (3600 s for EBSD) and 3x the
  nominal pixels x dwell.
- **Sessions are kept open** (one per instrument), re-checked before each use,
  and reconnected if they dropped: your colleague's hardware notes say closing
  an ESPRIT connection can grey out parts of the ESPRIT GUI.
- **EDS:** detector `park` <-> `RETRACTED`, `acquire` <-> `INSERTED`.
  `move_detector` is off unless set to `true` (an unticked GUI checkbox writes
  `false`; a missing value also means `false`), so a configuration never moves
  the detector by accident. Preflight checks the
  spectrometer is ready and each step's output folder; `set_eds_parameters`
  applies the map size and dwell, refuses a size ESPRIT changed, and has ESPRIT
  build the HyperMap profile. Each map saves a `.bcf` and a `.bmp` under the
  step's `output_path`; a missing `.bcf` is reported, not raised.
- **EBSD** runs on the existing scaffold and is **not hardware-validated**.
  The API positions the camera in millimetres only, so its measured inserted
  and retracted positions are required for Bruker EBSD (validation fails
  without them, or if they are within the 0.1 mm tolerance of each other). Its
  state is classified against them; it is refused to insert from an
  intermediate position and retracts from anywhere. Preflight checks the
  positions are set and the DLL exports the needed EBSD functions (including
  camera position get/set); parameters configure the scan area and select the
  step's acquisition profile.
- **A Bruker step without `bruker_settings`** is refused in preflight.
- **The `custom`-step tooling** (`bruker/tools/run_bruker_eds_custom_step.py`
  and related scripts) stays in place, documented as deprecated.

### TFS LaserControl fallback (`TFS_LASER`, `adapters/tfs_laser.py`)
- Calls `Laser.PythonControl` directly. That package imports `time`,
  `requests` and `json`, and no AutoScript. It is installed only on the
  microscope PC; without it the adapter still imports, and every call raises
  `DetectorError`.
- Keeps the motion and map logic that `laser.py` and `insertable_devices.py`
  used: the EBSD insert repeats every 4 s for up to 180 s (Oxford cameras need
  two insert calls); the EBSD retract waits up to 300 s for the map to end and
  needs 3 idle reads 3 s apart; a map that returns in under 30 s
  (`min_map_time_s`) is an error. The timings are in `OemConstants`.
- Like every adapter, it only moves; `pytribeam.external_devices` adds the
  collision check and the CCD.
- `PythonControl` returns `''` for a non-200 reply instead of raising. The
  adapter treats `''` or any unknown status text as a `DetectorError`, and a
  dropped HTTP link (`requests` raises an `OSError`) as one too.
- `*_StartMap` returns at once, without mapping, when the expected duration
  reads 0.0. The adapter checks the duration first and refuses the map. It
  stores the expected duration (minutes × 60) as
  `MapResult.predicted_duration_s`.
- **Hang risk, unverified on hardware:** `PythonControl`'s insert, retract and
  start-map calls wait in loops with no timeout. A detector that never reaches
  the target state blocks the run.
- **Parameters:** LaserControl can't set them. Preflight prints that once;
  `set_*_parameters` accepts every step.
- **Preflight** checks the vendor software's mapping status is idle.
- An unreachable LaserControl, a detector in error, a busy map, a failed
  move and a too-fast map raise `DetectorError`. Other exceptions from
  LaserControl pass through unchanged.

## 6. Tests and markers

### Test files

Each vendor has one flat folder, `tests/edax/`, `tests/bruker/` and
`tests/oxford/`, with every file named `test_<vendor>_*.py` and a README.
The file name and its markers say what it needs:

| Files | Markers | Covers |
|---|---|---|
| `test_<vendor>_<module>.py` | `detached` | the vendor wrapper's modules, against fakes or the in-process AZtec simulator |
| `test_<vendor>_adapter.py` | `detached` | the adapter, on AutoScript-free settings stand-ins (`tests/external_oem/records.py`) |
| `test_<vendor>_external_devices.py` | `simulated` | pyTriBeam's collision check and CCD around the adapter's moves (`chamber` fixture) |
| `test_bruker_*_integration.py` | `bruker_hardware` | live ESPRIT simulator; skipped with `PYTRIBEAM_BRUKER_TEST_ENV=hardware` |
| `test_<vendor>_adapter_hardware.py`, `test_edax_ipapi_hardware.py` | `<vendor>_hardware` | read-only checks against live vendor software; no AutoScript |
| `test_<vendor>_motion_hardware.py`, `test_edax_collection_hardware.py`, `test_bruker_*_hardware.py` that move | `<vendor>_hardware`, `hardware` | detector motion and maps on the microscope PC |

Cross-vendor files:
- `tests/external_oem/test_adapter_contract.py` (detached): every adapter
  implements the 13 contract functions with the documented signatures.
- `tests/external_oem/test_adapter_tfs_laser.py` (detached, plus read-only
  `laser_hardware` classes): the LaserControl adapter against a fake
  `Laser.PythonControl` on a fake clock.
- `tests/external_oem/test_standalone_imports.py` (detached): every
  `external_oem` module imports with AutoScript blocked.
- `tests/external_oem/test_records.py` (simulated): the settings stand-ins
  have the same fields and defaults as `pytribeam.types`.
- `tests/test_external_oem_dispatch.py` (simulated): backend resolution,
  forwarding and preflight sequencing, on fake adapters
  (`tests/external_oem/dispatch_fakes.py`).
- `tests/test_external_devices.py` (simulated): the pyTriBeam side on the
  same fakes: collision check and CCD around every move, the stage-motion
  check, retract-all, preflight step filtering, and logging each `MapResult`.
- `tests/test_external_oem_settings.py` (simulated): vendor settings blocks,
  their validation, and `resolve_backend`.
- `tests/test_external_detector_collisions.py` (simulated): external detector
  states in the collision checks.
- `tests/test_marker_gating.py`: the gating rules themselves.

### Markers

Implemented in `tests/conftest.py` as one table (`marker_gates()`). A test
carries every marker for what it needs and is skipped unless all are available:

| Marker | Needs | Enabled when |
|---|---|---|
| `detached` | nothing | always |
| `simulated` | AutoScript on an offline/simulated microscope PC | hostname in `Constants.offline_machines` |
| `hardware` | a physical TriBeam | hostname in `Constants.microscope_machines` |
| `laser_hardware` | TriBeam + TFS laser / LaserControl | `hardware`, and the Laser API imports |
| `edax_hardware` | live EDAX IPAPI | `PYTRIBEAM_TEST_OEM` names `edax` |
| `oxford_hardware` | live Oxford AZtec | same, for `oxford` |
| `bruker_hardware` | live Bruker ESPRIT (hardware or simulator) | same, for `bruker` |

- `PYTRIBEAM_TEST_OEM` takes a comma-separated list (`edax,bruker`).
- `PYTRIBEAM_BRUKER_TEST_ENV=simulator|hardware` also declares Bruker, since
  it says which is present. Every test variable, with its default, is in
  `.env.example` at the repository root (copy it to `.env`). The
  `edax_ipapi`, `esprit` and `bruker_simulator` markers are gone, folded into
  the vendor markers.
- A vendor marker alone means the test talks to the vendor's software but not
  the TriBeam (for example the IPAPI sweep, or ESPRIT runs). Tests that also
  move detectors under the chamber CCD add `hardware`. LaserControl fallback
  tests add `laser_hardware`.
- Tests that move detectors or collect maps also need their own opt-in
  (`PYTRIBEAM_EDAX_ALLOW_MAPPING`, `PYTRIBEAM_ALLOW_DETECTOR_MOTION`, or Bruker's
  `PYTRIBEAM_BRUKER_TEST_ENV=hardware` + `PYTRIBEAM_RUN_BRUKER_HARDWARE=1`).
- Skips are decided from a test's real markers, not its keywords, so a test
  name or parametrize id can no longer trigger a skip by coinciding with a
  marker name. The gate's reason is reported ahead of a test's own `skipif`.
- A declared vendor that isn't actually reachable fails its tests rather than
  skipping them, except the Bruker suites, which skip when ESPRIT can't load.

## 7. Phases

1. **Types and config.** Add `ExternalBackend`, `ExternalTechnique`,
   `OxfordConfig`, `BrukerConfig` and the `GeneralSettings` fields; YAML v1.2
   parsing and validation in `factory.py`; `bruker/config.from_dict`.
2. **Dispatcher.** Write `dispatch.py`: backend resolution, forwarding, metric
   logging and `retract_all_external_devices`; plus the routing tests.
3. **Adapters, in order of readiness:** `tfs_laser`, then `edax`, `oxford`
   (simulator tests) and `bruker`. Each lands with
   its tests.
4. **Callers.** Switch `workflow.py` and `factory.py` to the new names.
   `workflow.py` passes the experiment's steps to preflight.
5. **Markers.** Table-driven `conftest.py` gating with three vendor markers
   (`edax_hardware`, `oxford_hardware`, `bruker_hardware`).
6. **Integration.** Done; see "Integration with the rest of pyTriBeam" below.

## Integration with the rest of pyTriBeam

- **Collision checks** (`insertable_devices.detectors_will_collide`) read the
  external EBSD/EDS states from, in order: states the caller passes, the source
  pyTriBeam registers per experiment
  (`external_devices.use_for_collision_checks`, called by
  `workflow.pre_flight_check`), then LaserControl. An external
  detector no source can report is assumed to be in the way. Before, the check
  always asked LaserControl, and raised `AttributeError` without it, including
  when inserting the CBS.
- **Stage motion:** `stage.step_start_position` calls
  `external_devices.check_safe_for_stage_motion`, which refuses to move while a
  configured detector reports `INSERTED`, `BUSY` or `ERROR` (an unreadable
  state counts as `ERROR`). `INDERTERMINATE` is reported but allowed, so a
  vendor that cannot report the position does not halt every slice.
- **`insertable_devices.retract_all_devices`** takes optional
  `general_settings`; with them, external detectors are retracted through
  `external_devices`. The GUI's stop/abort and move-to-step paths pass them.
- **GUI connection test** (`laser._device_connections(general_settings=...)`)
  reports configured detectors through the dispatcher; the GUI builds the
  settings from the loaded configuration, and falls back to LaserControl (with
  a note) when they cannot be built.
- **Which vendor blocks are used:** the GUI writes every block it knows,
  often with defaults such as ports. `factory.vendor_block` uses a general
  block only when its vendor is an OEM of the experiment and its key field is
  set (EDAX/Oxford `connection.host`, Bruker `dll_dir`); otherwise it is
  ignored (with a warning if it has other values), so it neither selects a
  native backend nor fails validation. Step blocks are read only for their
  technique's OEM (`factory.step_uses`). A blank EBSD-step
  `edax_settings.scan_box` means "no scan box".
- **GUI configurator:** `Oxford_settings` and `Bruker_settings` fields, and
  each EDS/EBSD step's `oxford_settings` and `bruker_settings`, plus EDS
  steps' `edax_settings` (all v1.2+). The EBSD/EDS OEM menus
  offer Bruker. Fields with a fixed set of values (connection mode, EDS
  detector index 1-4, OEMs, grid type) are dropdowns. Checkboxes always hold a
  value, so they start unticked (= false) and booleans alone never make a
  vendor block count as filled in.

## 8. Decisions

| Topic | Decision |
|---|---|
| Choosing a backend | Native when the vendor's settings block is present; otherwise the LaserControl fallback (EDAX/Oxford only). |
| Oxford parameters | Applied by loading the AZtec profile each step names (`oxford_settings.profile`). |
| Bruker | Only what varies is configured: instrument settings in `Bruker_settings`, map size/dwell and output folder per step in `bruker_settings`; everything else is a fixed default. No second YAML file. EDS and EBSD both go through the dispatcher; the EBSD camera's measured positions are required for Bruker EBSD. |
| Public names | Only the docstring names; callers are updated with no aliases. |
| Preflight | Checks everything that can be set can be set, up to but not including data collection. |
| EDAX EBSD camera | Moved to the IPAPI. Native backends never use LaserControl. |
| Bruker credentials | Fixed defaults (`edx` / `edx`), not configured. |
| Sessions | A fresh session per call is fine. |
| Bruker HDF5 output | Dropped: ESPRIT's `.bcf` (and `.bmp` overview) per map is the data, as before. |
| Standalone package | `external_oem` imports no AutoScript and no AutoScript-bound pyTriBeam module. Collision checks, the chamber CCD, the stage-motion check and metric logging live in `pytribeam.external_devices`. The LaserControl adapter is `adapters.tfs_laser`, because `Laser.PythonControl` imports no AutoScript. |
| Map results | Maps return a `MapResult` (metrics, timing, files, messages) and raise on failure. pyTriBeam logs each result as an `External Map` row, and each known metric in its own dataset. Maps never move a detector. |
| EDAX camera saturation | Not measured until the IPAPI is shown to put the beam on the sample without AutoScript; TODO in `edax/workflow.map_ebsd`. |
