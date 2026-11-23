"""ChangeTransitionRange: a committed range change stays committed whatever recalculation does."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock

import pytest
from returns.result import Failure, Success

from cellar.application.screening.transition_range import (
    ChangeTransitionRange,
    ChangeTransitionRangeCommand,
)
from cellar.domain.screening_assay.melt_window import MeltMeasure
from cellar.domain.shared.errors import ConcurrencyConflictError, ConflictError
from tests.fakes.fake_auth import FakeAuth
from tests.unit.application.research_organization._helpers import FakeUnitOfWork
from tests.unit.domain.screening_assay.test_melt_config import _cfg, _melt_rd
from tests.unit.domain.screening_assay.test_protocol import _make_protocol

pytestmark = pytest.mark.asyncio


async def test_recalculation_failures_are_counted_not_raised() -> None:
    auth = FakeAuth()
    protocol = _make_protocol(auth.workspace_id, uuid.uuid4())
    protocol.add_readout_definition(
        _melt_rd("Tm (Main)", melt_config=_cfg(measure=MeltMeasure.TM))
    )
    ok, refused, raised = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    repo = AsyncMock()
    repo.find_by_id_in_workspace = AsyncMock(return_value=protocol)
    runs = AsyncMock()
    runs.signed_off_runs_with_values = AsyncMock(return_value=[])
    runs.open_traced_runs = AsyncMock(return_value=[raised, ok, refused])

    async def recompute(cmd, auth=None):  # type: ignore[no-untyped-def]
        if cmd.run_id == raised:
            raise ConcurrencyConflictError("Run", str(raised))
        if cmd.run_id == refused:
            return Failure(ConflictError("Run is approved"))
        return Success(None)

    uc = ChangeTransitionRange(FakeUnitOfWork(), repo, runs, recompute, AsyncMock())  # type: ignore[arg-type]
    result = await uc(
        ChangeTransitionRangeCommand(
            workspace_id=auth.workspace_id,
            protocol_id=protocol.id,
            window="Main",
            low=60.0,
            high=85.0,
        ),
        auth=auth,
    )

    changed = result.unwrap()
    assert (changed.runs_recalculated, changed.runs_not_recalculated) == (1, 2)
    repo.save.assert_awaited_once()
