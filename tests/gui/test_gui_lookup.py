import pytest
from copy import deepcopy

from pytribeam import alignment, autofocus
from pytribeam.GUI.config_ui.lookup import LUT, LUTField, VersionedLUT, get_lut


# ----------------------------------------------------------------------
# Fixtures
# ----------------------------------------------------------------------
class DummyWidget:
    pass


@pytest.fixture
def field_int():
    return LUTField(
        label="Voltage",
        default=5,
        widget=DummyWidget,
        widget_kwargs={},
        help_text="kV",
        dtype=int,
        version=(0, 10),
    )


@pytest.fixture
def field_bool():
    return LUTField(
        label="Enabled",
        default=True,
        widget=DummyWidget,
        widget_kwargs={},
        help_text="flag",
        dtype=bool,
        version=(0, 10),
    )


@pytest.fixture
def nested_lut(field_int, field_bool):
    root = LUT("root")
    beam = LUT("beam")

    beam["voltage"] = field_int
    beam["enabled"] = field_bool
    root["beam"] = beam

    return root


# ----------------------------------------------------------------------
# Basic behavior
# ----------------------------------------------------------------------
class TestLUTBasics:
    def test_add_and_get_entry(self, field_int):
        lut = LUT("test")
        lut["a"] = field_int
        assert lut["a"] == field_int

    def test_remove_entry(self, field_int):
        lut = LUT()
        lut["a"] = field_int
        lut.remove_entry("a")
        assert "a" not in lut.keys()

    def test_repr(self, field_int):
        lut = LUT("abc")
        assert "abc" in repr(lut)

    def test_equality(self, nested_lut):
        copy = deepcopy(nested_lut)
        assert nested_lut == copy


# ----------------------------------------------------------------------
# Flattening
# ----------------------------------------------------------------------
class TestFlattening:
    def test_flatten_produces_paths(self, nested_lut):
        nested_lut.flatten()
        keys = nested_lut.entries.keys()
        assert "beam/voltage" in keys
        assert "beam/enabled" in keys

    def test_unflatten_restores_structure(self, nested_lut):
        nested_lut.flatten()
        nested_lut.unflatten()

        assert isinstance(nested_lut["beam"], LUT)
        assert "voltage" in nested_lut["beam"].entries

    def test_roundtrip_equality(self, nested_lut):
        original = deepcopy(nested_lut)
        nested_lut.flatten()
        nested_lut.unflatten()
        assert nested_lut == original


# ----------------------------------------------------------------------
# Dict-like behavior
# ----------------------------------------------------------------------
class TestMappingInterface:
    def test_items_keys_values(self, nested_lut):
        assert list(nested_lut.keys()) == ["beam"]
        assert len(list(nested_lut.values())) == 1
        assert len(list(nested_lut.items())) == 1


# ----------------------------------------------------------------------
# VersionedLUT
# ----------------------------------------------------------------------
class DummyInterval:
    CLOSED = "closed"


def always_true(version, interval, mode):
    return True


def always_false(version, interval, mode):
    return False


