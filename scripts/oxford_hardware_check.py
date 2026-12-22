"""
Oxford hardware check without AutoScript: drive AZtec through pyTriBeam's
Oxford code path, with no TriBeam connection.

Use it when the microscope has no AutoScript server. It runs the same calls
`pytribeam_exp` makes for an Oxford EBSD step and an Oxford EDS step
(`pytribeam.external_oem.dispatch`, then `adapters.oxford`), and checks the
results the way `oxford_simulator_check.py check` does:

1. preflight: connection test, detector states, AZtec idle, EDS cold, the
   experiment's AZtec project created or reopened, every profile loaded;
2. per slice: insert, map, retract, for the EBSD step (concurrent EDS
   optional), then the EDS step.

What it does NOT do, because those need AutoScript:

- no stage moves: every slice maps the same area, wherever the stage is;
- no collision check before an insert (`pytribeam.external_devices`), and no
  chamber CCD view. Watch the chamber in xT or on the CCD yourself;
- no SEM image step, no specimen current, no beam settings: set the beam,
  the working distance and the field of view in xT before you start;
- no pyTriBeam h5 log: results go to `<exp dir>/oxford_results.json`.

Detector motion needs `--allow-motion`; without it the script stops after
preflight. Every detector is retracted at the end, also after an error.

    python scripts/oxford_hardware_check.py --exp-dir C:/pytribeam_runs/oxford_hw_1
    python scripts/oxford_hardware_check.py --exp-dir C:/pytribeam_runs/oxford_hw_1 --allow-motion --concurrent-eds

AZtec settings come from the `PYTRIBEAM_OXFORD_*` variables in `.env`, as for
the Oxford hardware tests, or from the command line.
"""

from __future__ import annotations

# Default python modules
import argparse
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional

# Local scripts
import oxford_simulator_check as simulator_check

from pytribeam.external_oem import dispatch
from pytribeam.external_oem.core import types as oem_types

EBSD_STEP = simulator_check.EBSD_STEP
EDS_STEP = simulator_check.EDS_STEP
RESULTS_NAME = "oxford_results.json"
DEBUG_LOG_NAME = "oxford_debug.log"

#: Motion through the dispatcher takes the microscope object only to pass it
#: on; no adapter uses it, and there is no AutoScript here.
NO_MICROSCOPE = None


# ----------------------------------------------------------------------
# Settings records
# ----------------------------------------------------------------------
# AutoScript-free stand-ins with the attributes the dispatcher and the Oxford
# adapter read from `pytribeam.types` records. `pytribeam.types` imports
# AutoScript, so it cannot be used here.


class Connection(NamedTuple):
    host: str
    port: Optional[int] = None


class GeneralSettings(NamedTuple):
    """The `pytribeam.types.GeneralSettings` fields the Oxford path reads."""

    EBSD_OEM: oem_types.ExternalDeviceOEM
    EDS_OEM: oem_types.ExternalDeviceOEM
    Oxford_settings: oem_types.OxfordConfig
    EDAX_settings: Any = None
    Bruker_settings: Any = None


class EBSDSettings(NamedTuple):
    """The `pytribeam.types.EBSDSettings` fields the Oxford path reads."""

    enable_eds: bool
    oxford: oem_types.OxfordStepSettings


class EDSSettings(NamedTuple):
    """The `pytribeam.types.EDSSettings` fields the Oxford path reads."""

    oxford: oem_types.OxfordStepSettings
    enable_eds: bool = True


def settings_build(
    *,
    host: str,
    port: int,
    project_folder: str,
    project_name: str,
    dll_dir: Optional[str],
    ebsd_profile: str,
    eds_profile: str,
    concurrent_eds: bool,
):
    """(general, EBSD step, EDS step) settings for one Oxford EBSD + EDS run."""
    oxford = oem_types.OxfordConfig(
        connection=Connection(host=host, port=port),
        project_folder=project_folder,
        project_name=project_name,
        dll_dir=dll_dir or None,
    )
    general = GeneralSettings(
        EBSD_OEM=oem_types.ExternalDeviceOEM.OXFORD,
        EDS_OEM=oem_types.ExternalDeviceOEM.OXFORD,
        Oxford_settings=oxford,
    )
    ebsd = EBSDSettings(
        enable_eds=concurrent_eds,
        oxford=oem_types.OxfordStepSettings(profile=ebsd_profile, run_name=EBSD_STEP),
    )
    eds = EDSSettings(
        oxford=oem_types.OxfordStepSettings(profile=eds_profile, run_name=EDS_STEP)
    )
    return general, ebsd, eds


