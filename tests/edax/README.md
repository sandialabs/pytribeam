# EDAX IPAPI test suite

Tests for `pytribeam.external_oem.edax` and the EDAX adapter. Every file sits
directly in `tests/edax/`, named `test_edax_*.py`; its markers say what it
needs (see **Markers** below). `*_hardware.py` files need live EDAX software.

## Unit tests — run anywhere

```
pytest tests/edax -m detached
```

No AutoScript, no EDAX installation, no network. They run against `FakeIpapi`
(`tests/edax/helpers.py`), a scriptable in-memory stand-in for the IPAPI socket
that records commands, answers from a payload table, and can inject
asynchronous events.

## Hardware tests — run against a live IPAPI service

The IPAPI is a TCP service and is independent of TFS AutoScript, so these run
from the **EDAX workstation itself or any machine on the same network**, not
only from the microscope PC.

The simplest setup is a `.env` file in the repository root. Copy
`.env.example` to `.env` and uncomment what you need. For the read-only sweep
with APEX on this PC, that is one line:

```ini
PYTRIBEAM_TEST_OEM=edax
```

Then, from the repository root:

```powershell
python tests/edax/diagnose.py            # what will run, and why not
python -m pytest tests/edax -m edax_hardware -v
```

`PYTRIBEAM_EDAX_HOST` defaults to `localhost`; set it only when APEX runs on
another PC. A wrong host fails with a connection error rather than skipping.

Shell variables work too, and win over `.env`:

```powershell
# PowerShell
$env:PYTRIBEAM_TEST_OEM = "edax"
python -m pytest tests/edax -m edax_hardware -v
```

```bat
:: Command Prompt (cmd.exe)
set PYTRIBEAM_TEST_OEM=edax
python -m pytest tests/edax -m edax_hardware -v
```

```bash
# bash / zsh -- scoped to the single command
PYTRIBEAM_TEST_OEM=edax python -m pytest tests/edax -m edax_hardware -v
```

Everything in this tier is read-only: nothing moves a detector and nothing
starts a map. It can run from a machine with no view of the chamber, so all
detector motion lives in the collection tests below, which run under the live
chamber CCD.

The two tiers share the `edax_hardware` marker; the collection tests also
carry `hardware`, because they need the TriBeam.

| Variable | Sweep | Collection | Purpose |
|---|---|---|---|
| `PYTRIBEAM_TEST_OEM` | `edax`* | `edax`* | Declares EDAX available (comma-separate several vendors). |
| `PYTRIBEAM_EDAX_HOST` | optional | optional | Host running the IPAPI service. Defaults to `localhost`. |
| `PYTRIBEAM_EDAX_ALLOW_MAPPING` | -- | required | Opt-in for inserting detectors and writing maps. |
| `PYTRIBEAM_EDAX_MAP_FOLDER` | -- | required | Existing scratch folder on the EDAX PC for test maps. |
| `PYTRIBEAM_EDAX_PORT` | optional | optional | Service port. Defaults to `8301`. |
| `PYTRIBEAM_EDAX_PAUSE_S` | optional | -- | Per-command settling pause. Defaults to `0.2`, the production value. |
| `PYTRIBEAM_EDAX_MAP_SIZE_UM` / `_STEP_UM` | -- | optional | Test scan size and step. Default 5 and 0.5. |

\* The former `PYTRIBEAM_RUN_EDAX_IPAPI=1` and `PYTRIBEAM_RUN_HARDWARE=1` no
longer declare EDAX; use `PYTRIBEAM_TEST_OEM=edax`.

The collection tests also require a PC listed in `Constants.microscope_machines`
(the `hardware` marker) with AutoScript importable. Native EDAX never uses
LaserControl, so the laser API is not needed. `python tests/edax/diagnose.py`
checks every gate for both tiers and names the first that fails.

The full sweep issues roughly 150 commands, so it takes about half a minute at
the default pause. Drop `PYTRIBEAM_EDAX_PAUSE_S` to `0.01` when iterating.

### Running from VS Code, or any editor test runner

An editor test runner starts its own process and does **not** inherit variables
exported in an interactive terminal, so `$env:` settings reach a CLI run but not
the VS Code test explorer. The `.env` file above (copied from `.env.example`,
git-ignored, per-machine) avoids that. That file is read two ways, so every runner agrees:

- VS Code's Python extension loads it natively; `python.envFile` already
  defaults to `${workspaceFolder}/.env`, so no settings change is needed.
- `tests/conftest.py` loads it during collection, which covers the plain CLI,
  PyCharm, and anything else.

Variables already set in the environment always win, so an explicit `$env:` value
or a CI variable is never overridden by a stale `.env`. `diagnose.py` reports
which variables came from the file.

Note that `$global:NAME = "value"` in PowerShell creates a PowerShell *variable*,
not an environment variable, and is never inherited by a child process. The
persistent equivalent is:

