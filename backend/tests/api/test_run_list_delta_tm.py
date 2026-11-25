"""The protocol's run list shows each ΔTm transition's reference Tm per thermal run."""

from __future__ import annotations

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.api.test_melting_steps_routes import _setup, _sql
from tests.fakes.fake_auth import FakeAuth


async def test_thermal_runs_list_reference_tm_per_transition(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    fake_auth: FakeAuth,
) -> None:
    s, _ = await _setup(client, session_factory, fake_auth.workspace_id)
    protocol_id = (
        await _sql(session_factory, "SELECT protocol_id FROM runs WHERE id = :id", id=s.run_id)
    ).scalar_one()
    resp = await client.get(f"/api/v1/protocols/{protocol_id}/runs")
    assert resp.status_code == 200, resp.text
    (run,) = [r for r in resp.json() if r["id"] == str(s.run_id)]
    assert run["delta_tm_summaries"] == [
        {"window": "Lower", "reference_tm": 36.6, "control_delta_tm": None},
        {"window": "Main", "reference_tm": 71.3, "control_delta_tm": None},
    ]
