"""The AutoScript-free stand-ins in `records.py` match `pytribeam.types`.

The vendor adapter tests run `detached` on these stand-ins. If a field is
added, renamed or reordered in `pytribeam.types`, this test fails, so the
stand-ins cannot drift from the records the adapters receive.
"""

import pytest

pytest.importorskip("autoscript_sdb_microscope_client")

import pytribeam.types as tbt  # noqa: E402
from tests.external_oem import records  # noqa: E402

pytestmark = pytest.mark.simulated


@pytest.mark.parametrize("name", records.MIRRORS)
def test_fields_and_defaults_match(name):
    stand_in = getattr(records, name)
    real = getattr(tbt, name)

    assert stand_in._fields == real._fields
    assert stand_in._field_defaults == real._field_defaults


def test_grid_square_value():
    assert records.GRID_SQUARE == tbt.EBSDGridType.SQUARE


def test_sectioning_axis_value():
    assert records.SectioningAxis.Z.value == tbt.SectioningAxis.Z.value


def test_log_filepath_matches():
    stand_in = records.general_settings(exp_dir="/runs/exp1")
    real = tbt.GeneralSettings(**stand_in._asdict())

    assert stand_in.log_filepath == real.log_filepath
