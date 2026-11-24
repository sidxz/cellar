"""Control functions in a per-well formula: neg_mean([Tm]) and friends."""

from __future__ import annotations

import pytest

from cellar.domain.screening_assay.control_functions import (
    CONTROL_FUNCTIONS,
    ControlRef,
    bind_control_refs,
    control_refs,
    control_value,
)
from cellar.domain.shared.enums import WellType


def test_control_refs_finds_each_call_once() -> None:
    formula = "[Tm] - neg_mean([Tm]) + neg_mean( [Tm] ) / pos_sd([Raw AU])"
    assert control_refs(formula) == [ControlRef("neg_mean", "Tm"), ControlRef("pos_sd", "Raw AU")]


def test_a_ref_knows_its_role_statistic_and_bracket_name() -> None:
    ref = ControlRef("blank_mean", "Raw AU")
    assert (ref.role, ref.stat, ref.key) == (WellType.BLANK, "mean", "blank_mean(Raw AU)")
    assert ControlRef("ref_sd", "Tm").role is WellType.REFERENCE


def test_bind_rewrites_calls_to_bracket_names() -> None:
    assert bind_control_refs("[Tm] - neg_mean([Tm])") == "[Tm] - [neg_mean(Tm)]"
    assert bind_control_refs("100 * [X] / neg_mean( [X] )") == "100 * [X] / [neg_mean(X)]"


def test_the_functions_in_order() -> None:
    assert CONTROL_FUNCTIONS == (
        "neg_mean",
        "pos_mean",
        "ref_mean",
        "blank_mean",
        "neg_sd",
        "pos_sd",
    )


def test_control_value() -> None:
    assert control_value([57.0, 57.4], "mean") == pytest.approx(57.2)
    assert control_value([], "mean") is None
    assert control_value([1.0], "sd") is None
    assert control_value([1.0, 3.0], "sd") == pytest.approx(1.41421356)
