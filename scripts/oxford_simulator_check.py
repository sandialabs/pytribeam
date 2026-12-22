"""
Oxford integration check: a real pyTriBeam run against AZtec and a microscope.

Two subcommands, run in order around `pytribeam_exp`:

1. `config` writes a 2-slice experiment YAML: an image step, an Oxford EBSD
   step (concurrent EDS optional), and an Oxford EDS step. The AZtec settings
   come from the same variables as the Oxford hardware tests
   (`PYTRIBEAM_OXFORD_*` in `.env`), or from the command line.
2. `pytribeam_exp <config>` runs the experiment. This script does not run it.
3. `check` reads the run's h5 log and reports each item as PASS, FAIL or WARN:
   one `External Map` row per Oxford step and slice, a measured duration, the
   expected `.h5oina` (and `.ebsp`) names, and no AZtec messages. When the
   AZtec data folder is visible from this PC it also checks that the files
   exist and lists the datasets in the first EBSD and EDS export, which shows
   of each technique in each step, which shows whether patterns and spectra
   are in the exports.

Imports no AutoScript and no pyTriBeam module that needs it, so `check` runs on
any PC with h5py and PyYAML.

Example (Windows, AZtec on this PC):

    python scripts/oxford_simulator_check.py config --exp-dir C:/pytribeam_runs/oxford_sim
    pytribeam_exp C:/pytribeam_runs/oxford_sim/oxford_sim.yml
    python scripts/oxford_simulator_check.py check --config C:/pytribeam_runs/oxford_sim/oxford_sim.yml
"""

from __future__ import annotations

# Default python modules
import argparse
import copy
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional

# 3rd party modules
import h5py
import yaml

#: Dataset that pyTriBeam writes once per external map (Constants.external_map_dataset_name).
EXTERNAL_MAP = "External Map"

