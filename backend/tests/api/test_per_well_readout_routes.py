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
    "aggregation": "mean",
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


async def test_recompute_works_out_delta_tm_per_well_and_says_which_plate_lacked_dmso(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    fake_auth: FakeAuth,
) -> None:
    ws = fake_auth.workspace_id
    protocol = await _draft(client, [TM, DELTA_TM])
    tm = next(rd["id"] for rd in protocol["readout_definitions"] if rd["name"] == "Tm")
    async with session_factory() as s, s.begin():
        run = await seed.run(s, ws, uuid.UUID(protocol["id"]), date(2026, 11, 24))
        one = await seed.plate(s, run, 1, format="96")
        two = await seed.plate(s, run, 2, format="96")
        cells = [(one, "A", 1, "negative_control", 57.0), (one, "A", 2, "negative_control", 57.4)]
        cells += [(one, "B", 1, "sample", 63.6), (two, "A", 1, "sample", 60.0)]
        sample = None
        for plate, row, col, role, value in cells:
            well = await seed.well(s, plate, row, col, well_type=role)
            mol = uuid.uuid4() if role == "sample" else None
            await seed.readout(s, ws, run, uuid.UUID(tm), mol, value, well_id=well)  # type: ignore[arg-type]
            if (plate, row, col) == (one, "B", 1):
                sample = well
    resp = await client.post(f"/api/v1/runs/{run}/recompute")
    assert resp.status_code == 200, resp.text
    assert (
        "ΔTm: plate 2 has no negative-control wells with Tm; no ΔTm there."
        in (resp.json()["fit_warnings"])
    )
    async with session_factory() as s:
        got = (
            await s.execute(
                sa.text(
                    "SELECT value_numeric FROM readout_data rd "
                    "JOIN readout_definitions d ON d.id = rd.readout_definition_id "
                    "WHERE rd.well_id = :w AND d.name = 'ΔTm'"
                ),
                {"w": sample},
            )
        ).scalar_one()
    assert abs(got - 6.4) < 1e-9


async def test_a_misspelt_readout_inside_a_control_average_is_refused(client: AsyncClient) -> None:
    protocol = await _draft(client, [TM])
    body = {**DELTA_TM, "calculation_formula": "[Tm] - neg_mean([TM])"}
    resp = await client.post(f"/api/v1/protocols/{protocol['id']}/readout-definitions", json=body)
    assert resp.status_code == 422, resp.text
    assert "TM" in resp.text


async def test_creating_a_protocol_refuses_a_per_well_formula_naming_no_readout(
    client: AsyncClient,
) -> None:
    body = await protocol_body(
        client, readout_definitions=[TM, {**DELTA_TM, "calculation_formula": "[Tmm] - 1"}]
    )
    resp = await client.post("/api/v1/protocols", json=body)
    assert resp.status_code == 422, resp.text
    assert "Tmm" in resp.text


def _bests(protocol: dict[str, Any]) -> dict[str, str | None]:
    return {rd["name"]: rd["best_direction"] for rd in protocol["readout_definitions"]}


async def test_a_readout_is_created_and_added_with_its_best_value(client: AsyncClient) -> None:
    protocol = await _draft(client, [TM, {**DELTA_TM, "best_direction": "magnitude"}])
    assert _bests(protocol) == {"Tm": None, "ΔTm": "magnitude"}
    resp = await client.post(
        f"/api/v1/protocols/{protocol['id']}/readout-definitions",
        json={"name": "Signal", "data_type": "numeric", "best_direction": "low"},
    )
    assert resp.status_code == 201, resp.text
    assert _bests(resp.json())["Signal"] == "low"


async def test_the_best_value_of_a_readout_in_use_changes_without_a_new_version(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    fake_auth: FakeAuth,
) -> None:
    ws = fake_auth.workspace_id
    async with session_factory() as s, s.begin():
        pid = await seed.protocol(s, ws)
        signal = await seed.readout_def(s, pid, name="Signal")
        run = await seed.run(s, ws, pid, date(2026, 11, 2))
        await seed.readout(s, ws, run, signal, uuid.uuid4(), 1.0)
    resp = await client.put(
        f"/api/v1/protocols/{pid}/readout-definitions/{signal}",
        json={"best_direction": "magnitude"},
    )
    assert resp.status_code == 200, resp.text
    assert _bests(resp.json())["Signal"] == "magnitude"
