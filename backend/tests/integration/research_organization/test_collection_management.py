"""A collection's management (which app keeps it) is stored and cleared with the collection."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from cellar.domain.research_organization.collection import Collection
from cellar.domain.research_organization.management import Management
from cellar.infrastructure.persistence.sqlalchemy.research_organization.collection_repository import (  # noqa: E501
    SQLAlchemyCollectionRepository,
)
from cellar.infrastructure.persistence.unit_of_work import AsyncUnitOfWork

_DAIKON = Management(
    managed_by="daikon", url="http://localhost:3002/hit-assessment/HA1", label="DAIKON"
)


async def _load(
    session_factory: async_sessionmaker[AsyncSession], c: Collection
) -> Collection | None:
    async with AsyncUnitOfWork(session_factory) as uow:
        return await SQLAlchemyCollectionRepository(uow).find_by_id_in_workspace(
            c.workspace_id, c.id
        )


async def test_management_round_trips_and_clears(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    c = Collection.create(workspace_id=uuid.uuid4(), name="HA1 · evolution", created_by=uuid.uuid4())
    c.set_management(_DAIKON, user_id=None)
    async with AsyncUnitOfWork(session_factory) as uow:
        await SQLAlchemyCollectionRepository(uow).save(c)
        await uow.commit()

    async with AsyncUnitOfWork(session_factory) as uow:
        repo = SQLAlchemyCollectionRepository(uow)
        loaded = await repo.find_by_id_in_workspace(c.workspace_id, c.id)
        assert loaded is not None and loaded.management == _DAIKON
        loaded.release_management(reason="assessment closed", user_id=None)
        await repo.save(loaded)
        await uow.commit()

    released = await _load(session_factory, c)
    assert released is not None and released.management is None


async def test_an_unmanaged_collection_stays_unmanaged(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    c = Collection.create(workspace_id=uuid.uuid4(), name="My hits", created_by=uuid.uuid4())
    async with AsyncUnitOfWork(session_factory) as uow:
        await SQLAlchemyCollectionRepository(uow).save(c)
        await uow.commit()

    loaded = await _load(session_factory, c)
    assert loaded is not None and loaded.management is None
