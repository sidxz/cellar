"""Collection aggregate — metadata-only grouping of molecules."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from cellar.domain.research_organization.enums import CollectionType, CollectionVisibility
from cellar.domain.research_organization.events import (
    CollectionCreated,
    CollectionManagementSet,
    CollectionOwnerChanged,
    CollectionReleased,
)
from cellar.domain.research_organization.management import (
    CollectionManagedElsewhereError,
    Management,
    ensure_writable_by,
)
from cellar.domain.shared.entity import AggregateRoot
from cellar.domain.shared.errors import CollectionFrozenError, ConflictError, ValidationError


class Collection(AggregateRoot):
    """A curated set of molecules within a workspace.

    Membership (the join table) is managed by the repository, not in-memory.
    The aggregate only tracks metadata and a denormalized molecule_count.

    Invariants:
    - Name must be non-empty (stripped).

    Frozen and managed are independent. Frozen (a closed campaign published it) refuses
    everyone, forever. Managed (another app, e.g. DAIKON, keeps it) refuses everyone but that
    app, until an admin releases it. The use cases check management; the freeze is checked in
    ``update()`` and in the repository's membership writes.
    """

    def __init__(
        self,
        *,
        id: uuid.UUID | None = None,
        workspace_id: uuid.UUID,
        name: str,
        description: str | None = None,
        project_id: uuid.UUID | None = None,
        owner_org_id: uuid.UUID | None = None,
        created_by: uuid.UUID,
        created_by_org_id: uuid.UUID | None = None,
        molecule_count: int = 0,
        visibility: CollectionVisibility = CollectionVisibility.PRIVATE,
        type: CollectionType = CollectionType.GENERIC,
        is_frozen: bool = False,
        derived_from_campaign_id: uuid.UUID | None = None,
        management: Management | None = None,
        created_at: datetime | None = None,
        updated_at: datetime | None = None,
        version: int = 1,
    ) -> None:
        super().__init__(id=id, created_at=created_at, updated_at=updated_at, version=version)
        if not name or not name.strip():
            raise ValidationError("Collection name must not be empty")
        self.workspace_id = workspace_id
        self.name = name.strip()
        self.description = description
        self.project_id = project_id
        # Duar org ids. The creator's org is fixed at creation; the owner can change.
        self.owner_org_id = owner_org_id
        self.created_by = created_by
        self.created_by_org_id = created_by_org_id
        self.molecule_count = molecule_count
        self.visibility = visibility
        self.type = type
        self.is_frozen = is_frozen
        self.derived_from_campaign_id = derived_from_campaign_id
        self.management = management

    @classmethod
    def create(
        cls,
        *,
        workspace_id: uuid.UUID,
        name: str,
        description: str | None = None,
        project_id: uuid.UUID | None = None,
        created_by: uuid.UUID,
        created_by_org_id: uuid.UUID | None = None,
        owner_org_id: uuid.UUID | None = None,
        visibility: CollectionVisibility = CollectionVisibility.PRIVATE,
        type: CollectionType = CollectionType.GENERIC,
    ) -> Collection:
        """The owner defaults to the creator's org."""
        collection = cls(
            workspace_id=workspace_id,
            name=name,
            description=description,
            project_id=project_id,
            owner_org_id=owner_org_id if owner_org_id is not None else created_by_org_id,
            created_by=created_by,
            created_by_org_id=created_by_org_id,
            visibility=visibility,
            type=type,
        )
        collection.register_event(
            CollectionCreated(
                aggregate_id=collection.id,
                aggregate_type="Collection",
                workspace_id=workspace_id,
                name=collection.name,
                type=collection.type.value,
            )
        )
        return collection

    def update(
        self,
        *,
        name: str | None = None,
        description: str | None = ...,  # type: ignore[assignment]
        project_id: uuid.UUID | None = ...,  # type: ignore[assignment]
        visibility: CollectionVisibility | None = None,
        type: CollectionType | None = None,
    ) -> None:
        """Update mutable fields.

        Uses sentinel ``...`` for nullable fields so callers can
        explicitly pass ``None`` to clear them.
        """
        if self.is_frozen:
            raise CollectionFrozenError("Cannot update a frozen collection")
        if name is not None:
            if not name.strip():
                raise ValidationError("Collection name must not be empty")
            self.name = name.strip()
        if description is not ...:
            self.description = description
        if project_id is not ...:
            self.project_id = project_id
        if visibility is not None:
            self.visibility = visibility
        if type is not None:
            self.type = type
        self.updated_at = datetime.now(UTC)

    def change_owner(self, owner_org_id: uuid.UUID) -> None:
        """Hand the collection to another org. Ownership isn't content, so a frozen
        collection takes it too."""
        if owner_org_id == self.owner_org_id:
            return
        old, self.owner_org_id = self.owner_org_id, owner_org_id
        self.updated_at = datetime.now(UTC)
        self.register_event(
            CollectionOwnerChanged(
                aggregate_id=self.id,
                aggregate_type="Collection",
                workspace_id=self.workspace_id,
                old_owner_org_id=old,
                new_owner_org_id=owner_org_id,
            )
        )

    def freeze(self, *, derived_from_campaign_id: uuid.UUID) -> None:
        """Mark the collection as frozen — origin campaign owns it forever.

        Idempotent when called with the same origin. Raises if already
        frozen with a different origin.

        A no-op re-entry (same origin) does not advance updated_at.
        """
        if self.is_frozen:
            if self.derived_from_campaign_id != derived_from_campaign_id:
                raise CollectionFrozenError("Collection is already frozen with a different origin")
            return
        self.is_frozen = True
        self.derived_from_campaign_id = derived_from_campaign_id
        self.updated_at = datetime.now(UTC)

    # ----- managed by another app -----

    def ensure_writable_by(self, acting_service: str | None) -> None:
        """Refuse a change to details or members unless the caller manages the collection."""
        ensure_writable_by(self.management, acting_service, CollectionManagedElsewhereError)

    def set_management(self, management: Management, *, user_id: uuid.UUID | None) -> None:
        """Hand the collection to the app that manages it (that app again: where it lives)."""
        if self.management is not None and self.management.managed_by != management.managed_by:
            raise ConflictError(f"This collection is already managed in {self.management.label}")
        self.management = management
        self.updated_at = datetime.now(UTC)
        self.register_event(
            CollectionManagementSet(
                aggregate_id=self.id,
                aggregate_type="Collection",
                workspace_id=self.workspace_id,
                managed_by=management.managed_by,
                url=management.url,
                label=management.label,
                set_by=user_id,
            )
        )

    def release_management(self, *, reason: str, user_id: uuid.UUID | None) -> None:
        """Give a managed collection back to ChemCellar (an admin's call, with a reason)."""
        if not reason or not reason.strip():
            raise ValidationError("Releasing a collection needs a reason")
        if self.management is None:
            raise ConflictError("This collection is not managed by another app")
        previous = self.management
        self.management = None
        self.updated_at = datetime.now(UTC)
        self.register_event(
            CollectionReleased(
                aggregate_id=self.id,
                aggregate_type="Collection",
                workspace_id=self.workspace_id,
                previous_managed_by=previous.managed_by,
                previous_label=previous.label,
                reason=reason.strip(),
                released_by=user_id,
            )
        )
