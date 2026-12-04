#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import random
import string
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
import anybadge
from colorama import Fore, init

import itertools
import sys
import threading
import time
import tomli


init()

_COLORS = {
    "green": Fore.GREEN,
    "red": Fore.RED,
    "blue": Fore.BLUE,
    "cyan": Fore.CYAN,
    "black": Fore.BLACK,
    "yellow": Fore.YELLOW,
    "magenta": Fore.MAGENTA,
    "white": Fore.WHITE,
}


def _color_text(text: str, color: str) -> str:
    """Color the text given using colorama for printing."""
    ansi_color = _COLORS.get(color.lower())
    if ansi_color is None:
        raise ValueError(f"Invalid color: '{color}'. Expected one of {list(_COLORS)}")
    return f"{ansi_color}{text}{Fore.RESET}"


class Spinner:
    def __init__(self, message: str):
        self.message = message
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._spin, daemon=True)
        self._final_status = _color_text("complete", "green")
        self.delay = 2.0
        self.type_delay = 0.13
        self.backspace_delay = 0.04
        self._current_status = "starting"
        self.words = [
            "Basting",
            "Beating",
            "Blending",
            "Browning",
            "Building",
            "Burying",
            "Carving",
            "Checking",
            "Chopping",
            "Closing",
            "Cooling",
            "Correcting",
            "Covering",
            "Crumpling",
            "Cutting",
            "Decorating",
            "Discarding",
            "Dividing",
            "Draping",
            "Dropping",
            "Drying",
            "Filming",
            "Folding",
            "Following",
            "Forming",
            "Forcing",
            "Glazing",
            "Inserting",
            "Laying",
            "Leaving",
            "Lifting",
            "Making",
            "Melting",
            "Mincing",
            "Mixing",
            "Moistening",
            "Mounding",
            "Opening",
            "Packing",
            "Painting",
            "Piercing",
            "Pouring",
            "Preparing",
            "Pressing",
            "Pricking",
            "Pulling",
            "Pureeing",
            "Pushing",
            "Quartering",
            "Raising",
            "Reducing",
            "Refreshing",
            "Reheating",
            "Replacing",
            "Returning",
            "Ringing",
            "Roasting",
            "Rolling",
            "Salting",
            "Sautéing",
            "Scattering",
            "Scooping",
            "Scraping",
            "Scrubbing",
            "Seasoning",
            "Separating",
            "Setting",
            "Settling",
            "Shaving",
            "Simmering",
            "Skimming",
            "Slicing",
            "Sliding",
            "Slipping",
            "Slitting",
            "Smearing",
            "Soaking",
            "Spooning",
            "Spreading",
            "Sprinkling",
            "Stirring",
            "Straining",
            "Strewing",
            "Stuffing",
            "Surrounding",
            "Tasting",
            "Thinning",
            "Tying",
            "Tilting",
            "Tipping",
            "Topping",
            "Tossing",
            "Trimming",
            "Turning",
            "Twisting",
            "Warming",
            "Wilting",
            "Winding",
            "Wrapping",
        ]

    def _spin_v1(self) -> None:
        for ch in itertools.cycle("|/-\\"):
            if self._stop_event.is_set():
                break
            sys.stdout.write(f"\r{self.message}... {ch}")
            sys.stdout.flush()
            time.sleep(0.1)

        sys.stdout.write(f"\r{self.message}... {self._final_status}      \n")
        sys.stdout.flush()

    def _random_status(self) -> str:
        return random.choice(self.words)

    def _overwrite_message(self, new_status: str, delay: float = 0.03) -> None:
        for i in range(len(new_status)):
            if self._stop_event.is_set():
                return
            s = new_status[: i + 1] + self._current_status[i + 1 :]

            # capitalize the current character to make it more visually interesting
            s = (
                _color_text(s[:i], "yellow")
                + _color_text(s[i].upper(), "green")
                + _color_text(s[i + 1 :], "blue")
            )

            sys.stdout.write(f"\r{self.message}... {s}")
            sys.stdout.flush()
            if self._stop_event.wait(delay):
                return

        extra_chars = len(self._current_status) - len(new_status)
        if extra_chars > 0:
            if not new_status:
                sys.stdout.write(
                    f"\r{self.message}... {_color_text(self._current_status, 'yellow')}"
                )
                sys.stdout.flush()

            for _ in range(extra_chars):
                sys.stdout.write("\b \b")
                sys.stdout.flush()
                if self._stop_event.wait(delay):
                    return

        self._current_status = new_status
        sys.stdout.write(
            f"\r{self.message}... {_color_text(self._current_status, 'yellow')}"
        )
        sys.stdout.flush()

    def _spin(self) -> None:
        prefix = f"\r{self.message}... "
        sys.stdout.write(prefix)
        sys.stdout.flush()

        while not self._stop_event.is_set():
            status = self._random_status()
            self._overwrite_message(status, delay=self.type_delay)

            if self._stop_event.is_set():
                break
            if self._stop_event.wait(self.delay):
                break

        self._overwrite_message(self._final_status, delay=self.backspace_delay)
        sys.stdout.write(f"\r{self.message}... {self._final_status}" + 20 * " " + "\n")
        sys.stdout.flush()

    def start(self) -> None:
        self._thread.start()

    def stop(self, status: str = "complete") -> None:
        self._final_status = status
        self._stop_event.set()
        if self._thread.is_alive():
            self._thread.join(timeout=1.5)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Command-line interface for running selected actions."
    )

    parser.add_argument("--all", action="store_true", help="Run all actions.")

    parser.add_argument(
        "-b", "--book", action="store_true", help="Run book-related action."
    )

    parser.add_argument(
        "-d", "--doc", action="store_true", help="Run book-related action."
    )

    parser.add_argument(
        "-a", "--api", action="store_true", help="Run API-related action."
    )

    parser.add_argument("-t", "--test", action="store_true", help="Run tests.")

    parser.add_argument("-l", "--lint", action="store_true", help="Run linting.")

    return parser.parse_args()


