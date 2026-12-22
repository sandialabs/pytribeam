"""
Oxford hardware config: the oxford_simulator_check experiment, at the
microscope's current stage position and imaging conditions.

Run it on the microscope PC (needs AutoScript). It connects to the
microscope, reads, and writes one YAML; it moves nothing:

- the stage position, in RAW coordinates (`factory.active_stage_position_settings`);
- the active beam, detector and scan (`factory.active_image_settings`), so
  select the electron beam quad with the conditions you want for the maps.

Every step (image, Oxford EBSD, Oxford EDS) gets that one position and those
imaging conditions. The slices then advance from that position by
`--slice-thickness-um`, with the `--pre-tilt-deg` and `--rotation-side` you give.
These two have no default: they decide the direction of every stage move.

Then run the experiment and check it with the simulator-check script:

    python scripts/oxford_hardware_config.py --exp-dir C:/pytribeam_runs/oxford_hw_1 --pre-tilt-deg 36 --rotation-side fsl_mill --concurrent-eds
    pytribeam_exp C:/pytribeam_runs/oxford_hw_1/oxford_hw_1.yml
    python scripts/oxford_simulator_check.py check --config C:/pytribeam_runs/oxford_hw_1/oxford_hw_1.yml

AZtec arguments (host, profiles, project) are the same as for
`oxford_simulator_check.py config`, read from `.env` by default.
"""

from __future__ import annotations

# Default python modules
import argparse
import sys
from pathlib import Path
from typing import List, Optional

# Local scripts
import oxford_simulator_check as simulator_check

import pytribeam.factory as factory
import pytribeam.types as tbt
import pytribeam.utilities as ut

ROTATION_SIDES = [side.value for side in tbt.RotationSide]


def microscope_read(*, host: str, port: Optional[int]):
    """(stage position, image settings) of the live microscope. Reads only."""
    microscope = tbt.Microscope()
    ut.connect_microscope(
        microscope=microscope, connection_host=host, connection_port=port
    )
    try:
        position = factory.active_stage_position_settings(microscope)
        image_settings = factory.active_image_settings(microscope)
    finally:
        ut.disconnect_microscope(microscope=microscope)
    return position, image_settings


def summary_print(*, position, imaging: dict) -> None:
    beam = imaging["beam"]
    print(
        "Stage (RAW): "
        f"x {position.x_mm:.4f} mm, y {position.y_mm:.4f} mm, "
        f"z {position.z_mm:.4f} mm, r {position.r_deg:.3f} deg, "
        f"t {position.t_deg:.3f} deg"
    )
    print(
        f"Beam: {beam['type']}, {beam['voltage_kv']:.2f} kV, "
        f"{beam['current_na']:.3f} nA, HFW {beam['hfw_mm']:.4f} mm, "
        f"WD {beam['working_dist_mm']:.4f} mm"
    )
    print(
        f"Detector: {imaging['detector']['type']} {imaging['detector']['mode']}; "
        f"scan {imaging['scan']['resolution']}, "
        f"{imaging['scan']['dwell_time_us']:.3f} us"
    )


def parser_build() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    simulator_check.config_arguments_add(parser=parser)
    parser.add_argument(
        "--pre-tilt-deg",
        type=float,
        required=True,
        help="the sample's pre-tilt (see the guide's reference frame page)",
    )
    parser.add_argument("--rotation-side", choices=ROTATION_SIDES, required=True)
    parser.add_argument("--slice-thickness-um", type=float, default=2.0)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    simulator_check.env_file_load(path=Path(__file__).resolve().parent.parent / ".env")
    args = parser_build().parse_args(argv)
    position, image_settings = microscope_read(
        host=args.microscope_host, port=args.microscope_port
    )
    imaging = simulator_check.imaging_block(image_settings=image_settings)
    if imaging["beam"]["type"] != tbt.BeamType.ELECTRON.value:
        print(
            f"The active beam is {imaging['beam']['type']}; select the electron "
            "beam quad with the map conditions, then run again."
        )
        return 2
    summary_print(position=position, imaging=imaging)
    return simulator_check.config_write(
        args=args,
        slice_thickness_um=args.slice_thickness_um,
        pre_tilt_deg=args.pre_tilt_deg,
        stage=simulator_check.stage_block(
            position=position, rotation_side=args.rotation_side
        ),
        imaging=imaging,
    )


if __name__ == "__main__":
    sys.exit(main())
