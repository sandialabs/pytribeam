"""Tests for pytribeam.autofocus: the step_general.autofocus block parser.

The guide page config_file/steps/general is the specification. Defaults are the
minimum-working-example values listed there.
"""

from __future__ import annotations

import pytest

import pytribeam.autofocus as af
from pytribeam.autofocus import AutofocusMethod, SobelBoundedSettings, WDGuess

pytestmark = pytest.mark.detached


def _parse(settings):
    return af.settings_parse(settings=settings, step_name="sem")


# --- disabled blocks ----------------------------------------------------------


@pytest.mark.parametrize(
    "settings",
    [None, {}, {"enabled": False}, {"enabled": None}, {"enabled": False, "x": None}],
)
def test_disabled_block_returns_disabled(settings):
    assert _parse(settings) == af.AutofocusSettings(enabled=False)


def test_disabled_block_with_method_still_rejects_typos():
    with pytest.raises(ValueError, match="unknown keys"):
        _parse({"enabled": False, "method": "sobel_bounded", "hfw_m": 0.02})


def test_disabled_block_without_method_rejects_values():
    with pytest.raises(ValueError, match="has no method"):
        _parse({"enabled": False, "hfw_mm": 0.02})


# --- enabled: defaults --------------------------------------------------------


def test_enabled_minimal_uses_minimum_working_example_defaults():
    got = _parse({"enabled": True, "method": "sobel_bounded"})
    assert got.enabled is True
    assert got.method is AutofocusMethod.SOBEL_BOUNDED
    assert got.params == SobelBoundedSettings(
        wd_guess=WDGuess.NOMINAL_PLUS_ADVANCE,
        wd_change_per_advance=None,
        search_range_mm=0.2,
        resolution_width_px=768,
        hfw_mm=0.020,
        dwell_us=3.0,
        tolerance_um=1.0,
        max_iterations=15,
    )


def test_null_values_fall_back_to_defaults():
    got = _parse(
        {"enabled": True, "method": "sobel_bounded", "hfw_mm": None, "dwell_us": None}
    )
    assert got.params.hfw_mm == 0.020
    assert got.params.dwell_us == 3.0


def test_all_keys_set():
    got = _parse(
        {
            "enabled": True,
            "method": "sobel_bounded",
            "wd_guess": "previous_plus_advance",
            "wd_change_per_advance": 0.342,
            "search_range_mm": 0.02,
            "resolution_width_px": 1536,
            "hfw_mm": 0.05,
            "dwell_us": 1,
            "tolerance_um": 0.5,
            "max_iterations": 10,
        }
    )
    assert got.params == SobelBoundedSettings(
        wd_guess=WDGuess.PREVIOUS_PLUS_ADVANCE,
        wd_change_per_advance=0.342,
        search_range_mm=0.02,
        resolution_width_px=1536,
        hfw_mm=0.05,
        dwell_us=1.0,
        tolerance_um=0.5,
        max_iterations=10,
    )
    assert isinstance(got.params.dwell_us, float)


def test_example_file_block_parses():
    # The sem_image block in docs/userguide/src/config_file/example/
    # no_stage_update.yml.
    got = _parse(
        {
            "enabled": True,
            "method": "sobel_bounded",
            "wd_guess": "previous_plus_advance",
            "wd_change_per_advance": None,
            "search_range_mm": 0.02,
            "resolution_width_px": 768,
            "hfw_mm": 0.02,
            "dwell_us": 3.0,
            "tolerance_um": 1.0,
            "max_iterations": 15,
        }
    )
    assert got.params.wd_change_per_advance is None
    assert got.params.search_range_mm == 0.02


# --- enabled: errors ----------------------------------------------------------


def test_enabled_requires_method():
    with pytest.raises(ValueError, match="method is required"):
        _parse({"enabled": True})


def test_unknown_method():
    with pytest.raises(ValueError, match="method must be one of"):
        _parse({"enabled": True, "method": "laplacian"})


def test_unknown_key_rejected():
    with pytest.raises(ValueError, match="unknown keys"):
        _parse({"enabled": True, "method": "sobel_bounded", "resolution": 768})


@pytest.mark.parametrize("enabled", ["yes", 1, 0.0])
def test_enabled_must_be_bool(enabled):
    with pytest.raises(ValueError, match="enabled must be true or false"):
        _parse({"enabled": enabled, "method": "sobel_bounded"})


@pytest.mark.parametrize(
    "key, value, match",
    [
        ("wd_guess", "nominal", "wd_guess must be one of"),
        ("wd_guess", "previous", "wd_guess must be one of"),
        ("wd_change_per_advance", -0.1, ">= 0.0"),
        ("wd_change_per_advance", 1.5, "<= 1.0"),
        ("wd_change_per_advance", True, "must be a number"),
        ("search_range_mm", 0.0, "> 0"),
        ("search_range_mm", -0.2, "> 0"),
        ("resolution_width_px", 1024, "must be one of"),
        ("resolution_width_px", True, "must be one of"),
        ("resolution_width_px", "768", "must be one of"),
        ("hfw_mm", 0, "> 0"),
        ("dwell_us", -3.0, "> 0"),
        ("tolerance_um", 0.0, "> 0"),
        ("max_iterations", 0, "1 or greater"),
        ("max_iterations", 2.5, "1 or greater"),
    ],
)
def test_bad_values(key, value, match):
    with pytest.raises(ValueError, match=match):
        _parse({"enabled": True, "method": "sobel_bounded", key: value})


def test_block_must_be_mapping():
    with pytest.raises(ValueError, match="must be a mapping"):
        _parse(["enabled", True])


def test_registry_covers_every_method():
    assert set(af.METHODS) == set(AutofocusMethod)
    for method, entry in af.METHODS.items():
        assert entry.settings_type is SobelBoundedSettings
        assert entry.parse(params={}, where="x") == SobelBoundedSettings()


def test_settings_parse_is_keyword_only():
    with pytest.raises(TypeError):
        af.settings_parse({"enabled": False}, "sem")
