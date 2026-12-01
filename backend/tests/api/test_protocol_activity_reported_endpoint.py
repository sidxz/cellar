"""API test: the protocol Activity summary marks a dose-response value read from
reported endpoints (a summary import, no curve) and leaves a fitted one unmarked."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from httpx import AsyncClient

from cellar.infrastructure.persistence.unit_of_work import AsyncUnitOfWork
from tests.integration import _screening_seed as seed

pytestmark = pytest.mark.asyncio


async def test_activity_summary_says_which_values_are_reported(
    client: AsyncClient, uow: AsyncUnitOfWork, workspace_id: uuid.UUID
) -> None:
    ws = workspace_id
    async with uow:
        s = uow.session
        org = await seed.org(s, ws)
        reported = await seed.molecule(s, ws, org, "reported")
        fitted = await seed.molecule(s, ws, org, "fitted")
        p = await seed.protocol(s, ws)
        rd = await seed.readout_def(s, p, name="CC50", data_type="dose_response", unit="uM")
        run = await seed.run(s, ws, p, date(2026, 11, 24), status="completed")
        await seed.readout(s, ws, run, rd, reported, 48.0, wellless=True)
        await seed.curve(s, ws, p, run, fitted, rd, fitted_value=2.0)
        await uow.commit()

    response = await client.get(f"/api/v1/protocols/{p}/activity-summary")

    assert response.status_code == 200, response.text
    by_mol = {i["molecule_id"]: i["readouts"]["CC50"] for i in response.json()["items"]}
    assert (by_mol[str(reported)]["best"], by_mol[str(reported)]["reported"]) == (48.0, True)
    assert by_mol[str(fitted)]["reported"] is False