class TestVersionedLUT:
    def test_invalid_version(self, monkeypatch):
        monkeypatch.setattr("pytribeam.GUI.config_ui.lookup.VERSIONS", [1])
        monkeypatch.setattr("pytribeam.GUI.config_ui.lookup.LUTs", {"image": LUT("x")})

        vlut = VersionedLUT()
        with pytest.raises(ValueError):
            vlut.get_lut("image", 999)

    def test_invalid_step_type(self, monkeypatch):
        monkeypatch.setattr("pytribeam.GUI.config_ui.lookup.VERSIONS", [1])
        monkeypatch.setattr("pytribeam.GUI.config_ui.lookup.LUTs", {"image": LUT("x")})

        vlut = VersionedLUT()
        with pytest.raises(ValueError):
            vlut.get_lut("unknown", 1)

    def test_filters_out_of_range_fields(self, monkeypatch, field_int):
        lut = LUT("image")
        lut["a"] = field_int

        monkeypatch.setattr("pytribeam.GUI.config_ui.lookup.VERSIONS", [1])
        monkeypatch.setattr("pytribeam.GUI.config_ui.lookup.LUTs", {"image": lut})
        monkeypatch.setattr(
            "pytribeam.GUI.config_ui.lookup.ut.in_interval", always_false
        )
        monkeypatch.setattr(
            "pytribeam.GUI.config_ui.lookup.tbt.IntervalType", DummyInterval
        )

        vlut = VersionedLUT()
        filtered = vlut.get_lut("image", 1)

        assert filtered.entries == {}

    def test_keeps_valid_fields(self, monkeypatch, field_int):
        lut = LUT("image")
        lut["a"] = field_int

        monkeypatch.setattr("pytribeam.GUI.config_ui.lookup.VERSIONS", [1])
        monkeypatch.setattr("pytribeam.GUI.config_ui.lookup.LUTs", {"image": lut})
        monkeypatch.setattr(
            "pytribeam.GUI.config_ui.lookup.ut.in_interval", always_true
        )
        monkeypatch.setattr(
            "pytribeam.GUI.config_ui.lookup.tbt.IntervalType", DummyInterval
        )

        vlut = VersionedLUT()
        filtered = vlut.get_lut("image", 1)

        assert "a" in filtered.entries

    def test_partial_nested_removal_preserves_structure(
        self, monkeypatch, field_int, field_bool
    ):
        """
        Removing only some nested fields must:
        - keep the parent LUT
        - keep remaining siblings
        - not flatten hierarchy
        """

        # Make versions distinguishable
        field_int = field_int._replace(version=(0, 5))
        field_bool = field_bool._replace(version=(6, 10))

        # Build nested structure
        root = LUT("root")
        beam = LUT("beam")
        beam["voltage"] = field_int
        beam["enabled"] = field_bool
        root["beam"] = beam

        # Only voltage survives filtering
        def selective_interval(version, interval, mode):
            start, end = interval
            return start <= version <= end

        monkeypatch.setattr("pytribeam.GUI.config_ui.lookup.VERSIONS", [1])
        monkeypatch.setattr("pytribeam.GUI.config_ui.lookup.LUTs", {"image": root})
        monkeypatch.setattr(
            "pytribeam.GUI.config_ui.lookup.ut.in_interval", selective_interval
        )

        class DummyInterval:
            CLOSED = "closed"

        monkeypatch.setattr(
            "pytribeam.GUI.config_ui.lookup.tbt.IntervalType", DummyInterval
        )

        vlut = VersionedLUT()
        filtered = vlut.get_lut("image", 1)

        # Parent must still exist
        assert "beam" in filtered.entries
        assert isinstance(filtered["beam"], LUT)

        # Only one child remains
        assert list(filtered["beam"].entries.keys()) == ["voltage"]

    def test_empty_nested_groups_removed(self, monkeypatch, field_int):
        """
        If all children of a nested LUT are filtered out,
        the parent container must also be removed.
        """

        # nested structure: root -> beam -> voltage
        root = LUT("root")
        beam = LUT("beam")
        beam["voltage"] = field_int
        root["beam"] = beam

        # Filter EVERYTHING out
        monkeypatch.setattr("pytribeam.GUI.config_ui.lookup.VERSIONS", [1])
        monkeypatch.setattr("pytribeam.GUI.config_ui.lookup.LUTs", {"image": root})
        monkeypatch.setattr(
            "pytribeam.GUI.config_ui.lookup.ut.in_interval", lambda *a: False
        )

        class DummyInterval:
            CLOSED = "closed"

        monkeypatch.setattr(
            "pytribeam.GUI.config_ui.lookup.tbt.IntervalType", DummyInterval
        )

        vlut = VersionedLUT()
        filtered = vlut.get_lut("image", 1)

        # Entire structure should disappear
        assert filtered.entries == {}


# ----------------------------------------------------------------------
# Version 1.3 keys (stage update, cut-face tracking, alignment, autofocus)
# ----------------------------------------------------------------------
def _keys(step_type, version):
    flat = get_lut(step_type, version)
    flat.flatten()
    return set(flat.keys())


