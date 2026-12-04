"""Autofocus settings, the method registry, and the routines.

A step's ``step_general.autofocus`` block names a ``method``. Every other key in
the block belongs to that method. The ``METHODS`` registry maps each method to
its settings record and its parser, so a new routine plugs in by adding one
entry. The guide page ``config_file/steps/general`` is the specification for
every key, default, and error.

This module does not import AutoScript, so detached tests cover it.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Callable, Dict, NamedTuple, Optional

__all__ = [
    "AutofocusMethod",
    "WDGuess",
    "SobelBoundedSettings",
    "AutofocusSettings",
    "MethodEntry",
    "METHODS",
    "RESOLUTION_WIDTHS_PX",
    "settings_parse",
]

# Preset scan widths the sobel_bounded routine can request (auto_functions.py).
RESOLUTION_WIDTHS_PX = (768, 1536, 3072, 6144)


class AutofocusMethod(Enum):
    """Registered autofocus routines."""

    SOBEL_BOUNDED = "sobel_bounded"


class WDGuess(Enum):
    """Where the autofocus search window centers.

    Both follow the expected cut-face position: ``k * B_n`` is added, where
    ``B_n`` is the beam-side advance and ``k`` is ``wd_change_per_advance``.
    """

    NOMINAL_PLUS_ADVANCE = "nominal_plus_advance"
    PREVIOUS_PLUS_ADVANCE = "previous_plus_advance"


class SobelBoundedSettings(NamedTuple):
    """Parameters of the ``sobel_bounded`` routine.

    Defaults are the values the first FIB-only experiments used.
    ``wd_change_per_advance`` is ``None`` after parsing when the YAML leaves it
    ``null``; ``factory.step`` replaces it with the value computed from the
    step geometry (``advance.wd_change_per_advance``).
    """

    wd_guess: WDGuess = WDGuess.NOMINAL_PLUS_ADVANCE
    wd_change_per_advance: Optional[float] = None
    search_range_mm: float = 0.2
    resolution_width_px: int = 768
    hfw_mm: float = 0.020
    dwell_us: float = 3.0
    tolerance_um: float = 1.0
    max_iterations: int = 15


class AutofocusSettings(NamedTuple):
    """A step's autofocus settings. ``params`` is the method's settings record."""

    enabled: bool = False
    method: Optional[AutofocusMethod] = None
    params: Optional[Any] = None


class MethodEntry(NamedTuple):
    """One registry entry: the method's settings record and its parser."""

    settings_type: type
    parse: Callable[..., Any]


def _sobel_bounded_parse(*, params: Dict[str, Any], where: str) -> SobelBoundedSettings:
    defaults = SobelBoundedSettings()
    allowed = SobelBoundedSettings._fields
    unknown = sorted(set(params) - set(allowed))
    if unknown:
        raise ValueError(
            f"{where} has unknown keys {unknown} for method 'sobel_bounded'. "
            f"Allowed keys: {['enabled', 'method'] + list(allowed)}."
        )

    def get(key):
        value = params.get(key)
        return getattr(defaults, key) if value is None else value

    guess_value = params.get("wd_guess")
    if guess_value is None:
        wd_guess = defaults.wd_guess
    else:
        valid = [g.value for g in WDGuess]
        if guess_value not in valid:
            raise ValueError(
                f"{where}.wd_guess must be one of {valid}, but {guess_value!r} "
                "was provided."
            )
        wd_guess = WDGuess(guess_value)

    k = params.get("wd_change_per_advance")
    if k is not None:
        _number_check(
            value=k, name=f"{where}.wd_change_per_advance", minimum=0.0, maximum=1.0
        )
        k = float(k)

    search_range_mm = _number_check(
        value=get("search_range_mm"), name=f"{where}.search_range_mm", positive=True
    )
    width = get("resolution_width_px")
    if isinstance(width, bool) or width not in RESOLUTION_WIDTHS_PX:
        raise ValueError(
            f"{where}.resolution_width_px must be one of "
            f"{list(RESOLUTION_WIDTHS_PX)}, but {width!r} was provided."
        )
    hfw_mm = _number_check(value=get("hfw_mm"), name=f"{where}.hfw_mm", positive=True)
    dwell_us = _number_check(
        value=get("dwell_us"), name=f"{where}.dwell_us", positive=True
    )
    tolerance_um = _number_check(
        value=get("tolerance_um"), name=f"{where}.tolerance_um", positive=True
    )
    max_iterations = get("max_iterations")
    if (
        not isinstance(max_iterations, int)
        or isinstance(max_iterations, bool)
        or max_iterations < 1
    ):
        raise ValueError(
            f"{where}.max_iterations must be an integer of 1 or greater, but "
            f"{max_iterations!r} was provided."
        )
    return SobelBoundedSettings(
        wd_guess=wd_guess,
        wd_change_per_advance=k,
        search_range_mm=float(search_range_mm),
        resolution_width_px=int(width),
        hfw_mm=float(hfw_mm),
        dwell_us=float(dwell_us),
        tolerance_um=float(tolerance_um),
        max_iterations=max_iterations,
    )


