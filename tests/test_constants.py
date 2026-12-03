## python standard libraries
from pathlib import Path
import math

# 3rd party libraries
import pytest

# Local
import pytribeam.constants as cs
import pytribeam.types as tbt


@pytest.mark.simulated
def test_constants():
    assert all(
        [
            cs.Constants().beam_types
            == [
                "electron",
                "ion",
            ]
        ]
    )


@pytest.mark.simulated
def test_conversions():
    """Tests unit converions"""
    aa = cs.Conversions()
    float_precision = 10  # n_digits

    # length
    meter = 0.002
    millimeter = 2.0
    micron = 2.0e3
    assert meter * aa.M_TO_MM == millimeter
    assert meter * aa.M_TO_UM == micron
    assert millimeter * aa.MM_TO_M == meter
    assert millimeter * aa.MM_TO_UM == micron
    assert micron * aa.UM_TO_M == meter
    assert micron * aa.UM_TO_MM == millimeter

    # time
    second = 2.0e-6
    microsecond = 2.0
    nanosecond = 2.0e3
    assert second * aa.S_TO_NS == nanosecond
    assert second * aa.S_TO_US == microsecond
    assert microsecond * aa.US_TO_NS == nanosecond
    assert microsecond * aa.US_TO_S == second
    assert round(nanosecond * aa.NS_TO_S, float_precision) == second
    assert nanosecond * aa.NS_TO_US == microsecond

    # voltage
    volt = 10000.0
    kilovolt = 10.0
    assert volt * aa.V_TO_KV == kilovolt
    assert kilovolt * aa.KV_TO_V == volt

    # current
    picoamp = 5000.0
    nanoamp = 5.0
    microamp = 0.005
    amp = 5.0e-9
    assert round(amp * aa.A_TO_PA, float_precision) == picoamp
    assert round(amp * aa.A_TO_NA, float_precision) == nanoamp
    assert round(amp * aa.A_TO_UA, float_precision) == microamp
    assert round(microamp * aa.UA_TO_A, float_precision) == amp
    assert round(microamp * aa.UA_TO_NA, float_precision) == nanoamp
    assert round(microamp * aa.UA_TO_PA, float_precision) == picoamp
    assert round(nanoamp * aa.NA_TO_A, float_precision) == amp
    assert round(nanoamp * aa.NA_TO_PA, float_precision) == picoamp
    assert round(nanoamp * aa.NA_TO_UA, float_precision) == microamp
    assert round(picoamp * aa.PA_TO_A, float_precision) == amp
    assert round(picoamp * aa.PA_TO_NA, float_precision) == nanoamp
    assert round(picoamp * aa.PA_TO_UA, float_precision) == microamp

    # angle
    degree = 90.0
    radian = math.pi / 2
    assert degree * aa.DEG_TO_RAD == radian


@pytest.mark.simulated  # constants imports types, which needs AutoScript
def test_every_detector_type_has_a_description():
    """A new DetectorType member (as LMABS was) must get a description too."""
    descriptions = cs.Constants.detector_descriptions
    missing = [d.name for d in tbt.DetectorType if d not in descriptions]
    assert not missing, f"no description for: {missing}"
    assert set(descriptions) <= set(tbt.DetectorType)
    for detector, text in descriptions.items():
        assert isinstance(text, str) and 20 <= len(text) <= 160, detector
