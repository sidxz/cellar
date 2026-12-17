"""The managing app marks a collection as its own (e.g. DAIKON, for a hit assessment's
evolution collection)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from returns.result import Failure, Result, Success

from cellar.application.auth import AuthContext, require_editor, require_same_workspace
from cellar.application.shared.command import Command
from cellar.application.shared.event_dispatcher import EventDispatcherProtocol
from cellar.application.shared.unit_of_work import UnitOfWork
from cellar.domain.research_organization.collection import Collection
from cellar.domain.research_organization.management import Management
from cellar.domain.research_organization.repository import CollectionRepository
from cellar.domain.shared.errors import (
    AuthorizationError,
    ConflictError,
    DomainError,
    NotFoundError,
    ValidationError,
)


@dataclass(frozen=True, kw_only=True)
class SetCollectionManagementCommand(Command):
    workspace_id: uuid.UUID
    collection_id: uuid.UUID
    managed_url: str
    managed_label: str
    # The realm app making the call (verified X-Service-Token); only it can mark a collection.
    acting_service: str | None = None
    user_id: uuid.UUID | None = None


class SetCollectionManagement:
    """Hand a collection to the app making the call; that app again updates where it lives."""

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
        self, input: SetCollectionManagementCommand, auth: AuthContext | None = None
    ) -> Result[Collection, DomainError]:
        require_editor(auth)
        require_same_workspace(auth, input.workspace_id)
        if input.acting_service is None:
            raise AuthorizationError(
                "Only the app that manages a collection can mark it; send X-Service-Token"
            )

        async with self._uow:
            collection = await self._collection_repo.find_by_id_in_workspace(
                input.workspace_id, input.collection_id
            )
            if collection is None:
                return Failure(NotFoundError("Collection", str(input.collection_id)))
            try:
                management = Management(
                    managed_by=input.acting_service,
                    url=input.managed_url,
                    label=input.managed_label,
                )
                collection.set_management(management, user_id=input.user_id)
            except (ValidationError, ConflictError) as e:
                return Failure(e)
            await self._collection_repo.save(collection)
            events = await self._uow.commit()

        await self._dispatcher.dispatch_all(events)
        return Success(collection)
