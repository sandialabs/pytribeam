"""Run the AZtec plugin on CoreCLR (.NET 8) off Windows: build and locate.

The plugin is a .NET Framework 4.5.2 WCF client. On macOS it runs on CoreCLR
with two extra pieces, both built from the projects in `wcf_projects/`:

* `publish/`: the CoreCLR WCF client packages and log4net (`WcfHost`).
* `shim/`: a `System.ServiceModel` shim (`WcfShim`). It adds the
  `DuplexClientBase` constructor the plugin calls, and sets the plugin's
  callbacks to `ConcurrencyMode.Multiple`. See `MACOS_TESTING.md`.

`python -m pytribeam.external_oem.oxford.coreclr` builds both into
`coreclr_dir()`, with `aztec.runtimeconfig.json` beside them. `_dotnet` then
uses that folder by itself when it exists. Needs the .NET 8 SDK.

This module imports neither pythonnet nor AutoScript.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List, NamedTuple, Optional, Sequence

#: Overrides the folder the pieces are built into and loaded from.
ENV_CORECLR_DIR = "AZTEC_CORECLR_DIR"
#: The .NET project files shipped with pyTriBeam.
PROJECTS_DIR = Path(__file__).resolve().parent / "wcf_projects"
RUNTIME_CONFIG_NAME = "aztec.runtimeconfig.json"
VERSIONS_NAME = "versions.txt"
#: The runtime config verified on macOS (2026-12-23): .NET 8, or any later
#: major version that is installed.
RUNTIME_CONFIG = {
    "runtimeOptions": {
        "tfm": "net8.0",
        "framework": {"name": "Microsoft.NETCore.App", "version": "8.0.0"},
        "rollForward": "LatestMajor",
    }
}
SDK_MAJOR_MIN = 8


class CoreClrLayout(NamedTuple):
    """Where the built pieces live inside one `coreclr_dir()`."""

    root: Path
    shim_dir: Path
    publish_dir: Path
    runtime_config: Path

    @property
    def is_built(self) -> bool:
        return (
            self.runtime_config.is_file()
            and (self.shim_dir / "System.ServiceModel.dll").is_file()
            and (self.publish_dir / "System.ServiceModel.Primitives.dll").is_file()
        )


def coreclr_dir(*, platform: str = sys.platform, environ=None) -> Path:
    """Folder for the built pieces.

    `$AZTEC_CORECLR_DIR` wins. Otherwise
    `~/Library/Application Support/pytribeam/aztec_coreclr` on macOS, and
    `$XDG_DATA_HOME/pytribeam/aztec_coreclr` (default `~/.local/share`)
    elsewhere.
    """
    environ = os.environ if environ is None else environ
    if environ.get(ENV_CORECLR_DIR):
        return Path(os.path.expanduser(environ[ENV_CORECLR_DIR]))
    home = Path(environ.get("HOME") or os.path.expanduser("~"))
    if platform == "darwin":
        base = home / "Library" / "Application Support"
    else:
        data = environ.get("XDG_DATA_HOME")
        base = Path(data) if data else home / ".local" / "share"
    return base / "pytribeam" / "aztec_coreclr"


def layout(*, root: Path) -> CoreClrLayout:
    root = Path(root)
    return CoreClrLayout(
        root=root,
        shim_dir=root / "shim",
        publish_dir=root / "publish",
        runtime_config=root / RUNTIME_CONFIG_NAME,
    )


def runtime_default(
    *, platform: str = sys.platform, environ=None, root: Optional[Path] = None
):
    """The pythonnet runtime to load when the caller names none.

    None on Windows (.NET Framework, pythonnet's default), when
    `$PYTHONNET_RUNTIME` is set (pythonnet then reads its own variables), or
    when the pieces are not built. Otherwise CoreCLR with the built runtime
    config, as `(name, kwargs)` for `pythonnet.load`.
    """
    environ = os.environ if environ is None else environ
    if platform == "win32" or environ.get("PYTHONNET_RUNTIME"):
        return None
    built = layout(root=root or coreclr_dir(platform=platform, environ=environ))
    if not built.runtime_config.is_file():
        return None
    return ("coreclr", {"runtime_config": str(built.runtime_config)})


def build_dirs_default(
    *, platform: str = sys.platform, environ=None, root: Optional[Path] = None
) -> List[str]:
    """Assembly folders to search before the plugin folder, shim first.

    Empty on Windows and when the pieces are not built.
    """
    if platform == "win32":
        return []
    environ = os.environ if environ is None else environ
    built = layout(root=root or coreclr_dir(platform=platform, environ=environ))
    if not built.is_built:
        return []
    return [str(built.shim_dir), str(built.publish_dir)]


def build_commands(
    *,
    projects: Path,
    built: CoreClrLayout,
    dotnet: str = "dotnet",
    wcf_version: Optional[str] = None,
) -> List[List[str]]:
    """The `dotnet` commands that build both projects into `built`."""
    pins = [] if wcf_version is None else ["-p:WcfVersion=%s" % wcf_version]
    host = str(Path(projects) / "WcfHost" / "WcfHost.csproj")
    shim = str(Path(projects) / "WcfShim" / "WcfShim.csproj")
    return [
        [dotnet, "publish", host, "-c", "Release", "-o", str(built.publish_dir)] + pins,
        [dotnet, "build", shim, "-c", "Release", "-o", str(built.shim_dir)] + pins,
        [dotnet, "list", host, "package"],
    ]


def sdk_major_versions(*, listing: str) -> List[int]:
    """Major versions in `dotnet --list-sdks` output ("8.0.404 [/path]")."""
    majors = []
    for line in listing.splitlines():
        head = line.strip().split(".", 1)[0]
        if head.isdigit():
            majors.append(int(head))
    return majors


def build(
    *,
    root: Optional[Path] = None,
    dotnet: str = "dotnet",
    wcf_version: Optional[str] = None,
) -> CoreClrLayout:
    """Build the WCF packages and the shim into `root` (default `coreclr_dir()`).

    The projects are copied to a temporary folder first, so no `bin`/`obj`
    folders land in the installed package. Replaces `shim/` and `publish/` in
    `root`; nothing else there is touched. Raises RuntimeError on failure.
    """
    built = layout(root=root or coreclr_dir())
    if shutil.which(dotnet) is None:
        raise RuntimeError(
            "'%s' was not found. Install the .NET %d SDK (macOS: brew install "
            "--cask dotnet-sdk)." % (dotnet, SDK_MAJOR_MIN)
        )
    sdks = subprocess.run(
        [dotnet, "--list-sdks"], capture_output=True, text=True, check=False
    ).stdout
    if not any(m >= SDK_MAJOR_MIN for m in sdk_major_versions(listing=sdks)):
        raise RuntimeError(
            "No .NET SDK %d or later found. `dotnet --list-sdks` printed:\n%s"
            % (SDK_MAJOR_MIN, sdks or "(nothing)")
        )
    built.root.mkdir(parents=True, exist_ok=True)
    for folder in (built.shim_dir, built.publish_dir):
        if folder.exists():
            shutil.rmtree(folder)
    with tempfile.TemporaryDirectory(prefix="pytribeam_wcf_") as scratch:
        projects = Path(scratch) / "wcf_projects"
        shutil.copytree(PROJECTS_DIR, projects)
        commands = build_commands(
            projects=projects, built=built, dotnet=dotnet, wcf_version=wcf_version
        )
        for command in commands[:-1]:
            print("$ " + " ".join(command))
            result = subprocess.run(command, check=False)
            if result.returncode != 0:
                raise RuntimeError(
                    "`%s` failed with exit code %d."
                    % (" ".join(command), result.returncode)
                )
        versions = subprocess.run(
            commands[-1], capture_output=True, text=True, check=False
        ).stdout
    built.runtime_config.write_text(json.dumps(RUNTIME_CONFIG, indent=2) + "\n")
    (built.root / VERSIONS_NAME).write_text(versions)
    if not built.is_built:
        raise RuntimeError(
            "The build finished, but files are missing in %s." % built.root
        )
    return built


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m pytribeam.external_oem.oxford.coreclr",
        description=(
            "Build the pieces the AZtec plugin needs on CoreCLR (macOS, Linux): "
            "the WCF client packages and the System.ServiceModel shim. Needs the "
            ".NET %d SDK." % SDK_MAJOR_MIN
        ),
    )
    parser.add_argument(
        "--dir",
        type=Path,
        default=None,
        help="Build folder (default: $%s, else %s)." % (ENV_CORECLR_DIR, coreclr_dir()),
    )
    parser.add_argument(
        "--wcf-version",
        default=None,
        help="Pin the System.ServiceModel.* package version (default: latest).",
    )
    args = parser.parse_args(argv)
    try:
        built = build(root=args.dir, wcf_version=args.wcf_version)
    except RuntimeError as error:
        print("Failed: %s" % error, file=sys.stderr)
        return 1
    print((built.root / VERSIONS_NAME).read_text())
    print("Built into %s" % built.root)
    if args.dir is not None and args.dir != coreclr_dir():
        print(
            "pyTriBeam looks in %s by default; set %s=%s to use this folder."
            % (coreclr_dir(), ENV_CORECLR_DIR, built.root)
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
