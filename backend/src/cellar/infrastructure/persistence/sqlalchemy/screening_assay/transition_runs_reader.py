"""SQLAlchemy implementation of TransitionRunsReader."""

from __future__ import annotations

import uuid
from collections.abc import Collection

from sqlalchemy import exists, or_, select

from cellar.domain.screening_assay.enums import RunStatus
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.models import (
    MeasuredCurveModel,
    ReadoutDataModel,
    ReadoutDefinitionModel,
    RunModel,
)
from cellar.infrastructure.persistence.unit_of_work import AsyncUnitOfWork


class SQLAlchemyTransitionRunsReader:
    """Reads inside the caller's unit of work, so a check and the change it allows share one
    transaction."""

    def __init__(self, uow: AsyncUnitOfWork) -> None:
        self._uow = uow

    async def signed_off_runs_with_values(
        self, workspace_id: uuid.UUID, protocol_id: uuid.UUID, readout_ids: Collection[uuid.UUID]
    ) -> list[str]:
        if not readout_ids:
            return []
        stmt = (
            select(RunModel.run_date)
            .where(
                RunModel.workspace_id == workspace_id,
                RunModel.protocol_id == protocol_id,
                or_(RunModel.status == RunStatus.APPROVED.value, RunModel.is_locked.is_(True)),
                exists().where(
                    ReadoutDataModel.run_id == RunModel.id,
                    ReadoutDataModel.readout_definition_id.in_(list(readout_ids)),
                ),
            )
            .order_by(RunModel.run_date, RunModel.created_at)
        )
        rows = (await self._uow.session.execute(stmt)).scalars().all()
        return [f"Run {d.isoformat()}" for d in rows]

    async def open_traced_runs(
        self, workspace_id: uuid.UUID, protocol_id: uuid.UUID
    ) -> list[uuid.UUID]:
        stmt = (
            select(RunModel.id)
            .where(
                RunModel.workspace_id == workspace_id,
                RunModel.protocol_id == protocol_id,
                RunModel.status != RunStatus.APPROVED.value,
                RunModel.is_locked.is_(False),
                exists().where(MeasuredCurveModel.run_id == RunModel.id),
            )
            .order_by(RunModel.run_date, RunModel.created_at)
        )
        return list((await self._uow.session.execute(stmt)).scalars().all())

    async def runs_with_delta_tm(
        self, workspace_id: uuid.UUID, protocol_id: uuid.UUID
    ) -> list[uuid.UUID]:
        delta_tm = select(ReadoutDefinitionModel.id).where(
            ReadoutDefinitionModel.protocol_id == protocol_id,
            ReadoutDefinitionModel.melt_config["measure"].astext == "delta_tm",
        )
        stmt = (
            select(ReadoutDataModel.run_id)
            .where(
                ReadoutDataModel.workspace_id == workspace_id,
                ReadoutDataModel.readout_definition_id.in_(delta_tm),
                ReadoutDataModel.value_numeric.is_not(None),
            )
            .distinct()
        )
        return list((await self._uow.session.execute(stmt)).scalars().all())
