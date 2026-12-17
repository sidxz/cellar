"""API tests for POST /api/v1/sar/clusters.

The chemical series of a molecule set, with no UMAP embedding on the path —
see ``ComputeClusters`` for why that is a separate route rather than a flag on
``/sar/umap-cluster``.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.api.conftest import _create_test_app
from tests.fakes.fake_auth import FakeAuth

CLUSTERS = "/api/v1/sar/clusters"

#: Two quinoline acids that differ by one substituent, and two long-chain fatty
#: acids. Butina should keep the two pairs apart at the default threshold.
SERIES_A = [
    "Cc1ccc2ncc(C(=O)O)c(N)c2c1",
    "COc1ccc2ncc(C(=O)O)c(N)c2c1",
]
SERIES_B = [
    "CCCCCCCCCCCCCCCC(=O)O",
    "CCCCCCCCCCCCCCCCCC(=O)O",
]


_ORG_ID_CACHE: dict[int, str] = {}


async def _org(client: AsyncClient) -> str:
    key = id(client)
    if key not in _ORG_ID_CACHE:
        res = await client.post(
            "/api/v1/organizations", json={"name": "TestOrg", "org_type": "internal"}
        )
        assert res.status_code == 201, res.text
        _ORG_ID_CACHE[key] = res.json()["id"]
    return _ORG_ID_CACHE[key]


async def _register(client: AsyncClient, smiles: str, name: str) -> str:
    res = await client.post(
        "/api/v1/molecules",
        json={"smiles": smiles, "name": name, "originating_org_id": await _org(client)},
    )
    assert res.status_code == 201, res.text
    return res.json()["molecule"]["id"]


@pytest.fixture
async def other_workspace_client(
    database_url: str, _run_migrations: None
) -> AsyncIterator[AsyncClient]:
    """A client in a different workspace, for the cross-workspace read."""
    auth = FakeAuth(role="admin", workspace_id=uuid.uuid4(), user_id=uuid.uuid4())
    app = _create_test_app(database_url, auth)
    transport = ASGITransport(app=app)  # type: ignore[arg-type]
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    engine = app.state.container[AsyncEngine]
    await engine.dispose()


@pytest.mark.asyncio
async def test_two_series_come_back_as_two_clusters(client: AsyncClient) -> None:
    ids = [await _register(client, smi, f"clu-{i}") for i, smi in enumerate(SERIES_A + SERIES_B)]

    res = await client.post(CLUSTERS, json={"molecule_ids": ids})

    assert res.status_code == 200, res.text
    body = res.json()
    # The envelope matches /sar/mcs; this endpoint never defers either.
    assert body["job"] is None
    result = body["result"]
    assert result["cluster_count"] == 2
    assert result["threshold"] == 0.4
    assert result["skipped_molecule_ids"] == []
    assert len(result["clusters"]) == 4
    # No scatter: the point of the route.
    assert "points" not in result

    by_id = {c["molecule_id"]: c["cluster_id"] for c in result["clusters"]}
    assert by_id[ids[0]] == by_id[ids[1]]
    assert by_id[ids[2]] == by_id[ids[3]]
    assert by_id[ids[0]] != by_id[ids[2]]

    # One representative per cluster, each a member of the cluster it stands for.
    assert len(result["representatives"]) == 2
    assert {r["cluster_id"] for r in result["representatives"]} == {0, 1}
    for rep in result["representatives"]:
        assert by_id[rep["molecule_id"]] == rep["cluster_id"]


@pytest.mark.asyncio
async def test_a_looser_threshold_merges_the_two_series(client: AsyncClient) -> None:
    """The control DAIKON wants: one knob, and no embedding to pay for moving it."""
    ids = [await _register(client, smi, f"thr-{i}") for i, smi in enumerate(SERIES_A + SERIES_B)]

    tight = await client.post(CLUSTERS, json={"molecule_ids": ids, "threshold": 0.4})
    loose = await client.post(CLUSTERS, json={"molecule_ids": ids, "threshold": 0.95})

    assert tight.json()["result"]["cluster_count"] == 2
    assert loose.status_code == 200, loose.text
    assert loose.json()["result"]["cluster_count"] == 1
    assert loose.json()["result"]["threshold"] == 0.95


@pytest.mark.asyncio
async def test_two_molecules_are_enough(client: AsyncClient) -> None:
    """Butina has no ten-row floor; only UMAP did."""
    ids = [await _register(client, smi, f"min-{i}") for i, smi in enumerate(SERIES_A)]

    res = await client.post(CLUSTERS, json={"molecule_ids": ids})

    assert res.status_code == 200, res.text
    assert len(res.json()["result"]["clusters"]) == 2


@pytest.mark.asyncio
async def test_one_molecule_is_refused(client: AsyncClient) -> None:
    only = await _register(client, SERIES_A[0], "one-only")

    res = await client.post(CLUSTERS, json={"molecule_ids": [only]})

    assert res.status_code == 400
    assert "at least 2" in res.json()["detail"]


@pytest.mark.asyncio
async def test_more_than_the_cap_is_refused_without_computing(client: AsyncClient) -> None:
    """The route exists to be fast, so it refuses the set that would be slow."""
    res = await client.post(
        CLUSTERS, json={"molecule_ids": [str(uuid.uuid4()) for _ in range(501)]}
    )

    assert res.status_code == 400
    assert "500" in res.json()["detail"]


@pytest.mark.asyncio
async def test_a_molecule_from_another_workspace_is_skipped_not_clustered(
    client: AsyncClient, other_workspace_client: AsyncClient
) -> None:
    """Naming someone else's molecule tells you nothing about it."""
    mine = [await _register(client, smi, f"ws-{i}") for i, smi in enumerate(SERIES_A)]
    theirs = await _register(other_workspace_client, SERIES_B[0], "ws-theirs")

    res = await client.post(CLUSTERS, json={"molecule_ids": [*mine, theirs]})

    assert res.status_code == 200, res.text
    result = res.json()["result"]
    assert result["skipped_molecule_ids"] == [theirs]
    assert {c["molecule_id"] for c in result["clusters"]} == set(mine)