# ----------------------------------------------------------------------
# Run
# ----------------------------------------------------------------------


def debug_log_start(*, path: Path) -> None:
    """Write the wrapper's log to `path`, flushed per line, so a freeze or a
    crash still leaves every insertion state it read. The detector module logs
    each state at DEBUG while it waits for a move."""
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s.%(msecs)03d %(name)s %(levelname)s %(message)s",
            datefmt="%H:%M:%S",
        )
    )
    handler.setLevel(logging.DEBUG)
    wrapper = logging.getLogger("pytribeam.external_oem.oxford")
    wrapper.setLevel(logging.DEBUG)
    wrapper.addHandler(handler)
    print(f"Debug log: {path}")


def result_row(*, slice_number: int, result: oem_types.MapResult) -> Dict:
    """One map result, in the form `oxford_simulator_check.step_check` reads."""
    duration = result.duration_s
    predicted = result.predicted_duration_s
    return {
        "slice": slice_number,
        "name": result.name,
        "duration_s": float("nan") if duration is None else float(duration),
        "predicted_duration_s": float("nan") if predicted is None else predicted,
        "files": list(result.files),
        "messages": list(result.messages),
        "metrics": dict(result.metrics),
    }


def _timed(label: str, action: Callable[[], Any]) -> Any:
    print(f"{label} ...", flush=True)
    start = time.monotonic()
    value = action()
    print(f"{label}: done in {time.monotonic() - start:.1f} s", flush=True)
    return value


def retract_all(*, general) -> List[str]:
    """Retract both detectors, attempting each; return the failures."""
    failures = []
    for name, retract in (
        ("EBSD camera", dispatch.retract_ebsd_camera),
        ("EDS detector", dispatch.retract_eds_detector),
    ):
        try:
            retract(NO_MICROSCOPE, general)
        except Exception as error:  # report every failure, then go on
            failures.append(f"{name}: {type(error).__name__}: {error}")
    return failures


def slice_run(
    *, general, ebsd, eds, slice_number: int, record: Callable[[str, Dict], None]
) -> None:
    """The EBSD step then the EDS step of one slice, as `workflow` runs them:
    insert, map, retract. `record(step name, row)` saves each map's result as
    soon as the map returns, so a later failure keeps it."""
    _timed(
        "Insert EBSD camera",
        lambda: dispatch.insert_ebsd_camera(NO_MICROSCOPE, general),
    )
    if ebsd.enable_eds:
        _timed(
            "Insert EDS detector",
            lambda: dispatch.insert_eds_detector(NO_MICROSCOPE, general),
        )
    ebsd_result = _timed(
        f"EBSD map, slice {slice_number}",
        lambda: dispatch.map_ebsd(general, ebsd, slice_number),
    )
    record(EBSD_STEP, result_row(slice_number=slice_number, result=ebsd_result))
    _timed(
        "Retract EBSD camera",
        lambda: dispatch.retract_ebsd_camera(NO_MICROSCOPE, general),
    )
    if ebsd.enable_eds:
        _timed(
            "Retract EDS detector",
            lambda: dispatch.retract_eds_detector(NO_MICROSCOPE, general),
        )

    _timed(
        "Insert EDS detector",
        lambda: dispatch.insert_eds_detector(NO_MICROSCOPE, general),
    )
    eds_result = _timed(
        f"EDS map, slice {slice_number}",
        lambda: dispatch.map_eds(general, eds, slice_number),
    )
    record(EDS_STEP, result_row(slice_number=slice_number, result=eds_result))
    _timed(
        "Retract EDS detector",
        lambda: dispatch.retract_eds_detector(NO_MICROSCOPE, general),
    )


def results_write(*, path: Path, settings: Dict, rows: Dict[str, List[Dict]]) -> None:
    with open(path, "w", encoding="utf-8") as file:
        json.dump({"settings": settings, "maps": rows}, file, indent=2)


def report_print(
    *, rows: Dict[str, List[Dict]], slices: int, concurrent_eds: bool
) -> int:
    """PASS / FAIL / WARN lines for every map, as `oxford_simulator_check.py check`."""
    report = simulator_check.Report()
    listed: Dict[str, bool] = {}
    for step_name, technique in ((EBSD_STEP, "ebsd"), (EDS_STEP, "eds")):
        simulator_check.step_check(
            report=report,
            rows=rows[step_name],
            step_group=step_name,
            step_name=step_name,
            technique=technique,
            slices=slices,
            concurrent_eds=concurrent_eds,
            listed=listed,
        )
    print(
        f"\n{report.failures} failed, {report.warnings} warnings. "
        "Paste this output back."
    )
    return 1 if report.failures else 0


