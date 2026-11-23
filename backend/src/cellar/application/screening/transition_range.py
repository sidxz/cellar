"""Change a transition's range, and ask first what a change would do.

The range is a protocol fact (where the protein unfolds in its buffer), settled on the first run
and rarely touched again. It changes in place until a run that is approved or locked holds
values of the transition; then a change needs a new protocol version. Every other run of the
protocol with traces is recalculated after a change.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from typing import Protocol as TypingProtocol

import structlog
from returns.result import Failure, Result, Success

from cellar.application.auth import (
    AuthContext,
    require_editor,
    require_same_workspace,
    require_workspace_role,
)
from cellar.application.screening.recompute_run import RecomputeRun, RecomputeRunCommand
from cellar.application.shared.command import Command
from cellar.application.shared.event_dispatcher import EventDispatcherProtocol
from cellar.application.shared.query import Query
from cellar.application.shared.unit_of_work import UnitOfWork
from cellar.domain.screening_assay.melt_window import (
    MeltReadoutConfig,
    evaluate_window,
    window_positions,
)
from cellar.domain.screening_assay.protocol import Protocol
from cellar.domain.screening_assay.repository import (
    MeasuredCurveRepository,
    MeltingStepRepository,
    ProtocolRepository,
    RunRepository,
)
from cellar.domain.shared.errors import ConflictError, DomainError, NotFoundError

_log = structlog.get_logger(__name__)


class TransitionRunsReader(TypingProtocol):
    """The runs of a protocol a transition's range change touches."""

    async def signed_off_runs_with_values(
        self, workspace_id: uuid.UUID, protocol_id: uuid.UUID, readout_ids: Collection[uuid.UUID]
    ) -> list[str]:
        """Names of approved or locked runs holding values of these readouts."""
        ...

    async def open_traced_runs(
        self, workspace_id: uuid.UUID, protocol_id: uuid.UUID
    ) -> list[uuid.UUID]:
        """Runs with traces that are neither approved nor locked: a change recalculates them."""
        ...

    async def runs_with_delta_tm(
        self, workspace_id: uuid.UUID, protocol_id: uuid.UUID
    ) -> list[uuid.UUID]:
        """Runs holding a value of any of the protocol's ΔTm readouts."""
        ...


@dataclass(frozen=True, kw_only=True)
class ChangeTransitionRangeCommand(Command):
    workspace_id: uuid.UUID
    protocol_id: uuid.UUID
    window: str
    low: float
    high: float


@dataclass(frozen=True)
class TransitionRangeChanged:
    protocol: Protocol
    runs_recalculated: int
    # Runs that kept their old values: each needs Recompute (logged with its reason).
    runs_not_recalculated: int = 0


@dataclass(frozen=True, kw_only=True)
class PreviewTransitionRangeQuery(Query):
    workspace_id: uuid.UUID
    protocol_id: uuid.UUID
    window: str
    low: float
    high: float
    # The run the user is on: left out of the counts, which are about the other runs.
    run_id: uuid.UUID | None = None


@dataclass(frozen=True)
class TransitionRangePreview:
    allowed: bool
    refusal: str | None
    runs_recalculated: int
    # Runs whose reference has one transition in the current range and none or several in the
    # new one: their ΔTm goes away.
    runs_losing_delta_tm: int


def _window_config(protocol: Protocol, window: str) -> tuple[MeltReadoutConfig, list[uuid.UUID]]:
    readouts = [
        rd
        for rd in protocol.readout_definitions
        if rd.melt_config is not None and rd.melt_config.window == window
    ]
    if not readouts or readouts[0].melt_config is None:
        raise NotFoundError("Transition", window)
    return readouts[0].melt_config, [rd.id for rd in readouts]


