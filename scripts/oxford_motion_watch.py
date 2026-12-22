"""
Watch the AZtec insertion state of the EBSD camera and EDS detector. Read only.

Connects to AZtec and prints a line each time a detector's reported state
changes: position, activity, position state and the can-drive flags. It sends
no motion command. Move the detectors from the AZtec GUI while it runs, to
record the state sequence AZtec reports for a real insert and retract.

    python scripts/oxford_motion_watch.py
    python scripts/oxford_motion_watch.py --seconds 300 --out C:/pytribeam_runs/watch_1.txt

Stop with Ctrl+C. AZtec allows one plugin session at a time, so no other
pyTriBeam script may be connected while this runs.
"""

from __future__ import annotations

# Default python modules
import argparse
import sys
import time
from pathlib import Path
from typing import List, Optional, TextIO

# Local scripts
import oxford_simulator_check as simulator_check

from pytribeam.external_oem.oxford.session import AztecSession


def state_text(*, state) -> str:
    """One detector's insertion state, every field AZtec reports."""
    fields = [
        f"pos {state.position_mm:8.3f} mm",
        f"activity {state.activity.name}",
        f"state {state.state.name}",
        f"in {int(state.can_drive_in)}",
        f"out {int(state.can_drive_out)}",
        f"stop {int(state.can_stop)}",
    ]
    for name in ("is_touching", "can_move_to"):
        if hasattr(state, name):
            fields.append(f"{name} {int(getattr(state, name))}")
    return ", ".join(fields)


def watch(
    *, session: AztecSession, seconds: float, poll_s: float, out: Optional[TextIO]
) -> None:
    detectors = (("EBSD", session.ebsd), ("EDS", session.eds))
    last = {}
    start = time.monotonic()
    while time.monotonic() - start < seconds:
        for name, detector in detectors:
            try:
                text = state_text(state=detector.insertion_state())
            except Exception as error:  # report and keep watching
                text = f"read failed: {type(error).__name__}: {error}"
            if last.get(name) != text:
                last[name] = text
                line = f"{time.monotonic() - start:8.2f} s  {name:4s}  {text}"
                print(line, flush=True)
                if out is not None:
                    out.write(line + "\n")
                    out.flush()
        time.sleep(poll_s)


def main(argv: Optional[List[str]] = None) -> int:
    simulator_check.env_file_load(path=Path(__file__).resolve().parent.parent / ".env")
    env = simulator_check._env
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--host", default=env("PYTRIBEAM_OXFORD_HOST"))
    parser.add_argument(
        "--port", type=int, default=int(env("PYTRIBEAM_OXFORD_PORT", "22201"))
    )
    parser.add_argument("--dll-dir", default=env("AZTEC_PLUGIN_DIR") or None)
    parser.add_argument("--seconds", type=float, default=600.0)
    parser.add_argument("--poll-s", type=float, default=0.25)
    parser.add_argument("--out", type=Path, default=None, help="also write lines here")
    args = parser.parse_args(argv)
    if not args.host:
        print("Missing: --host / PYTRIBEAM_OXFORD_HOST")
        return 2
    out = open(args.out, "w", encoding="utf-8") if args.out else None
    try:
        with AztecSession(args.host, args.port, dll_dir=args.dll_dir) as session:
            print(
                f"Connected to AZtec {session.server_version}. Watching; Ctrl+C stops."
            )
            watch(session=session, seconds=args.seconds, poll_s=args.poll_s, out=out)
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        if out is not None:
            out.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
