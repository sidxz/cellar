"""A transition's readouts: one per measure, named and united for what they measure."""

from __future__ import annotations

import uuid

import pytest

from cellar.application.screening.transition_readouts import TransitionSpec, transition_readouts
from cellar.domain.screening_assay.melt_window import MeltMeasure
from cellar.domain.shared.enums import ConcentrationUnit
from cellar.domain.shared.errors import ValidationError


def _spec(**over: object) -> TransitionSpec:
    args: dict[str, object] = {
        "window": "Unfolding",
        "channel_key": "ratio",
        "low": 20.0,
        "high": 95.0,
        "measures": (MeltMeasure.DELTA_TM, MeltMeasure.TM),
    }
    return TransitionSpec(**(args | over))  # type: ignore[arg-type]


def test_names_and_order_follow_the_measures_declaration_order() -> None:
    rds = transition_readouts(
        _spec(), protocol_id=uuid.uuid4(), dose_unit=ConcentrationUnit.UM, first_order=3
    )
    assert [r.name for r in rds] == ["Tm (Unfolding)", "ΔTm (Unfolding)"]
    assert [r.display_order for r in rds] == [3, 4]
    assert [(r.unit, r.melt_config.low, r.melt_config.high) for r in rds] == [  # type: ignore[union-attr]
        ("°C", 20.0, 95.0),
        ("°C", 20.0, 95.0),
    ]


def test_lowest_shift_concentration_is_in_the_dose_unit() -> None:
    (rd,) = transition_readouts(
        _spec(measures=(MeltMeasure.LOWEST_SHIFT_CONCENTRATION,), threshold=2.0),
        protocol_id=uuid.uuid4(),
        dose_unit=ConcentrationUnit.UM,
        first_order=0,
    )
    assert (rd.name, rd.unit) == ("Lowest shifting conc. (Unfolding, ±2 °C)", "µM")


@pytest.mark.parametrize(
    "over",
    [
        {"measures": ()},
        {"measures": (MeltMeasure.TM, MeltMeasure.TM)},
        {"threshold": 2.0},
        {"measures": (MeltMeasure.DELTA_TM_AT_CONCENTRATION,)},
    ],
)
def test_bad_measure_sets_are_refused(over: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        transition_readouts(
            _spec(**over), protocol_id=uuid.uuid4(), dose_unit=ConcentrationUnit.UM, first_order=0
        )
