"""ComputeClusters — Butina clusters and medoids, with no embedding on the path.

``/sar/umap-cluster`` can already produce these, but only after a UMAP fit it
always runs (``ComputeUmapCluster.execute`` embeds before it clusters), which
is single-threaded, holds the event loop, and pays numba's JIT on a process's
first call. A caller that wants the series and not the scatter — DAIKON's
hit-picking step, which bins its ``points`` — paid all of it, and paid again
on every change of threshold, because both of that route's caches key on the
threshold.

So this is that route's computation minus the embed step, as its own use case.
It is deliberately cacheless: Butina on a set this size is milliseconds
(measured below), which is cheaper than deciding whether a cached answer is
still valid.

ponytail: no cache, no job, no polling. The ceiling is that Butina builds the
full pairwise distance matrix, so cost is quadratic — measured on 2048-bit
fingerprints: 0.9 ms at 100 molecules, 18 ms at 500, 71 ms at 1,000, 291 ms at
2,000, 1.9 s at 5,000. ``MAX_SET_SIZE`` sits at the 500 the sync path of
``/sar/umap-cluster`` already uses, so the route cannot become the slow thing
it exists to avoid. Past that it should stop being inline rather than start
being slow: it would become a job like its three SAR siblings, keeping this
use case as the compute body.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import UUID

from cellar.application.auth import AuthContext, require_same_workspace, require_workspace_role
from cellar.domain.sar_analysis.cluster_types import (
    DEFAULT_CLUSTER_THRESHOLD,
    ClusterSetResult,
)
from cellar.domain.sar_analysis.umap_types import ClusterAssignment, RepresentativePick

#: Two compounds are the fewest that can fall in the same series or not.
#: ``/sar/umap-cluster`` needs ten because UMAP needs ten rows; Butina does not,
#: and a stage with only a handful of structures is ordinary.
MIN_SET_SIZE = 2

#: Above this the request is refused rather than run long — see the ponytail
#: note above for the measurements this number comes from.
MAX_SET_SIZE = 500


class FingerprintLoader(Protocol):
    async def load_morgan(self, ids: Iterable[UUID], *, workspace_id: UUID) -> dict[UUID, Any]: ...


class Clusterer(Protocol):
    def cluster(
        self, fingerprints: list[Any], *, threshold: float | None = None
    ) -> tuple[list[int], list[int]]: ...


@dataclass(frozen=True)
class ComputeClustersInput:
    molecule_ids: list[UUID]
    workspace_id: UUID
    #: ``None`` means the shared default, which is also what the clusterer
    #: would fall back to — passed explicitly so the answer can report it.
    threshold: float | None = field(default=None)


class ComputeClusters:
    def __init__(
        self,
        *,
        fingerprint_loader: FingerprintLoader,
        clusterer: Clusterer,
    ) -> None:
        self._loader = fingerprint_loader
        self._clusterer = clusterer

    async def execute(
        self, payload: ComputeClustersInput, auth: AuthContext | None = None
    ) -> ClusterSetResult:
        require_workspace_role(auth, "viewer")
        require_same_workspace(auth, payload.workspace_id)

        threshold = (
            payload.threshold if payload.threshold is not None else DEFAULT_CLUSTER_THRESHOLD
        )

        # The load is workspace-scoped, so a molecule the caller named but does
        # not own comes back missing, exactly like one without a fingerprint,
        # and lands in `skipped_molecule_ids` either way.
        loaded = await self._loader.load_morgan(
            payload.molecule_ids, workspace_id=payload.workspace_id
        )
        ordered_ids = [i for i in payload.molecule_ids if i in loaded]
        skipped = [i for i in payload.molecule_ids if i not in loaded]

        if not ordered_ids:
            return ClusterSetResult(
                clusters=[],
                representatives=[],
                cluster_count=0,
                threshold=threshold,
                skipped_molecule_ids=skipped,
            )

        fps = [loaded[i] for i in ordered_ids]
        cluster_ids, medoid_indices = self._clusterer.cluster(fps, threshold=threshold)

        return ClusterSetResult(
            clusters=[
                ClusterAssignment(molecule_id=mid, cluster_id=cluster_ids[i])
                for i, mid in enumerate(ordered_ids)
            ],
            representatives=[
                RepresentativePick(molecule_id=ordered_ids[idx], cluster_id=cluster_ids[idx])
                for idx in medoid_indices
            ],
            cluster_count=max(cluster_ids) + 1 if cluster_ids else 0,
            threshold=threshold,
            skipped_molecule_ids=skipped,
        )
