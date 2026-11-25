"""Protocol.create holds window readouts to the same agreement rules as adding them later."""

from __future__ import annotations

import uuid

import pytest

from cellar.domain.screening_assay.enums import ProtocolType
from cellar.domain.screening_assay.melt_window import MeltMeasure
from cellar.domain.screening_assay.protocol import Protocol, ReadoutDefinition
from cellar.domain.shared.errors import ValidationError
from tests.unit.domain.screening_assay.test_melt_config import _cfg, _melt_rd


def _create(readouts: list[ReadoutDefinition]) -> Protocol:
    return Protocol.create(
        workspace_id=uuid.uuid4(),
        name="Thermal shift",
        protocol_type=ProtocolType.BIOCHEMICAL,
        created_by=uuid.uuid4(),
        readout_definitions=readouts,
    )


def test_create_refuses_two_readouts_of_one_window_with_different_limits() -> None:
    with pytest.raises(ValidationError, match="Temperature window 'Main'"):
        _create(
            [
                _melt_rd("Tm (Main)"),
                _melt_rd("ΔTm (Main)", melt_config=_cfg(measure=MeltMeasure.DELTA_TM, high=90.0)),
            ]
        )


def test_create_accepts_a_window_pair_that_agrees() -> None:
    p = _create(
        [
            _melt_rd("Tm (Main)"),
            _melt_rd("ΔTm (Main)", melt_config=_cfg(measure=MeltMeasure.DELTA_TM)),
        ]
    )
    assert [rd.name for rd in p.readout_definitions] == ["Tm (Main)", "ΔTm (Main)"]
