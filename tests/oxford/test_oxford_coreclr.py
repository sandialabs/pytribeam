"""Tests for `oxford.coreclr`: where the CoreCLR pieces live, and how they are
built. No .NET SDK, pythonnet or AutoScript needed; `build` itself runs on a
Mac (see oxford/MACOS_TESTING.md).
"""

# Default python modules
import json
import os
from pathlib import Path

# Third-party modules
import pytest

# Local scripts
from pytribeam.external_oem.oxford import coreclr

pytestmark = pytest.mark.detached

HOME = os.path.join(os.sep, "home", "user")


def _built(root):
    built = coreclr.layout(root=root)
    built.shim_dir.mkdir(parents=True)
    built.publish_dir.mkdir(parents=True)
    (built.shim_dir / "System.ServiceModel.dll").write_bytes(b"")
    (built.publish_dir / "System.ServiceModel.Primitives.dll").write_bytes(b"")
    built.runtime_config.write_text("{}")
    return built


class TestCoreclrDir:
    def test_macos_uses_application_support(self):
        folder = coreclr.coreclr_dir(platform="darwin", environ={"HOME": HOME})

        assert folder == Path(
            HOME, "Library", "Application Support", "pytribeam", "aztec_coreclr"
        )

    def test_linux_uses_xdg_data_home(self):
        data = os.path.join(os.sep, "data")
        folder = coreclr.coreclr_dir(
            platform="linux", environ={"HOME": HOME, "XDG_DATA_HOME": data}
        )

        assert folder == Path(data, "pytribeam", "aztec_coreclr")

    def test_linux_default_is_local_share(self):
        folder = coreclr.coreclr_dir(platform="linux", environ={"HOME": HOME})

        assert folder == Path(HOME, ".local", "share", "pytribeam", "aztec_coreclr")

    def test_the_environment_variable_wins(self):
        chosen = os.path.join(os.sep, "opt", "aztec")
        folder = coreclr.coreclr_dir(
            platform="darwin", environ={"HOME": HOME, coreclr.ENV_CORECLR_DIR: chosen}
        )

        assert folder == Path(chosen)


class TestRuntimeDefault:
    def test_built_folder_selects_coreclr_with_its_config(self, tmp_path):
        """After the setup, a Mac needs no PYTHONNET_ variables."""
        built = _built(tmp_path)

        runtime = coreclr.runtime_default(platform="darwin", environ={}, root=tmp_path)

        assert runtime == ("coreclr", {"runtime_config": str(built.runtime_config)})

    def test_nothing_built_leaves_pythonnet_to_choose(self, tmp_path):
        assert (
            coreclr.runtime_default(platform="darwin", environ={}, root=tmp_path)
            is None
        )

    def test_windows_keeps_net_framework(self, tmp_path):
        _built(tmp_path)

        assert (
            coreclr.runtime_default(platform="win32", environ={}, root=tmp_path) is None
        )

    def test_pythonnet_runtime_variable_wins(self, tmp_path):
        _built(tmp_path)
        environ = {"PYTHONNET_RUNTIME": "mono"}

        assert (
            coreclr.runtime_default(platform="darwin", environ=environ, root=tmp_path)
            is None
        )


class TestLayout:
    def test_is_built_needs_all_three_pieces(self, tmp_path):
        built = _built(tmp_path)
        assert built.is_built

        (built.shim_dir / "System.ServiceModel.dll").unlink()
        assert not built.is_built


class TestBuildCommands:
    def test_publishes_the_packages_then_builds_the_shim(self, tmp_path):
        built = coreclr.layout(root=tmp_path / "out")
        projects = tmp_path / "projects"

        commands = coreclr.build_commands(projects=projects, built=built)

        assert commands[0][:2] == ["dotnet", "publish"]
        assert commands[0][2] == str(projects / "WcfHost" / "WcfHost.csproj")
        assert commands[0][-2:] == ["-o", str(built.publish_dir)]
        assert commands[1][:2] == ["dotnet", "build"]
        assert commands[1][2] == str(projects / "WcfShim" / "WcfShim.csproj")
        assert commands[1][-2:] == ["-o", str(built.shim_dir)]
        assert commands[2] == ["dotnet", "list", commands[0][2], "package"]

    def test_a_pinned_version_reaches_both_projects(self, tmp_path):
        """The shim and the packages must be one WCF build."""
        built = coreclr.layout(root=tmp_path)

        commands = coreclr.build_commands(
            projects=tmp_path, built=built, wcf_version="8.1.2"
        )

        assert commands[0][-1] == "-p:WcfVersion=8.1.2"
        assert commands[1][-1] == "-p:WcfVersion=8.1.2"


class TestShippedProjects:
    def test_both_projects_ship_with_the_package(self):
        assert (coreclr.PROJECTS_DIR / "WcfHost" / "WcfHost.csproj").is_file()
        assert (coreclr.PROJECTS_DIR / "WcfShim" / "WcfShim.csproj").is_file()
        assert (coreclr.PROJECTS_DIR / "WcfShim" / "Shim.cs").is_file()

    def test_the_shim_prints_nothing(self):
        """Reported: one stderr line per proxy, 3 per session, flooded the
        hardware check output."""
        source = (coreclr.PROJECTS_DIR / "WcfShim" / "Shim.cs").read_text()

        assert "Console." not in source

    def test_runtime_config_is_the_verified_one(self):
        assert json.loads(json.dumps(coreclr.RUNTIME_CONFIG)) == {
            "runtimeOptions": {
                "tfm": "net8.0",
                "framework": {"name": "Microsoft.NETCore.App", "version": "8.0.0"},
                "rollForward": "LatestMajor",
            }
        }


class TestSdkMajorVersions:
    def test_reads_each_sdk_line(self):
        listing = "8.0.404 [/usr/local/share/dotnet/sdk]\n9.0.100 [/x]\n"

        assert coreclr.sdk_major_versions(listing=listing) == [8, 9]

    def test_empty_listing(self):
        assert coreclr.sdk_major_versions(listing="") == []