```powershell
[Environment]::SetEnvironmentVariable("PYTRIBEAM_TEST_OEM", "edax", "User")
```

which applies to processes started afterwards, so VS Code must be restarted to
pick it up. The `.env` file is usually the easier option.

### PowerShell notes

Confirm the service is reachable before blaming the tests:

```powershell
Test-NetConnection -ComputerName localhost -Port 8301
```

`$env:` variables last for the life of that PowerShell window. Inspect or clear
them with:

```powershell
Get-ChildItem Env:PYTRIBEAM*
Remove-Item Env:\PYTRIBEAM_TEST_OEM
```

PowerShell has no `VAR=value command` prefix form, so set the variables on their
own lines rather than inline.

If every test reports `SKIPPED ... requires a reachable EDAX IPAPI service`, the
variables did not reach pytest. Run the diagnostic from the same terminal:

```powershell
python tests/edax/diagnose.py
```

It prints both variables as the Python process sees them, plus every
`PYTRIBEAM_*` and `*EDAX*` variable in the environment, so a mis-typed or
unprefixed name shows up immediately next to the one that is missing. Skip
reasons print automatically in pytest because `-rs` is in the project
`addopts`.

Use `python -m pytest` rather than a bare `pytest`, so the run uses the
interpreter of the activated environment.

### What the sweep is for

`test_read_only_command_conforms` is parameterized over every read-only command,
so a surprising reply names the exact command in the test ID rather than failing
one large aggregate assertion:

```
FAILED ...::test_read_only_command_conforms[get_camera_params_gain]
E  Failed: get_camera_params_gain returned 'N/A', which is not float
```

It checks three things per command: that the service answers at all, that the
reply uses the documented `<command> RESPONSE "<payload>"` framing, and that the
payload converts to the type the wrapper expects.

Type conformance alone will not catch a *semantically* new value — a camera
status of `SlideBrandNewState` is still a valid string. The dedicated
`test_camera_status_is_recognized` and `test_ebsd_map_status_is_recognized`
cover that, and report the raw payload so the new value can be added to the
corresponding enum in `edax/types.py`.

`test_no_unexpected_events_while_idle` catches events the wrapper does not
anticipate, which is worth knowing before they interfere with a collection.

### Commands a build does not implement

Some commands in the reference are missing from shipping IPAPI builds, which
reject them at runtime with `Invalid Command or Invalid Syntax` rather than
failing at connect time. `get_ebsd_params_bytesperchannel` is one observed on
hardware.

The rejection arrives *without* a command prefix, so the client treats an
un-prefixed non-event reply as the answer to whatever is outstanding and raises
`EdaxUnsupportedCommandError` immediately. Without that, the reply is discarded
as stale and the caller waits out the full timeout for a response that already
arrived.

The sweep reports these as skips naming the command:

```
SKIPPED [1] ...: get_ebsd_params_bytesperchannel is not implemented by this IPAPI build
```

The parameter read-backs (`map_parameters()` on both controllers) degrade the
affected field to `None` rather than failing the whole set, so a missing command
costs one field, not the read.

### EDS map resolution

APEX maps only at the presets in its resolution menu (64 x 50 up to
4096 x 3200), and the IPAPI selects one through `set_map_params_numpoints`
alone: APEX takes the preset at or below the points value and ignores
`set_map_params_numlines`. `EdaxEdsResolution` therefore sends each preset as
its exact point count and never sends lines.

APEX's `get_map_duration` still multiplies by the stored line count, which
never updates, so EDS maps are timed from the preset instead
(`EdaxEdsController.dwell_duration_s`). If the stored point count is not a
preset, the size is unknown: APEX's figure then sizes the budget only, and the
map is waited for while APEX reports it in progress.

### EDS maps start slowly

After `do_map_collection_start`, APEX identifies elements before it scans,
which can take minutes, and reports `Ready` meanwhile: the same status as a
finished map. So until an EDS map has been seen mapping (`MappingActive`),
`Ready` means "not started yet". The wait allows
`OemConstants.edax_eds_map_start_timeout_s` (10 minutes, in
`external_oem/core/constants.py`) for the scan to begin,
and the duration budget runs from then. A map not seen starting in that time
fails with an error saying so. EBSD maps start at once and keep the old rule.

### Rehearsing without hardware

The protocol is simple enough to stand up a local stub, which is how the
hardware tier itself was validated:

```python
# minimal server: reply to "<cmd> ..." with '<cmd> RESPONSE "<payload>"',
# and to "edax_unlock" with the bare string "Client connection accepted"
```

Point `PYTRIBEAM_EDAX_HOST=127.0.0.1` and `PYTRIBEAM_EDAX_PORT` at it to
exercise the full connect, unlock, sweep, and teardown path.
## Collection tests — on the microscope PC

