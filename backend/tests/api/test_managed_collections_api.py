"""A collection managed by another app (DAIKON): only that app changes its details or members.

The same write succeeds when the managing app makes it (a verified X-Service-Token, here the
acting-service dependency overridden) and is refused when ChemCellar's own client makes it.
Reads, a dry-run preview, compose, owner changes and molecule merges stay open.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from cellar.application.chemical_registration.merge_side_effect_registry import (
    MergeSideEffectRegistry,
)
from cellar.domain.shared.events import DomainEvent
from cellar.infrastructure.messaging.audit_event_handler import AuditEventHandler
from cellar.infrastructure.messaging.event_dispatcher import EventDispatcher
from cellar.infrastructure.persistence.unit_of_work import AsyncUnitOfWork
from tests.api.conftest import OTHER_ORG_ID
from tests.api.test_collections import _register_molecule

URL = "http://localhost:3002/hit-assessment/HA1"
MARK = {"managed_url": URL, "managed_label": "DAIKON"}
MANAGED = "CollectionManagedElsewhereError"


async def _managed(client: AsyncClient, acting_as, molecule_ids: list[str]) -> str:
    """A collection DAIKON made, holding these molecules."""
    acting_as("daikon")
    resp = await client.post(
        "/api/v1/collections",
        json={
            "name": f"HA-{uuid.uuid4().hex[:6]} · evolution",
            "molecule_ids": molecule_ids,
            **MARK,
        },
    )
    acting_as(None)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _members(client: AsyncClient, collection_id: str) -> set[str]:
    resp = await client.get(f"/api/v1/collections/{collection_id}/molecules")
    assert resp.status_code == 200, resp.text
    return set(resp.json())


def _writes(collection_id: str, member: str, other: str) -> dict[str, tuple[str, str, dict]]:
    """Every door that changes the collection's details or members: (method, path, body)."""
    c = f"/api/v1/collections/{collection_id}"
    return {
        "rename": ("PATCH", c, {"name": "Renamed"}),
        "delete": ("DELETE", c, None),
        "add": (
            "POST",
            f"{c}/molecules",
            {"references": [{"value": other, "ref_type": "uuid"}]},
        ),
        "remove": ("DELETE", f"{c}/molecules", {"molecule_ids": [member]}),
        "bulk": ("POST", f"{c}/molecules/bulk", {"rows": [{"row_index": 0, "name": "CCO"}]}),
    }


WRITES = ["rename", "delete", "add", "remove", "bulk"]


@pytest.fixture
async def two_molecules(client: AsyncClient) -> tuple[str, str]:
    return await _register_molecule(client, "CCO"), await _register_molecule(client, "CCN")


# ---------------------------------------------------------------------------
# Who may write
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("which", WRITES)
async def test_refused_from_chemcellar(
    client: AsyncClient, acting_as, two_molecules: tuple[str, str], which: str
) -> None:
    member, other = two_molecules
    cid = await _managed(client, acting_as, [member])
    method, path, body = _writes(cid, member, other)[which]
    response = await client.request(method, path, json=body)
    assert response.status_code == 423, response.text
    error = response.json()
    assert error["error"] == MANAGED
    assert error["message"] == "This collection is managed in DAIKON; change it there."
    assert (error["managed_by"], error["managed_label"], error["managed_url"]) == (
        "daikon",
        "DAIKON",
        URL,
    )
    assert await _members(client, cid) == {member}


@pytest.mark.parametrize("which", WRITES)
async def test_managing_app_is_not_refused(
    client: AsyncClient, acting_as, two_molecules: tuple[str, str], which: str
) -> None:
    member, other = two_molecules
    cid = await _managed(client, acting_as, [member])
    method, path, body = _writes(cid, member, other)[which]
    acting_as("daikon")
    response = await client.request(method, path, json=body)
    assert response.status_code < 300, response.text


async def test_daikon_adds_and_removes_and_chemcellar_sees_it(
    client: AsyncClient, acting_as, two_molecules: tuple[str, str]
) -> None:
    member, other = two_molecules
    cid = await _managed(client, acting_as, [member])
    acting_as("daikon")
    added = await client.post(
        f"/api/v1/collections/{cid}/molecules",
        json={"references": [{"value": other, "ref_type": "uuid"}]},
    )
    assert added.status_code == 201 and added.json()["added_count"] == 1, added.text
    removed = await client.request(
        "DELETE", f"/api/v1/collections/{cid}/molecules", json={"molecule_ids": [member]}
    )
    assert removed.status_code == 200 and removed.json()["removed_count"] == 1, removed.text
    acting_as(None)
    assert await _members(client, cid) == {other}


