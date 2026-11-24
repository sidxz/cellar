"""Tests for MoleculeActivityService.enrich_molecules — ActivityValue enrichment.

Most of the file mocks the persistence ports (curve_repo, run_repo) and
exercises the application-layer aggregation pipeline. The integration
between the aggregator + the SQL repos is covered by
``tests/integration/test_dose_response_curve_repository_find_all.py``
(Task 5) and ``tests/integration/test_run_repository_find_by_ids.py``.
"""

from __future__ import annotations

import math
import uuid
from datetime import date
from typing import Self
from unittest.mock import AsyncMock

import pytest

from cellar.application.screening.molecule_activity_service import (
    MoleculeActivityService,
)
from cellar.domain.screening_assay.activity_types import (
    AggregatedReadout,
    ReplicateStats,
    RunHeader,
    RunReadoutStats,
)
from cellar.domain.screening_assay.aggregation_types import SelectionRule, ValueQualifier
from cellar.domain.screening_assay.curve_fitting import InterceptValue
from cellar.domain.screening_assay.dose_response_config import (
    InterceptBasis,
    InterceptKind,
    InterceptSpec,
)
from cellar.domain.screening_assay.dose_response_curve import DoseResponseCurve
from cellar.domain.screening_assay.enums import CurveClass, CurveType, RunStatus
from cellar.domain.screening_assay.readout_data import ReadoutData
from cellar.domain.screening_assay.run import Run
from cellar.domain.screening_assay.run_scope import RunScope

# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

WS = uuid.uuid4()
MOL_ID = uuid.uuid4()
PROTO_ID = uuid.uuid4()
RD_ID = uuid.uuid4()


class _FakeUoW:
    is_active = True

    async def commit(self) -> list:
        return []

    async def rollback(self) -> None:
        pass

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *args: object) -> None:
        pass


def _make_curve(
    *,
    molecule_id: uuid.UUID = MOL_ID,
    protocol_id: uuid.UUID = PROTO_ID,
    readout_definition_id: uuid.UUID = RD_ID,
    curve_type: CurveType = CurveType.IC50,
    fitted_value: float = 5.2,
    hill_slope: float = -1.1,
    top: float = 100.0,
    bottom: float = 0.5,
    r_squared: float = 0.97,
    num_points: int = 8,
    curve_class: CurveClass | None = CurveClass.FULL,
    raw_data: list[dict] | None = None,
    confidence_interval_low: float | None = 3.8,
    confidence_interval_high: float | None = 7.1,
    intercept_values: list[InterceptValue] | None = None,
    run_id: uuid.UUID | None = None,
) -> DoseResponseCurve:
    return DoseResponseCurve(
        workspace_id=WS,
        molecule_id=molecule_id,
        batch_id=uuid.uuid4(),
        protocol_id=protocol_id,
        run_id=run_id or uuid.uuid4(),
        readout_definition_id=readout_definition_id,
        curve_type=curve_type,
        fitted_value=fitted_value,
        hill_slope=hill_slope,
        top=top,
        bottom=bottom,
        r_squared=r_squared,
        num_points=num_points,
        curve_class=curve_class,
        raw_data=raw_data,
        confidence_interval_low=confidence_interval_low,
        confidence_interval_high=confidence_interval_high,
        intercept_values=intercept_values,
    )


def _make_run(
    *,
    run_id: uuid.UUID,
    run_date: date,
    status: RunStatus = RunStatus.APPROVED,
    protocol_id: uuid.UUID = PROTO_ID,
    notes: str | None = None,
) -> Run:
    """Build a Run aggregate suitable as a `find_by_ids` payload row.

    Defaults to APPROVED so the aggregator's LATEST_RUN treats
    every seeded run as approved (matches the "all runs approved" common
    case in test scenarios). Override per-test when exercising mixed-status
    behavior.
    """
    return Run(
        id=run_id,
        workspace_id=WS,
        protocol_id=protocol_id,
        run_date=run_date,
        operator=uuid.uuid4(),
        status=status,
        notes=notes,
    )


def _make_intercept_value(
    *, kind: InterceptKind, level: float, label: str, value: float, at_bound: bool = False
) -> InterceptValue:
    return InterceptValue(
        spec=InterceptSpec(
            kind=kind,
            level=level,
            basis=InterceptBasis.RELATIVE_PERCENT,
            label=label,
        ),
        value=value,
        confidence_interval_low=None,
        confidence_interval_high=None,
        at_bound=at_bound,
    )


def _seed_runs(
    dates_and_values: list[tuple[date, float]],
    *,
    status: RunStatus = RunStatus.APPROVED,
    curve_class: CurveClass | None = CurveClass.FULL,
    intercept_kind: InterceptKind = InterceptKind.IC,
    intercept_level: float = 50.0,
    intercept_label: str = "IC50",
) -> tuple[list[DoseResponseCurve], dict[uuid.UUID, Run]]:
    """Build a parallel list of curves + runs for the (MOL_ID, RD_ID) cell.

    Each tuple is ``(run_date, fitted_value)``. Returns both the curve
    list (in the order given) and a ``{run_id: Run}`` dict suitable to
    pass as `run_repo.find_by_ids`'s return.

    Intercept defaults to a single IC50 spec carrying the same numeric
    value as the curve's ``fitted_value`` — keeps the resolver's
    intercept-derived scalar identical to the curve's headline, so tests
    that compare against the latest fitted_value get the right answer.
    """
    curves: list[DoseResponseCurve] = []
    runs: dict[uuid.UUID, Run] = {}
    for run_date, value in dates_and_values:
        run_id = uuid.uuid4()
        intercept = _make_intercept_value(
            kind=intercept_kind,
            level=intercept_level,
            label=intercept_label,
            value=value,
        )
        curves.append(
            _make_curve(
                fitted_value=value,
                run_id=run_id,
                curve_class=curve_class,
                intercept_values=[intercept],
            )
        )
        runs[run_id] = _make_run(run_id=run_id, run_date=run_date, status=status)
    return curves, runs


def _make_service(curve_repo=None, run_repo=None, readout_repo=None) -> MoleculeActivityService:
    protocol_repo = AsyncMock()
    # find_by_ids returns [] by default — service falls back to "uM" for
    # IC50 unit decoration. Tests that need a specific unit should override.
    protocol_repo.find_by_ids = AsyncMock(return_value=[])
    # Every readout-def in these tests belongs to PROTO_ID unless it is RD_B.
    protocol_repo.find_ids_by_readout_definition_ids = AsyncMock(
        side_effect=lambda ws, ids: {i: PROTO_B if i == RD_B else PROTO_ID for i in ids}
    )
    protocol_repo.find_effective_targets_for_protocols = AsyncMock(return_value={})

    if readout_repo is None:
        readout_repo = AsyncMock()
        # Default: no readout rows (and so no reported endpoints). The
        # molecule page's activity summary still reads pooled aggregates.
        readout_repo.find_run_stats = AsyncMock(return_value=[])
        readout_repo.find_aggregated_by_molecules = AsyncMock(return_value={})
        readout_repo.find_readout_definitions_by_names = AsyncMock(return_value={})
        readout_repo.find_by_molecule = AsyncMock(return_value=[])

    if run_repo is None:
        run_repo = AsyncMock()
        # Default: no runs registered. Tests that exercise the DR path
        # must override this so `_build_resolved_runs` can adapt curves
        # back to their owning run (run_date + status).
        run_repo.find_headers = AsyncMock(return_value={})

    return MoleculeActivityService(
        uow=_FakeUoW(),
        readout_repo=readout_repo,
        curve_repo=curve_repo or AsyncMock(),
        protocol_repo=protocol_repo,
        run_repo=run_repo,
    )