#: Step names in the generated config; also the AZtec map name prefixes.
IMAGE_STEP = "sim_image"
EBSD_STEP = "sim_ebsd"
EDS_STEP = "sim_eds"


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def env_file_load(*, path: Path) -> None:
    """Read KEY=value lines from `.env`, as tests/conftest.py does; shell wins."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        if name and name not in os.environ:
            os.environ[name] = value.strip().strip('"').strip("'")


# ----------------------------------------------------------------------
# config
# ----------------------------------------------------------------------


def _stage() -> dict:
    """The stage block of every step. Values are the simulated-tier test
    defaults (tests/conftest.py `_base_stage`); arbitrary, not measured."""
    return {
        "rotation_side": "fsl_mill",
        "initial_position": {
            "x_mm": 1.0,
            "y_mm": 2.0,
            "z_mm": 5.0,
            "r_deg": -50.0,
            "t_deg": 0.0,
        },
    }


def _imaging(*, dynamic_focus: bool) -> dict:
    """Beam, detector and scan blocks. Values are the simulated-tier test
    defaults (tests/conftest.py `_image_step`)."""
    return {
        "beam": {
            "type": "electron",
            "voltage_kv": 5.0,
            "voltage_tol_kv": 0.5,
            "current_na": 6.4,
            "current_tol_na": 0.3,
            "hfw_mm": 0.9,
            "working_dist_mm": 4.093,
            "dynamic_focus": dynamic_focus,
            "tilt_correction": dynamic_focus,
        },
        "detector": {
            "type": "ETD",
            "mode": "SecondaryElectrons",
            "brightness": 0.2,
            "contrast": 0.3,
            "auto_cb": {"left": None, "top": None, "width": None, "height": None},
        },
        "scan": {"rotation_deg": 0.0, "dwell_time_us": 1.0, "resolution": "768x512"},
        "bit_depth": 8,
    }


def _step_general(*, number: int, step_type: str, stage: dict) -> dict:
    return {
        "step_number": number,
        "step_type": step_type,
        "frequency": 1,
        "stage": stage,
    }


def stage_block(*, position, rotation_side: str = "fsl_mill") -> dict:
    """The stage block for a step at `position`, a `StagePositionUser`-like
    record (RAW coordinates, mm and degrees)."""
    return {
        "rotation_side": rotation_side,
        "initial_position": {
            "x_mm": float(position.x_mm),
            "y_mm": float(position.y_mm),
            "z_mm": float(position.z_mm),
            "r_deg": float(position.r_deg),
            "t_deg": float(position.t_deg),
        },
    }


def _optional_bool(value) -> Optional[bool]:
    return None if value is None else bool(value)


def imaging_block(*, image_settings) -> dict:
    """Beam, detector and scan blocks from an `ImageSettings`-like record, as
    `factory.active_image_settings` reads them from the microscope. Enum values
    become plain `str`, because AutoScript's can be `str` subclasses that
    `yaml.safe_dump` refuses."""
    beam = image_settings.beam
    settings = beam.settings
    detector = image_settings.detector
    scan = image_settings.scan
    return {
        "beam": {
            "type": str(beam.type.value),
            "voltage_kv": float(settings.voltage_kv),
            "voltage_tol_kv": float(settings.voltage_tol_kv),
            "current_na": float(settings.current_na),
            "current_tol_na": float(settings.current_tol_na),
            "hfw_mm": float(settings.hfw_mm),
            "working_dist_mm": float(settings.working_dist_mm),
            "dynamic_focus": _optional_bool(settings.dynamic_focus),
            "tilt_correction": _optional_bool(settings.tilt_correction),
        },
        "detector": {
            "type": str(detector.type.value),
            "mode": str(detector.mode.value),
            "brightness": float(detector.brightness),
            "contrast": float(detector.contrast),
            "auto_cb": {"left": None, "top": None, "width": None, "height": None},
        },
        "scan": {
            "rotation_deg": float(scan.rotation_deg),
            "dwell_time_us": float(scan.dwell_time_us),
            "resolution": f"{scan.resolution.width}x{scan.resolution.height}",
        },
        "bit_depth": int(image_settings.bit_depth),
    }


def config_build(
    *,
    exp_dir: str,
    host: str,
    port: Optional[int],
    project_folder: str,
    project_name: str,
    dll_dir: Optional[str],
    ebsd_profile: str,
    eds_profile: str,
    concurrent_eds: bool,
    slices: int,
    microscope_host: str,
    microscope_port: Optional[int],
    slice_thickness_um: float = 2.0,
    pre_tilt_deg: float = 36.0,
    stage: Optional[dict] = None,
    imaging: Optional[dict] = None,
) -> dict:
    """Return the experiment config as a dictionary (config_file_version 1.2).

    `stage` and `imaging` default to the simulated-tier test values, with
    dynamic focus off for the image step and on for the map steps. When given
    (read from a live microscope), every step uses them unchanged.
    """

    # Each step gets its own copy, so the YAML has no anchors (&id001).
    def step_stage() -> dict:
        return copy.deepcopy(stage) if stage else _stage()

    def step_imaging(*, dynamic_focus: bool) -> dict:
        return (
            copy.deepcopy(imaging) if imaging else _imaging(dynamic_focus=dynamic_focus)
        )

    steps = {
        IMAGE_STEP: {
            "step_general": _step_general(
                number=1, step_type="image", stage=step_stage()
            ),
            **step_imaging(dynamic_focus=False),
        },
        EBSD_STEP: {
            "step_general": _step_general(
                number=2, step_type="ebsd", stage=step_stage()
            ),
            "concurrent_EDS": concurrent_eds,
            "oxford_settings": {"profile": ebsd_profile},
            **step_imaging(dynamic_focus=True),
        },
        EDS_STEP: {
            "step_general": _step_general(
                number=3, step_type="eds", stage=step_stage()
            ),
            "oxford_settings": {"profile": eds_profile},
            **step_imaging(dynamic_focus=True),
        },
    }
    return {
        "config_file_version": 1.2,
        "general": {
            "slice_thickness_um": slice_thickness_um,
            "max_slice_num": slices,
            "pre_tilt_deg": pre_tilt_deg,
            "sectioning_axis": "Z",
            "stage_translational_tol_um": 0.5,
            "stage_angular_tol_deg": 0.02,
            "connection_host": microscope_host,
            "connection_port": microscope_port,
            "EBSD_OEM": "Oxford",
            "EDS_OEM": "Oxford",
            "Oxford_settings": {
                "connection": {"host": host, "port": port},
                "project_folder": project_folder,
                "project_name": project_name,
                "dll_dir": dll_dir,
            },
            "exp_dir": exp_dir,
            "h5_log_name": "log",
            "step_count": len(steps),
        },
        "steps": steps,
    }


def config_command(args) -> int:
    return config_write(args=args)


def config_write(
    *,
    args,
    slice_thickness_um: float = 2.0,
    pre_tilt_deg: float = 36.0,
    stage: Optional[dict] = None,
    imaging: Optional[dict] = None,
) -> int:
    """Check the AZtec arguments, then write `<exp dir>/<exp dir name>.yml`."""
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
    exp_dir = Path(args.exp_dir)
    config_path = exp_dir / f"{exp_dir.name}.yml"
    if config_path.exists() and not args.overwrite:
        print(f"{config_path} exists; pass --overwrite to replace it.")
        return 2
    config = config_build(
        exp_dir=exp_dir.as_posix(),
        host=args.host,
        port=args.port,
        project_folder=args.project_folder,
        project_name=args.project_name,
        dll_dir=args.dll_dir or None,
        ebsd_profile=args.ebsd_profile,
        eds_profile=args.eds_profile,
        concurrent_eds=args.concurrent_eds,
        slices=args.slices,
        microscope_host=args.microscope_host,
        microscope_port=args.microscope_port,
        slice_thickness_um=slice_thickness_um,
        pre_tilt_deg=pre_tilt_deg,
        stage=stage,
        imaging=imaging,
    )
    exp_dir.mkdir(parents=True, exist_ok=True)
    with open(config_path, "w", encoding="utf-8") as file:
        yaml.safe_dump(config, file, sort_keys=False)
    print(f"Wrote {config_path}")
    print(
        f"AZtec project: {args.project_folder}/{args.project_name} "
        "(use a new --project-name for a fresh project)"
    )
    print(f"Next: pytribeam_exp {config_path}")
    return 0


# ----------------------------------------------------------------------
# check
# ----------------------------------------------------------------------


class Report:
    """PASS / FAIL / WARN lines, and the exit code they imply."""

    def __init__(self):
        self.failures = 0
        self.warnings = 0

    def check(self, ok: bool, message: str) -> bool:
        print(("PASS  " if ok else "FAIL  ") + message)
        self.failures += 0 if ok else 1
        return ok

    def warn(self, message: str) -> None:
        print("WARN  " + message)
        self.warnings += 1

    def note(self, message: str) -> None:
        print("      " + message)


def _text(value) -> str:
    return value.decode() if isinstance(value, bytes) else str(value)


def map_rows_read(*, log_path: Path, step_group: str) -> List[Dict]:
    """Return the External Map rows of one step group as dictionaries."""
    with h5py.File(log_path, "r") as file:
        location = f"{step_group}/{EXTERNAL_MAP}"
        if location not in file:
            return []
        rows = file[location][()]
    return [
        {
            "slice": int(row["Slice"]),
            "name": _text(row["Name"]),
            "duration_s": float(row["Duration"]),
            "predicted_duration_s": float(row["Predicted Duration"]),
            "files": [p for p in _text(row["Files"]).split("\n") if p],
            "messages": [m for m in _text(row["Messages"]).split("\n") if m],
            "metrics": json.loads(_text(row["Metrics"]) or "{}"),
        }
        for row in rows
    ]


def _local(path: str) -> str:
    return path.replace("\\", "/")


def h5oina_datasets_list(*, path: str, report: Report) -> None:
    """Print each dataset under a `Data` group, with its shape and dtype."""
    with h5py.File(path, "r") as file:
        found = []

        def visit(name, obj):
            if isinstance(obj, h5py.Dataset) and "/Data/" in "/" + name + "/":
                found.append((name, obj.shape, str(obj.dtype)))

        file.visititems(visit)
    report.note(f"datasets in {Path(_local(path)).name}:")
    for name, shape, dtype in found:
        report.note(f"  /{name}  {shape}  {dtype}")


def step_check(
    *,
    report: Report,
    log_path: Path,
    step_group: str,
    step_name: str,
    technique: str,
    slices: int,
    concurrent_eds: bool,
    listed: Dict[str, bool],
) -> None:
    rows = map_rows_read(log_path=log_path, step_group=step_group)
    report.check(
        [row["slice"] for row in rows] == list(range(1, slices + 1)),
        f"{step_group}: one External Map row per slice 1..{slices} "
        f"(found slices {[row['slice'] for row in rows]})",
    )
    for row in rows:
        where = f"{step_group} slice {row['slice']}"
        expected_name = f"{step_name}_slice_{row['slice']:04d}"
        report.check(row["name"] == expected_name, f"{where}: map name {row['name']!r}")
        report.check(
            math.isfinite(row["duration_s"]) and row["duration_s"] > 0,
            f"{where}: duration {row['duration_s']:.1f} s",
        )
        scans = [p for p in row["files"] if p.lower().endswith(".h5oina")]
        patterns = [p for p in row["files"] if p.lower().endswith(".ebsp")]
        expected_scans = 2 if (technique == "ebsd" and concurrent_eds) else 1
        report.check(
            len(scans) == expected_scans,
            f"{where}: {len(scans)} .h5oina export(s), expected {expected_scans}",
        )
        stem = re.compile(re.escape(expected_name) + r"_[0-9a-f]{8}\.h5oina$")
        report.check(
            all(stem.search(Path(_local(p)).name) for p in scans),
            f"{where}: export names are {expected_name}_<map id 8>.h5oina",
        )
        if technique == "ebsd":
            report.check(len(patterns) == 1, f"{where}: one .ebsp path listed")
            if patterns and scans:
                ebsp_id = Path(_local(patterns[0])).stem[:8]
                report.check(
                    any(Path(_local(p)).stem.endswith(ebsp_id) for p in scans),
                    f"{where}: an .h5oina name ends with the .ebsp id {ebsp_id}",
                )
        for message in row["messages"]:
            report.warn(f"{where}: AZtec message: {message}")
        if row["metrics"]:
            report.note(f"{where}: metrics {row['metrics']}")
        for path in row["files"]:
            local = _local(path)
            if not os.path.isdir(os.path.dirname(local)):
                if not listed.get("not_visible"):
                    report.warn(
                        f"AZtec data folder {os.path.dirname(local)} is not visible "
                        "from this PC; file checks skipped. Run `check` on the "
                        "AZtec PC to check the files."
                    )
                    listed["not_visible"] = True
                continue
            exists = os.path.isfile(local)
            size = os.path.getsize(local) if exists else 0
            report.check(
                exists and size > 0, f"{where}: {Path(local).name} ({size} bytes)"
            )
            if exists and local.lower().endswith(".h5oina"):
                technique_found = _export_technique(local)
                key = f"{step_group}:{technique_found}"
                if technique_found and not listed.get(key):
                    h5oina_datasets_list(path=local, report=report)
                    listed[key] = True


def _export_technique(path: str) -> Optional[str]:
    """'EBSD' or 'EDS' from an export's slice-1 groups, or None."""
    try:
        with h5py.File(path, "r") as file:
            groups = set(file["1"].keys()) if "1" in file else set()
    except OSError:
        return None
    if "EBSD" in groups:
        return "EBSD"
    if "EDS" in groups:
        return "EDS"
    return None