async def test_another_realm_app_is_refused(
    client: AsyncClient, acting_as, two_molecules: tuple[str, str]
) -> None:
    member, _ = two_molecules
    cid = await _managed(client, acting_as, [member])
    acting_as("other-app")
    response = await client.patch(f"/api/v1/collections/{cid}", json={"name": "Mine now"})
    assert response.status_code == 423 and response.json()["error"] == MANAGED


async def test_an_unmanaged_collection_is_unchanged(client: AsyncClient) -> None:
    created = await client.post("/api/v1/collections", json={"name": "My hits"})
    assert created.status_code == 201, created.text
    body = created.json()
    assert (body["managed_by"], body["managed_url"], body["managed_label"]) == (None,) * 3
    renamed = await client.patch(f"/api/v1/collections/{body['id']}", json={"name": "My leads"})
    assert renamed.status_code == 200, renamed.text
    deleted = await client.delete(f"/api/v1/collections/{body['id']}")
    assert deleted.status_code == 204, deleted.text


# ---------------------------------------------------------------------------
# What stays open on a managed collection
# ---------------------------------------------------------------------------


async def test_reads_preview_compose_and_owner_stay_open(
    client: AsyncClient, acting_as, two_molecules: tuple[str, str]
) -> None:
    member, other = two_molecules
    cid = await _managed(client, acting_as, [member])
    c = f"/api/v1/collections/{cid}"
    mine = await client.post("/api/v1/collections", json={"name": "Mine", "molecule_ids": [other]})
    assert mine.status_code == 201, mine.text

    got = await client.get(c)
    assert got.status_code == 200, got.text
    assert (got.json()["managed_by"], got.json()["managed_label"]) == ("daikon", "DAIKON")
    assert (await client.get(f"{c}/plate-groups")).status_code == 200
    preview = await client.post(
        f"{c}/molecules/preview-bulk", json={"rows": [{"row_index": 0, "name": "CCN"}]}
    )
    assert preview.status_code == 200, preview.text
    composed = await client.post(
        "/api/v1/collections/compose",
        json={
            "operation": "union",
            "collection_ids": [cid, mine.json()["id"]],
            "result_name": "Line plus mine",
        },
    )
    assert composed.status_code == 201, composed.text
    assert composed.json()["managed_by"] is None
    assert composed.json()["molecule_count"] == 2
    owner = await client.put(f"{c}/owner", json={"owner_org_id": str(OTHER_ORG_ID)})
    assert owner.status_code == 200, owner.text

    assert await _members(client, cid) == {member}


async def test_a_molecule_merge_re_points_a_managed_collection(
    client: AsyncClient,
    api_app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
    acting_as,
    two_molecules: tuple[str, str],
) -> None:
    """Merges are ChemCellar's own housekeeping and must reach a managed collection.

    Runs the merge side effects exactly as wired in the container, so this fails if a merge
    ever stops re-pointing a managed collection (a management filter, or a rewiring through
    a path that skips it).
    """
    source, target = two_molecules
    cid = await _managed(client, acting_as, [source])
    registry = api_app.state.container[MergeSideEffectRegistry]
    async with AsyncUnitOfWork(session_factory) as uow:
        await registry.execute_all(uow, uuid.UUID(source), uuid.UUID(target))
        await uow.commit()
    assert await _members(client, cid) == {target}


# ---------------------------------------------------------------------------
# Marking: on create, or later; an admin releases
# ---------------------------------------------------------------------------


async def test_create_managed_from_daikon(client: AsyncClient, acting_as) -> None:
    acting_as("daikon")
    resp = await client.post("/api/v1/collections", json={"name": "HA1 · evolution", **MARK})
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert (body["managed_by"], body["managed_url"], body["managed_label"]) == (
        "daikon",
        URL,
        "DAIKON",
    )


