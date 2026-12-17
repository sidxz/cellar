"""Clustering types that do not depend on an embedding.

``ClusterAssignment`` and ``RepresentativePick`` live in ``umap_types`` for
historical reasons — the scatter was built first — and are imported from there
rather than moved, because they are persisted inside ``UmapResult`` on the job
row. Clustering is the part that stands on its own: see ``ComputeClusters``.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from cellar.domain.sar_analysis.umap_types import ClusterAssignment, RepresentativePick

#: Tanimoto distance at which Butina stops joining compounds. 0.4 is the
#: chemistry convention for ECFP4-like fingerprints, and the figure DAIKON
#: sends to keep both tools' idea of "a series" the same — so it is one
#: constant, read by the routes and by ``ButinaClusterer``'s own default,
#: rather than a literal repeated at each. Changing it changes what every
#: caller calls a series: tell DAIKON before it merges.
DEFAULT_CLUSTER_THRESHOLD = 0.4


@dataclass(frozen=True)
class ClusterSetResult:
    """Butina clusters over a supplied molecule set, and each cluster's medoid.

    Not persisted: this is computed per request. ``threshold`` travels with the
    answer because it is the one input that decides what the clusters mean.
    """

    clusters: list[ClusterAssignment]
    #: One per cluster: Butina's own centroid — the member with the most near
    #: neighbours at this threshold, not an arbitrary member and not the
    #: minimum-summed-distance medoid, which is a different compound.
    representatives: list[RepresentativePick]
    cluster_count: int
    threshold: float
    #: Named by the caller but not clustered — no fingerprint, or not theirs.
    skipped_molecule_ids: list[UUID]