def run_to_log(
    cmd: list[str],
    log_file: Path,
    *,
    check: bool = True,
    spinner_message: str | None = None,
) -> subprocess.CompletedProcess[str]:
    spinner = Spinner(spinner_message) if spinner_message else None
    proc = None

    try:
        if spinner:
            spinner.start()

        with log_file.open("w", encoding="utf-8") as f:
            proc = subprocess.run(
                cmd,
                stdout=f,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )
    except KeyboardInterrupt:
        if spinner:
            spinner.stop(status="interrupted")
    except Exception:
        if spinner:
            spinner.stop(status="failed")
    finally:
        if spinner:
            spinner.stop(status="done")

    if check and proc.returncode != 0:
        raise subprocess.CalledProcessError(proc.returncode, cmd)

    return proc


def run_capture(
    cmd: list[str], *, check: bool = True
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=check,
    )


def need(cmd: str) -> None:
    if shutil.which(cmd) is None:
        print(f"ERROR: Missing command: {cmd}", file=sys.stderr)
        sys.exit(1)


def available(cmd: str) -> bool:
    if shutil.which(cmd) is None:
        print(f"ERROR: Missing command: {cmd}", file=sys.stderr)
        return False
    return True


def badge_color(coverage: float) -> str:
    if coverage < 40:
        return "red"
    if coverage < 80:
        return "orange"
    if coverage < 90:
        return "yellow"
    return "green"


def require_repo_root() -> None:
    if not (
        (REPO_ROOT / "pyproject.toml").exists() or (REPO_ROOT / "README.md").exists()
    ):
        print(
            "ERROR: Run from repo root (expected pyproject.toml and/or README.md).",
            file=sys.stderr,
        )
        sys.exit(1)


def ensure_dirs() -> None:
    BADGES_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_API_DIR.mkdir(parents=True, exist_ok=True)
    COVERAGE_DIR.mkdir(parents=True, exist_ok=True)


#: Names the coverage run as pytest sees it: tests/conftest.py loads the
#: repository .env, then adds the vendors whose hardware tests are enabled
#: (e.g. laser_hardware_edax_4.8.1), so runs from different vendor systems
#: combine without overwriting each other.
_RUN_NAME_SCRIPT = (
    "import sys; sys.path.insert(0, 'tests'); import conftest; "
    "from pytribeam.utilities import get_test_description; "
    "print(conftest.coverage_run_name(get_test_description()))"
)


def get_test_description() -> str:
    result = subprocess.run(
        [sys.executable, "-c", _RUN_NAME_SCRIPT],
        capture_output=True,
        text=True,
        check=True,
        cwd=REPO_ROOT,
    )
    desc = result.stdout.strip()
    if not desc:
        raise RuntimeError("get_test_description() returned an empty string")
    return desc


def is_hardware_mode(test_description: str) -> bool:
    return "hardware" in test_description.lower()