@pytest.mark.asyncio
async def test_a_molecule_with_no_fingerprint_is_skipped(client: AsyncClient) -> None:
    """An unknown id behaves like a structureless one: named, not clustered."""
    ids = [await _register(client, smi, f"skip-{i}") for i, smi in enumerate(SERIES_A)]
    unknown = str(uuid.uuid4())

    res = await client.post(CLUSTERS, json={"molecule_ids": [*ids, unknown]})

    assert res.status_code == 200, res.text
    assert res.json()["result"]["skipped_molecule_ids"] == [unknown]


@pytest.mark.asyncio
async def test_a_collection_can_be_clustered_too(client: AsyncClient) -> None:
    ids = [await _register(client, smi, f"coll-{i}") for i, smi in enumerate(SERIES_A + SERIES_B)]
    created = await client.post("/api/v1/collections", json={"name": "Cluster me"})
    assert created.status_code == 201, created.text
    collection_id = created.json()["id"]
    added = await client.post(
        f"/api/v1/collections/{collection_id}/molecules",
        json={"references": [{"ref_type": "uuid", "value": i} for i in ids]},
    )
    assert added.status_code in (200, 201), added.text

    res = await client.post(CLUSTERS, json={"collection_id": collection_id})

    assert res.status_code == 200, res.text
    assert res.json()["result"]["cluster_count"] == 2


@pytest.mark.asyncio
async def test_naming_both_sources_is_refused(client: AsyncClient) -> None:
    res = await client.post(
        CLUSTERS,
        json={"collection_id": str(uuid.uuid4()), "molecule_ids": [str(uuid.uuid4())]},
    )

    assert res.status_code == 422


@pytest.mark.asyncio
async def test_a_threshold_outside_the_range_is_refused(client: AsyncClient) -> None:
    res = await client.post(
        CLUSTERS,
        json={"molecule_ids": [str(uuid.uuid4()), str(uuid.uuid4())], "threshold": 1.5},
    )

    assert res.status_code == 422


@pytest.mark.asyncio
async def test_a_viewer_can_cluster(viewer_client: AsyncClient, client: AsyncClient) -> None:
    """Clustering is a read; it must not need write rights."""
    ids = [await _register(client, smi, f"view-{i}") for i, smi in enumerate(SERIES_A)]

    res = await viewer_client.post(CLUSTERS, json={"molecule_ids": ids})

    assert res.status_code == 200, res.text
    assert len(res.json()["result"]["clusters"]) == 2
