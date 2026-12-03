"""API tests for molecule registration and CRUD endpoints."""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient


@pytest.fixture
def org_id(workspace_id: uuid.UUID) -> uuid.UUID:
    """Pre-created organization ID for molecule registration."""
    return uuid.uuid4()


@pytest.fixture
async def seed_org(client: AsyncClient, org_id: uuid.UUID) -> uuid.UUID:
    """Create an organization so molecules can reference it."""
    resp = await client.post(
        "/api/v1/organizations",
        json={
            "name": "TestOrg",
            "org_type": "internal",
        },
    )
    assert resp.status_code == 201
    return resp.json()["id"]


class TestRegisterMolecule:
    async def test_register_disclosed_molecule(
        self, client: AsyncClient, seed_org: str
    ) -> None:
        resp = await client.post(
            "/api/v1/molecules",
            json={
                "name": "Aspirin",
                "smiles": "CC(=O)Oc1ccccc1C(=O)O",
                "molecule_type": "small_molecule",
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["is_new"] is True
        mol = data["molecule"]
        assert mol["name"] == "Aspirin"
        assert mol["structure_status"] == "disclosed"
        assert mol["structure"]["smiles"] is not None
        assert mol["structure"]["inchi_key"] is not None
        assert mol["descriptors"]["molecular_weight"] > 0

    async def test_register_undisclosed_molecule(
        self, client: AsyncClient, seed_org: str
    ) -> None:
        resp = await client.post(
            "/api/v1/molecules",
            json={
                "name": "Partner Compound X",
                "molecule_type": "small_molecule",
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["is_new"] is True
        mol = data["molecule"]
        assert mol["structure_status"] == "undisclosed"
        assert mol["structure"] is None
        assert mol["descriptors"] is None

    async def test_register_invalid_smiles(
        self, client: AsyncClient, seed_org: str
    ) -> None:
        resp = await client.post(
            "/api/v1/molecules",
            json={
                "name": "Bad Molecule",
                "smiles": "not_valid_smiles",
                "molecule_type": "small_molecule",
            },
        )
        assert resp.status_code == 422 or resp.status_code == 400

    async def test_register_with_external_ids(
        self, client: AsyncClient, seed_org: str
    ) -> None:
        resp = await client.post(
            "/api/v1/molecules",
            json={
                "name": "Ibuprofen",
                "smiles": "CC(C)Cc1ccc(cc1)C(C)C(O)=O",
                "molecule_type": "small_molecule",
                "external_ids": [
                    {"identifier": "CAS-15687-27-1", "identifier_type": "cas_number"},
                ],
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        # The name is auto-promoted to a "custom" identifier alongside the explicit CAS.
        identifiers = {(i["identifier"], i["identifier_type"]) for i in data["molecule"]["identifiers"]}
        assert ("CAS-15687-27-1", "cas_number") in identifiers
        assert ("Ibuprofen", "custom") in identifiers

    async def test_duplicate_inchi_key_returns_existing(
        self, client: AsyncClient, seed_org: str
    ) -> None:
        # Register first
        resp1 = await client.post(
            "/api/v1/molecules",
            json={
                "name": "Aspirin",
                "smiles": "CC(=O)Oc1ccccc1C(=O)O",
            },
        )
        assert resp1.status_code == 201
        assert resp1.json()["is_new"] is True

        # Register again with same SMILES
        resp2 = await client.post(
            "/api/v1/molecules",
            json={
                "name": "Aspirin again",
                "smiles": "CC(=O)Oc1ccccc1C(=O)O",
            },
        )
        assert resp2.status_code == 201
        assert resp2.json()["is_new"] is False
        assert resp2.json()["molecule"]["id"] == resp1.json()["molecule"]["id"]


class TestListMolecules:

    async def test_list_empty_workspace(self, client: AsyncClient) -> None:
        resp = await client.get("/api/v1/molecules")
        assert resp.status_code == 200
        data = resp.json()
        assert data["items"] == []
        assert data["next_cursor"] is None

    async def test_list_is_newest_registered_first_and_pages_on(
        self, client: AsyncClient, seed_org: str
    ) -> None:
        for name, smiles in (("First", "CCO"), ("Second", "CCCO"), ("Third", "CCCCO")):
            resp = await client.post(
                "/api/v1/molecules",
                json={"name": name, "smiles": smiles, "originating_org_id": seed_org},
            )
            assert resp.status_code == 201, resp.text

        whole = (await client.get("/api/v1/molecules")).json()
        assert [m["name"] for m in whole["items"]] == ["Third", "Second", "First"]

        # One at a time, the cursor walks the same order to the end.
        names, cursor = [], None
        while True:
            params = {"limit": 1, **({"cursor": cursor} if cursor else {})}
            page = (await client.get("/api/v1/molecules", params=params)).json()
            names += [m["name"] for m in page["items"]]
            cursor = page["next_cursor"]
            if not cursor:
                break
        assert names == ["Third", "Second", "First"]


class TestListMoleculesByIds:
    async def test_bulk_by_ids_returns_matching_molecules(
        self, client: AsyncClient, seed_org: str
    ) -> None:
        """GET /api/v1/molecules?ids=<csv> returns exactly the requested molecules."""
        resp1 = await client.post(
            "/api/v1/molecules",
            json={"name": "Mol-BulkA", "smiles": "C", "originating_org_id": seed_org},
        )
        resp2 = await client.post(
            "/api/v1/molecules",
            json={"name": "Mol-BulkB", "smiles": "CC", "originating_org_id": seed_org},
        )
        # Third molecule that should NOT appear in results
        resp3 = await client.post(
            "/api/v1/molecules",
            json={"name": "Mol-BulkC", "smiles": "CCC", "originating_org_id": seed_org},
        )
        id1 = resp1.json()["molecule"]["id"]
        id2 = resp2.json()["molecule"]["id"]
        id3 = resp3.json()["molecule"]["id"]

        resp = await client.get("/api/v1/molecules", params={"ids": f"{id1},{id2}"})
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert "items" in data
        returned_ids = {m["id"] for m in data["items"]}
        assert returned_ids == {id1, id2}
        assert id3 not in returned_ids
        assert data["next_cursor"] is None

    async def test_bulk_by_ids_workspace_scoped(self, client: AsyncClient, seed_org: str) -> None:
        """An unknown (or wrong-workspace) id in the csv is silently omitted."""
        resp = await client.post(
            "/api/v1/molecules",
            json={"name": "Mol-Scope", "smiles": "c1ccccc1", "originating_org_id": seed_org},
        )
        real_id = resp.json()["molecule"]["id"]
        fake_id = str(uuid.uuid4())

        resp2 = await client.get("/api/v1/molecules", params={"ids": f"{real_id},{fake_id}"})
        assert resp2.status_code == 200, resp2.text
        returned_ids = {m["id"] for m in resp2.json()["items"]}
        assert real_id in returned_ids
        assert fake_id not in returned_ids


class TestGetMolecule:

    async def test_get_not_found(self, client: AsyncClient) -> None:
        resp = await client.get(f"/api/v1/molecules/{uuid.uuid4()}")
        assert resp.status_code == 404


class TestUpdateMolecule:
    async def test_update_lifecycle_stage(
        self, client: AsyncClient, seed_org: str
    ) -> None:
        reg_resp = await client.post(
            "/api/v1/molecules",
            json={
                "name": "Test Mol",
                "smiles": "CCCC",
            },
        )
        mol_id = reg_resp.json()["molecule"]["id"]

        resp = await client.patch(
            f"/api/v1/molecules/{mol_id}",
            json={"lifecycle_stage": "active"},
        )
        assert resp.status_code == 200
        assert resp.json()["lifecycle_stage"] == "active"


# ---------------------------------------------------------------------------
# POST /api/v1/molecules/test-counts
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestMoleculeTestCounts:
    async def test_empty_body_returns_empty(self, client: AsyncClient) -> None:
        resp = await client.post(
            "/api/v1/molecules/test-counts",
            json={"molecule_ids": []},
        )
        assert resp.status_code == 200
        assert resp.json()["counts"] == {}

    async def test_untested_molecule_returns_zero(
        self, client: AsyncClient, workspace_id: uuid.UUID
    ) -> None:
        mol_id = uuid.uuid4()
        resp = await client.post(
            "/api/v1/molecules/test-counts",
            json={"molecule_ids": [str(mol_id)]},
        )
        assert resp.status_code == 200
        assert resp.json()["counts"][str(mol_id)] == 0