`hardware/test_edax_collection_hardware.py` collects three real maps through the
same dispatcher calls as the workflow's EBSD and EDS steps:

| Test | Map | Path |
|---|---|---|
| `test_ebsd_map` | EBSD | native IPAPI |
| `test_ebsd_map_with_concurrent_eds` | EBSD + spectra | native IPAPI, both detectors |
| `test_eds_map` | EDS | native IPAPI throughout, headless |

Unlike the read-only sweep above, these need the microscope PC (AutoScript for
the collision check and the CCD view around each detector move).
They insert detectors, scan the beam, and write maps, so they have their own
opt-in:

```ini
# .env
PYTRIBEAM_TEST_OEM=edax
PYTRIBEAM_EDAX_ALLOW_MAPPING=1
PYTRIBEAM_EDAX_MAP_FOLDER=D:\EDAX Data\pytribeam_hardware_test
```

```powershell
python -m pytest tests/edax/test_edax_collection_hardware.py -v
```

Before running:

- Sample at the EBSD position (tilted, at working distance), electron beam on.
  **Nothing moves the stage.**
- EDAX software open, no map running. The tests skip rather than interfere if
  EDAX reports a map or setup in progress.
- The EDS map is set to 64 x 50, two frames at 100 us (`TEST_EDS_MAP`).
  Frames and dwell are restored afterwards; **the resolution is left at
  64 x 50**, because the IPAPI only echoes the last value sent, not what
  APEX shows, so there is no safe value to restore.
  `PYTRIBEAM_EDAX_MAP_SIZE_UM` applies to the EBSD maps only.
- `PYTRIBEAM_EDAX_MAP_FOLDER` must be an existing scratch folder on the EDAX PC.
  **Clear it between runs**: each run writes `Slice_0001`, `Slice_0002`, and
  `Slice_0003_EDS` there, and EDAX requires tags to be unique within a folder.

`PYTRIBEAM_EDAX_MAP_SIZE_UM` (default 5) and `PYTRIBEAM_EDAX_MAP_STEP_UM`
(default 0.5) set the square scan area, centered in the field of view. Keep it
inside the field of view at the current magnification.

What they check, beyond the map completing:

- **each map wrote data to the folder**, when the IPAPI host is this machine
  (`localhost`), so a map that "succeeds" but saves nothing fails;
- APEX's EDS folder was set to the experiment folder before the EDS map, and
  the EDS side is idle afterwards;
- no map "completes" sooner than predicted, and every EDS map was seen
  running (an in-progress status, the completion event, or
  `MappingComplete`). The EDS prediction is points x lines x frames x dwell
  from the preset, not APEX's `get_map_duration`, which multiplies by the
  stale stored line count. It omits APEX's overhead, so it is a lower bound;
- average CI lands in the HDF5 log for the right slice, and no camera
  saturation does (it needs the beam on the sample; see the TODO in
  `edax/workflow.map_ebsd`);
- the map leaves the microscope's field width and detector unchanged;
- EDAX received the requested scan area, custom resolution, and step size;
- spectra are enabled for the EBSD + EDS map and **cleared** for the EBSD-only
  map, which first switches them on to mimic a preceding EBSD + EDS step;
- the camera ends retracted;
- **every detector insertion and retraction happened with the chamber CCD live**
  in the lower-right quadrant, whether it went through LaserControl or the
  IPAPI. A move made with the CCD off fails the test and names the move.

Camera motion over the IPAPI cannot reach the microscope to turn the CCD on, so
the map sequence in `edax/mapping.py` refuses to move the camera without a
motion guard. `edax/workflow.py` supplies
`insertable_devices.ccd_live_view` as that guard.

### Probing EDS map completion

`python tests/edax/probe_eds_map.py --folder <map folder> --yes` starts one
small EDS map with the workflow's headless setup and prints, about once a
second, APEX's EDS and EBSD map status and every event, then the files that
appeared. Use it when an EDS map "finishes" too quickly: it shows whether the
map ran at all and which signal marks its end. It never moves a detector, so
insert the EDS detector from APEX, with the chamber CCD on, first. Without
`--yes` it only prints what it would do.

## Markers

- `detached` — unit tests, always runnable: the wrapper modules and the
  adapter (`test_edax_adapter.py`), against fakes.
- `simulated` — needs AutoScript, not EDAX or the TriBeam: pyTriBeam's
  collision check and CCD around the adapter's moves
  (`test_edax_external_devices.py`).
- `edax_hardware` — needs a reachable EDAX IPAPI service, but not the TriBeam:
  the read-only sweep and the adapter checks
  (`test_edax_ipapi_hardware.py`, `test_edax_adapter_hardware.py`).
- `hardware` + `edax_hardware` — needs the TriBeam *and* EDAX together
  (AutoScript and the IPAPI): the collection tests.

See `tests/conftest.py` for how each marker is enabled.