def store_run_coverage(test_description: str) -> Path | None:
    src = REPO_ROOT / ".coverage"
    if not src.exists():
        return None

    dest_dir = COVERAGE_DIR / test_description
    dest_dir.mkdir(parents=True, exist_ok=True)

    dest = dest_dir / ".coverage"
    if dest.exists():
        dest.unlink()

    shutil.move(str(src), str(dest))
    return dest


def find_all_coverage_files() -> list[Path]:
    files: list[Path] = []

    if not COVERAGE_DIR.exists():
        return files

    for child in COVERAGE_DIR.iterdir():
        if not child.is_dir():
            continue
        if child.name == "combined":
            continue

        cov_file = child / ".coverage"
        if cov_file.exists():
            files.append(cov_file)

    return sorted(files)


def create_userguide_badge() -> None:

    badge = anybadge.Badge(
        label=USERGUIDE_BADGE_LABEL,
        value=USERGUIDE_BADGE_VALUE,
        default_color="blue",
        num_value_padding_chars=1,
    )

    out_path = BADGES_DIR / "userguide.svg"
    out_path.write_text(badge.badge_svg_text, encoding="utf-8")
    print(f"Userguide badge updated: {BADGES_DIR / 'userguide.svg'}")


def build_userguide() -> None:
    print("\n[STEP] Userguide (mdbook)")
    try:
        run_to_log(
            ["mdbook", "build", "."], MDBOOK_LOG, spinner_message="Building userguide"
        )
        print(f"userguide build completed successfully. See {MDBOOK_LOG}")
    except subprocess.CalledProcessError:
        print(f"userguide build failed. See {MDBOOK_LOG}")


def build_api_docs() -> None:
    print("\n[INFO] API docs (pdoc)")

    if DOCS_API_DIR.exists():
        shutil.rmtree(DOCS_API_DIR)
    DOCS_API_DIR.mkdir(parents=True, exist_ok=True)

    try:
        run_to_log(
            [
                "pdoc",
                "-o",
                str(DOCS_API_DIR),
                PACKAGE_NAME,
            ],
            PDOC_LOG,
            spinner_message="Building API docs",
        )
        print(f"API documentation build completed successfully. See {PDOC_LOG}")
    except subprocess.CalledProcessError:
        print(f"API documentation build failed. See {PDOC_LOG}")


def run_docstring_coverage() -> None:
    print("\n[STEP] Docstring coverage (interrogate)")

    result = run_to_log(
        ["interrogate", "src"],
        DOCSTRING_LOG,
        check=False,
        spinner_message="Calculating docstring coverage",
    )

    coverage_value = None
    try:
        text = DOCSTRING_LOG.read_text(encoding="utf-8")
        match = re.search(r"actual:\s*([0-9.]+)%", text)
        if match:
            coverage_value = float(match.group(1))
    except Exception:
        coverage_value = None

    if result.returncode != 0:
        print(f"Docstring coverage failed. See {DOCSTRING_LOG}")
        return

    if coverage_value is None:
        print(
            f"Docstring coverage completed, but coverage percentage could not be parsed. See {DOCSTRING_LOG}"
        )
        return

    coverage_str = f"{coverage_value:.1f}"
    color = badge_color(coverage_value)
    run_capture(
        [
            "anybadge",
            "-o",
            "-l",
            "api",
            "-v",
            f"{coverage_str}% coverage",
            "-f",
            str(BADGES_DIR / "api.svg"),
            "-c",
            color,
        ]
    )
    print(f"Docstring coverage completed successfully: {coverage_str}%")


def run_tests_and_store_coverage() -> int:
    print("\n[STEP] Tests (pytest)")

    try:
        test_description = get_test_description()
    except Exception as exc:
        print(f"ERROR: Could not determine test description: {exc}", file=sys.stderr)
        return 2

    cmd = ["pytest"]
    if is_hardware_mode(test_description):
        cmd.append("-x")

    result = run_to_log(cmd, PYTEST_LOG, check=False, spinner_message="Running tests")
    pytest_rc = result.returncode

    if pytest_rc != 0:
        print(
            f"WARNING: pytest failed (exit code {pytest_rc}). Continuing workflow... See {PYTEST_LOG}"
        )
    else:
        print(f"Tests completed successfully. See {PYTEST_LOG}")

    moved = store_run_coverage(test_description)
    if moved is None:
        print("WARNING: No .coverage file was produced by pytest.")
    else:
        print(f"Stored coverage data: {moved}")

    return pytest_rc


