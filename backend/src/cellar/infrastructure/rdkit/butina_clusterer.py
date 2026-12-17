"""Butina clustering wrapper — returns per-compound cluster ids + per-cluster medoid index."""

from __future__ import annotations

from rdkit import DataStructs
from rdkit.ML.Cluster import Butina

from cellar.domain.sar_analysis.cluster_types import DEFAULT_CLUSTER_THRESHOLD


class ButinaClusterer:
    """Threshold-based clustering on Tanimoto distance.

    Returns:
        clusters: list[int] of length n, mapping compound index -> cluster id.
        medoid_indices: list[int] of length cluster_count, the centroid of each cluster
            (RDKit Butina returns each cluster as a tuple whose index 0 is its centroid:
            the member with the most neighbours within the threshold — NOT the member
            with the smallest summed distance, and NOT the lowest index).
    """

    def __init__(self, *, threshold: float = DEFAULT_CLUSTER_THRESHOLD) -> None:
        self._default_threshold = threshold

    def cluster(
        self, fingerprints: list, *, threshold: float | None = None
    ) -> tuple[list[int], list[int]]:
        effective_threshold = threshold if threshold is not None else self._default_threshold
        n = len(fingerprints)
        dists: list[float] = []
        for i in range(1, n):
            sims = DataStructs.BulkTanimotoSimilarity(fingerprints[i], fingerprints[:i])
            dists.extend(1.0 - s for s in sims)

        cluster_tuples = Butina.ClusterData(dists, n, effective_threshold, isDistData=True)
        cluster_ids = [0] * n
        medoid_indices: list[int] = []
        for cid, members in enumerate(cluster_tuples):
            medoid_indices.append(members[0])
            for m in members:
                cluster_ids[m] = cid
        return cluster_ids, medoid_indices