METHODS: Dict[AutofocusMethod, MethodEntry] = {
    AutofocusMethod.SOBEL_BOUNDED: MethodEntry(
        settings_type=SobelBoundedSettings, parse=_sobel_bounded_parse
    ),
}


def settings_parse(
    *,
    settings: Optional[Dict[str, Any]],
    step_name: str,
) -> AutofocusSettings:
    """Validate a ``step_general.autofocus`` dictionary and return its settings.

    ``None`` or an empty dictionary means autofocus is disabled. When enabled,
    ``method`` is required and the remaining keys go to that method's parser,
    which rejects keys it does not know. Step-type rules (no autofocus on FIB,
    laser, or custom steps) live in ``factory.step``.
    """

    where = f"In step '{step_name}', autofocus"
    if settings is None:
        return AutofocusSettings()
    if not isinstance(settings, dict):
        raise ValueError(f"{where} must be a mapping, not {type(settings).__name__}.")

    enabled = settings.get("enabled")
    if enabled is None:
        enabled = False
    if not isinstance(enabled, bool):
        raise ValueError(
            f"{where}.enabled must be true or false, but {enabled!r} was provided."
        )
    method_value = settings.get("method")
    params = {k: v for k, v in settings.items() if k not in ("enabled", "method")}
    if not enabled:
        # Still reject typos in a disabled block. With a method, its parser
        # checks the keys; without one, any non-null key is an error.
        if method_value is not None:
            method = _method_lookup(method_value=method_value, where=where)
            METHODS[method].parse(params=params, where=where)
        else:
            extra = sorted(k for k, v in params.items() if v is not None)
            if extra:
                raise ValueError(
                    f"{where} sets {extra} but has no method. Add a method or "
                    "remove these keys."
                )
        return AutofocusSettings()

    if method_value is None:
        raise ValueError(
            f"{where}.method is required when autofocus is enabled. "
            f"Available methods: {[m.value for m in AutofocusMethod]}."
        )
    method = _method_lookup(method_value=method_value, where=where)
    parsed = METHODS[method].parse(params=params, where=where)
    return AutofocusSettings(enabled=True, method=method, params=parsed)


def _method_lookup(*, method_value: Any, where: str) -> AutofocusMethod:
    valid = [m.value for m in AutofocusMethod]
    if method_value not in valid:
        raise ValueError(
            f"{where}.method must be one of {valid}, but {method_value!r} was provided."
        )
    return AutofocusMethod(method_value)


def _number_check(
    *,
    value,
    name: str,
    minimum: Optional[float] = None,
    maximum: Optional[float] = None,
    positive: bool = False,
) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"{name} must be a number, but {value!r} was provided.")
    if positive and value <= 0:
        raise ValueError(f"{name} must be > 0, but {value} was provided.")
    if minimum is not None and value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, but {value} was provided.")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name} must be <= {maximum}, but {value} was provided.")
    return value
