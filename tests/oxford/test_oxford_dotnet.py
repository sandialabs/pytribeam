"""Tests for the AutoScript- and .NET-free parts of `oxford._dotnet`.

The log redirect itself needs pythonnet and the plugin DLLs; it is checked by
stage 5 of `oxford/MACOS_TESTING.md` on a Mac.
"""

# Default python modules
import os

# Third-party modules
import pytest

# Local scripts
from pytribeam.external_oem.oxford import _dotnet, coreclr

pytestmark = pytest.mark.detached

HOME = os.path.join(os.sep, "home", "user")


class TestNativeLogDir:
    def test_macos_uses_the_user_library_logs(self):
        """Reported: the plugin's default folder is under /usr/share on macOS,
        which no user can write."""
        folder = _dotnet.native_log_dir(platform="darwin", environ={"HOME": HOME})

        assert folder == os.path.join(HOME, "Library", "Logs", "pytribeam")

    def test_linux_uses_the_xdg_state_folder(self):
        folder = _dotnet.native_log_dir(platform="linux", environ={"HOME": HOME})

        assert folder == os.path.join(HOME, ".local", "state", "pytribeam")

    def test_xdg_state_home_wins_on_linux(self):
        state = os.path.join(os.sep, "var", "state")
        folder = _dotnet.native_log_dir(
            platform="linux", environ={"HOME": HOME, "XDG_STATE_HOME": state}
        )

        assert folder == os.path.join(state, "pytribeam")

    @pytest.mark.parametrize("platform", ["darwin", "linux"])
    def test_the_environment_variable_wins(self, platform):
        chosen = os.path.join(os.sep, "tmp", "aztec_logs")
        folder = _dotnet.native_log_dir(
            platform=platform, environ={"HOME": HOME, _dotnet.ENV_LOG_DIR: chosen}
        )

        assert folder == chosen


class TestWcfDirs:
    def test_folders_keep_their_order(self):
        """Reported: stage 6 on a Mac bound the plugin to the WCF package's
        facade, not the shim, because pytest saw only the package folder. The
        shim folder must come first."""
        shim = os.path.join(HOME, "aztec_wcf", "shim")
        publish = os.path.join(HOME, "aztec_wcf", "publish")
        environ = {_dotnet.ENV_WCF_DIRS: os.pathsep.join([shim, publish])}

        assert _dotnet.wcf_dirs(environ=environ) == [shim, publish]

    def test_tilde_is_expanded(self):
        environ = {_dotnet.ENV_WCF_DIRS: "~/aztec_wcf/shim"}

        assert _dotnet.wcf_dirs(environ=environ) == [
            os.path.expanduser("~/aztec_wcf/shim")
        ]

    @pytest.mark.parametrize("value", [None, "", os.pathsep])
    def test_unset_or_empty_and_nothing_built_gives_no_folders(self, value, tmp_path):
        environ = {} if value is None else {_dotnet.ENV_WCF_DIRS: value}

        folders = _dotnet.wcf_dirs(environ=environ, platform="darwin", root=tmp_path)

        assert folders == []

    def test_unset_uses_the_built_folders_shim_first(self, tmp_path):
        """With nothing set, the folders the coreclr setup built are used, so
        a Mac needs no environment variables after the setup."""
        built = _built_layout(tmp_path)

        folders = _dotnet.wcf_dirs(environ={}, platform="darwin", root=tmp_path)

        assert folders == [str(built.shim_dir), str(built.publish_dir)]

    def test_the_variable_wins_over_the_built_folders(self, tmp_path):
        _built_layout(tmp_path)
        chosen = os.path.join(HOME, "my_shim")

        folders = _dotnet.wcf_dirs(
            environ={_dotnet.ENV_WCF_DIRS: chosen}, platform="darwin", root=tmp_path
        )

        assert folders == [chosen]

    def test_windows_never_uses_built_folders(self, tmp_path):
        _built_layout(tmp_path)

        assert _dotnet.wcf_dirs(environ={}, platform="win32", root=tmp_path) == []


def _built_layout(root):
    """The files `coreclr.build` leaves behind, empty."""
    built = coreclr.layout(root=root)
    built.shim_dir.mkdir()
    built.publish_dir.mkdir()
    (built.shim_dir / "System.ServiceModel.dll").write_bytes(b"")
    (built.publish_dir / "System.ServiceModel.Primitives.dll").write_bytes(b"")
    built.runtime_config.write_text("{}")
    return built
