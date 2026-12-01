"""A dose-response search condition reads reported endpoints where no curve answers.

Rule D1, as the search cell shows it: a compound with a curve on the readout in scope is
read from its curves; one without is read from its reported endpoints (well-less summary
values on the readout), bounds kept as bounds.
"""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from cellar.infrastructure.persistence.sqlalchemy.chemical_registration.molecule_reader import (
    SQLAlchemyMoleculeReader,
)
from tests.integration import _screening_seed as seed

pytestmark = pytest.mark.asyncio


async def _matches(session_factory, workspace_id, world, **where) -> set[uuid.UUID]:
    criterion = {
        "type": "activity",
        "protocol_id": str(world["p"]),
        "where": [{"source": "dr_curve", "readout_definition_id": str(world["dr"]), **where}],
    }
    reader = SQLAlchemyMoleculeReader(session_factory)
    query = {"logic": "and", "criteria": [criterion]}
    found = {m.id for m in await reader.search_by_query(workspace_id, query)}
    assert await reader.count_by_query(workspace_id, query) == len(found)
    return {name for name, mol in world.items() if mol in found}


@pytest.fixture
async def world(uow, workspace_id):
    """CC50: `reported` = 9 and `censored` = ">50" (summary values only); `fitted` has a
    curve at 20 and a summary 5 the curve must win over; `rejected` has a summary 3 in a
    rejected run."""
    ws = workspace_id
    async with uow:
        s = uow.session
        o = await seed.org(s, ws)
        mols = {
            name: await seed.molecule(s, ws, o, name, **seed.descriptors(300.0))
            for name in ("reported", "censored", "fitted", "rejected")
        }
        p = await seed.protocol(s, ws)
        dr = await seed.readout_def(s, p, name="CC50", data_type="dose_response", unit="uM")
        ok = await seed.run(s, ws, p, date(2026, 11, 1))
        bad = await seed.run(s, ws, p, date(2026, 11, 2), status="rejected")
        await seed.readout(s, ws, ok, dr, mols["reported"], 9.0, wellless=True)
        await seed.readout(s, ws, ok, dr, mols["censored"], 50.0, qualifier=">", wellless=True)
        await seed.curve(s, ws, p, ok, mols["fitted"], dr, fitted_value=20.0)
        await seed.readout(s, ws, ok, dr, mols["fitted"], 5.0, wellless=True)
        await seed.readout(s, ws, bad, dr, mols["rejected"], 3.0, wellless=True)
        await uow.commit()
    return {**mols, "p": p, "dr": dr}


async def test_a_reported_endpoint_meets_a_cutoff_when_no_curve_answers(
    session_factory, workspace_id, world
):
    assert await _matches(session_factory, workspace_id, world, operator="lt", value=10) == {
        "reported"
    }


async def test_a_reported_bound_matches_only_when_certain(session_factory, workspace_id, world):
    above = await _matches(session_factory, workspace_id, world, operator="gt", value=40)
    below = await _matches(session_factory, workspace_id, world, operator="lt", value=60)
    assert above == {"censored"}
    assert below == {"reported", "fitted"}


async def test_a_secondary_intercept_never_reads_a_reported_endpoint(
    session_factory, workspace_id, world
):
    found = await _matches(
        session_factory,
        workspace_id,
        world,
        operator="lt",
        value=100,
        intercept_key={"kind": "ic", "level": 90},
    )
    assert "reported" not in found
    assert "censored" not in found