def build_combined_coverage() -> None:
    print("\n[STEP] Test coverage (coverage)")

    coverage_files = find_all_coverage_files()
    combined_dir = COVERAGE_DIR / "combined"
    combined_dir.mkdir(parents=True, exist_ok=True)

    if not coverage_files:
        print("No coverage files found; skipping combined coverage generation.")
        return

    root_cov = REPO_ROOT / ".coverage"
    if root_cov.exists():
        root_cov.unlink()

    if len(coverage_files) > 1:
        print(f"Combining {len(coverage_files)} coverage files into {combined_dir}")
        run_to_log(
            ["coverage", "combine", "--keep", *[str(p) for p in coverage_files]],
            COVERAGE_COMBINE_LOG,
            spinner_message="Combining coverages",
        )
    else:
        print(f"Using single coverage file: {coverage_files[0]}")
        shutil.copyfile(coverage_files[0], root_cov)
        COVERAGE_COMBINE_LOG.write_text(
            f"Single coverage file used without combine:\n{coverage_files[0]}\n",
            encoding="utf-8",
        )

    for coverage_file in coverage_files:
        run_to_log(
            [
                "coverage",
                "html",
                "-d",
                str(coverage_file.parent / "htmlcov"),
                "--data-file",
                str(coverage_file),
            ],
            COVERAGE_HTML_LOG,
            spinner_message="Generating HTML coverage report",
        )
        run_to_log(
            [
                "coverage",
                "xml",
                "-o",
                str(coverage_file.parent / "coverage.xml"),
                "--data-file",
                str(coverage_file),
            ],
            COVERAGE_XML_LOG,
            spinner_message="Generating XML coverage report",
        )

    run_to_log(
        ["coverage", "html", "-d", str(combined_dir / "htmlcov")],
        COVERAGE_HTML_LOG,
        spinner_message="Generating HTML coverage report",
    )
    run_to_log(
        ["coverage", "xml", "-o", str(combined_dir / "coverage.xml")],
        COVERAGE_XML_LOG,
        spinner_message="Generating XML coverage report",
    )
    print(f"Combined coverage report generated in {combined_dir}")


def make_test_coverage_badge() -> None:
    xml_path = COVERAGE_DIR / "combined" / "coverage.xml"
    if not xml_path.exists():
        print(f"WARNING: Coverage XML not found: {xml_path} (skipping coverage badge)")
        return

    try:
        root = ET.parse(xml_path).getroot()
        lines_covered = int(root.attrib["lines-covered"])
        lines_valid = int(root.attrib["lines-valid"])
        branches_covered = int(root.attrib["branches-covered"])
        branches_valid = int(root.attrib["branches-valid"])
    except Exception:
        print(f"WARNING: Could not parse coverage totals from {xml_path}")
        return

    if lines_valid == 0:
        print(f"WARNING: Could not parse coverage totals from {xml_path}")
        return

    total_covered = lines_covered + branches_covered
    total_valid = lines_valid + branches_valid
    pct = (total_covered / total_valid) * 100.0
    pct_str = f"{pct:.1f}"
    color = badge_color(pct)

    run_capture(
        [
            "anybadge",
            "-o",
            "-l",
            "Coverage",
            "-v",
            f"{pct_str}%",
            "-f",
            str(BADGES_DIR / "test-coverage.svg"),
            "-c",
            color,
        ]
    )
    print(f"Coverage: {pct_str}% ({color})")


def run_pylint_and_badge() -> None:
    print("\n[STEP] Linting (pylint)")

    pylint_proc = run_to_log(
        ["pylint", "-v", SRC_DIR],
        PYLINT_LOG,
        check=False,
        spinner_message="Running pylint",
    )

    if pylint_proc.returncode != 0:
        subprocess.run(["pylint-exit", str(pylint_proc.returncode)], check=False)

    lint_output = PYLINT_LOG.read_text(encoding="utf-8")
    score = None
    try:
        matches = re.findall(
            r"^Your code has been rated at ([\-0-9.]+)/",
            lint_output,
            flags=re.MULTILINE,
        )
        if matches:
            score = matches[-1]
    except Exception:
        score = None

    if score is not None:
        run_capture(
            [
                "anybadge",
                "-o",
                "--label=lint",
                f"--file={BADGES_DIR / 'lint.svg'}",
                f"--value={score}",
                "2=red",
                "4=orange",
                "8=yellow",
                "10=green",
            ]
        )
        print(f"pylint completed successfully: score {score}. See {PYLINT_LOG}")
    else:
        print(
            f"WARNING: Could not parse pylint score; skipping lint badge. See {PYLINT_LOG}"
        )


