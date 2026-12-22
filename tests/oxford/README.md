# Oxford AZtec test suite

Tests for `pytribeam.external_oem.oxford` and the Oxford adapter. Every file
sits directly in `tests/oxford/`, named `test_oxford_*.py`; its markers say
what it needs.

| Files | Markers | Needs |
|---|---|---|
| `test_oxford_session.py`, `_detectors.py`, `_acquisition.py`, `_data.py`, `_h5oina.py`, `_events.py` | `detached` | nothing: the wrapper's modules against the in-process AZtec simulator (`oxford/simulator.py`) |
| `test_oxford_adapter.py` | `detached` | nothing: the adapter, end to end against the simulator |
| `test_oxford_external_devices.py` | `simulated` | AutoScript: pyTriBeam's collision check and CCD around the adapter's moves |
| `test_oxford_adapter_hardware.py` | `oxford_hardware` | live AZtec, real or in AZtec's simulation mode; read-only, no AutoScript |
| `test_oxford_motion_hardware.py` | `oxford_hardware`, `hardware` | the microscope PC: inserts and retracts both detectors under the CCD |

The in-process simulator was written with the wrapper, so the `detached` tests
show the wrapper and the simulator agree. Only the `oxford_hardware` tests and
`scripts/oxford_simulator_check.py` exercise real AZtec.

## Run anywhere

```
pytest tests/oxford -m detached
```

## Live AZtec

Copy `.env.example` to `.env` at the repository root and set:

```ini
PYTRIBEAM_TEST_OEM=oxford
PYTRIBEAM_OXFORD_HOST=127.0.0.1
PYTRIBEAM_OXFORD_EBSD_PROFILE=<AZtec profile name>
PYTRIBEAM_OXFORD_EDS_PROFILE=<AZtec profile name>
# optional: PYTRIBEAM_OXFORD_PORT (22201), AZTEC_PLUGIN_DIR,
# PYTRIBEAM_OXFORD_PROJECT_FOLDER (C:/pytribeam_projects, on the AZtec PC),
# PYTRIBEAM_OXFORD_PROJECT_NAME (pytribeam_hardware_test)
```

Then:

```
pytest tests/oxford -m oxford_hardware -v
```

The read-only tests run from any PC that can reach the AZtec plugin service.
The motion tests also need the microscope PC (a hostname in
`Constants.microscope_machines`) and `PYTRIBEAM_ALLOW_DETECTOR_MOTION=1`.
Before them: sample at the EBSD position, nothing else inserted, and someone
watching the chamber CCD.

## A full experiment

`scripts/oxford_simulator_check.py` writes a 2-slice image + EBSD + EDS
experiment, which `pytribeam_exp` runs, and then checks the h5 log and the
exports. See its docstring.

`scripts/oxford_hardware_check.py` runs the Oxford part of that experiment
without AutoScript, for a microscope with no AutoScript server. It calls the
same dispatcher and adapter functions as `pytribeam_exp`: preflight, then per
slice insert, map and retract for an EBSD step and an EDS step. It moves no
stage, runs no collision check, shows no CCD view and writes no h5 log; the
map results go to `<exp dir>/oxford_results.json` and are checked as `check`
does. Detector motion needs `--allow-motion`. See its docstring.
