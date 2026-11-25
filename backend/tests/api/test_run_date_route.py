"""PATCH /runs/{id} changes the date of an open run; a completed run keeps its date."""

from __future__ import annotations

from httpx import AsyncClient

from tests.api.test_run_plate_links import _mk_run


async def test_patch_changes_the_date_of_a_draft_run(client: AsyncClient) -> None:
    run_id = await _mk_run(client)
    resp = await client.patch(f"/api/v1/runs/{run_id}", json={"run_date": "2026-11-02"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["run_date"] == "2026-11-02"


async def test_patch_refuses_a_completed_runs_date(client: AsyncClient) -> None:
    run_id = await _mk_run(client)
    assert (await client.post(f"/api/v1/runs/{run_id}/start")).status_code == 200
    assert (await client.post(f"/api/v1/runs/{run_id}/complete", json={})).status_code == 200
    resp = await client.patch(f"/api/v1/runs/{run_id}", json={"run_date": "2026-11-02"})
    assert resp.status_code == 409, resp.text
