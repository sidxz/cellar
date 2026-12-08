"""API: an API key cannot be reached through another key's name, in any workspace.

Runs the real Infisical adapter against an in-memory stand-in for its server, so
a key name is followed all the way to the address it would hit.
"""

from __future__ import annotations

import json
import uuid

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from cellar.domain.shared.secret_provider import SecretProvider
from cellar.infrastructure.secrets.infisical_provider import InfisicalSecretProvider
from tests.api.conftest import _create_test_app
from tests.fakes.fake_auth import FakeAuth

KEYS = "/api/v1/api-keys"
RAW = "/api/v3/secrets/raw/"


class _FakeInfisical:
    """Stores secrets by the path a request really lands on; deletes need a JSON body."""

    def __init__(self) -> None:
        self.secrets: dict[str, str] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/universal-auth/login"):
            return httpx.Response(200, json={"accessToken": "tok"})
        if not path.startswith(RAW):
            return httpx.Response(404)
        name = path.removeprefix(RAW)
        body = json.loads(request.content or b"{}")
        if request.method == "DELETE" and "workspaceId" not in body:
            return httpx.Response(422)
        if request.method != "POST" and name not in self.secrets:
            return httpx.Response(404)
        if request.method in ("POST", "PATCH"):
            self.secrets[name] = body["secretValue"]
        elif request.method == "DELETE":
            del self.secrets[name]
        return httpx.Response(200, json={"secret": {"secretValue": self.secrets.get(name)}})


@pytest.fixture
def infisical() -> _FakeInfisical:
    return _FakeInfisical()


@pytest.fixture
async def admin_of(database_url, _run_migrations, infisical):  # type: ignore[no-untyped-def]
    """A client signed in as an admin of the given workspace; all share one key store."""
    opened = []

    async def _open(workspace_id: uuid.UUID) -> AsyncClient:
        provider = InfisicalSecretProvider(
            base_url="http://infisical.test",
            client_id="cid",
            client_secret="cs",
            project_id="proj",
            client=AsyncClient(transport=httpx.MockTransport(infisical)),
        )
        app = _create_test_app(
            database_url,
            FakeAuth(role="admin", workspace_id=workspace_id),
            overrides={SecretProvider: provider},
        )
        client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        opened.append((client, app))
        return client

    yield _open
    for client, app in opened:
        await client.aclose()
        await app.state.container[AsyncEngine].dispose()


def _key(name: str, secret: str) -> dict[str, str]:
    return {"key_name": name, "label": "CDD Vault", "secret_value": secret}


async def test_a_crafted_name_cannot_replace_another_workspaces_key(admin_of, infisical) -> None:
    victim_ws = uuid.uuid4()
    victim, attacker = await admin_of(victim_ws), await admin_of(uuid.uuid4())
    assert (await victim.post(KEYS, json=_key("cdd_vault", "victim-key"))).status_code == 201

    crafted = f"x/../{str(victim_ws).replace('-', '_')}_cdd_vault"
    resp = await attacker.post(KEYS, json=_key(crafted, "attacker-key"))

    assert list(infisical.secrets.values()) == ["victim-key"]
    assert resp.status_code == 422, resp.text
    assert "letters, numbers, hyphens and underscores" in resp.json()["message"]
    assert (await attacker.get(KEYS)).json() == []


async def test_a_data_source_cannot_point_at_another_workspaces_key(admin_of) -> None:
    attacker = await admin_of(uuid.uuid4())
    body = {
        "name": "vault",
        "source_type": "cdd_vault",
        "config": {"vault_id": "42"},
        "api_key_name": "cdd_vault",
    }
    crafted = {"api_key_name": "x/../other_cdd_vault"}

    refused = await attacker.post("/api/v1/data-sources", json=body | crafted)
    assert refused.status_code == 422, refused.text

    saved = (await attacker.post("/api/v1/data-sources", json=body)).json()
    changed = await attacker.patch(f"/api/v1/data-sources/{saved['id']}", json=crafted)
    assert changed.status_code == 422, changed.text


async def test_deleting_a_key_removes_it_and_its_secret(admin_of, infisical) -> None:
    admin, neighbour = await admin_of(uuid.uuid4()), await admin_of(uuid.uuid4())
    created = (await admin.post(KEYS, json=_key("cdd_vault", "mine"))).json()
    await neighbour.post(KEYS, json=_key("cdd_vault", "theirs"))

    resp = await admin.delete(f"{KEYS}/{created['id']}")

    assert resp.status_code == 204, resp.text
    assert (await admin.get(KEYS)).json() == []
    assert list(infisical.secrets.values()) == ["theirs"]


async def test_a_crafted_name_saved_before_the_rule_is_harmless_and_removable(
    admin_of, infisical, database_url
) -> None:
    victim_ws = uuid.uuid4()
    victim, attacker = await admin_of(victim_ws), await admin_of(uuid.uuid4())
    await victim.post(KEYS, json=_key("cdd_vault", "victim-key"))
    old = (await attacker.post(KEYS, json=_key("old_row", "attacker-key"))).json()
    crafted = f"x/../{str(victim_ws).replace('-', '_')}_cdd_vault"
    engine = create_async_engine(database_url)
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE external_api_keys SET key_name = :name WHERE id = :id"),
            {"name": crafted, "id": old["id"]},
        )
    await engine.dispose()

    changed = await attacker.patch(f"{KEYS}/{old['id']}", json={"secret_value": "evil"})
    removed = await attacker.delete(f"{KEYS}/{old['id']}")

    assert changed.status_code == 422, changed.text
    assert removed.status_code == 204, removed.text
    assert (await attacker.get(KEYS)).json() == []
    assert "victim-key" in infisical.secrets.values()
    assert "evil" not in infisical.secrets.values()


@pytest.mark.parametrize("similar", ["cdd-vault", "CDD_VAULT", "Cdd-Vault"])
async def test_names_the_key_store_cannot_tell_apart_are_one_name(
    admin_of, infisical, similar
) -> None:
    """Both rows would share one secret: saving either replaces it, deleting either loses it."""
    admin = await admin_of(uuid.uuid4())
    await admin.post(KEYS, json=_key("cdd_vault", "first"))

    resp = await admin.post(KEYS, json=_key(similar, "second"))

    assert list(infisical.secrets.values()) == ["first"]
    assert resp.status_code == 409, resp.text
    assert "cdd_vault" in resp.json()["message"]
    assert [k["key_name"] for k in (await admin.get(KEYS)).json()] == ["cdd_vault"]
