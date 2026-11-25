"""API tests: adding a temperature window's Tm and ΔTm readouts to a protocol."""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.api.test_instrument_import_routes import _seed
from tests.fakes.fake_auth import FakeAuth


async def _protocol_id(
    session_factory: async_sessionmaker[AsyncSession], ws: uuid.UUID
) -> uuid.UUID:
    s = await _seed(session_factory, ws)
    async with session_factory() as session:
        return (
            await session.execute(
                sa.text("SELECT protocol_id FROM runs WHERE id = :id"), {"id": s.run_id}
            )
        ).scalar_one()


def _window(**over: object) -> dict[str, object]:
    body: dict[str, object] = {
        "window": "Main",
        "channel_key": "ratio",
        "low": 50.0,
        "high": 85.0,
        "measures": ["tm", "delta_tm"],
    }
    return body | over


async def test_add_window_route_adds_two_readouts_with_melt_config(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    fake_auth: FakeAuth,
) -> None:
    protocol_id = await _protocol_id(session_factory, fake_auth.workspace_id)
    resp = await client.post(
        f"/api/v1/protocols/{protocol_id}/temperature-windows", json=_window()
    )
    assert resp.status_code == 201, resp.text

    got = (await client.get(f"/api/v1/protocols/{protocol_id}")).json()
    by_name = {rd["name"]: rd for rd in got["readout_definitions"]}
    assert by_name["Onset #1 for Ratio"]["melt_config"] is None
    for name, measure in (("Tm (Main)", "tm"), ("ΔTm (Main)", "delta_tm")):
        rd = by_name[name]
        assert (rd["unit"], rd["data_type"], rd["aggregation"]) == ("°C", "numeric", "mean")
        assert rd["melt_config"] == {
            "window": "Main",
            "measure": measure,
            "channel_key": "ratio",
            "low": 50.0,
            "high": 85.0,
            "threshold": None,
            "concentration": None,
        }
    assert {rd["name"] for rd in resp.json()["readout_definitions"]} == set(by_name)


async def test_add_window_with_bad_bounds_returns_422(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    fake_auth: FakeAuth,
) -> None:
    protocol_id = await _protocol_id(session_factory, fake_auth.workspace_id)
    url = f"/api/v1/protocols/{protocol_id}/temperature-windows"
    for body in (_window(low=85.0, high=50.0), _window(low=60.0, high=60.0), _window(measures=[])):
        resp = await client.post(url, json=body)
        assert resp.status_code == 422, resp.text

    got = (await client.get(f"/api/v1/protocols/{protocol_id}")).json()
    assert [rd["name"] for rd in got["readout_definitions"]] == ["Onset #1 for Ratio"]


async def test_viewer_cannot_add_a_window(
    viewer_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    fake_auth: FakeAuth,
) -> None:
    protocol_id = await _protocol_id(session_factory, fake_auth.workspace_id)
    resp = await viewer_client.post(
        f"/api/v1/protocols/{protocol_id}/temperature-windows", json=_window()
    )
    assert resp.status_code == 403, resp.text


async def test_update_readout_sets_and_clears_melt_config(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    fake_auth: FakeAuth,
) -> None:
    protocol_id = await _protocol_id(session_factory, fake_auth.workspace_id)
    # A window's limits change only on a draft protocol.
    async with session_factory() as session:
        await session.execute(
            sa.text("UPDATE protocols SET status = 'draft' WHERE id = :id"), {"id": protocol_id}
        )
        await session.commit()
    added = await client.post(
        f"/api/v1/protocols/{protocol_id}/temperature-windows", json=_window(measures=["tm"])
    )
    rd = next(r for r in added.json()["readout_definitions"] if r["name"] == "Tm (Main)")
    url = f"/api/v1/protocols/{protocol_id}/readout-definitions/{rd['id']}"

    moved = rd["melt_config"] | {"low": 55.0}
    resp = await client.put(url, json={"melt_config": moved})
    assert resp.status_code == 200, resp.text
    updated = next(r for r in resp.json()["readout_definitions"] if r["id"] == rd["id"])
    assert updated["melt_config"]["low"] == 55.0

    resp = await client.put(url, json={"melt_config": None})
    assert resp.status_code == 200, resp.text
    cleared = next(r for r in resp.json()["readout_definitions"] if r["id"] == rd["id"])
    assert cleared["melt_config"] is None