def _curve_repo_for(curves: list[DoseResponseCurve]) -> AsyncMock:
    """Build a curve_repo mock whose `find_all_curves_for_molecules` returns
    the given curves under (MOL_ID, RD_ID), sorted newest-first by run_id
    appearance — the SQL repo sorts by run_date desc, so the caller is
    expected to pass curves already sorted by run_date desc.
    """
    repo = AsyncMock()
    repo.find_all_curves_for_molecules = AsyncMock(return_value={MOL_ID: {RD_ID: list(curves)}})
    return repo


def _header(run: Run) -> RunHeader:
    return RunHeader(
        id=run.id,
        protocol_id=run.protocol_id,
        run_date=run.run_date,
        created_at=None,
        status=run.status.value,
        operator=run.operator,
        notes=run.notes,
        conditions=None,
    )


def _run_repo_for(runs: dict[uuid.UUID, Run]) -> AsyncMock:
    repo = AsyncMock()
    # Search cells read run headers; the molecule page's summary reads runs.
    repo.find_headers = AsyncMock(return_value={i: _header(r) for i, r in runs.items()})
    repo.find_by_ids = AsyncMock(return_value=dict(runs))
    return repo


# ---------------------------------------------------------------------------
# Tests — single-run behavior (curve params + intercept values).
# ---------------------------------------------------------------------------


class TestEnrichMoleculesWithCurveParams:
    """enrich_molecules populates raw_data and curve_params from DoseResponseCurve."""

    @pytest.mark.asyncio
    async def test_curve_params_and_raw_data_populated(self) -> None:
        """ActivityValue should contain condensed raw_data and full curve params."""
        raw_points = [
            {"concentration": 0.01, "response": 95.0},
            {"concentration": 0.1, "response": 80.0},
            {"concentration": 1.0, "response": 50.0},
            {"concentration": 10.0, "response": 10.0},
        ]
        run_id = uuid.uuid4()
        curve = _make_curve(raw_data=raw_points, run_id=run_id)
        runs = {run_id: _make_run(run_id=run_id, run_date=date(2026, 4, 1))}

        service = _make_service(
            curve_repo=_curve_repo_for([curve]),
            run_repo=_run_repo_for(runs),
        )
        col_spec = f"drc:{RD_ID}"

        result = await service.enrich_molecules(WS, [MOL_ID], [col_spec])

        assert MOL_ID in result
        av = result[MOL_ID][col_spec]

        # Basic fields — single-run cell, value comes from the only curve.
        assert av.value == 5.2
        assert av.unit == "uM"
        assert av.source == "dose_response"
        assert av.curve_type == "ic50"
        assert av.r_squared == 0.97
        # data_point_count now reflects the number of raw points on the
        # representative curve (4 here), not num_points from the fit.
        assert av.data_point_count == 4

        # raw_data condensed to [{x, y}]
        assert av.raw_data is not None
        assert len(av.raw_data) == 4
        assert av.raw_data[0] == {"x": 0.01, "y": 95.0}
        assert av.raw_data[3] == {"x": 10.0, "y": 10.0}

        # curve_params
        assert av.curve_params is not None
        assert av.curve_params.hill_slope == -1.1
        assert av.curve_params.top == 100.0
        assert av.curve_params.bottom == 0.5
        # num_points on CurveParams now reflects raw_data length (same
        # source of truth as data_point_count).
        assert av.curve_params.num_points == 4
        assert av.curve_params.curve_class == "full"
        assert av.curve_params.confidence_interval_low == 3.8
        assert av.curve_params.confidence_interval_high == 7.1

        # New multi-run context fields on a single-run cell
        assert av.run_count == 1
        assert av.selection_rule == SelectionRule.LATEST_RUN.value
        assert av.runs is not None and len(av.runs) == 1
        assert av.disagreement_flag is False

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("qualifier", "stored", "reported"),
        [(ValueQualifier.GT, 10.0, (10.0, ">")), (ValueQualifier.ND, math.nan, (None, "nd"))],
        ids=["above-the-doses", "nd"],
    )
    async def test_curve_params_carry_the_fitted_midpoint_beside_the_reported_value(
        self, qualifier, stored, reported
    ) -> None:
        """A thumbnail draws the sigmoid at the fit, not at the reported bound: a partial
        curve fitted at 1000 reads "> 10" (or n.d.), and its curve still sits at 1000."""
        run_id = uuid.uuid4()
        doses = [{"concentration": d, "response": 30.0} for d in (0.01, 0.1, 1.0, 10.0)]
        primary = InterceptValue(
            spec=InterceptSpec(kind=InterceptKind.IC, level=50.0),
            value=stored,
            confidence_interval_low=None,
            confidence_interval_high=None,
            at_bound=qualifier == ValueQualifier.GT,
            qualifier=qualifier,
        )
        curve = _make_curve(
            fitted_value=1000.0,
            curve_class=CurveClass.PARTIAL,
            raw_data=doses,
            intercept_values=[primary],
            run_id=run_id,
        )
        service = _make_service(
            curve_repo=_curve_repo_for([curve]),
            run_repo=_run_repo_for({run_id: _make_run(run_id=run_id, run_date=date(2026, 4, 1))}),
        )
        col_spec = f"drc:{RD_ID}"

        av = (await service.enrich_molecules(WS, [MOL_ID], [col_spec]))[MOL_ID][col_spec]

        assert (av.value, av.qualifier) == reported
        assert av.curve_params is not None
        assert av.curve_params.fitted_value == 1000.0

    @pytest.mark.asyncio
    async def test_curve_without_raw_data(self) -> None:
        """When raw_data is empty/None, raw_data on ActivityValue is None."""
        run_id = uuid.uuid4()
        curve = _make_curve(raw_data=None, run_id=run_id)
        runs = {run_id: _make_run(run_id=run_id, run_date=date(2026, 4, 1))}

        service = _make_service(
            curve_repo=_curve_repo_for([curve]),
            run_repo=_run_repo_for(runs),
        )
        col_spec = f"drc:{RD_ID}"

        result = await service.enrich_molecules(WS, [MOL_ID], [col_spec])

        av = result[MOL_ID][col_spec]
        assert av.raw_data is None
        # curve_params should still be populated
        assert av.curve_params is not None
        assert av.curve_params.hill_slope == -1.1

    @pytest.mark.asyncio
    async def test_curve_without_curve_class(self) -> None:
        """When curve_class is None, CurveParams.curve_class is None."""
        run_id = uuid.uuid4()
        curve = _make_curve(
            curve_class=None,
            confidence_interval_low=None,
            confidence_interval_high=None,
            run_id=run_id,
        )
        runs = {run_id: _make_run(run_id=run_id, run_date=date(2026, 4, 1))}

        service = _make_service(
            curve_repo=_curve_repo_for([curve]),
            run_repo=_run_repo_for(runs),
        )
        col_spec = f"drc:{RD_ID}"

        result = await service.enrich_molecules(WS, [MOL_ID], [col_spec])

        av = result[MOL_ID][col_spec]
        assert av.curve_params is not None
        assert av.curve_params.curve_class is None
        assert av.curve_params.confidence_interval_low is None
        assert av.curve_params.confidence_interval_high is None


