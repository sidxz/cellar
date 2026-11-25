"""Migration 121 turns each workspace's untouched shipped thermal shift form into a transition."""

from __future__ import annotations

import importlib.util
import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

_M121 = Path(__file__).parents[2] / "alembic" / "versions" / "121_protocol_form_transitions.py"

# The readout the 2026-10-08 form shipped, exactly as asdict() stored it.
_OLD = [
    {
        "name": "ΔTm",
        "data_type": "numeric",
        "unit": "°C",
        "aggregation": "none",
        "normalization": "none",
        "is_calculated": False,
        "calculation_formula": None,
        "pick_list_values": None,
        "dose_response_config": None,
    }
]
_UNFOLDING = [
    {
        "window": "Unfolding",
        "channel_key": "ratio",
        "low": 20.0,
        "high": 95.0,
        "measures": ["tm", "delta_tm"],
    }
]


@pytest.fixture
async def conn(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    async with engine.connect() as c:
        outer = await c.begin()
        yield c
        await outer.rollback()


async def _form(conn: AsyncConnection, name: str, readouts: list[dict]) -> uuid.UUID:
    fid = uuid.uuid4()
    await conn.execute(
        sa.text(
            "INSERT INTO protocol_forms (id, workspace_id, name, readout_templates, version, "
            "created_at, updated_at) VALUES (:id, :ws, :name, CAST(:r AS jsonb), 1, now(), now())"
        ),
        {"id": fid, "ws": uuid.uuid4(), "name": name, "r": json.dumps(readouts)},
    )
    return fid


async def test_migration_121_rewrites_only_the_untouched_shipped_thermal_form(
    conn: AsyncConnection,
) -> None:
    shipped = await _form(conn, "Thermal shift (ΔTm)", _OLD)
    edited = await _form(conn, "Thermal shift (ΔTm)", [_OLD[0] | {"aggregation": "mean"}])
    other = await _form(conn, "Kd", [_OLD[0] | {"name": "Kd", "unit": "µM"}])

    spec = importlib.util.spec_from_file_location(_M121.stem, _M121)
    assert spec is not None and spec.loader is not None
    m121 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m121)

    def up(sync_conn):  # type: ignore[no-untyped-def]
        with Operations.context(MigrationContext.configure(sync_conn)):
            m121.rewrite_shipped_thermal_forms()

    await conn.run_sync(up)
    rows = await conn.execute(
        sa.text(
            "SELECT id, readout_templates, transition_templates FROM protocol_forms "
            "WHERE id IN (:a, :b, :c)"
        ),
        {"a": shipped, "b": edited, "c": other},
    )
    got = {r[0]: (r[1], r[2]) for r in rows}
    assert got[shipped] == ([], _UNFOLDING)
    assert got[edited] == ([_OLD[0] | {"aggregation": "mean"}], [])
    assert got[other] == ([_OLD[0] | {"name": "Kd", "unit": "µM"}], [])