def main(args) -> int:
    all_cmds = [
        "mdbook",
        "pdoc",
        "interrogate",
        "anybadge",
        "pytest",
        "coverage",
        "pylint",
        "pylint-exit",
    ]

    cmds = []
    funcs = []
    names = []
    if args.book or args.all:
        cmds.append("mdbook")
        funcs.extend([build_userguide, create_userguide_badge])
        names.extend(["userguide", "userguide badge"])
    if args.doc or args.all:
        cmds.append("interrogate")
        funcs.append(run_docstring_coverage)
        names.append("docstring coverage")
    if args.api or args.all:
        cmds.append("pdoc")
        funcs.append(build_api_docs)
        names.append("API docs")
    if args.test or args.all:
        cmds.extend(["pytest", "coverage"])
        funcs.extend(
            [
                run_tests_and_store_coverage,
                build_combined_coverage,
                make_test_coverage_badge,
            ]
        )
        names.extend(["unit test", "combine coverage", "coverage badge"])
    if args.lint or args.all:
        cmds.extend(["pylint", "pylint-exit"])
        funcs.append(run_pylint_and_badge)
        names.append("lint")

    if args.book or args.api or args.test or args.lint:
        cmds.append("anybadge")

    for cmd in cmds:
        need(cmd)

    require_repo_root()
    ensure_dirs()

    print("=== Local CI workflow (no git actions) ===")

    # build_api_docs()
    # run_docstring_coverage()
    # run_tests_and_store_coverage()
    # build_combined_coverage()
    # make_test_coverage_badge()
    # run_pylint_and_badge()

    for i in range(len(funcs)):
        try:
            funcs[i]()
        except Exception as e:
            print(f"Failed to complete step {names[i]}")
            raise e

    print(
        "\nDone. Artifacts updated in: badges/, logs/, docs/api/, docs/userguide/book/, coverage_reports/"
    )


# --------------------------------------


def load_pyproject() -> dict:
    pyproject_file = REPO_ROOT / "pyproject.toml"
    with pyproject_file.open("rb") as f:
        return tomli.load(f)


def get_local_ci_config() -> dict:
    data = load_pyproject()
    return data.get("tool", {}).get("pytribeam", {}).get("local_ci", {})


REPO_ROOT = Path(__file__).resolve().parents[1]

LOCAL_CI = get_local_ci_config()

PACKAGE_NAME = LOCAL_CI.get("package_name", "pytribeam")
SRC_DIR = LOCAL_CI.get("src_dir", "src/pytribeam")

BADGES_DIR = REPO_ROOT / LOCAL_CI.get("badges_dir", "badges")
LOGS_DIR = REPO_ROOT / LOCAL_CI.get("logs_dir", "logs")
DOCS_API_DIR = REPO_ROOT / LOCAL_CI.get("docs_api_dir", "docs/api")
COVERAGE_DIR = REPO_ROOT / LOCAL_CI.get("coverage_dir", "coverage_reports")

USERGUIDE_BADGE_LABEL = LOCAL_CI.get("userguide_badge_label", "userguide")
USERGUIDE_BADGE_VALUE = LOCAL_CI.get("userguide_badge_value", "📖")

VERSION_LOG = LOGS_DIR / "version.log"
MDBOOK_LOG = LOGS_DIR / "mdbook.log"
PDOC_LOG = LOGS_DIR / "pdoc.log"
DOCSTRING_LOG = LOGS_DIR / "docstring_coverage.log"
PYTEST_LOG = LOGS_DIR / "pytest.log"
PYLINT_LOG = LOGS_DIR / "lint.log"
COVERAGE_COMBINE_LOG = LOGS_DIR / "coverage_combine.log"
COVERAGE_HTML_LOG = LOGS_DIR / "coverage_html.log"
COVERAGE_XML_LOG = LOGS_DIR / "coverage_xml.log"


package_name = "pytribeam"
src_dir = "src/pytribeam"
docs_api_dir = "docs/api"
coverage_dir = "coverage_reports"
badges_dir = "badges"
logs_dir = "logs"
userguide_badge_label = "userguide"
userguide_badge_value = "📖"


if __name__ == "__main__":
    # Tools below are run with repo-relative paths (src, tests), so run from
    # the repo root no matter where this script was launched from.
    os.chdir(REPO_ROOT)
    main(parse_args())
    # raise SystemExit(main())