async def test_create_with_managed_fields_but_no_app_is_refused(client: AsyncClient) -> None:
    resp = await client.post("/api/v1/collections", json={"name": "HA1 · evolution", **MARK})
    assert resp.status_code == 422, resp.text
    listed = await client.get("/api/v1/collections")
    assert listed.json()["items"] == []


async def test_create_with_a_bad_address_is_refused(client: AsyncClient, acting_as) -> None:
    acting_as("daikon")
    resp = await client.post(
        "/api/v1/collections",
        json={
            "name": "HA1 · evolution",
            "managed_url": "javascript:alert(1)",
            "managed_label": "X",
        },
    )
    assert resp.status_code == 422, resp.text


async def test_mark_an_existing_collection_and_move_it(client: AsyncClient, acting_as) -> None:
    cid = (await client.post("/api/v1/collections", json={"name": "HA1 · evolution"})).json()["id"]
    acting_as("daikon")
    marked = await client.put(f"/api/v1/collections/{cid}/managed-by", json=MARK)
    assert marked.status_code == 200, marked.text
    assert marked.json()["managed_by"] == "daikon"

    moved_url = "http://localhost:3002/hit-assessment/HA2"
    moved = await client.put(
        f"/api/v1/collections/{cid}/managed-by",
        json={"managed_url": moved_url, "managed_label": "DAIKON"},
    )
    assert moved.status_code == 200 and moved.json()["managed_url"] == moved_url


async def test_mark_without_an_app_is_forbidden(client: AsyncClient) -> None:
    cid = (await client.post("/api/v1/collections", json={"name": "HA1 · evolution"})).json()["id"]
    resp = await client.put(f"/api/v1/collections/{cid}/managed-by", json=MARK)
    assert resp.status_code == 403, resp.text


async def test_mark_a_collection_another_app_manages_conflicts(
    client: AsyncClient, acting_as
) -> None:
    cid = await _managed(client, acting_as, [])
    acting_as("other-app")
    resp = await client.put(
        f"/api/v1/collections/{cid}/managed-by",
        json={"managed_url": "https://other.example.org/x", "managed_label": "Other"},
    )
    assert resp.status_code == 409, resp.text
    assert resp.json()["message"] == "This collection is already managed in DAIKON"


async def test_an_admin_releases_it_and_chemcellar_may_edit_again(
    client: AsyncClient,
    api_app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
    acting_as,
) -> None:
    cid = await _managed(client, acting_as, [])
    # The shared test app leaves out the audit catch-all that production's lifespan wires.
    container = api_app.state.container
    container[EventDispatcher].register(
        DomainEvent, AuditEventHandler(container[async_sessionmaker])
    )
    released = await client.post(
        f"/api/v1/collections/{cid}/release", json={"reason": "assessment closed"}
    )
    assert released.status_code == 200, released.text
    assert released.json()["managed_by"] is None

    renamed = await client.patch(f"/api/v1/collections/{cid}", json={"name": "Chemist's now"})
    assert renamed.status_code == 200, renamed.text

    async with session_factory() as s:
        reasons = (
            (
                await s.execute(
                    text("SELECT reason FROM audit_operations WHERE entity_id = :id"),
                    {"id": uuid.UUID(cid)},
                )
            )
            .scalars()
            .all()
        )
    assert "assessment closed" in reasons


async def test_a_release_needs_a_reason(client: AsyncClient, acting_as) -> None:
    cid = await _managed(client, acting_as, [])
    resp = await client.post(f"/api/v1/collections/{cid}/release", json={"reason": "  "})
    assert resp.status_code == 422, resp.text


async def test_an_editor_may_not_release(
    client: AsyncClient, editor_client: AsyncClient, acting_as
) -> None:
    cid = await _managed(client, acting_as, [])
    resp = await editor_client.post(
        f"/api/v1/collections/{cid}/release", json={"reason": "assessment closed"}
    )
    assert resp.status_code == 403, resp.text


async def test_mark_or_release_an_unknown_collection_is_not_found(
    client: AsyncClient, acting_as
) -> None:
    missing = f"/api/v1/collections/{uuid.uuid4()}"
    released = await client.post(f"{missing}/release", json={"reason": "assessment closed"})
    assert released.status_code == 404, released.text
    acting_as("daikon")
    marked = await client.put(f"{missing}/managed-by", json=MARK)
    assert marked.status_code == 404, marked.text