class ChangeTransitionRange:
    def __init__(
        self,
        uow: UnitOfWork,
        repo: ProtocolRepository,
        runs: TransitionRunsReader,
        recompute: RecomputeRun,
        dispatcher: EventDispatcherProtocol,
    ) -> None:
        self._uow = uow
        self._repo = repo
        self._runs = runs
        self._recompute = recompute
        self._dispatcher = dispatcher

    async def __call__(
        self, input: ChangeTransitionRangeCommand, auth: AuthContext | None = None
    ) -> Result[TransitionRangeChanged, DomainError]:
        require_editor(auth)
        require_same_workspace(auth, input.workspace_id)
        ws = input.workspace_id
        async with self._uow:
            protocol = await self._repo.find_by_id_in_workspace(ws, input.protocol_id)
            if protocol is None:
                return Failure(NotFoundError("Protocol", str(input.protocol_id)))
            try:
                _, ids = _window_config(protocol, input.window)
                signed = await self._runs.signed_off_runs_with_values(ws, protocol.id, ids)
                protocol.change_window_range(
                    input.window, input.low, input.high, signed_off_runs=signed
                )
            except DomainError as exc:
                return Failure(exc)
            await self._repo.save(protocol)
            open_runs = await self._runs.open_traced_runs(ws, protocol.id)
            events = await self._uow.commit()
        await self._dispatcher.dispatch_all(events)

        # The change is committed: a run that cannot be recalculated now keeps its old values
        # and is reported, never turned into a failure of the change itself.
        # ponytail: one run at a time in the request; move to a background job if a protocol
        # ever has hundreds of open thermal runs.
        recalculated = failed = 0
        for run_id in open_runs:
            try:
                result = await self._recompute(
                    RecomputeRunCommand(workspace_id=ws, run_id=run_id), auth=auth
                )
                error: object = result.failure() if isinstance(result, Failure) else None
            except DomainError as exc:
                error = exc
            if error is None:
                recalculated += 1
            else:
                failed += 1
                _log.warning(
                    "transition_range.recompute_failed",
                    protocol_id=str(protocol.id),
                    run_id=str(run_id),
                    window=input.window,
                    error=str(error),
                )
        return Success(TransitionRangeChanged(protocol, recalculated, failed))


class PreviewTransitionRange:
    def __init__(
        self,
        uow: UnitOfWork,
        repo: ProtocolRepository,
        runs: TransitionRunsReader,
        run_repo: RunRepository,
        step_repo: MeltingStepRepository,
        curve_repo: MeasuredCurveRepository,
    ) -> None:
        self._uow = uow
        self._repo = repo
        self._runs = runs
        self._run_repo = run_repo
        self._step_repo = step_repo
        self._curve_repo = curve_repo

    async def __call__(
        self, input: PreviewTransitionRangeQuery, auth: AuthContext | None = None
    ) -> Result[TransitionRangePreview, DomainError]:
        require_workspace_role(auth, "viewer")
        require_same_workspace(auth, input.workspace_id)
        ws = input.workspace_id
        async with self._uow:
            protocol = await self._repo.find_by_id_in_workspace(ws, input.protocol_id)
            if protocol is None:
                return Failure(NotFoundError("Protocol", str(input.protocol_id)))
            try:
                cfg, ids = _window_config(protocol, input.window)
            except DomainError as exc:
                return Failure(exc)
            on_signal = {
                rd.melt_config.window
                for rd in protocol.readout_definitions
                if rd.melt_config is not None and rd.melt_config.channel_key == cfg.channel_key
            }
            refusal: str | None = None
            signed = await self._runs.signed_off_runs_with_values(ws, protocol.id, ids)
            try:
                # Checked on the loaded aggregate, which is never saved.
                protocol.change_window_range(
                    input.window, input.low, input.high, signed_off_runs=signed
                )
            except ConflictError as exc:
                refusal = str(exc)
            except DomainError as exc:
                return Failure(exc)

            others = [
                r for r in await self._runs.open_traced_runs(ws, protocol.id) if r != input.run_id
            ]
            losing = 0
            for run_id in others:
                run = await self._run_repo.find_by_id_in_workspace(ws, run_id)
                if run is None:
                    continue
                facts = [s.fact for s in await self._step_repo.find_by_run(ws, run_id)]
                traced = await self._curve_repo.list_traced(ws, run_id)
                positions = window_positions(
                    [(w.id, w.well_type) for w in run.wells], facts, cfg.channel_key, traced
                )
                before = evaluate_window(input.window, cfg.low, cfg.high, positions, on_signal)
                after = evaluate_window(input.window, input.low, input.high, positions, on_signal)
                losing += before.reference_tm is not None and after.reference_tm is None

        return Success(
            TransitionRangePreview(
                allowed=refusal is None,
                refusal=refusal,
                runs_recalculated=0 if refusal else len(others),
                runs_losing_delta_tm=0 if refusal else losing,
            )
        )
