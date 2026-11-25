"""A transition's range changes on both its readouts, until a signed-off run depends on it."""

from __future__ import annotations

import uuid

import pytest

from cellar.domain.screening_assay.events import ProtocolUpdated
from cellar.domain.screening_assay.melt_window import MeltMeasure
from cellar.domain.screening_assay.protocol import Protocol
from cellar.domain.shared.errors import ConflictError, NotFoundError, ValidationError
from tests.unit.domain.screening_assay.test_melt_config import _cfg, _melt_rd
from tests.unit.domain.screening_assay.test_protocol import _make_protocol


def _thermal() -> Protocol:
    p = _make_protocol(uuid.uuid4(), uuid.uuid4())
    p.add_readout_definition(
        _melt_rd("Tm (Main)", melt_config=_cfg(low=20.0, high=95.0, measure=MeltMeasure.TM))
    )
    p.add_readout_definition(
        _melt_rd("ΔTm (Main)", melt_config=_cfg(low=20.0, high=95.0, measure=MeltMeasure.DELTA_TM))
    )
    return p


def _limits(p: Protocol) -> set[tuple[float, float]]:
    return {
        (rd.melt_config.low, rd.melt_config.high) for rd in p.readout_definitions if rd.melt_config
    }


def test_changes_both_readouts_of_the_transition_and_audits_it() -> None:
    p = _thermal()
    p.publish()
    p.clear_events()
    p.change_window_range("Main", 54.0, 95.0, signed_off_runs=[])
    assert _limits(p) == {(54.0, 95.0)}
    (event,) = [e for e in p.collect_events() if isinstance(e, ProtocolUpdated)]
    assert (event.field, event.old_value, event.new_value) == (
        "Transition 'Main' range",
        "20 to 95 °C",
        "54 to 95 °C",
    )


def test_a_draft_changes_whatever_runs_say() -> None:
    p = _thermal()
    p.change_window_range("Main", 54.0, 95.0, signed_off_runs=["Run 3"])
    assert _limits(p) == {(54.0, 95.0)}


def test_a_published_protocol_refuses_when_a_signed_off_run_uses_it() -> None:
    p = _thermal()
    p.publish()
    with pytest.raises(ConflictError, match="Run 3") as exc:
        p.change_window_range("Main", 54.0, 95.0, signed_off_runs=["Run 3"])
    assert "new protocol version" in str(exc.value)
    assert _limits(p) == {(20.0, 95.0)}


def test_a_locked_protocol_refuses() -> None:
    p = _thermal()
    p.publish()
    p.lock(locked_by=uuid.uuid4(), reason="review")
    with pytest.raises(ConflictError):
        p.change_window_range("Main", 54.0, 95.0, signed_off_runs=[])


def test_an_unknown_transition_is_not_found() -> None:
    with pytest.raises(NotFoundError):
        _thermal().change_window_range("Other", 54.0, 95.0, signed_off_runs=[])


@pytest.mark.parametrize(("low", "high"), [(95.0, 54.0), (60.0, 60.0), (float("nan"), 95.0)])
def test_bad_limits_are_refused_and_change_nothing(low: float, high: float) -> None:
    p = _thermal()
    with pytest.raises(ValidationError):
        p.change_window_range("Main", low, high, signed_off_runs=[])
    assert _limits(p) == {(20.0, 95.0)}
