"""Write the CLI text files that the user guide includes.

`docs/userguide/src/installation/README.md` includes three files from
`docs/userguide/src/generated/cli/`. CI writes them (`.github/workflows/ci.yml`,
"Generate CLI Documentation"), and `.gitignore` excludes them, so a local
`mdbook build` or `mdbook serve` fails on the includes until this script runs.

Run it from the repository root, in the environment where pytribeam is
installed:

    python scripts/cli_docs_generate.py

It runs the same three commands as CI, through the current Python, so it works
without the console scripts on PATH. `pytribeam` and `pytribeam_info` need no
microscope. `pytribeam_exp --help` prints argparse help only.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = REPO_ROOT / "docs" / "userguide" / "src" / "generated" / "cli"

# (file name, console script name, function in pytribeam.command_line, arguments)
COMMANDS = (
    ("pytribeam.txt", "pytribeam", "pytribeam", []),
    ("pytribeam-info.txt", "pytribeam_info", "module_info", []),
    ("pytribeam-exp-help.txt", "pytribeam_exp", "run_experiment", ["--help"]),
)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for file_name, script, function, arguments in COMMANDS:
        # argparse names the program after sys.argv[0], so set the script name.
        code = (
            "import sys; import pytribeam.command_line as c; "
            f"sys.argv = [{script!r}] + {arguments!r}; c.{function}()"
        )
        result = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True
        )
        if result.returncode != 0:  # argparse exits 0 after --help
            print(f"{script} failed:\n{result.stderr}", file=sys.stderr)
            return result.returncode
        (OUT_DIR / file_name).write_text(result.stdout, encoding="utf-8")
        print(f"wrote {OUT_DIR / file_name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