def run(args) -> int:
    general, ebsd, eds = settings_build(
        host=args.host,
        port=args.port,
        project_folder=args.project_folder,
        project_name=args.project_name,
        dll_dir=args.dll_dir,
        ebsd_profile=args.ebsd_profile,
        eds_profile=args.eds_profile,
        concurrent_eds=args.concurrent_eds,
    )
    exp_dir = Path(args.exp_dir)
    results_path = exp_dir / RESULTS_NAME
    if results_path.exists():
        print(f"{results_path} exists; choose a new --exp-dir.")
        return 2

    _timed("Preflight EBSD", lambda: dispatch.preflight_ebsd(general, [ebsd]))
    _timed("Preflight EDS", lambda: dispatch.preflight_eds(general, [eds]))
    print(
        "Detector states: EBSD "
        f"{dispatch.get_ebsd_camera_state(general).value}, EDS "
        f"{dispatch.get_eds_detector_state(general).value}"
    )
    if not args.allow_motion:
        print("Preflight passed. Pass --allow-motion to insert detectors and map.")
        return 0

    exp_dir.mkdir(parents=True, exist_ok=True)
    debug_log_start(path=exp_dir / DEBUG_LOG_NAME)
    rows: Dict[str, List[Dict]] = {EBSD_STEP: [], EDS_STEP: []}
    settings = vars(args)

    def record(step_name: str, row: Dict) -> None:
        rows[step_name].append(row)
        results_write(path=results_path, settings=settings, rows=rows)

    error = None
    try:
        for slice_number in range(1, args.slices + 1):
            slice_run(
                general=general,
                ebsd=ebsd,
                eds=eds,
                slice_number=slice_number,
                record=record,
            )
    except BaseException as caught:  # also Ctrl+C: retract before leaving
        error = caught
    finally:
        failures = retract_all(general=general)
        results_write(path=results_path, settings=settings, rows=rows)
        print(f"Wrote {results_path}")
        for failure in failures:
            print(f"FAIL  retract: {failure}")
    if error is not None:
        print(f"Stopped: {type(error).__name__}: {error}")
        raise error
    status = report_print(
        rows=rows, slices=args.slices, concurrent_eds=args.concurrent_eds
    )
    return 1 if failures else status


# ----------------------------------------------------------------------
# command line
# ----------------------------------------------------------------------


def parser_build() -> argparse.ArgumentParser:
    env = simulator_check._env
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--exp-dir", required=True, help="new folder for the results")
    parser.add_argument("--host", default=env("PYTRIBEAM_OXFORD_HOST"))
    parser.add_argument(
        "--port", type=int, default=int(env("PYTRIBEAM_OXFORD_PORT", "22201"))
    )
    parser.add_argument(
        "--project-folder",
        default=env("PYTRIBEAM_OXFORD_PROJECT_FOLDER", "C:/pytribeam_projects"),
        help="on the AZtec PC",
    )
    parser.add_argument(
        "--project-name",
        default=env("PYTRIBEAM_OXFORD_PROJECT_NAME", "pytribeam_hardware_check"),
    )
    parser.add_argument("--dll-dir", default=env("AZTEC_PLUGIN_DIR"))
    parser.add_argument("--ebsd-profile", default=env("PYTRIBEAM_OXFORD_EBSD_PROFILE"))
    parser.add_argument("--eds-profile", default=env("PYTRIBEAM_OXFORD_EDS_PROFILE"))
    parser.add_argument(
        "--concurrent-eds",
        action="store_true",
        help="EBSD step also collects EDS (enable Include EDS in the profile)",
    )
    parser.add_argument("--slices", type=int, default=2)
    parser.add_argument(
        "--allow-motion",
        action="store_true",
        help="insert and retract detectors and collect maps; without it, "
        "preflight only",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    simulator_check.env_file_load(path=Path(__file__).resolve().parent.parent / ".env")
    args = parser_build().parse_args(argv)
    missing = [
        flag
        for flag, value in (
            ("--host / PYTRIBEAM_OXFORD_HOST", args.host),
            ("--ebsd-profile / PYTRIBEAM_OXFORD_EBSD_PROFILE", args.ebsd_profile),
            ("--eds-profile / PYTRIBEAM_OXFORD_EDS_PROFILE", args.eds_profile),
        )
        if not value
    ]
    if missing:
        print("Missing: " + ", ".join(missing))
        return 2
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
