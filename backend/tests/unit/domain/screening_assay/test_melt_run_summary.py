"""A thermal run at a glance: the reference's Tm and the positive control's ΔTm per transition."""

from __future__ import annotations

import uuid

import pytest

from cellar.domain.screening_assay.melt_window import (
    MeltMeasure,
    MeltReadoutConfig,
    StepFact,
    delta_tm_summaries,
)
from cellar.domain.shared.enums import WellType

REF, CTRL, CTRL2, SAMPLE = (uuid.uuid4() for _ in range(4))
WELLS = [
    (REF, WellType.REFERENCE),
    (CTRL, WellType.POSITIVE_CONTROL),
    (CTRL2, WellType.POSITIVE_CONTROL),
    (SAMPLE, WellType.SAMPLE),
]
TRACED = {(w, "ratio") for w, _ in WELLS}


def _cfg(window: str, measure: MeltMeasure, low: float, high: float) -> MeltReadoutConfig:
    return MeltReadoutConfig(
        window=window, measure=measure, channel_key="ratio", low=low, high=high
    )


def _step(well: uuid.UUID, value: float) -> StepFact:
    return StepFact(uuid.uuid4(), well, "ratio", value, True, None)


STEPS = [_step(REF, 36.6), _step(REF, 57.2), _step(CTRL, 63.6), _step(CTRL2, 63.4)]
STEPS += [_step(SAMPLE, 70.0)]


def test_each_delta_tm_transition_gives_the_reference_tm_and_mean_control_shift() -> None:
    configs = [
        _cfg("Unfolding", MeltMeasure.TM, 45, 95),
        _cfg("Unfolding", MeltMeasure.DELTA_TM, 45, 95),
        _cfg("Early", MeltMeasure.DELTA_TM, 20, 45),
    ]
    early, unfolding = delta_tm_summaries(configs, WELLS, STEPS, TRACED)
    assert (early.window, early.reference_tm, early.control_delta_tm) == ("Early", 36.6, None)
    assert unfolding.window == "Unfolding"
    assert unfolding.reference_tm == 57.2
    assert unfolding.control_delta_tm == pytest.approx(6.3)


def test_a_protocol_without_delta_tm_has_no_summary() -> None:
    assert delta_tm_summaries([_cfg("U", MeltMeasure.TM, 45, 95)], WELLS, STEPS, TRACED) == ()


def test_no_reference_peak_leaves_both_blank() -> None:
    (only,) = delta_tm_summaries([_cfg("U", MeltMeasure.DELTA_TM, 80, 95)], WELLS, STEPS, TRACED)
    assert (only.reference_tm, only.control_delta_tm) == (None, None)
