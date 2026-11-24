"""API: a calculated readout worked out for each well, with the plate's control averages."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.api._protocols import protocol_body
from tests.fakes.fake_auth import FakeAuth
from tests.integration import _screening_seed as seed

DELTA_TM = {
    "name": "ΔTm",
    "data_type": "numeric",
    "unit": "°C",
    "is_calculated": True,
    "calculation_formula": "[Tm] - neg_mean([Tm])",
    "calculation_scope": "well",
    "display_order": 1,
}
TM = {"name": "Tm", "data_type": "numeric", "unit": "°C", "display_order": 0}


async def _draft(client: AsyncClient, readouts: list[dict[str, Any]]) -> dict[str, Any]:
    resp = await client.post(
        "/api/v1/protocols", json=await protocol_body(client, readout_definitions=readouts)
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _scopes(protocol: dict[str, Any]) -> dict[str, str]:
    return {rd["name"]: rd["calculation_scope"] for rd in protocol["readout_definitions"]}


async def test_a_protocol_is_created_with_a_per_well_readout(client: AsyncClient) -> None:
    protocol = await _draft(client, [TM, DELTA_TM])
    assert _scopes(protocol) == {"Tm": "compound", "ΔTm": "well"}


async def test_adding_a_per_well_readout(client: AsyncClient) -> None:
    protocol = await _draft(client, [TM])
    resp = await client.post(
        f"/api/v1/protocols/{protocol['id']}/readout-definitions", json=DELTA_TM
    )
    assert resp.status_code == 201, resp.text
    assert _scopes(resp.json())["ΔTm"] == "well"


async def test_a_control_average_needs_the_well_scope(client: AsyncClient) -> None:
    protocol = await _draft(client, [TM])
    body = {**DELTA_TM, "calculation_scope": "compound"}
    resp = await client.post(f"/api/v1/protocols/{protocol['id']}/readout-definitions", json=body)
    assert resp.status_code == 422, resp.text
    assert "for each well" in resp.text


async def test_a_per_well_formula_naming_an_unknown_readout_is_refused(
    client: AsyncClient,
) -> None:
    protocol = await _draft(client, [TM])
    body = {**DELTA_TM, "calculation_formula": "[Tmm] - neg_mean([Tmm])"}
    resp = await client.post(f"/api/v1/protocols/{protocol['id']}/readout-definitions", json=body)
    assert resp.status_code == 422, resp.text
    assert "Tmm" in resp.text


async def test_the_scope_of_a_readout_in_use_changes_only_in_a_new_version(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    fake_auth: FakeAuth,
) -> None:
    ws = fake_auth.workspace_id
    async with session_factory() as s, s.begin():
        pid = await seed.protocol(s, ws)
        signal = await seed.readout_def(s, pid, name="Signal")
        doubled = await seed.readout_def(s, pid, name="Doubled")
        await s.execute(
            sa.text(
                "UPDATE readout_definitions SET is_calculated = true, "
                "calculation_formula = '[Signal] * 2' WHERE id = :id"
            ),
            {"id": doubled},
        )
        run = await seed.run(s, ws, pid, date(2026, 11, 2))
        await seed.readout(s, ws, run, signal, uuid.uuid4(), 1.0)
        await seed.readout(s, ws, run, doubled, uuid.uuid4(), 2.0)
    resp = await client.put(
        f"/api/v1/protocols/{pid}/readout-definitions/{doubled}",
        json={"calculation_scope": "well"},
    )
    assert resp.status_code == 409, resp.text
    assert "calculation_scope" in resp.text
