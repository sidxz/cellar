"""Units are stored one way: spelling variants of the same unit collapse; nothing else changes."""

import uuid

import pytest

from cellar.domain.screening_assay.enums import ConditionDataType, ReadoutDataType
from cellar.domain.screening_assay.protocol import ConditionDefinition, ReadoutDefinition
from cellar.domain.shared.units import (
    COMMON_UNITS,
    canonical_unit,
    comparable_magnitude,
    is_concentration_unit,
    p_scale,
)
from cellar.domain.workspace_config.protocol_form import (
    ProtocolFormCondition,
    ProtocolFormReadout,
)

MICRO = "µ"  # micro sign


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("uM", f"{MICRO}M"),
        ("μM", f"{MICRO}M"),  # Greek mu
        ("mcg/mL", f"{MICRO}g/mL"),
        ("ug/ml", f"{MICRO}g/mL"),
        ("uL/min/mg", f"{MICRO}L/min/mg"),
        ("ml", "mL"),
        ("dl", "dL"),
        ("umol/L", f"{MICRO}M"),
        ("nmol/L", "nM"),
        ("mol/L", "M"),
        ("mg/Kg", "mg/kg"),
        ("hr", "h"),
        ("Hours", "h"),
        ("mins", "min"),
        ("seconds", "s"),
        ("days", "d"),
        ("percent", "%"),
        ("deg C", "°C"),
        # The ordinal indicator a Mac's Option+0 types, the one-character sign, a space.
        ("\u00baC", "°C"),
        ("\u2103", "°C"),
        ("° C", "°C"),
        ("ng*h/mL", "ng·h/mL"),
        ("ng.h/mL", "ng·h/mL"),
        ("  µM  ", f"{MICRO}M"),
        ("ug.mL-1", f"{MICRO}g·mL-1"),
        ("ng.h.mL-1", "ng·h·mL-1"),
        # A power of ten is rewritten only with an explicit marker: ^, e, or a leading ×.
        ("10^-6 cm/s", "×10⁻⁶ cm/s"),
        ("x10-6 cm/s", "×10⁻⁶ cm/s"),
        ("×10-6 cm/s", "×10⁻⁶ cm/s"),
        ("*10^-6 cm/s", "×10⁻⁶ cm/s"),
        ("X 10^-6 cm/s", "×10⁻⁶ cm/s"),
        ("1e-6 cm/s", "×10⁻⁶ cm/s"),
        ("1E-6cm/sec", "×10⁻⁶ cm/s"),
        ("10^6 cells/mL", "×10⁶ cells/mL"),
    ],
)
def test_spelling_variants_collapse(raw, expected):
    assert canonical_unit(raw) == expected


@pytest.mark.parametrize(
    "unchanged",
    [
        "U/mL",
        "% remaining",
        "mm",
        "mM",
        "M",
        "mP",
        "log10 CFU",
        "RFU",
        "OD600",
        "mL/min/g liver",
        "fold",
        "Da",
        "1.5 h",
        "100 mL",
        "10-6 cm/s",  # a bare hyphen could be a range: no marker, no rewrite
        "10-15 min",
        "a.u.",  # dotted abbreviations are not products
        "A.U.",
        "O.D.",
        "um",  # µM in an assay, µm as a length: ambiguous, so left alone
        f"{MICRO}m",
    ],
)
def test_anything_else_is_left_as_typed(unchanged):
    assert canonical_unit(unchanged) == unchanged


@pytest.mark.parametrize("blank", [None, "", "   "])
def test_blank_is_none(blank):
    assert canonical_unit(blank) is None


def test_every_suggestion_is_already_canonical():
    for s in COMMON_UNITS:
        assert canonical_unit(s.unit) == s.unit


def test_readout_and_condition_definitions_store_the_canonical_spelling():
    pid = uuid.uuid4()
    rd = ReadoutDefinition(
        protocol_id=pid, name="IC50", data_type=ReadoutDataType.NUMERIC, unit="uM"
    )
    cd = ConditionDefinition(
        protocol_id=pid, name="Dose", data_type=ConditionDataType.NUMERIC, unit="mg/Kg"
    )
    assert rd.unit == f"{MICRO}M" and cd.unit == "mg/kg"


def test_form_templates_store_the_canonical_spelling():
    assert (
        ProtocolFormReadout(name="MIC", data_type="numeric", unit="ug/ml").unit == f"{MICRO}g/mL"
    )
    assert ProtocolFormCondition(name="Time", data_type="numeric", unit="hrs").unit == "h"


@pytest.mark.parametrize("unit", ["µM", "uM", "nM", "mM", "pM", "M", "µg/mL", "ng/mL", "mg/mL"])
def test_concentration_units(unit):
    assert is_concentration_unit(unit) is True


@pytest.mark.parametrize("unit", [None, "", "%", "RFU", "fold", "h", "z"])
def test_non_concentration_units(unit):
    assert is_concentration_unit(unit) is False


def test_comparable_magnitude_orders_within_a_unit_family():
    assert comparable_magnitude(10, "µM") < comparable_magnitude(1, "mM")
    assert comparable_magnitude(500, "ng/mL") < comparable_magnitude(1, "µg/mL")
    assert comparable_magnitude(90, "min") < comparable_magnitude(2, "h")
    assert comparable_magnitude(10, "uM")[0] == comparable_magnitude(1, "nM")[0]


def test_comparable_magnitude_keeps_unknown_units_apart():
    assert comparable_magnitude(5, "RFU") == ("RFU", 5.0)
    assert comparable_magnitude(5, None) == ("", 5.0)


@pytest.mark.parametrize(
    ("value", "unit"), [(100, "nM"), (0.1, "uM"), (0.1, "µM"), (1e-7, "M"), (1e-4, "mM")]
)
def test_p_scale_is_minus_log10_of_the_molar_value(value, unit):
    assert p_scale(value, unit) == pytest.approx(7.0)


@pytest.mark.parametrize(
    ("value", "unit"), [(10, "mg/mL"), (0, "nM"), (-1, "nM"), (5, "%"), (5, None), (5, "RFU")]
)
def test_p_scale_needs_a_positive_molar_value(value, unit):
    assert p_scale(value, unit) is None