class TestEnrichMoleculesInterceptValues:
    """Per-spec intercepts (EC50/EC90/IC10/...) flow to ActivityValue."""

    @pytest.mark.asyncio
    async def test_intercept_values_serialized_on_dr_activity(self) -> None:
        """DR-source ActivityValue carries the curve's intercept_values list.

        Search results grid keys per-protocol column groups by ``drc:<rd_id>``
        and renders one sub-column per protocol intercept (EC50, EC90, ...).
        Each cell looks up its value by (kind, level) — so the wire payload
        must carry both the spec and the value for every persisted intercept.
        """
        intercepts = [
            InterceptValue(
                spec=InterceptSpec(
                    kind=InterceptKind.EC,
                    level=50.0,
                    basis=InterceptBasis.RELATIVE_PERCENT,
                    label="EC50",
                ),
                value=5.2,
                confidence_interval_low=3.8,
                confidence_interval_high=7.1,
                at_bound=False,
            ),
            InterceptValue(
                spec=InterceptSpec(
                    kind=InterceptKind.EC,
                    level=90.0,
                    basis=InterceptBasis.RELATIVE_PERCENT,
                    label="EC90",
                ),
                value=12.4,
                confidence_interval_low=None,
                confidence_interval_high=None,
                at_bound=True,
            ),
        ]
        run_id = uuid.uuid4()
        curve = _make_curve(intercept_values=intercepts, run_id=run_id)
        runs = {run_id: _make_run(run_id=run_id, run_date=date(2026, 4, 1))}

        service = _make_service(
            curve_repo=_curve_repo_for([curve]),
            run_repo=_run_repo_for(runs),
        )
        col_spec = f"drc:{RD_ID}"

        result = await service.enrich_molecules(WS, [MOL_ID], [col_spec])
        av = result[MOL_ID][col_spec]

        assert av.intercept_values is not None
        assert len(av.intercept_values) == 2

        ec50 = av.intercept_values[0]
        assert ec50["spec"]["kind"] == "ec"
        assert ec50["spec"]["level"] == 50.0
        assert ec50["spec"]["label"] == "EC50"
        assert ec50["value"] == 5.2
        assert ec50["at_bound"] is False

        ec90 = av.intercept_values[1]
        assert ec90["spec"]["level"] == 90.0
        assert ec90["spec"]["label"] == "EC90"
        assert ec90["at_bound"] is True
        assert ec90["confidence_interval_low"] is None

        # Aggregator built one InterceptAggregate per spec.
        assert av.intercept_aggregates is not None
        assert len(av.intercept_aggregates) == 2
        ec50_agg = av.intercept_aggregates[0]
        assert ec50_agg.spec["kind"] == "ec"
        assert ec50_agg.spec["level"] == 50.0
        assert ec50_agg.selected_value == 5.2
        # at_bound on EC90 → resolver flips to GT max-of-raw, ND when no raw.
        ec90_agg = av.intercept_aggregates[1]
        assert ec90_agg.selected_value is None  # no raw_data → ND
        assert ec90_agg.selected_qualifier == "nd"

    @pytest.mark.asyncio
    async def test_intercept_values_carry_their_qualifiers_and_nd_has_no_value(self) -> None:
        """Each intercept goes out with its qualifier (None when fitted before
        qualifiers); an nd one's NaN goes out as None, never as a number."""

        def iv(level: float, value: float, qualifier: ValueQualifier | None) -> InterceptValue:
            return InterceptValue(
                spec=InterceptSpec(kind=InterceptKind.EC, level=level),
                value=value,
                confidence_interval_low=None,
                confidence_interval_high=None,
                qualifier=qualifier,
            )

        run_id = uuid.uuid4()
        curve = _make_curve(
            intercept_values=[
                iv(50.0, 0.0002, ValueQualifier.LT),
                iv(90.0, math.nan, ValueQualifier.ND),
                iv(10.0, 0.0002, None),
            ],
            run_id=run_id,
        )
        service = _make_service(
            curve_repo=_curve_repo_for([curve]),
            run_repo=_run_repo_for({run_id: _make_run(run_id=run_id, run_date=date(2026, 4, 1))}),
        )

        av = (await service.enrich_molecules(WS, [MOL_ID], [f"drc:{RD_ID}"]))[MOL_ID][
            f"drc:{RD_ID}"
        ]

        assert [(i["spec"]["level"], i["value"], i["qualifier"]) for i in av.intercept_values] == [
            (50.0, 0.0002, "<"),
            (90.0, None, "nd"),
            (10.0, 0.0002, None),
        ]

    @pytest.mark.asyncio
    async def test_intercept_values_none_when_curve_has_none(self) -> None:
        """Legacy curve with no intercept_values yields intercept_values=None."""
        run_id = uuid.uuid4()
        curve = _make_curve(intercept_values=None, run_id=run_id)
        runs = {run_id: _make_run(run_id=run_id, run_date=date(2026, 4, 1))}

        service = _make_service(
            curve_repo=_curve_repo_for([curve]),
            run_repo=_run_repo_for(runs),
        )
        col_spec = f"drc:{RD_ID}"

        result = await service.enrich_molecules(WS, [MOL_ID], [col_spec])
        av = result[MOL_ID][col_spec]
        assert av.intercept_values is None
        # No intercepts → no per-intercept aggregates either; top-level value
        # falls back to the curve's fitted_value through the None-key path.
        assert av.intercept_aggregates is None
        assert av.value == 5.2


class TestEnrichMoleculesEmptyInputs:
    """Edge cases for empty inputs."""

    @pytest.mark.asyncio
    async def test_empty_molecule_ids_returns_empty(self) -> None:
        service = _make_service()
        result = await service.enrich_molecules(WS, [], [f"drc:{RD_ID}"])
        assert result == {}

    @pytest.mark.asyncio
    async def test_empty_columns_returns_empty(self) -> None:
        service = _make_service()
        result = await service.enrich_molecules(WS, [MOL_ID], [])
        assert result == {}

    @pytest.mark.asyncio
    async def test_no_matching_curve_returns_empty(self) -> None:
        """When the curve repo returns no curves for the molecule."""
        curve_repo = AsyncMock()
        curve_repo.find_all_curves_for_molecules = AsyncMock(return_value={})

        service = _make_service(curve_repo=curve_repo)
        col_spec = f"drc:{RD_ID}"

        result = await service.enrich_molecules(WS, [MOL_ID], [col_spec])
        assert result == {}


# Reported-endpoint fallback (D1, per run filter and per group) is covered
# against the real database in
# tests/integration/application/screening/test_enrich_plan.py.


# ---------------------------------------------------------------------------
# NEW — multi-run aggregation behavior (Task 6).
# ---------------------------------------------------------------------------