class TestVersion13Keys:
    def test_general_menus(self):
        flat = get_lut("general", 1.3)
        flat.flatten()
        assert flat["sectioning_axis"].widget_kwargs["options"] == ["Z", "Y-"]
        assert "state" not in flat["sectioning_axis"].widget_kwargs
        # `interval` is rejected by validation, so the menu must not offer it.
        assert flat["stage_update_mode"].widget_kwargs["options"] == [
            "every_slice",
            "never",
        ]
        assert flat["stage_update_mode"].default == "every_slice"
        assert "stage_update_interval_um" not in flat.keys()

    def test_general_key_absent_before_1_3(self):
        assert "stage_update_mode" not in _keys("general", 1.2)

    @pytest.mark.parametrize("step_type", ["image", "fib", "ebsd", "eds", "laser"])
    def test_no_step_general_hooks_before_1_3(self, step_type):
        hooks = [
            k
            for k in _keys(step_type, 1.2)
            if k.startswith(
                (
                    "step_general/alignment",
                    "step_general/autofocus",
                    "step_general/track_cut_face",
                )
            )
        ]
        assert hooks == []
        assert not any(
            k.endswith("pattern/advance/axis") for k in _keys(step_type, 1.2)
        )

    @pytest.mark.parametrize("step_type", ["image", "ebsd", "eds"])
    def test_electron_beam_step_blocks(self, step_type):
        keys = _keys(step_type, 1.3)
        assert "step_general/track_cut_face" in keys
        assert "step_general/autofocus/save_frames" in keys
        # pattern shift moves a FIB pattern, so only fib steps keep those keys.
        assert "step_general/alignment/use_pattern_shift" not in keys
        assert "step_general/alignment/max_residual_for_pattern_shift_um" not in keys

    def test_alignment_keys_equal_parser_keys(self):
        parser_keys = set(alignment._ALIGNMENT_KEYS)
        gui_fib = {
            k.split("/", 2)[2]
            for k in _keys("fib", 1.3)
            if k.startswith("step_general/alignment/")
        }
        assert gui_fib == parser_keys
        gui_image = {
            k.split("/", 2)[2]
            for k in _keys("image", 1.3)
            if k.startswith("step_general/alignment/")
        }
        assert gui_image == parser_keys - {
            "use_pattern_shift",
            "max_residual_for_pattern_shift_um",
        }

    def test_autofocus_keys_equal_parser_keys(self):
        gui = {
            k.split("/", 2)[2]
            for k in _keys("image", 1.3)
            if k.startswith("step_general/autofocus/")
        }
        assert gui == {"enabled", "method"} | set(
            autofocus.SobelBoundedSettings._fields
        )

    def test_autofocus_menus_equal_enums(self):
        flat = get_lut("image", 1.3)
        flat.flatten()
        base = "step_general/autofocus/"
        assert flat[base + "method"].widget_kwargs["options"] == ["sobel_bounded"]
        assert flat[base + "wd_guess"].widget_kwargs["options"] == [
            "",
            "nominal_plus_advance",
            "previous_plus_advance",
        ]
        assert flat[base + "resolution_width_px"].widget_kwargs["options"] == [
            "",
            "768",
            "1536",
            "3072",
            "6144",
        ]

    def test_steps_without_hooks(self):
        for step_type in ("laser", "custom"):
            assert not any(
                k.startswith("step_general/a") for k in _keys(step_type, 1.3)
            )
            assert "step_general/track_cut_face" not in _keys(step_type, 1.3)

    def test_fib_has_alignment_but_no_autofocus_or_tracking(self):
        keys = _keys("fib", 1.3)
        assert "step_general/alignment/use_pattern_shift" in keys
        assert not any(k.startswith("step_general/autofocus") for k in keys)
        assert "step_general/track_cut_face" not in keys

    def test_fib_pattern_advance(self):
        flat = get_lut("fib", 1.3)
        flat.flatten()
        assert flat["mill/pattern/advance/axis"].widget_kwargs["options"] == [
            "",
            "x",
            "y",
        ]
        assert flat["mill/pattern/advance/sign"].widget_kwargs["options"] == [
            "",
            "1",
            "-1",
        ]

    def test_ebsd_scan_box_listed_once(self):
        flat = get_lut("ebsd", 1.3)
        flat.flatten()
        assert list(flat.keys()).count("edax_settings/scan_box/y_start_um") == 1

    def test_checkbox_defaults_equal_parser_defaults(self):
        """A fresh step must run as it does with the key absent."""
        flat = get_lut("fib", 1.3)
        flat.flatten()
        base = "step_general/alignment/"
        assert flat[base + "enabled"].default is False
        assert flat[base + "use_beam_shift"].default is True
        assert flat[base + "use_pattern_shift"].default is True
        assert flat[base + "save_debug_images"].default is True
        assert flat[base + "save_debug_heatmap"].default is True
        flat = get_lut("ebsd", 1.3)
        flat.flatten()
        assert flat["step_general/track_cut_face"].default is True
        assert flat["step_general/track_cut_face"].widget.__name__ == "Checkbutton"
        assert flat["step_general/autofocus/enabled"].default is False
        assert flat["step_general/autofocus/save_frames"].default is False
        assert flat["step_general/autofocus/method"].default == "sobel_bounded"

    def test_defaults_left_empty_write_null(self):
        flat = get_lut("ebsd", 1.3)
        flat.flatten()
        base = "step_general/autofocus/"
        for key in ("wd_guess", "search_range_mm", "resolution_width_px", "hfw_mm"):
            assert flat[base + key].default == "", key
