"""A readout worked out for each well keeps that scope through the database."""

import uuid

from cellar.domain.screening_assay.enums import (
    CalculationScope,
    ProtocolType,
    ReadoutAggregation,
    ReadoutDataType,
)
from cellar.domain.screening_assay.protocol import Protocol, ReadoutDefinition
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.protocol_repository import (
    SQLAlchemyProtocolRepository,
)
from cellar.infrastructure.persistence.unit_of_work import AsyncUnitOfWork

_PID = uuid.UUID(int=0)


async def test_per_well_scope_round_trips(session_factory, workspace_id, user_id):
    protocol = Protocol.create(
        workspace_id=workspace_id,
        name=f"p {uuid.uuid4()}",
        protocol_type=ProtocolType.BIOCHEMICAL,
        created_by=user_id,
        readout_definitions=[
            ReadoutDefinition(protocol_id=_PID, name="Tm", data_type=ReadoutDataType.NUMERIC),
            ReadoutDefinition(
                protocol_id=_PID,
                name="ΔTm",
                data_type=ReadoutDataType.NUMERIC,
                is_calculated=True,
                calculation_formula="[Tm] - neg_mean([Tm])",
                calculation_scope=CalculationScope.WELL,
                aggregation=ReadoutAggregation.MEAN,
            ),
        ],
    )
    uow = AsyncUnitOfWork(session_factory)
    async with uow:
        await SQLAlchemyProtocolRepository(uow).save(protocol)
        await uow.commit()

    uow = AsyncUnitOfWork(session_factory)
    async with uow:
        loaded = await SQLAlchemyProtocolRepository(uow).find_by_id_in_workspace(
            workspace_id, protocol.id
        )
    assert loaded is not None
    scopes = {rd.name: rd.calculation_scope for rd in loaded.readout_definitions}
    assert scopes == {"Tm": CalculationScope.COMPOUND, "ΔTm": CalculationScope.WELL}


async def test_the_best_value_chosen_for_a_readout_round_trips(
    session_factory, workspace_id, user_id
):
    from cellar.domain.screening_assay.readout_best import BestDirection

    protocol = Protocol.create(
        workspace_id=workspace_id,
        name=f"p {uuid.uuid4()}",
        protocol_type=ProtocolType.BIOCHEMICAL,
        created_by=user_id,
        readout_definitions=[
            ReadoutDefinition(protocol_id=_PID, name="Tm", data_type=ReadoutDataType.NUMERIC),
            ReadoutDefinition(
                protocol_id=_PID,
                name="Shift",
                data_type=ReadoutDataType.NUMERIC,
                best_direction=BestDirection.MAGNITUDE,
            ),
        ],
    )
    uow = AsyncUnitOfWork(session_factory)
    async with uow:
        await SQLAlchemyProtocolRepository(uow).save(protocol)
        await uow.commit()

    uow = AsyncUnitOfWork(session_factory)
    async with uow:
        loaded = await SQLAlchemyProtocolRepository(uow).find_by_id_in_workspace(
            workspace_id, protocol.id
        )
    assert loaded is not None
    bests = {rd.name: rd.best_direction for rd in loaded.readout_definitions}
    assert bests == {"Tm": None, "Shift": BestDirection.MAGNITUDE}