def check_command(args) -> int:
    with open(args.config, "r", encoding="utf-8") as file:
        config = yaml.safe_load(file)
    general = config["general"]
    log_name = general["h5_log_name"]
    if not log_name.endswith(".h5"):
        log_name += ".h5"  # pyTriBeam adds the suffix the same way
    log_path = Path(general["exp_dir"]) / log_name
    report = Report()
    if not report.check(log_path.is_file(), f"log file {log_path}"):
        return 1
    slices = int(general["max_slice_num"])
    listed: Dict[str, bool] = {}
    with h5py.File(log_path, "r") as file:
        groups = list(file.keys())
    for step_name, step in config["steps"].items():
        step_type = step["step_general"]["step_type"].lower()
        if step_type not in ("ebsd", "eds"):
            continue
        number = int(step["step_general"]["step_number"])
        step_group = f"{number:02d}_{step_name}"
        if not report.check(step_group in groups, f"log group {step_group}"):
            continue
        step_check(
            report=report,
            log_path=log_path,
            step_group=step_group,
            step_name=step_name,
            technique=step_type,
            slices=slices,
            concurrent_eds=bool(step.get("concurrent_EDS")),
            listed=listed,
        )
    print(
        f"\n{report.failures} failed, {report.warnings} warnings. "
        "Paste this output back."
    )
    return 1 if report.failures else 0