class TestEnrichMoleculesMultiRunAggregation:
    """The new aggregator-driven path replaces best-R² cherry-picking."""

    @pytest.mark.asyncio
    async def test_potency_outside_the_doses_reads_as_a_bound_in_cell_and_run_history(
        self,
    ) -> None:
        """Parity with the run tab: an inactive curve reads "> top dose", an
        extrapolated fit the dose it lies beyond — the cell, its intercept
        aggregate, and each run's row in the run-history tooltip."""
        doses = [
            {"concentration": 0.5, "response": 1.0},
            {"concentration": 500.0, "response": 3.0},
        ]
        inactive_run, extrapolated_run = uuid.uuid4(), uuid.uuid4()
        ic50 = {"kind": InterceptKind.IC, "level": 50.0, "label": "IC50"}
        curves = [
            _make_curve(
                fitted_value=3.0,
                curve_class=CurveClass.INACTIVE,
                raw_data=doses,
                run_id=inactive_run,
                intercept_values=[_make_intercept_value(**ic50, value=3.0)],
            ),
            _make_curve(
                fitted_value=823.4,
                raw_data=doses,
                run_id=extrapolated_run,
                intercept_values=[_make_intercept_value(**ic50, value=823.4)],
            ),
        ]
        runs = {
            inactive_run: _make_run(run_id=inactive_run, run_date=date(2026, 4, 1)),
            extrapolated_run: _make_run(run_id=extrapolated_run, run_date=date(2026, 1, 1)),
        }
        service = _make_service(curve_repo=_curve_repo_for(curves), run_repo=_run_repo_for(runs))
        col_spec = f"drc:{RD_ID}"

        av = (await service.enrich_molecules(WS, [MOL_ID], [col_spec]))[MOL_ID][col_spec]

        assert (av.value, av.qualifier) == (500.0, ">")
        assert av.intercept_aggregates is not None
        assert (
            av.intercept_aggregates[0].selected_value,
            av.intercept_aggregates[0].selected_qualifier,
        ) == (500.0, ">")
        assert av.runs is not None
        firsts = [r.intercept_values[0] for r in av.runs]
        rows = [(iv["value"], iv["qualifier"]) for iv in firsts]
        assert rows == [(500.0, ">"), (500.0, ">")]

    @pytest.mark.asyncio
    async def test_default_uses_latest_run(self) -> None:
        """3 runs: latest fitted IC50 = 0.20 wins under the default rule."""
        # Order matches what the SQL repo returns: newest first.
        curves, runs = _seed_runs(
            [
                (date(2026, 4, 1), 0.20),
                (date(2026, 3, 1), 0.05),
                (date(2026, 1, 1), 0.10),
            ]
        )
        service = _make_service(
            curve_repo=_curve_repo_for(curves),
            run_repo=_run_repo_for(runs),
        )
        col_spec = f"drc:{RD_ID}"

        out = await service.enrich_molecules(WS, [MOL_ID], [col_spec])

        av = out[MOL_ID][col_spec]
        assert av.value == 0.20
        assert av.run_count == 3
        assert av.selection_rule == SelectionRule.LATEST_RUN.value
        assert av.runs is not None and len(av.runs) == 3
        # Tooltip rows are also sorted latest-first.
        assert av.runs[0].run_date == date(2026, 4, 1)

    @pytest.mark.asyncio
    async def test_geometric_mean_aggregates(self) -> None:
        """gmean of 0.10, 0.20, 0.40 = 0.20; fold_range = 0.40/0.10 = 4.0."""
        curves, runs = _seed_runs(
            [
                (date(2026, 4, 1), 0.10),
                (date(2026, 3, 1), 0.20),
                (date(2026, 1, 1), 0.40),
            ]
        )
        service = _make_service(
            curve_repo=_curve_repo_for(curves),
            run_repo=_run_repo_for(runs),
        )
        col_spec = f"drc:{RD_ID}"

        out = await service.enrich_molecules(
            WS,
            [MOL_ID],
            [col_spec],
            selection_rule=SelectionRule.GEOMETRIC_MEAN,
        )

        av = out[MOL_ID][col_spec]
        assert av.value == pytest.approx(0.20, rel=1e-3)
        assert av.selection_rule == SelectionRule.GEOMETRIC_MEAN.value
        assert av.intercept_aggregates is not None
        assert len(av.intercept_aggregates) == 1
        stats = av.intercept_aggregates[0].aggregate_stats
        assert stats is not None
        assert stats.geometric_mean == pytest.approx(0.20, rel=1e-3)
        assert stats.fold_range == pytest.approx(4.0)

    @pytest.mark.asyncio
    async def test_run_scope_caps_input(self) -> None:
        """A narrowing scope → only the repo's in-scope curves reach the aggregator."""
        # The SQL repo applies the scope itself; the service trusts what the
        # repo returns. Mock returns only 2 curves to mirror that contract.
        curves, runs = _seed_runs(
            [
                (date(2026, 4, 1), 0.10),
                (date(2026, 3, 1), 0.20),
            ]
        )
        # All 5 runs registered in run_repo (defensive — only the 2 returned
        # ones are looked up), 2 returned by curve_repo.
        service = _make_service(
            curve_repo=_curve_repo_for(curves),
            run_repo=_run_repo_for(runs),
        )
        col_spec = f"drc:{RD_ID}"

        out = await service.enrich_molecules(
            WS,
            [MOL_ID],
            [col_spec],
            run_scopes={col_spec: RunScope.since(date(2026, 3, 1))},
        )

        av = out[MOL_ID][col_spec]
        assert av.run_count == 2

        # Verify the scope was passed through to the repo call.
        service._curve_repo.find_all_curves_for_molecules.assert_awaited_once()
        kwargs = service._curve_repo.find_all_curves_for_molecules.await_args.kwargs
        assert kwargs["run_scope"] == RunScope.since(date(2026, 3, 1))

    @pytest.mark.asyncio
    async def test_inactive_runs_trigger_disagreement(self) -> None:
        """2 active EQ runs + 1 Inactive run → disagreement_flag=True on the cell."""
        # Two healthy + one inactive; latest is healthy so cell still has a value.
        active_a, runs_a = _seed_runs([(date(2026, 4, 1), 0.20), (date(2026, 3, 1), 0.40)])
        inactive, runs_inactive = _seed_runs(
            [(date(2026, 1, 1), 0.10)], curve_class=CurveClass.INACTIVE
        )
        curves = active_a + inactive
        runs = {**runs_a, **runs_inactive}

        service = _make_service(
            curve_repo=_curve_repo_for(curves),
            run_repo=_run_repo_for(runs),
        )
        col_spec = f"drc:{RD_ID}"

        out = await service.enrich_molecules(WS, [MOL_ID], [col_spec])

        av = out[MOL_ID][col_spec]
        assert av.disagreement_flag is True
        assert av.intercept_aggregates is not None
        assert av.intercept_aggregates[0].disagreement_flag is True

    @pytest.mark.asyncio
    async def test_runs_payload_capped_at_10(self) -> None:
        """run_count carries the full history; runs[] is bounded to 10 entries."""
        # 15 runs, distinct dates so sort order is deterministic.
        seeds = [(date(2025, 1 + (i % 12), 1 + (i // 12)), 0.5 + i * 0.01) for i in range(15)]
        curves, runs = _seed_runs(seeds)
        service = _make_service(
            curve_repo=_curve_repo_for(curves),
            run_repo=_run_repo_for(runs),
        )
        col_spec = f"drc:{RD_ID}"

        out = await service.enrich_molecules(WS, [MOL_ID], [col_spec])

        av = out[MOL_ID][col_spec]
        assert av.run_count == 15
        assert av.runs is not None and len(av.runs) == 10
        # The run history alone carries no curves: those are for "List all runs".
        assert all(r.curve_snapshot is None for r in av.runs)

    # ─── "List all runs" ─────────────────────────────────────────────────

    @staticmethod
    async def _listed(seeds: list[tuple[date, float]], *, list_runs: bool):
        curves, runs = _seed_runs(seeds)
        service = _make_service(curve_repo=_curve_repo_for(curves), run_repo=_run_repo_for(runs))
        col_spec = f"drc:{RD_ID}"
        plan = await service.planner.plan_from_scopes(WS, [col_spec], {})
        out = await service.enrich_plan(WS, [MOL_ID], plan, list_runs=list_runs)
        return out[MOL_ID][col_spec]

    @pytest.mark.asyncio
    async def test_list_runs_lists_every_run_with_its_curve(self) -> None:
        """Past the run-history cap of 10: every run, newest first, each with
        its own curve so the plot can overlay them one colour per run."""
        seeds = [(date(2025, 1 + (i % 12), 1 + (i // 12)), 0.5 + i * 0.01) for i in range(15)]

        av = await self._listed(seeds, list_runs=True)

        assert av.run_count == 15
        assert av.runs is not None and len(av.runs) == 15
        dates = [r.run_date for r in av.runs]
        assert dates == sorted(dates, reverse=True)
        by_date = dict(seeds)
        for r in av.runs:
            assert r.curve_snapshot is not None
            assert r.curve_snapshot["fitted_value"] == by_date[r.run_date]
            assert r.curve_snapshot["top"] == 100.0
        # The headline (and so sorting) stays the newest run's value.
        assert av.value == by_date[max(dates)]

    @pytest.mark.asyncio
    async def test_list_runs_caps_at_50(self) -> None:
        seeds = [(date(2020 + i // 12, 1 + i % 12, 1), 1.0 + i) for i in range(55)]

        av = await self._listed(seeds, list_runs=True)

        assert av.run_count == 55
        assert av.runs is not None and len(av.runs) == 50
        assert av.runs[0].run_date == date(2024, 7, 1)

    @pytest.mark.asyncio
    async def test_without_list_runs_the_page_keeps_the_history_cap(self) -> None:
        seeds = [(date(2025, 1 + (i % 12), 1 + (i // 12)), 0.5 + i * 0.01) for i in range(15)]

        av = await self._listed(seeds, list_runs=False)

        assert av.runs is not None and len(av.runs) == 10
        assert all(r.curve_snapshot is None for r in av.runs)

    # ─── Aggregate-mode chart overlay ────────────────────────────────────

    @pytest.mark.asyncio
    async def test_geometric_mean_emits_aggregate_overlay(self) -> None:
        """GEOMETRIC_MEAN cells carry additional_curves[] + aggregate marker.

        The FE chart needs every contributing curve so it can overlay them
        muted and draw a single vertical marker at the cell's gmean (rather
        than the rep curve's intercept dashed line, which would point at
        the latest run's intercept, not the aggregate).
        """
        # Need raw_data on every curve for build_curve_snapshot to produce
        # a non-None snapshot (it gates on top/bottom/hill_slope being
        # present, which _make_curve already provides).
        raw = [{"x": 0.1, "y": 90}, {"x": 1.0, "y": 50}, {"x": 10.0, "y": 10}]
        curves, runs = _seed_runs(
            [
                (date(2026, 4, 1), 0.10),
                (date(2026, 3, 1), 0.20),
                (date(2026, 1, 1), 0.40),
            ]
        )
        for c in curves:
            object.__setattr__(c, "raw_data", list(raw))
        service = _make_service(
            curve_repo=_curve_repo_for(curves),
            run_repo=_run_repo_for(runs),
        )
        col_spec = f"drc:{RD_ID}"

        out = await service.enrich_molecules(
            WS,
            [MOL_ID],
            [col_spec],
            selection_rule=SelectionRule.GEOMETRIC_MEAN,
        )

        av = out[MOL_ID][col_spec]
        # The cell's value is the gmean — the chart's marker should point here.
        assert av.aggregate is not None
        assert av.aggregate["marker_x"] == pytest.approx(0.20, rel=1e-3)
        assert av.aggregate["marker_label"] == "gmean"
        # 3 runs → 1 rep + 2 additional contributors carried on the wire.
        assert av.additional_curves is not None
        assert len(av.additional_curves) == 2
        # Each carries run identity for keying + chronological label.
        for entry in av.additional_curves:
            assert "run_id" in entry
            assert "run_date" in entry

    @pytest.mark.asyncio
    async def test_mean_emits_aggregate_overlay_with_mean_label(self) -> None:
        """MEAN_ACROSS_RUNS marker label is "mean" (not "gmean")."""
        raw = [{"x": 0.1, "y": 90}, {"x": 1.0, "y": 50}, {"x": 10.0, "y": 10}]
        curves, runs = _seed_runs(
            [
                (date(2026, 4, 1), 0.10),
                (date(2026, 3, 1), 0.20),
            ]
        )
        for c in curves:
            object.__setattr__(c, "raw_data", list(raw))
        service = _make_service(
            curve_repo=_curve_repo_for(curves),
            run_repo=_run_repo_for(runs),
        )
        col_spec = f"drc:{RD_ID}"

        out = await service.enrich_molecules(
            WS,
            [MOL_ID],
            [col_spec],
            selection_rule=SelectionRule.MEAN_ACROSS_RUNS,
        )

        av = out[MOL_ID][col_spec]
        assert av.aggregate is not None
        assert av.aggregate["marker_label"] == "mean"
        assert av.additional_curves is not None
        assert len(av.additional_curves) == 1

    @pytest.mark.asyncio
    async def test_latest_run_omits_aggregate_overlay(self) -> None:
        """LATEST_RUN doesn't aggregate → no overlay fields on the wire.

        The per-curve intercept dashed line correctly represents the cell
        value in this mode (because the cell IS the rep curve), so the
        chart should draw the standard rep-only treatment.
        """
        curves, runs = _seed_runs(
            [
                (date(2026, 4, 1), 0.10),
                (date(2026, 3, 1), 0.20),
            ]
        )
        service = _make_service(
            curve_repo=_curve_repo_for(curves),
            run_repo=_run_repo_for(runs),
        )
        col_spec = f"drc:{RD_ID}"

        out = await service.enrich_molecules(
            WS,
            [MOL_ID],
            [col_spec],
            # Default rule is LATEST_RUN.
        )

        av = out[MOL_ID][col_spec]
        assert av.additional_curves is None
        assert av.aggregate is None

    @pytest.mark.asyncio
    async def test_aggregate_overlay_skips_readout_data_sources(self) -> None:
        """Cells whose rep has no curve shape can't carry an overlay.

        build_curve_snapshot guards on top/bottom/hill_slope being present.
        If they're missing (readout_data source, or a defensive fallback),
        the aggregate overlay falls back to None on both fields rather
        than carrying a half-shaped snapshot.
        """
        curves, runs = _seed_runs(
            [
                (date(2026, 4, 1), 0.10),
                (date(2026, 3, 1), 0.20),
            ]
        )
        # Strip curve shape from every curve → rep snapshot is None.
        for c in curves:
            object.__setattr__(c, "top", None)
            object.__setattr__(c, "bottom", None)
            object.__setattr__(c, "hill_slope", None)
        service = _make_service(
            curve_repo=_curve_repo_for(curves),
            run_repo=_run_repo_for(runs),
        )
        col_spec = f"drc:{RD_ID}"

        out = await service.enrich_molecules(
            WS,
            [MOL_ID],
            [col_spec],
            selection_rule=SelectionRule.GEOMETRIC_MEAN,
        )

        av = out[MOL_ID][col_spec]
        # Cell still has a gmean value — only the overlay is suppressed.
        assert av.value == pytest.approx(0.1414, rel=1e-2)
        assert av.additional_curves is None
        assert av.aggregate is None


# ---------------------------------------------------------------------------
# Tests — "any" column: one entry per (protocol, DR readout-def), best first.
# ---------------------------------------------------------------------------

PROTO_B = uuid.UUID("bbbbbbbb-0000-0000-0000-00000000000b")
RD_B = uuid.UUID("bbbbbbbb-0000-0000-0000-00000000000d")


def _make_protocol(*, protocol_id: uuid.UUID, name: str, dose_unit: str, readout_defs=None):
    """Minimal stand-in for the Protocol aggregate as the service reads it."""
    from types import SimpleNamespace

    from cellar.domain.shared.enums import ConcentrationUnit

    return SimpleNamespace(
        id=protocol_id,
        name=name,
        code=None,
        protocol_type=SimpleNamespace(value="biochemical"),
        dose_unit=ConcentrationUnit(dose_unit),
        readout_definitions=readout_defs or [],
    )


def _make_dr_readout_def(readout_definition_id: uuid.UUID = RD_ID):
    """A readout definition the service reads as dose-response."""
    from types import SimpleNamespace

    return SimpleNamespace(
        id=readout_definition_id,
        name="IC50",
        dose_response_config=SimpleNamespace(
            intercepts=[], y_readout_name="Signal", y_normalization=None
        ),
    )


def _make_y_readout_def(normalizations: frozenset[str]):
    """The Y readout a dose-response readout fits ("Signal")."""
    from types import SimpleNamespace

    return SimpleNamespace(
        id=uuid.uuid4(),
        name="Signal",
        dose_response_config=None,
        normalizations=normalizations,
        is_calculated=False,
    )


class TestEnrichMoleculesAnyColumn:
    @pytest.mark.asyncio
    async def test_any_lists_protocols_best_first_in_native_units(self) -> None:
        run_a, run_b = uuid.uuid4(), uuid.uuid4()
        curve_a = _make_curve(
            fitted_value=5.0,
            run_id=run_a,
            intercept_values=[
                _make_intercept_value(kind=InterceptKind.IC, level=50.0, label="IC50", value=5.0)
            ],
        )
        curve_b = _make_curve(
            protocol_id=PROTO_B,
            readout_definition_id=RD_B,
            fitted_value=5.0,
            run_id=run_b,
            curve_class=CurveClass.PARTIAL,
            intercept_values=[
                _make_intercept_value(kind=InterceptKind.IC, level=50.0, label="IC50", value=5.0)
            ],
        )
        curve_repo = AsyncMock()
        curve_repo.find_all_curves_for_molecules = AsyncMock(
            return_value={MOL_ID: {RD_ID: [curve_a], RD_B: [curve_b]}}
        )
        runs = {
            run_a: _make_run(run_id=run_a, run_date=date(2026, 4, 1)),
            run_b: _make_run(run_id=run_b, run_date=date(2026, 4, 2), protocol_id=PROTO_B),
        }
        service = _make_service(curve_repo=curve_repo, run_repo=_run_repo_for(runs))
        service._protocol_repo.find_by_ids = AsyncMock(
            return_value=[
                _make_protocol(protocol_id=PROTO_ID, name="Alpha", dose_unit="uM"),
                _make_protocol(protocol_id=PROTO_B, name="Beta", dose_unit="nM"),
            ]
        )
        from types import SimpleNamespace

        service._protocol_repo.find_effective_targets_for_protocols = AsyncMock(
            return_value={
                PROTO_ID: [SimpleNamespace(id=uuid.uuid4(), name="NadD")],
                PROTO_B: [],
            }
        )

        result = await service.enrich_molecules(WS, [MOL_ID], ["any"])

        block = result[MOL_ID]["any"]
        assert [e.protocol_name for e in block.entries] == ["Beta", "Alpha"]  # 5 nM < 5 µM
        beta, alpha = block.entries
        assert (beta.value, beta.unit) == (5.0, "nM")
        assert beta.value_um == pytest.approx(0.005)
        assert (alpha.value, alpha.unit, alpha.value_um) == (5.0, "uM", 5.0)
        assert alpha.label == "IC50"
        assert alpha.curve_class == "full" and beta.curve_class == "partial"
        assert alpha.target_names == ["NadD"] and beta.target_names == []
        assert alpha.source == "dose_response"
        assert alpha.readout_definition_id == RD_ID
        assert alpha.run_count == 1

    @pytest.mark.asyncio
    async def test_any_absent_when_molecule_has_no_curves(self) -> None:
        curve_repo = AsyncMock()
        curve_repo.find_all_curves_for_molecules = AsyncMock(return_value={})
        service = _make_service(curve_repo=curve_repo)
        result = await service.enrich_molecules(WS, [MOL_ID], ["any"])
        assert result == {}

    @pytest.mark.asyncio
    async def test_any_includes_named_readout_groups(self) -> None:
        curve_repo = AsyncMock()
        curve_repo.find_all_curves_for_molecules = AsyncMock(return_value={})
        service = _make_service(curve_repo=curve_repo)
        rd_x = uuid.uuid4()
        service._readout_repo.find_readout_definitions_by_names = AsyncMock(
            return_value={rd_x: PROTO_B}
        )
        service._readout_repo.find_run_stats = AsyncMock(
            return_value=[_run_stats(rd_x, run_date=date(2026, 4, 1), mean=82.0, count=3)]
        )
        service._protocol_repo.find_by_ids = AsyncMock(
            return_value=[_make_protocol(protocol_id=PROTO_B, name="Beta", dose_unit="uM")]
        )

        result = await service.enrich_molecules(
            WS, [MOL_ID], ["any"], any_readout_groups=[("% inhibition", "%")]
        )
        [entry] = result[MOL_ID]["any"].entries
        assert (entry.label, entry.value, entry.unit, entry.source) == (
            "% Inhibition",
            82.0,
            "%",
            "readout",
        )
        assert entry.value_um is None and entry.curve_class is None
        assert entry.protocol_name == "Beta" and entry.run_count == 1
        assert entry.readout_definition_id == rd_x


def _run_stats(rd_id: uuid.UUID, *, run_date: date, mean: float, count: int) -> RunReadoutStats:
    return RunReadoutStats(
        molecule_id=MOL_ID,
        readout_definition_id=rd_id,
        normalization=None,
        run_id=uuid.uuid4(),
        run_date=run_date,
        run_status="approved",
        protocol_id=PROTO_B,
        unit="%",
        aggregation="mean",
        readout_name="% Inhibition",
        stats=ReplicateStats(
            eq_count=count,
            eq_mean=mean,
            eq_median=mean,
            eq_min=mean,
            eq_max=mean,
            eq_geomean=mean,
            gt_count=0,
            gt_max_bound=None,
            lt_count=0,
            lt_min_bound=None,
        ),
    )


# ---------------------------------------------------------------------------
# get_activity_summary — the compound Activity tab's reported-endpoint rows.
# ---------------------------------------------------------------------------


class TestGetActivitySummaryReportedEndpoints:
    """A DR readout-def with no fitted curve surfaces its raw-layer endpoint."""

    RUN_ID = uuid.uuid4()

    @classmethod
    def _readout_repo(
        cls, *, aggregated: dict | None = None, well_id: uuid.UUID | None = None
    ) -> AsyncMock:
        repo = AsyncMock()
        repo.find_by_molecule = AsyncMock(
            return_value=[
                ReadoutData(
                    workspace_id=WS,
                    run_id=cls.RUN_ID,
                    well_id=well_id,
                    molecule_id=MOL_ID,
                    readout_definition_id=RD_ID,
                )
            ]
        )
        repo.find_aggregated_by_molecules = AsyncMock(return_value=aggregated or {})
        return repo

    @classmethod
    def _service(cls, *, curves: list[DoseResponseCurve], readout_repo: AsyncMock):
        curve_repo = AsyncMock()
        curve_repo.find_by_molecule = AsyncMock(return_value=curves)
        service = _make_service(
            curve_repo=curve_repo,
            run_repo=_run_repo_for(
                {cls.RUN_ID: _make_run(run_id=cls.RUN_ID, run_date=date(2026, 4, 1))}
            ),
            readout_repo=readout_repo,
        )
        service._protocol_repo.find_by_ids = AsyncMock(
            return_value=[
                _make_protocol(
                    protocol_id=PROTO_ID,
                    name="Alpha",
                    dose_unit="uM",
                    readout_defs=[_make_dr_readout_def()],
                )
            ]
        )
        return service

    @pytest.mark.asyncio
    async def test_curveless_dr_readout_becomes_a_reported_row(self) -> None:
        readout_repo = self._readout_repo(
            aggregated={
                MOL_ID: {
                    (RD_ID, None): AggregatedReadout(
                        readout_definition_id=RD_ID,
                        readout_name="IC50 (reported)",
                        value=3.4,
                        qualifier=">",
                        unit="nM",
                        aggregation="mean",
                        data_point_count=2,
                    )
                }
            }
        )
        service = self._service(curves=[], readout_repo=readout_repo)

        summary = await service.get_activity_summary(WS, MOL_ID)

        # The protocol reaches the page even though it owns no curve.
        assert len(summary.protocols) == 1
        proto = summary.protocols[0]
        assert proto.protocol_id == PROTO_ID
        assert proto.best_curves == []
        assert len(proto.readouts) == 1
        row = proto.readouts[0]
        assert row.source == "readout"
        assert row.value == 3.4
        assert row.qualifier == ">"
        assert row.unit == "nM"
        assert row.data_point_count == 2
        # No fit behind it.
        assert row.curve_type is None
        assert row.r_squared is None

    @pytest.mark.asyncio
    async def test_curve_suppresses_the_reported_row(self) -> None:
        """A fitted curve on the readout-def leaves the curve rows untouched."""
        readout_repo = self._readout_repo()
        service = self._service(curves=[_make_curve()], readout_repo=readout_repo)

        summary = await service.get_activity_summary(WS, MOL_ID)

        proto = summary.protocols[0]
        assert len(proto.best_curves) == 1
        assert proto.best_curves[0]["fitted_value"] == 5.2
        assert proto.readouts == []
        # Curves: the results live on the run's Dose-Response tab.
        assert proto.results_tab == "dose-response"
        readout_repo.find_aggregated_by_molecules.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_a_curve_says_which_layer_it_fits(self) -> None:
        """The compound page frames a curve's thumbnail on a % scale only when the curve
        fits a % layer, so each curve row carries its fitted layer."""
        service = self._service(curves=[_make_curve()], readout_repo=self._readout_repo())
        service._protocol_repo.find_by_ids = AsyncMock(
            return_value=[
                _make_protocol(
                    protocol_id=PROTO_ID,
                    name="Alpha",
                    dose_unit="uM",
                    readout_defs=[
                        _make_dr_readout_def(),
                        _make_y_readout_def(frozenset({"percent_inhibition"})),
                    ],
                )
            ]
        )

        summary = await service.get_activity_summary(WS, MOL_ID)

        assert summary.protocols[0].best_curves[0]["fitted_layer"] == "percent_inhibition"

    @pytest.mark.asyncio
    async def test_per_well_rows_are_not_reported_endpoints(self) -> None:
        """A plate column mapped onto a DR def carries a well_id — it must not
        become a fake endpoint, and must not conjure an empty protocol card."""
        readout_repo = self._readout_repo(well_id=uuid.uuid4())
        service = self._service(curves=[], readout_repo=readout_repo)

        summary = await service.get_activity_summary(WS, MOL_ID)

        assert summary.protocols == []
        readout_repo.find_aggregated_by_molecules.assert_not_awaited()


# ---------------------------------------------------------------------------
# get_activity_summary — plain (non-dose-response) readouts and the hit marker.
# ---------------------------------------------------------------------------


class TestGetActivitySummaryPlainReadouts:
    """A thermal-shift protocol has no curves; its readouts still earn a card."""

    DRAFT_RUN = uuid.uuid4()
    DONE_RUN = uuid.uuid4()

    @staticmethod
    def _rd(name: str, measure: str | None, unit: str = "°C", best=None):
        from cellar.domain.screening_assay.enums import ReadoutAggregation, ReadoutDataType
        from cellar.domain.screening_assay.melt_window import MeltMeasure, MeltReadoutConfig
        from cellar.domain.screening_assay.protocol import ReadoutDefinition

        param = {}
        if measure == "lowest_shift_concentration":
            param = {"threshold": 2.0}
        cfg = (
            MeltReadoutConfig(
                window="Main",
                measure=MeltMeasure(measure),
                channel_key="ratio",
                low=50.0,
                high=85.0,
                **param,
            )
            if measure
            else None
        )
        return ReadoutDefinition(
            protocol_id=PROTO_ID,
            name=name,
            data_type=ReadoutDataType.NUMERIC,
            unit=unit,
            aggregation=ReadoutAggregation.MEAN,
            melt_config=cfg,
            best_direction=best,
        )

    def _setup(self, criteria=None, dtm_best=None):
        from cellar.domain.screening_assay.enums import ReadoutNormalization
        from cellar.domain.shared.enums import Qualifier
        from cellar.domain.shared.value_objects import QualifiedValue

        dtm = self._rd("ΔTm (Main)", "delta_tm", best=dtm_best)
        mx = self._rd("Max ΔTm (Main)", "max_delta_tm")
        low = self._rd("Lowest shifting conc. (Main, ±2 °C)", "lowest_shift_concentration", "uM")

        def row(rd, run, value, *, q=Qualifier.EQUAL, well=True, norm=None, outlier=False):
            return ReadoutData(
                workspace_id=WS,
                run_id=run,
                well_id=uuid.uuid4() if well else None,
                molecule_id=MOL_ID,
                readout_definition_id=rd.id,
                value=QualifiedValue(value=value, qualifier=q),
                is_computed=True,
                normalization_applied=norm,
                is_outlier=outlier,
            )

        rows = [
            row(dtm, self.DRAFT_RUN, -8.5),
            row(dtm, self.DRAFT_RUN, -7.8),
            row(dtm, self.DRAFT_RUN, 1.4),
            row(dtm, self.DRAFT_RUN, -30.0, outlier=True),
            row(dtm, self.DRAFT_RUN, 99.0, norm=ReadoutNormalization.PERCENT_INHIBITION),
            row(mx, self.DRAFT_RUN, -8.5, well=False),
            row(low, self.DRAFT_RUN, 6.25, well=False),
            row(low, self.DONE_RUN, 50.0, q=Qualifier.GREATER_THAN, well=False),
        ]
        readout_repo = AsyncMock()
        readout_repo.find_by_molecule = AsyncMock(return_value=rows)
        readout_repo.find_aggregated_by_molecules = AsyncMock(return_value={})
        curve_repo = AsyncMock()
        curve_repo.find_by_molecule = AsyncMock(return_value=[])
        service = _make_service(
            curve_repo=curve_repo,
            run_repo=_run_repo_for(
                {
                    self.DRAFT_RUN: _make_run(
                        run_id=self.DRAFT_RUN,
                        run_date=date(2026, 11, 13),
                        status=RunStatus.DRAFT,
                        notes="Second walk-through run",
                    ),
                    self.DONE_RUN: _make_run(run_id=self.DONE_RUN, run_date=date(2026, 11, 1)),
                }
            ),
            readout_repo=readout_repo,
        )
        proto = _make_protocol(
            protocol_id=PROTO_ID, name="Thermal", dose_unit="uM", readout_defs=[dtm, mx, low]
        )
        proto.recommended_hit_criteria = criteria
        service._protocol_repo.find_by_ids = AsyncMock(return_value=[proto])
        return service

    @pytest.mark.asyncio
    async def test_plain_readouts_earn_a_card_with_best_value_runs_and_drafts(self) -> None:
        summary = await self._setup().get_activity_summary(WS, MOL_ID)

        [card] = summary.protocols
        assert card.best_curves == [] and card.readouts == []
        got = {r.readout_name: r for r in card.plain_readouts}
        assert list(got) == [
            "ΔTm (Main)",
            "Max ΔTm (Main)",
            "Lowest shifting conc. (Main, ±2 °C)",
        ]
        dtm = got["ΔTm (Main)"]
        # Largest shift either way; the outlier and the normalized layer are left out.
        assert (dtm.value, dtm.qualifier, dtm.data_point_count) == (-8.5, "=", 3)
        assert (dtm.run_count, dtm.draft_run_count, dtm.unit) == (1, 1, "°C")
        low = got["Lowest shifting conc. (Main, ±2 °C)"]
        assert (low.value, low.qualifier, low.run_count, low.draft_run_count) == (6.25, "=", 2, 1)
        assert card.hit is None and card.hit_criteria == []

    @pytest.mark.asyncio
    async def test_the_best_value_chosen_for_a_readout_decides_its_card_value(self) -> None:
        from cellar.domain.screening_assay.readout_best import BestDirection

        summary = await self._setup(dtm_best=BestDirection.HIGH).get_activity_summary(WS, MOL_ID)
        [card] = summary.protocols
        dtm = next(r for r in card.plain_readouts if r.readout_name == "ΔTm (Main)")
        assert (dtm.value, dtm.best_direction) == (1.4, "high")

    @pytest.mark.asyncio
    async def test_hit_marker_follows_the_protocol_recommendation(self) -> None:
        from cellar.domain.shared.hit_criterion import HitCriterion

        outside = HitCriterion(
            readout_name="Max ΔTm (Main)", operator="not_between", value=[-2.0, 2.0]
        )
        summary = await self._setup([outside]).get_activity_summary(WS, MOL_ID)
        [card] = summary.protocols
        assert card.hit is True
        assert card.hit_criteria == [outside.to_dict()]

        big = HitCriterion(readout_name="ΔTm (Main)", operator="gt", value=5.0)
        [card] = (await self._setup([outside, big]).get_activity_summary(WS, MOL_ID)).protocols
        assert card.hit is False

        missing = HitCriterion(readout_name="Not measured", operator="gt", value=0.0)
        [card] = (await self._setup([missing]).get_activity_summary(WS, MOL_ID)).protocols
        assert card.hit is False

    @pytest.mark.asyncio
    async def test_card_names_the_protocol_its_runs_and_where_to_look(self) -> None:
        service = self._setup()
        [proto] = service._protocol_repo.find_by_ids.return_value
        proto.code = "PRT-00219"

        [card] = (await service.get_activity_summary(WS, MOL_ID)).protocols

        assert card.protocol_code == "PRT-00219"
        # Newest first, with status, so the page can link each and mark drafts.
        assert [(r.run_id, r.run_date, r.status, r.notes) for r in card.runs] == [
            (self.DRAFT_RUN, date(2026, 11, 13), "draft", "Second walk-through run"),
            (self.DONE_RUN, date(2026, 11, 1), "approved", None),
        ]
        # Thermal-shift readouts: the results live on the run's Traces tab.
        assert card.results_tab == "curves"
        directions = {r.readout_name: r.best_direction for r in card.plain_readouts}
        assert directions == {
            "ΔTm (Main)": "magnitude",
            "Max ΔTm (Main)": "magnitude",
            "Lowest shifting conc. (Main, ±2 °C)": "low",
        }


class TestProtocolHitReadsCurvesAsReported:
    """A dose-response rule reads each curve as every grid reports it: an inactive
    curve's placeholder is no potency; one active at every dose is below its doses."""

    @staticmethod
    def _hit(rule_value: float, *curves: DoseResponseCurve) -> bool:
        from types import SimpleNamespace

        from cellar.application.screening.molecule_activity_service import _protocol_hit
        from cellar.domain.shared.hit_criterion import HitCriterion

        proto = SimpleNamespace(readout_definitions=[SimpleNamespace(id=RD_ID, name="IC50")])
        rule = HitCriterion(readout_name="IC50", operator="lt", value=rule_value)
        return _protocol_hit([rule], proto, [], list(curves))

    @staticmethod
    def _curve(curve_class: CurveClass, fitted_value: float, qualifier=None, value=None):
        doses = [{"concentration": d, "response": 50.0} for d in (0.01, 0.1, 1.0, 10.0)]
        ivs = (
            [
                InterceptValue(
                    spec=InterceptSpec(kind=InterceptKind.IC, level=50.0),
                    value=value,
                    confidence_interval_low=None,
                    confidence_interval_high=None,
                    qualifier=qualifier,
                )
            ]
            if qualifier
            else None
        )
        return _make_curve(
            curve_class=curve_class, fitted_value=fitted_value, raw_data=doses,
            intercept_values=ivs,
        )  # fmt: skip

    def test_an_inactive_curves_placeholder_value_is_no_hit(self) -> None:
        assert self._hit(1.0, self._curve(CurveClass.INACTIVE, 0.0)) is False

    def test_a_curve_active_at_every_dose_is_a_hit_below_its_lowest_dose(self) -> None:
        flat = self._curve(CurveClass.ACTIVE_ALL_DOSES, 5.0, ValueQualifier.LT, 0.01)
        assert self._hit(1.0, flat) is True

    def test_the_most_potent_curve_decides(self) -> None:
        exact = self._curve(CurveClass.FULL, 2.0, ValueQualifier.EQ, 2.0)
        flat = self._curve(CurveClass.ACTIVE_ALL_DOSES, 5.0, ValueQualifier.LT, 0.01)
        assert self._hit(1.0, exact) is False
        assert self._hit(1.0, exact, flat) is True

    def test_an_nd_curve_is_no_hit(self) -> None:
        nd = self._curve(CurveClass.PARTIAL, 0.5, ValueQualifier.ND, math.nan)
        assert self._hit(1.0, nd) is False

    def test_a_curve_fitted_before_qualifiers_reads_by_todays_rules(self) -> None:
        assert self._hit(1.0, self._curve(CurveClass.FULL, 0.5)) is True
        assert self._hit(1.0, self._curve(CurveClass.FULL, 50.0)) is False  # "> 10"

    def test_a_curve_class_rule_allowing_full_allows_active_at_all_doses(self) -> None:
        """Active at all doses is a stronger result than full (its potency lies below the
        doses), and a rule saved before the class existed named such curves full."""
        from types import SimpleNamespace

        from cellar.application.screening.molecule_activity_service import _protocol_hit
        from cellar.domain.shared.hit_criterion import HitCriterion

        flat = self._curve(CurveClass.ACTIVE_ALL_DOSES, 5.0, ValueQualifier.LT, 0.01)
        proto = SimpleNamespace(readout_definitions=[])

        def hit(classes: list[str]) -> bool:
            rule = HitCriterion(readout_name="Curve Class", operator="in", value=classes)
            return _protocol_hit([rule], proto, [], [flat])

        assert hit(["full"]) is True
        assert hit(["partial"]) is False


class TestEnrichMoleculesFittedLayer:
    DOSES = (0.01, 0.1, 1.0, 10.0, 100.0)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("layers", "fitted"), [({"percent_inhibition"}, "percent_inhibition"), (set(), None)]
    )
    async def test_a_dose_response_cell_names_the_layer_its_curves_fit(self, layers, fitted):
        """Resolved from the protocol by the fit's rule; a curve stored before the field
        existed resolves too. The cell's curve snapshots carry it as well."""
        from cellar.domain.screening_assay.dose_response_config import DoseResponseConfig
        from cellar.domain.screening_assay.enums import (
            ProtocolType,
            ReadoutDataType,
            ReadoutNormalization,
        )
        from cellar.domain.screening_assay.protocol import Protocol, ReadoutDefinition

        protocol = Protocol.create(
            workspace_id=WS,
            name="DR",
            protocol_type=ProtocolType.BIOCHEMICAL,
            created_by=uuid.uuid4(),
            readout_definitions=[
                ReadoutDefinition(
                    protocol_id=PROTO_ID,
                    name="Signal",
                    data_type=ReadoutDataType.NUMERIC,
                    normalizations=frozenset(ReadoutNormalization(n) for n in layers),
                ),
                ReadoutDefinition(
                    protocol_id=PROTO_ID,
                    name="IC50",
                    data_type=ReadoutDataType.DOSE_RESPONSE,
                    dose_response_config=DoseResponseConfig(
                        curve_type=CurveType.IC50, y_readout_name="Signal"
                    ),
                ),
            ],
        )
        protocol.id = PROTO_ID
        dr = next(rd for rd in protocol.readout_definitions if rd.name == "IC50")
        dr.id = RD_ID
        runs = [uuid.uuid4(), uuid.uuid4()]
        curves = [
            _make_curve(
                run_id=r, raw_data=[{"concentration": d, "response": 50.0} for d in self.DOSES]
            )
            for r in runs
        ]
        service = _make_service(
            curve_repo=_curve_repo_for(curves),
            run_repo=_run_repo_for(
                {r: _make_run(run_id=r, run_date=date(2026, 4, i + 1)) for i, r in enumerate(runs)}
            ),
        )
        service._protocol_repo.find_by_ids = AsyncMock(return_value=[protocol])

        av = (
            await service.enrich_molecules(
                WS, [MOL_ID], [f"drc:{RD_ID}"], selection_rule=SelectionRule.GEOMETRIC_MEAN
            )
        )[MOL_ID][f"drc:{RD_ID}"]

        assert av.fitted_layer == fitted
        assert [c["fitted_layer"] for c in av.additional_curves or []] == [fitted]