async def test_update_readout_with_malformed_melt_config_returns_422(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    fake_auth: FakeAuth,
) -> None:
    protocol_id = await _protocol_id(session_factory, fake_auth.workspace_id)
    async with session_factory() as session:
        await session.execute(
            sa.text("UPDATE protocols SET status = 'draft' WHERE id = :id"), {"id": protocol_id}
        )
        await session.commit()
    added = await client.post(
        f"/api/v1/protocols/{protocol_id}/temperature-windows", json=_window(measures=["tm"])
    )
    rd = next(r for r in added.json()["readout_definitions"] if r["name"] == "Tm (Main)")
    url = f"/api/v1/protocols/{protocol_id}/readout-definitions/{rd['id']}"
    good = rd["melt_config"]
    missing_low = {k: v for k, v in good.items() if k != "low"}
    for bad in (missing_low, good | {"measure": "tmax"}, good | {"high": "hot"}):
        resp = await client.put(url, json={"melt_config": bad})
        assert resp.status_code == 422, resp.text


async def test_add_window_series_values_201(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    fake_auth: FakeAuth,
) -> None:
    protocol_id = await _protocol_id(session_factory, fake_auth.workspace_id)
    url = f"/api/v1/protocols/{protocol_id}/temperature-windows"
    body = _window(
        measures=["max_delta_tm", "lowest_shift_concentration", "delta_tm_at_concentration"],
        lowest_shift_threshold=2.0,
        delta_tm_at_concentration=50.0,
    )
    resp = await client.post(url, json=body)
    assert resp.status_code == 201, resp.text
    by_name = {rd["name"]: rd for rd in resp.json()["readout_definitions"]}
    low = by_name["Lowest shifting conc. (Main, ±2 °C)"]
    assert low["melt_config"]["threshold"] == 2.0 and low["melt_config"]["concentration"] is None
    assert by_name["ΔTm at 50 µM (Main)"]["melt_config"]["concentration"] == 50.0
    assert by_name["Max ΔTm (Main)"]["melt_config"]["measure"] == "max_delta_tm"


async def test_series_parameter_must_match_its_measure_422(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    fake_auth: FakeAuth,
) -> None:
    protocol_id = await _protocol_id(session_factory, fake_auth.workspace_id)
    url = f"/api/v1/protocols/{protocol_id}/temperature-windows"
    for body in (
        _window(measures=["lowest_shift_concentration"]),
        _window(measures=["tm"], lowest_shift_threshold=2.0),
        _window(measures=["delta_tm_at_concentration"]),
        _window(measures=["tm"], delta_tm_at_concentration=50.0),
    ):
        resp = await client.post(url, json=body)
        assert resp.status_code == 422, resp.text
    got = (await client.get(f"/api/v1/protocols/{protocol_id}")).json()
    assert [rd["name"] for rd in got["readout_definitions"]] == ["Onset #1 for Ratio"]


async def test_add_window_in_other_workspace_is_404(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    protocol_id = await _protocol_id(session_factory, uuid.uuid4())
    resp = await client.post(
        f"/api/v1/protocols/{protocol_id}/temperature-windows",
        json=_window(measures=["max_delta_tm"]),
    )
    assert resp.status_code == 404, resp.text


# ---- A transition set up when the protocol is created ----


async def test_create_protocol_with_a_transition_and_no_readouts(client: AsyncClient) -> None:
    from tests.api._protocols import protocol_body

    body = await protocol_body(
        client,
        "thermal",
        readout_definitions=[],
        transitions=[_window(window="Unfolding", low=20.0, high=95.0)],
    )
    resp = await client.post("/api/v1/protocols", json=body)
    assert resp.status_code == 201, resp.text
    rds = resp.json()["readout_definitions"]
    assert [rd["name"] for rd in rds] == ["Tm (Unfolding)", "ΔTm (Unfolding)"]
    assert [rd["melt_config"]["measure"] for rd in rds] == ["tm", "delta_tm"]
    assert {(rd["melt_config"]["low"], rd["melt_config"]["high"]) for rd in rds} == {(20.0, 95.0)}


async def test_create_protocol_transition_follows_plain_readouts(client: AsyncClient) -> None:
    from tests.api._protocols import protocol_body

    body = await protocol_body(client, "thermal", transitions=[_window()])
    resp = await client.post("/api/v1/protocols", json=body)
    assert resp.status_code == 201, resp.text
    assert [(rd["name"], rd["display_order"]) for rd in resp.json()["readout_definitions"]] == [
        ("IC50", 0),
        ("Tm (Main)", 1),
        ("ΔTm (Main)", 2),
    ]


async def test_create_protocol_with_bad_transition_is_refused(client: AsyncClient) -> None:
    from tests.api._protocols import protocol_body

    for bad in (_window(low=95.0, high=20.0), _window(measures=[])):
        body = await protocol_body(client, "thermal", readout_definitions=[], transitions=[bad])
        resp = await client.post("/api/v1/protocols", json=body)
        assert resp.status_code == 422, resp.text


async def test_create_protocol_with_neither_readouts_nor_transitions_is_refused(
    client: AsyncClient,
) -> None:
    from tests.api._protocols import protocol_body

    body = await protocol_body(client, "thermal", readout_definitions=[])
    resp = await client.post("/api/v1/protocols", json=body)
    assert resp.status_code == 422, resp.text
