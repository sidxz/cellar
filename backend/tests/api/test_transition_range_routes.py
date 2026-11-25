"""API tests: changing a transition's range, and asking first what a change would do.

The run comes from tests.api.test_melting_steps_routes: its reference sits at 36.6 and 71.3 °C,
read by Main (50 to 85) and Lower (25 to 50) on an active protocol.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.api.test_melting_steps_routes import _analysis, _setup, _sql, _window
from tests.fakes.fake_auth import FakeAuth


async def _protocol_id(sf: async_sessionmaker[AsyncSession], run_id: uuid.UUID) -> uuid.UUID:
    return (await _sql(sf, "SELECT protocol_id FROM runs WHERE id = :id", id=run_id)).scalar_one()


async def _preview(
    client: AsyncClient, pid: uuid.UUID, low: float, high: float, **params: Any
) -> dict[str, Any]:
    resp = await client.get(
        f"/api/v1/protocols/{pid}/temperature-windows/Main/range-change",
        params={"low": low, "high": high} | params,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def test_change_moves_both_readouts_and_recalculates_the_open_run(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession], fake_auth: FakeAuth
) -> None:
    s, _ = await _setup(client, session_factory, fake_auth.workspace_id)
    pid = await _protocol_id(session_factory, s.run_id)

    resp = await client.patch(
        f"/api/v1/protocols/{pid}/temperature-windows/Main", json={"low": 60.0, "high": 85.0}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["runs_recalculated"] == 1
    limits = {
        (rd["melt_config"]["low"], rd["melt_config"]["high"])
        for rd in body["protocol"]["readout_definitions"]
        if rd["melt_config"] and rd["melt_config"]["window"] == "Main"
    }
    assert limits == {(60.0, 85.0)}
    main = _window(await _analysis(client, s.run_id), "Main")
    assert (main["low"], main["reference_tm"]) == (60.0, 71.3)


@pytest.mark.parametrize("signed_off", ["status = 'approved'", "is_locked = true"])
async def test_change_is_refused_once_an_approved_or_locked_run_has_values(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    fake_auth: FakeAuth,
    signed_off: str,
) -> None:
    s, _ = await _setup(client, session_factory, fake_auth.workspace_id)
    pid = await _protocol_id(session_factory, s.run_id)
    await _sql(session_factory, f"UPDATE runs SET {signed_off} WHERE id = :id", id=s.run_id)

    preview = await _preview(client, pid, 60.0, 85.0)
    assert preview["allowed"] is False
    assert "new protocol version" in preview["refusal"]
    resp = await client.patch(
        f"/api/v1/protocols/{pid}/temperature-windows/Main", json={"low": 60.0, "high": 85.0}
    )
    assert resp.status_code == 409, resp.text
    assert "new protocol version" in resp.text


async def test_preview_counts_runs_that_would_lose_delta_tm(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession], fake_auth: FakeAuth
) -> None:
    s, _ = await _setup(client, session_factory, fake_auth.workspace_id)
    pid = await _protocol_id(session_factory, s.run_id)

    # 20 to 85 holds both of the reference's transitions: no single Tm, so no ΔTm.
    assert await _preview(client, pid, 20.0, 85.0) == {
        "allowed": True,
        "refusal": None,
        "runs_recalculated": 1,
        "runs_losing_delta_tm": 1,
    }
    # 55 to 90 still holds 71.3 alone.
    assert (await _preview(client, pid, 55.0, 90.0))["runs_losing_delta_tm"] == 0
    # Asked from the run itself: it is not one of the "other" runs.
    assert await _preview(client, pid, 20.0, 85.0, run_id=str(s.run_id)) == {
        "allowed": True,
        "refusal": None,
        "runs_recalculated": 0,
        "runs_losing_delta_tm": 0,
    }


async def test_preview_ignores_runs_without_a_reference(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession], fake_auth: FakeAuth
) -> None:
    s, _ = await _setup(client, session_factory, fake_auth.workspace_id)
    pid = await _protocol_id(session_factory, s.run_id)
    await _sql(
        session_factory,
        "UPDATE wells SET well_type = 'sample' WHERE well_type = 'reference' "
        "AND plate_id IN (SELECT id FROM plates WHERE run_id = :id)",
        id=s.run_id,
    )
    got = await _preview(client, pid, 20.0, 85.0)
    assert (got["runs_recalculated"], got["runs_losing_delta_tm"]) == (1, 0)


async def test_unknown_transition_is_404(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession], fake_auth: FakeAuth
) -> None:
    s, _ = await _setup(client, session_factory, fake_auth.workspace_id)
    pid = await _protocol_id(session_factory, s.run_id)
    resp = await client.patch(
        f"/api/v1/protocols/{pid}/temperature-windows/Nope", json={"low": 60.0, "high": 85.0}
    )
    assert resp.status_code == 404, resp.text


async def test_analysis_says_how_many_other_runs_already_have_delta_tm(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession], fake_auth: FakeAuth
) -> None:
    from cellar.infrastructure.persistence.unit_of_work import AsyncUnitOfWork
    from tests.fixtures.dose_response_curves import _insert_run

    s, analysis = await _setup(client, session_factory, fake_auth.workspace_id)
    assert analysis["other_runs_with_delta_tm"] == 0  # its own values don't count
    pid = await _protocol_id(session_factory, s.run_id)
    second = uuid.uuid4()
    uow = AsyncUnitOfWork(session_factory)
    async with uow:
        await _insert_run(uow, second, pid, fake_auth.workspace_id)
        await uow.commit()
    assert (await _analysis(client, second))["other_runs_with_delta_tm"] == 1
