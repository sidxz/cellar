"""A workspace admin gives a managed collection back to ChemCellar (e.g. a closed assessment)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from returns.result import Failure, Result, Success

from cellar.application.auth import AuthContext, require_admin, require_same_workspace
from cellar.application.shared.command import Command
from cellar.application.shared.event_dispatcher import EventDispatcherProtocol
from cellar.application.shared.unit_of_work import UnitOfWork
from cellar.domain.research_organization.collection import Collection
from cellar.domain.research_organization.repository import CollectionRepository
from cellar.domain.shared.errors import (
    ConflictError,
    DomainError,
    NotFoundError,
    ValidationError,
)


@dataclass(frozen=True, kw_only=True)
class ReleaseCollectionCommand(Command):
    workspace_id: uuid.UUID
    collection_id: uuid.UUID
    user_id: uuid.UUID
    reason: str


class ReleaseCollection:
    """Clear who manages a collection; recorded in the audit trail with the admin's reason."""

    def __init__(
        self,
        *,
        uow: UnitOfWork,
        collection_repo: CollectionRepository,
        dispatcher: EventDispatcherProtocol,
    ) -> None:
        self._uow = uow
        self._collection_repo = collection_repo
        self._dispatcher = dispatcher

    async def __call__(
        self, input: ReleaseCollectionCommand, auth: AuthContext | None = None
    ) -> Result[Collection, DomainError]:
        require_admin(auth)
        require_same_workspace(auth, input.workspace_id)

        async with self._uow:
            collection = await self._collection_repo.find_by_id_in_workspace(
                input.workspace_id, input.collection_id
            )
            if collection is None:
                return Failure(NotFoundError("Collection", str(input.collection_id)))
            try:
                collection.release_management(reason=input.reason, user_id=input.user_id)
            except (ValidationError, ConflictError) as e:
                return Failure(e)
            await self._collection_repo.save(collection)
            events = await self._uow.commit()

        await self._dispatcher.dispatch_all(events)
        return Success(collection)
