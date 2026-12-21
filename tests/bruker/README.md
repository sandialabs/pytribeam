# Bruker ESPRIT test suite

Tests for `pytribeam.external_oem.bruker` and the Bruker adapter. Every file
sits directly in `tests/bruker/`, named `test_bruker_*.py`; its markers say
what it needs.

| Files | Markers | Needs |
|---|---|---|
| `test_bruker_<module>.py`, `test_bruker_adapter.py` | `detached` | nothing: fake ESPRIT DLLs and controllers |
| `test_bruker_external_devices.py` | `simulated` | AutoScript: pyTriBeam's collision check and CCD around the adapter's moves |
| `test_bruker_*_integration.py` | `bruker_hardware` | live ESPRIT, normally its simulator; skipped with `PYTRIBEAM_BRUKER_TEST_ENV=hardware` |
| `test_bruker_adapter_hardware.py` | `bruker_hardware` | live ESPRIT; read-only, no AutoScript |
| `test_bruker_detector_motion_hardware.py`, `test_bruker_eds_workflow_hardware.py`, `test_bruker_motion_hardware.py` | `bruker_hardware`, `hardware` | the instrument and the microscope PC: they move the EDS detector |

```
pytest tests/bruker -m detached                                   # anywhere
pytest tests/bruker -m bruker_hardware -k integration -rs         # ESPRIT simulator
pytest tests/bruker -m bruker_hardware -k "not integration" -rs   # instrument
```

Environment variables, opt-ins and the order to run the hardware tests are in
`src/pytribeam/external_oem/bruker/TESTING_GUIDE.md`.
