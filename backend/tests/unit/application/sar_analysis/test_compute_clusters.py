"""ComputeClusters — Butina clusters and their medoids, with no embedding.

Fakes the fingerprint loader and the clusterer so the test is about what the
use case does with them, not about RDKit.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID, uuid4

import pytest

from cellar.application.sar_analysis.compute_clusters import (
    ComputeClusters,
    ComputeClustersInput,
)
from cellar.domain.sar_analysis.cluster_types import DEFAULT_CLUSTER_THRESHOLD
from cellar.domain.shared.errors import AuthorizationError, NotFoundError
from tests.unit.application.research_organization._helpers import fake_auth

_AUTH = fake_auth(role="viewer")
WORKSPACE_ID = _AUTH.workspace_id


def _auth():
    return _AUTH


@dataclass
class _FakeFp:
    tag: int


class _FakeFingerprintLoader:
    """Returns a FP for every id it knows, and records the workspace it was asked for."""

    def __init__(self, items: dict[UUID, _FakeFp]) -> None:
        self._items = items
        self.asked_for_workspace: UUID | None = None

    async def load_morgan(self, ids: Iterable[UUID], *, workspace_id: UUID) -> dict[UUID, object]:
        self.asked_for_workspace = workspace_id
        return {i: self._items[i] for i in ids if i in self._items}


class _FakeButina:
    """Splits the set in half: cluster 0 is the front, cluster 1 the back.

    The medoid of each half is its *last* member, so a test can tell a real
    medoid apart from "the first member we happened to scan".
    """

    def __init__(self) -> None:
        self.called_with_threshold: float | None = None

    def cluster(self, fps, *, threshold=None):
        self.called_with_threshold = threshold
        half = len(fps) // 2
        cluster_ids = [0] * half + [1] * (len(fps) - half)
        return cluster_ids, [half - 1, len(fps) - 1]


def _runner(fps: dict[UUID, _FakeFp], clusterer: _FakeButina | None = None) -> ComputeClusters:
    return ComputeClusters(
        fingerprint_loader=_FakeFingerprintLoader(fps),
        clusterer=clusterer or _FakeButina(),
    )


@pytest.mark.asyncio
async def test_every_molecule_gets_a_cluster_and_each_cluster_its_medoid() -> None:
    ids = [uuid4() for _ in range(6)]
    runner = _runner({i: _FakeFp(n) for n, i in enumerate(ids)})

    out = await runner.execute(
        ComputeClustersInput(molecule_ids=ids, workspace_id=WORKSPACE_ID), auth=_auth()
    )

    assert [c.molecule_id for c in out.clusters] == ids
    assert [c.cluster_id for c in out.clusters] == [0, 0, 0, 1, 1, 1]
    assert out.cluster_count == 2
    # The fake's medoids are the last member of each half, not the first.
    assert [(r.molecule_id, r.cluster_id) for r in out.representatives] == [
        (ids[2], 0),
        (ids[5], 1),
    ]


@pytest.mark.asyncio
async def test_the_threshold_defaults_to_the_shared_constant() -> None:
    ids = [uuid4() for _ in range(4)]
    clusterer = _FakeButina()
    runner = _runner({i: _FakeFp(0) for i in ids}, clusterer)

    out = await runner.execute(
        ComputeClustersInput(molecule_ids=ids, workspace_id=WORKSPACE_ID), auth=_auth()
    )

    assert clusterer.called_with_threshold == DEFAULT_CLUSTER_THRESHOLD
    # It travels back so the caller can record what it actually got.
    assert out.threshold == DEFAULT_CLUSTER_THRESHOLD


@pytest.mark.asyncio
async def test_a_supplied_threshold_reaches_the_clusterer() -> None:
    ids = [uuid4() for _ in range(4)]
    clusterer = _FakeButina()
    runner = _runner({i: _FakeFp(0) for i in ids}, clusterer)

    out = await runner.execute(
        ComputeClustersInput(molecule_ids=ids, workspace_id=WORKSPACE_ID, threshold=0.7),
        auth=_auth(),
    )

    assert clusterer.called_with_threshold == 0.7
    assert out.threshold == 0.7


@pytest.mark.asyncio
async def test_molecules_without_a_fingerprint_are_skipped_not_clustered() -> None:
    ids = [uuid4() for _ in range(5)]
    # Only the first four are loadable; the last has no fingerprint.
    runner = _runner({i: _FakeFp(0) for i in ids[:4]})

    out = await runner.execute(
        ComputeClustersInput(molecule_ids=ids, workspace_id=WORKSPACE_ID), auth=_auth()
    )

    assert out.skipped_molecule_ids == [ids[4]]
    assert [c.molecule_id for c in out.clusters] == ids[:4]


@pytest.mark.asyncio
async def test_the_load_is_scoped_to_the_callers_workspace() -> None:
    ids = [uuid4() for _ in range(3)]
    loader = _FakeFingerprintLoader({i: _FakeFp(0) for i in ids})
    runner = ComputeClusters(fingerprint_loader=loader, clusterer=_FakeButina())

    await runner.execute(
        ComputeClustersInput(molecule_ids=ids, workspace_id=WORKSPACE_ID), auth=_auth()
    )

    assert loader.asked_for_workspace == WORKSPACE_ID


@pytest.mark.asyncio
async def test_nothing_loadable_gives_an_empty_answer_not_a_crash() -> None:
    ids = [uuid4() for _ in range(3)]
    runner = _runner({})

    out = await runner.execute(
        ComputeClustersInput(molecule_ids=ids, workspace_id=WORKSPACE_ID), auth=_auth()
    )

    assert out.clusters == []
    assert out.representatives == []
    assert out.cluster_count == 0
    assert out.skipped_molecule_ids == ids


@pytest.mark.asyncio
async def test_another_workspace_is_refused() -> None:
    """Asking for someone else's workspace is NotFound, not Forbidden.

    The guard answers that way everywhere so a refusal does not confirm that
    the workspace exists.
    """
    ids = [uuid4() for _ in range(3)]
    runner = _runner({i: _FakeFp(0) for i in ids})

    with pytest.raises(NotFoundError):
        await runner.execute(
            ComputeClustersInput(molecule_ids=ids, workspace_id=uuid4()), auth=_auth()
        )


@pytest.mark.asyncio
async def test_a_role_below_viewer_is_refused() -> None:
    ids = [uuid4() for _ in range(3)]
    runner = _runner({i: _FakeFp(0) for i in ids})
    auth = fake_auth(role="viewer")
    auth.has_role = lambda _minimum_role: False

    with pytest.raises(AuthorizationError):
        await runner.execute(
            ComputeClustersInput(molecule_ids=ids, workspace_id=auth.workspace_id), auth=auth
        )


def test_the_use_case_has_no_embedder_to_call() -> None:
    """The promise is that this path cannot embed, so it cannot hold an embedder.

    ``/sar/umap-cluster`` exists for the scatter; this route exists because a
    caller that wants only the series should not pay a UMAP fit for one. If an
    embedder is ever wired in here, that promise is gone and this fails.
    """
    import inspect

    params = set(inspect.signature(ComputeClusters.__init__).parameters) - {"self"}

    assert params == {"fingerprint_loader", "clusterer"}
