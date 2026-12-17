"""Collection CRUD + membership endpoints."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from cellar.application.inventory.collection_plate_groups import (
    CollectionPlateGroupRow,
    ListPlateGroupsForCollectionQuery,
)
from cellar.application.research_organization.bulk_add_to_collection import (
    BulkAddToCollectionCommand,
)
from cellar.application.research_organization.collection_membership import (
    AddMoleculesToCollectionCommand,
    ListCollectionMoleculesQuery,
    RemoveMoleculesFromCollectionCommand,
)
from cellar.application.research_organization.compose_collections import ComposeCollectionsCommand
from cellar.application.research_organization.create_collection import CreateCollectionCommand
from cellar.application.research_organization.delete_collection import DeleteCollectionCommand
from cellar.application.research_organization.get_collection import (
    GetCollectionQuery,
    ListCollectionsQuery,
)
from cellar.application.research_organization.release_collection import (
    ReleaseCollectionCommand,
)
from cellar.application.research_organization.set_collection_management import (
    SetCollectionManagementCommand,
)
from cellar.application.research_organization.update_collection import UpdateCollectionCommand
from cellar.application.shared.change_owner import ChangeOwnerCommand
from cellar.application.shared.molecule_resolver import MoleculeReference, RefType
from cellar.application.shared.sentinel import UNSET
from cellar.domain.research_organization.bulk_add_types import BulkAddRow
from cellar.domain.research_organization.collection import Collection
from cellar.domain.research_organization.enums import CollectionType
from cellar.interface.dependencies import (
    ActingServiceDep,
    AddMoleculesToCollectionDep,
    AuthDep,
    BulkAddToCollectionDep,
    ChangeCollectionOwnerDep,
    ComposeCollectionsDep,
    CreateCollectionDep,
    DeleteCollectionDep,
    GetCollectionDep,
    ListCollectionMoleculesDep,
    ListCollectionsDep,
    ListPlateGroupsForCollectionDep,
    ReleaseCollectionDep,
    RemoveMoleculesFromCollectionDep,
    SetCollectionManagementDep,
    UpdateCollectionDep,
)
from cellar.interface.error_handlers import result_to_response
from cellar.interface.pagination import (
    PaginatedResponse,
    clamp_limit,
    parse_ts_cursor,
)

router = APIRouter(prefix="/api/v1/collections", tags=["collections"])


class CollectionResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    description: str | None = None
    project_id: uuid.UUID | None = None
    # Duar org ids: who owns it now, and the creator's org when it was made.
    owner_org_id: uuid.UUID | None = None
    created_by: uuid.UUID
    created_by_org_id: uuid.UUID | None = None
    molecule_count: int
    visibility: str
    type: str
    is_frozen: bool = False
    derived_from_campaign_id: uuid.UUID | None = None
    # The realm app that manages the collection (only it changes details or members); all
    # three null when ChemCellar does.
    managed_by: str | None = None
    managed_url: str | None = None
    managed_label: str | None = None
    version: int

    @classmethod
    def from_domain(cls, coll: Collection) -> CollectionResponse:
        return cls(
            id=coll.id,
            workspace_id=coll.workspace_id,
            name=coll.name,
            description=coll.description,
            project_id=coll.project_id,
            owner_org_id=coll.owner_org_id,
            created_by=coll.created_by,
            created_by_org_id=coll.created_by_org_id,
            molecule_count=coll.molecule_count,
            visibility=coll.visibility.value,
            type=coll.type.value,
            is_frozen=coll.is_frozen,
            derived_from_campaign_id=coll.derived_from_campaign_id,
            managed_by=coll.management.managed_by if coll.management else None,
            managed_url=coll.management.url if coll.management else None,
            managed_label=coll.management.label if coll.management else None,
            version=coll.version,
        )


class CreateCollectionBody(BaseModel):
    name: str
    description: str | None = None
    project_id: uuid.UUID | None = None
    # A Duar org; omitted = your own org.
    owner_org_id: uuid.UUID | None = None
    visibility: str = "private"
    type: CollectionType = CollectionType.GENERIC
    # Seed members in the same transaction; every id must be in the workspace.
    molecule_ids: list[uuid.UUID] | None = None
    # Sent by the managing app, with its X-Service-Token: the collection is managed from
    # creation. Refused (422) without that token.
    managed_url: str | None = None
    managed_label: str | None = None


class UpdateCollectionBody(BaseModel):
    name: str | None = None
    description: str | None = None
    project_id: uuid.UUID | None = None
    visibility: str | None = None
    # Non-nullable: explicit JSON null 422s at Pydantic boundary (matches invalid-string).
    type: CollectionType = CollectionType.GENERIC

    model_config = {"extra": "forbid"}


class ComposeCollectionsBody(BaseModel):
    operation: str
    collection_ids: list[uuid.UUID]
    result_name: str


class MoleculeReferenceBody(BaseModel):
    value: str
    ref_type: str  # "uuid", "registration_number", "external_id", "smiles", "inchi_key", "name"


class AddMoleculesBody(BaseModel):
    references: list[MoleculeReferenceBody]


class RemoveMoleculesBody(BaseModel):
    molecule_ids: list[uuid.UUID]


class UnresolvedMoleculeResponse(BaseModel):
    value: str
    ref_type: str
    reason: str


class MembershipResultResponse(BaseModel):
    added_count: int
    already_present: int
    unresolved: list[UnresolvedMoleculeResponse]


class BulkAddRowBody(BaseModel):
    row_index: int
    registration_number: str | None = None
    external_id: str | None = None
    inchi_key: str | None = None
    smiles: str | None = None
    name: str | None = None
    notes: str | None = None


class BulkAddRequestBody(BaseModel):
    rows: list[BulkAddRowBody]
    template_id: uuid.UUID | None = None
    # Optional preview_id from a prior dry_run. Allows the commit path to
    # reuse cached preview outcomes (skip the resolver) for big imports.
    preview_id: uuid.UUID | None = None


class RowOutcomeResponse(BaseModel):
    row_index: int
    status: str
    molecule_id: uuid.UUID | None = None
    molecule_name: str | None = None
    candidates: list[uuid.UUID] = Field(default_factory=list)
    message: str | None = None


class BulkAddResponse(BaseModel):
    outcomes: list[RowOutcomeResponse]
    resolved_count: int
    already_present_count: int
    unregistered_count: int
    ambiguous_count: int
    error_count: int
    preview_id: uuid.UUID | None = None


class CollectionPlateGroupResponse(BaseModel):
    """A plate group that physically realizes this collection (S16)."""

    group_id: uuid.UUID
    name: str
    group_type: str | None = None
    owner_org_id: uuid.UUID
    path: str
    plate_count: int
    subtree_plate_count: int
    on_loan_count: int
    overdue_count: int

    @classmethod
    def from_row(cls, r: CollectionPlateGroupRow) -> CollectionPlateGroupResponse:
        return cls(**r.__dict__)


@router.get("", response_model=PaginatedResponse[CollectionResponse])
async def list_collections(
    auth: AuthDep,
    use_case: ListCollectionsDep,
    project_ids: list[uuid.UUID] | None = Query(default=None),
    cursor: str | None = None,
    limit: int | None = None,
    tags: list[uuid.UUID] | None = Query(default=None),
    tag_logic: Literal["any", "all"] = Query(default="any"),
) -> PaginatedResponse[CollectionResponse]:
    query = ListCollectionsQuery(
        workspace_id=auth.workspace_id,
        project_ids=tuple(project_ids) if project_ids else None,
        cursor=parse_ts_cursor(cursor),
        limit=clamp_limit(limit),
        tags=tags,
        tag_logic=tag_logic,
    )
    page = result_to_response(await use_case(query, auth=auth))
    return PaginatedResponse(
        items=[CollectionResponse.from_domain(c) for c in page.items],
        next_cursor=page.next_cursor,
    )


@router.post("/compose", response_model=CollectionResponse, status_code=201)
async def compose_collections(
    body: ComposeCollectionsBody,
    auth: AuthDep,
    use_case: ComposeCollectionsDep,
) -> CollectionResponse:
    """Create a new collection from a boolean set operation on existing collections."""
    cmd = ComposeCollectionsCommand(
        workspace_id=auth.workspace_id,
        operation=body.operation,
        collection_ids=body.collection_ids,
        result_name=body.result_name,
        created_by=auth.user_id,
    )
    collection = result_to_response(await use_case(cmd, auth=auth))
    return CollectionResponse.from_domain(collection)


@router.get("/{collection_id}", response_model=CollectionResponse)
async def get_collection(
    collection_id: uuid.UUID,
    auth: AuthDep,
    use_case: GetCollectionDep,
) -> CollectionResponse:
    query = GetCollectionQuery(workspace_id=auth.workspace_id, collection_id=collection_id)
    collection = result_to_response(await use_case(query, auth=auth))
    return CollectionResponse.from_domain(collection)


@router.post("", response_model=CollectionResponse, status_code=201)
async def create_collection(
    body: CreateCollectionBody,
    auth: AuthDep,
    use_case: CreateCollectionDep,
    acting: ActingServiceDep,
) -> CollectionResponse:
    command = CreateCollectionCommand(
        workspace_id=auth.workspace_id,
        name=body.name,
        description=body.description,
        project_id=body.project_id,
        owner_org_id=body.owner_org_id,
        created_by=auth.user_id,
        visibility=body.visibility,
        type=body.type.value,
        molecule_ids=tuple(body.molecule_ids or ()),
        acting_service=acting,
        managed_url=body.managed_url,
        managed_label=body.managed_label,
    )
    collection = result_to_response(await use_case(command, auth=auth))
    return CollectionResponse.from_domain(collection)


@router.patch("/{collection_id}", response_model=CollectionResponse)
async def update_collection(
    collection_id: uuid.UUID,
    body: UpdateCollectionBody,
    auth: AuthDep,
    use_case: UpdateCollectionDep,
    acting: ActingServiceDep,
) -> CollectionResponse:
    provided = body.model_fields_set
    command = UpdateCollectionCommand(
        workspace_id=auth.workspace_id,
        collection_id=collection_id,
        name=body.name if "name" in provided else UNSET,
        description=body.description if "description" in provided else UNSET,
        project_id=body.project_id if "project_id" in provided else UNSET,
        visibility=body.visibility if "visibility" in provided else UNSET,
        type=body.type.value if "type" in provided else UNSET,
        acting_service=acting,
    )
    collection = result_to_response(await use_case(command, auth=auth))
    return CollectionResponse.from_domain(collection)


class ChangeOwnerBody(BaseModel):
    owner_org_id: uuid.UUID


@router.put("/{collection_id}/owner", response_model=CollectionResponse)
async def change_collection_owner(
    collection_id: uuid.UUID,
    body: ChangeOwnerBody,
    auth: AuthDep,
    use_case: ChangeCollectionOwnerDep,
) -> CollectionResponse:
    """Hand the collection to another Duar org (an admin or its creator)."""
    command = ChangeOwnerCommand(
        workspace_id=auth.workspace_id, entity_id=collection_id, owner_org_id=body.owner_org_id
    )
    return CollectionResponse.from_domain(result_to_response(await use_case(command, auth=auth)))


@router.delete("/{collection_id}", status_code=204)
async def delete_collection(
    collection_id: uuid.UUID,
    auth: AuthDep,
    use_case: DeleteCollectionDep,
    acting: ActingServiceDep,
) -> None:
    command = DeleteCollectionCommand(
        workspace_id=auth.workspace_id, collection_id=collection_id, acting_service=acting
    )
    result_to_response(await use_case(command, auth=auth))


class SetCollectionManagementBody(BaseModel):
    """Sent by the managing app: where the collection lives there, and what to call that app."""

    managed_url: str
    managed_label: str

    model_config = {"extra": "forbid"}


class ReleaseCollectionBody(BaseModel):
    reason: str

    model_config = {"extra": "forbid"}


@router.put("/{collection_id}/managed-by", response_model=CollectionResponse)
async def set_collection_management(
    collection_id: uuid.UUID,
    body: SetCollectionManagementBody,
    auth: AuthDep,
    use_case: SetCollectionManagementDep,
    acting: ActingServiceDep,
) -> CollectionResponse:
    """The app making the call (its X-Service-Token) manages this collection from now on.

    Only that app then changes the collection's details and members; calling again updates
    where the collection lives there.
    """
    command = SetCollectionManagementCommand(
        workspace_id=auth.workspace_id,
        collection_id=collection_id,
        managed_url=body.managed_url,
        managed_label=body.managed_label,
        acting_service=acting,
        user_id=auth.user_id,
    )
    return CollectionResponse.from_domain(result_to_response(await use_case(command, auth=auth)))


@router.post("/{collection_id}/release", response_model=CollectionResponse)
async def release_collection(
    collection_id: uuid.UUID,
    body: ReleaseCollectionBody,
    auth: AuthDep,
    use_case: ReleaseCollectionDep,
) -> CollectionResponse:
    """A workspace admin gives a managed collection back to ChemCellar, with a reason."""
    command = ReleaseCollectionCommand(
        workspace_id=auth.workspace_id,
        collection_id=collection_id,
        user_id=auth.user_id,
        reason=body.reason,
    )
    return CollectionResponse.from_domain(result_to_response(await use_case(command, auth=auth)))


@router.post(
    "/{collection_id}/molecules",
    response_model=MembershipResultResponse,
    status_code=201,
)
async def add_molecules_to_collection(
    collection_id: uuid.UUID,
    body: AddMoleculesBody,
    auth: AuthDep,
    use_case: AddMoleculesToCollectionDep,
    acting: ActingServiceDep,
) -> MembershipResultResponse:
    refs = [
        MoleculeReference(value=r.value, ref_type=RefType(r.ref_type)) for r in body.references
    ]
    command = AddMoleculesToCollectionCommand(
        workspace_id=auth.workspace_id,
        collection_id=collection_id,
        refs=refs,
        added_by=auth.user_id,
        acting_service=acting,
    )
    result = result_to_response(await use_case(command, auth=auth))
    return MembershipResultResponse(
        added_count=len(result.added),
        already_present=result.already_present,
        unresolved=[
            UnresolvedMoleculeResponse(
                value=u.ref.value, ref_type=u.ref.ref_type.value, reason=u.reason
            )
            for u in result.unresolved
        ],
    )


@router.delete("/{collection_id}/molecules", status_code=200)
async def remove_molecules_from_collection(
    collection_id: uuid.UUID,
    body: RemoveMoleculesBody,
    auth: AuthDep,
    use_case: RemoveMoleculesFromCollectionDep,
    acting: ActingServiceDep,
) -> dict[str, int]:
    command = RemoveMoleculesFromCollectionCommand(
        workspace_id=auth.workspace_id,
        collection_id=collection_id,
        molecule_ids=body.molecule_ids,
        acting_service=acting,
    )
    removed_count = result_to_response(await use_case(command, auth=auth))
    return {"removed_count": removed_count}


@router.get("/{collection_id}/molecules", response_model=list[uuid.UUID])
async def list_collection_molecules(
    collection_id: uuid.UUID,
    auth: AuthDep,
    use_case: ListCollectionMoleculesDep,
    offset: int = 0,
    limit: int = 100,
) -> list[uuid.UUID]:
    query = ListCollectionMoleculesQuery(
        workspace_id=auth.workspace_id,
        collection_id=collection_id,
        offset=offset,
        limit=limit,
    )
    molecule_ids = result_to_response(await use_case(query, auth=auth))
    return molecule_ids


@router.get("/{collection_id}/plate-groups", response_model=list[CollectionPlateGroupResponse])
async def list_collection_plate_groups(
    collection_id: uuid.UUID,
    auth: AuthDep,
    use_case: ListPlateGroupsForCollectionDep,
) -> list[CollectionPlateGroupResponse]:
    """Plate groups (any level) linked to this collection, with plate/loan counts."""
    query = ListPlateGroupsForCollectionQuery(
        workspace_id=auth.workspace_id, collection_id=collection_id
    )
    rows = result_to_response(await use_case(query, auth=auth))
    return [CollectionPlateGroupResponse.from_row(r) for r in rows]


@router.post(
    "/{collection_id}/molecules/preview-bulk",
    response_model=BulkAddResponse,
)
async def preview_bulk_add_to_collection(
    collection_id: uuid.UUID,
    body: BulkAddRequestBody,
    auth: AuthDep,
    use_case: BulkAddToCollectionDep,
) -> BulkAddResponse:
    return await _run_bulk(collection_id, body, auth, use_case, dry_run=True, acting=None)


@router.post(
    "/{collection_id}/molecules/bulk",
    response_model=BulkAddResponse,
)
async def bulk_add_to_collection(
    collection_id: uuid.UUID,
    body: BulkAddRequestBody,
    auth: AuthDep,
    use_case: BulkAddToCollectionDep,
    acting: ActingServiceDep,
) -> BulkAddResponse:
    return await _run_bulk(collection_id, body, auth, use_case, dry_run=False, acting=acting)


async def _run_bulk(
    collection_id: uuid.UUID,
    body: BulkAddRequestBody,
    auth,
    use_case,
    *,
    dry_run: bool,
    acting: str | None,
) -> BulkAddResponse:
    rows = [
        BulkAddRow(
            row_index=r.row_index,
            registration_number=r.registration_number,
            external_id=r.external_id,
            inchi_key=r.inchi_key,
            smiles=r.smiles,
            name=r.name,
            notes=r.notes,
        )
        for r in body.rows
    ]
    cmd = BulkAddToCollectionCommand(
        workspace_id=auth.workspace_id,
        collection_id=collection_id,
        rows=rows,
        dry_run=dry_run,
        template_id=body.template_id,
        preview_id=body.preview_id,
        acting_service=acting,
    )
    result = result_to_response(await use_case(cmd, auth=auth))
    return bulk_add_result_to_response(result)


def bulk_add_result_to_response(result) -> BulkAddResponse:
    """Map a BulkAddResult (domain) to the BulkAddResponse wire model.

    Shared by the preview/commit endpoints and the preview re-resolve endpoint
    so all three return an identical shape.
    """
    return BulkAddResponse(
        outcomes=[
            RowOutcomeResponse(
                row_index=o.row_index,
                status=o.status.value,
                molecule_id=o.molecule_id,
                molecule_name=o.molecule_name,
                candidates=list(o.candidates),
                message=o.message,
            )
            for o in result.outcomes
        ],
        resolved_count=result.resolved_count,
        already_present_count=result.already_present_count,
        unregistered_count=result.unregistered_count,
        ambiguous_count=result.ambiguous_count,
        error_count=result.error_count,
        preview_id=result.preview_id,
    )