# ----------------------------------------------------------------------
# command line
# ----------------------------------------------------------------------


def config_arguments_add(*, parser: argparse.ArgumentParser) -> None:
    """The AZtec, experiment-folder and connection arguments of `config`."""
    config = parser
    config.add_argument("--exp-dir", required=True, help="new experiment folder")
    config.add_argument("--host", default=_env("PYTRIBEAM_OXFORD_HOST"))
    config.add_argument(
        "--port", type=int, default=int(_env("PYTRIBEAM_OXFORD_PORT", "22201"))
    )
    config.add_argument(
        "--project-folder",
        default=_env("PYTRIBEAM_OXFORD_PROJECT_FOLDER", "C:/pytribeam_projects"),
        help="on the AZtec PC",
    )
    config.add_argument(
        "--project-name",
        default=_env("PYTRIBEAM_OXFORD_PROJECT_NAME", "pytribeam_sim_run"),
    )
    config.add_argument("--dll-dir", default=_env("AZTEC_PLUGIN_DIR"))
    config.add_argument("--ebsd-profile", default=_env("PYTRIBEAM_OXFORD_EBSD_PROFILE"))
    config.add_argument("--eds-profile", default=_env("PYTRIBEAM_OXFORD_EDS_PROFILE"))
    config.add_argument(
        "--concurrent-eds",
        action="store_true",
        help="EBSD step also collects EDS (enable Include EDS in the profile)",
    )
    config.add_argument("--slices", type=int, default=2)
    config.add_argument("--microscope-host", default="localhost")
    config.add_argument("--microscope-port", type=int, default=None)
    config.add_argument("--overwrite", action="store_true")


def parser_build() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)

    config = commands.add_parser("config", help="write the experiment YAML")
    config_arguments_add(parser=config)
    config.set_defaults(run=config_command)

    check = commands.add_parser("check", help="check the run's log and exports")
    check.add_argument("--config", required=True, type=Path)
    check.set_defaults(run=check_command)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    env_file_load(path=Path(__file__).resolve().parent.parent / ".env")
    args = parser_build().parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
