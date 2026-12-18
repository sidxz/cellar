"""POST /api/v1/sar/clusters — the chemical series of a molecule set.

Takes the same input shape as ``/sar/mcs``, ``/sar/scaffold-tree`` and
``/sar/umap-cluster`` (exactly one of ``molecule_ids`` or ``collection_id``,
expanded server-side) and returns the same ``{result, job}`` envelope, with
``job`` always null.

Deliberately NOT a flag on ``/sar/umap-cluster``: the promise here is a call
that cannot be slow, which a shared route could not keep — it always embeds,
and a caller that wanted clusters would pay a UMAP fit for a scatter it threw
away. The separation also keeps the floor honest: UMAP needs ten rows, Butina
needs two. See ``ComputeClusters``.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, model_validator

from cellar.application.research_organization.collection_membership import (
    ListCollectionMoleculesQuery,
)
from cellar.application.sar_analysis.compute_clusters import (
    MAX_SET_SIZE,
    MIN_SET_SIZE,
    ComputeClustersInput,
)
from cellar.domain.sar_analysis.cluster_types import ClusterSetResult
from cellar.interface.dependencies import AuthDep
from cellar.interface.dependencies._research_organization import ListCollectionMoleculesDep
from cellar.interface.dependencies._sar_analysis import ComputeClustersDep
from cellar.interface.error_handlers import result_to_response
from cellar.interface.pagination import COLLECTION_EXPANSION_LIMIT

router = APIRouter(prefix="/api/v1/sar", tags=["sar-analysis"])


class ComputeClustersBody(BaseModel):
    """Exactly one of ``collection_id`` or ``molecule_ids`` must be supplied.

    ``threshold`` is the Tanimoto distance at which Butina stops joining
    compounds: lower groups more tightly, higher more loosely. Omitted, the
    server default applies — the same one ``/sar/umap-cluster`` uses, so both
    routes mean the same thing by a series.
    """

    collection_id: UUID | None = None
    molecule_ids: list[UUID] | None = None
    threshold: float | None = Field(None, ge=0.05, le=0.95)

    @model_validator(mode="after")
    def _check_exactly_one_source(self) -> ComputeClustersBody:
        if (self.collection_id is not None) == bool(self.molecule_ids):
            raise ValueError("Provide exactly one of collection_id or molecule_ids.")
        return self


class ClusterAssignmentDto(BaseModel):
    molecule_id: UUID
    cluster_id: int


class RepresentativeDto(BaseModel):
    molecule_id: UUID
    cluster_id: int


class ClusterSetResultDto(BaseModel):
    #: One per clustered molecule, in the order they were supplied.
    clusters: list[ClusterAssignmentDto]
    #: One per cluster: the compound that stands for the series — Butina's
    #: centroid, meaning the member with the most near neighbours at this
    #: threshold. Never an arbitrary member.
    representatives: list[RepresentativeDto]
    cluster_count: int
    #: The threshold the answer was computed at, including when it defaulted.
    threshold: float
    #: Named by the caller but not clustered: no fingerprint, or not theirs.
    skipped_molecule_ids: list[UUID]


class ComputeClustersResponse(BaseModel):
    result: ClusterSetResultDto | None
    #: Always null. Present so this endpoint's envelope matches its siblings,
    #: two of which do schedule jobs.
    job: None = None


def _to_dto(r: ClusterSetResult) -> ClusterSetResultDto:
    return ClusterSetResultDto(
        clusters=[
            ClusterAssignmentDto(molecule_id=c.molecule_id, cluster_id=c.cluster_id)
            for c in r.clusters
        ],
        representatives=[
            RepresentativeDto(molecule_id=rp.molecule_id, cluster_id=rp.cluster_id)
            for rp in r.representatives
        ],
        cluster_count=r.cluster_count,
        threshold=r.threshold,
        skipped_molecule_ids=r.skipped_molecule_ids,
    )


@router.post("/clusters", status_code=status.HTTP_200_OK)
async def compute_clusters(
    body: ComputeClustersBody,
    auth: AuthDep,
    uc: ComputeClustersDep,
    list_collection_members: ListCollectionMoleculesDep,
) -> ComputeClustersResponse:
    """Group a supplied set of molecules into chemical series."""
    if body.collection_id is not None:
        molecule_ids = result_to_response(
            await list_collection_members(
                ListCollectionMoleculesQuery(
                    workspace_id=auth.workspace_id,
                    collection_id=body.collection_id,
                    offset=0,
                    limit=COLLECTION_EXPANSION_LIMIT,
                ),
                auth=auth,
            )
        )
    else:
        molecule_ids = list(dict.fromkeys(body.molecule_ids or []))

    if len(molecule_ids) < MIN_SET_SIZE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Need at least {MIN_SET_SIZE} molecules to cluster.",
        )
    if len(molecule_ids) > MAX_SET_SIZE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Clustering capped at {MAX_SET_SIZE} molecules; refine the selection. "
                "Use /sar/umap-cluster for a larger set, which computes in the background."
            ),
        )

    result = await uc.execute(
        ComputeClustersInput(
            molecule_ids=molecule_ids,
            workspace_id=auth.workspace_id,
            threshold=body.threshold,
        ),
        auth=auth,
    )
    return ComputeClustersResponse(result=_to_dto(result))
