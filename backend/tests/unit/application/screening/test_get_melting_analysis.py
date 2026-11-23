"""GetMeltingAnalysis: a run's melting steps, window results and step-count checks."""

from __future__ import annotations

import uuid
from datetime import date
from unittest.mock import AsyncMock

import pytest

from cellar.application.screening.get_melting_analysis import (
    GetMeltingAnalysis,
    GetMeltingAnalysisQuery,
)
from cellar.application.screening.manage_melting_steps import LOCKED, NOT_EDITABLE
from cellar.domain.screening_assay.enums import (
    PlateFormat,
    ProtocolType,
    ReadoutAggregation,
    ReadoutDataType,
    RunStatus,
    WellType,
)
from cellar.domain.screening_assay.melt_window import (
    MeltMeasure,
    MeltReadoutConfig,
    NamedBy,
    WindowFlag,
)
from cellar.domain.screening_assay.melting_step import (
    MeltingStep,
    MeltingStepSource,
    MeltingStepStatus,
)
from cellar.domain.screening_assay.protocol import Protocol, ReadoutDefinition
from cellar.domain.screening_assay.run import Plate, Run, Well
from cellar.domain.shared.errors import AuthorizationError, NotFoundError
from tests.fakes.fake_auth import FakeAuth
from tests.unit.application.screening.test_import_instrument_file import FakeUoW

WS = uuid.uuid4()
USER = uuid.uuid4()
CH = "350nm"
WINDOWS = {"Low": (25.0, 50.0), "Main": (50.0, 85.0)}


def _rd(window: str, measure: MeltMeasure) -> ReadoutDefinition:
    low, high = WINDOWS[window]
    prefix = "Tm" if measure is MeltMeasure.TM else "ΔTm"
    return ReadoutDefinition(
        protocol_id=uuid.UUID(int=0),
        name=f"{prefix} ({window})",
        data_type=ReadoutDataType.NUMERIC,
        unit="°C",
        aggregation=ReadoutAggregation.MEAN,
        melt_config=MeltReadoutConfig(
            window=window, measure=measure, channel_key=CH, low=low, high=high
        ),
    )


class Harness:
    def __init__(self, status: RunStatus = RunStatus.DRAFT, locked: bool = False) -> None:
        # Declared high window first: results must still come back ordered by low.
        self.defs = [
            _rd(w, m) for w in ("Main", "Low") for m in (MeltMeasure.TM, MeltMeasure.DELTA_TM)
        ]
        self.protocol = Protocol.create(
            workspace_id=WS,
            name="Thermal shift",
            protocol_type=ProtocolType.BIOCHEMICAL,
            created_by=USER,
            readout_definitions=self.defs,
        )
        self.run = Run.create(
            workspace_id=WS,
            protocol_id=self.protocol.id,
            run_date=date(2026, 11, 13),
            operator=USER,
        )
        plate = Plate(run_id=self.run.id, plate_number=1, format=PlateFormat.F96)
        self.run.plates.append(plate)
        self.ref = Well(plate_id=plate.id, row="A", column=1, well_type=WellType.REFERENCE)
        self.sample = Well(plate_id=plate.id, row="A", column=2, well_type=WellType.SAMPLE)
        self.run.wells.extend([self.ref, self.sample])
        self.run.status = status
        self.run.is_locked = locked
        self.steps: list[MeltingStep] = []
        self.auth = FakeAuth(role="viewer", workspace_id=WS)
        self.run_repo = AsyncMock()
        self.run_repo.find_by_id_in_workspace = AsyncMock(return_value=self.run)
        self.protocol_repo = AsyncMock()
        self.protocol_repo.find_by_id_in_workspace = AsyncMock(return_value=self.protocol)
        self.step_repo = AsyncMock()
        self.step_repo.find_by_run = AsyncMock(side_effect=lambda ws, rid: list(self.steps))
        self.traced = {(self.ref.id, CH), (self.sample.id, CH)}
        self.curve_repo = AsyncMock()
        self.curve_repo.list_traced = AsyncMock(side_effect=lambda ws, rid: set(self.traced))
        self.uc = GetMeltingAnalysis(
            uow=FakeUoW([]),
            run_repo=self.run_repo,
            protocol_repo=self.protocol_repo,
            step_repo=self.step_repo,
            curve_repo=self.curve_repo,
            runs=AsyncMock(runs_with_delta_tm=AsyncMock(return_value=[])),
        )

    def step(
        self,
        well: Well,
        value: float,
        status=MeltingStepStatus.UNREVIEWED,
        *,
        channel: str = CH,
        assigned_window: str | None = None,
    ) -> MeltingStep:
        s = MeltingStep(
            workspace_id=WS,
            run_id=self.run.id,
            well_id=well.id,
            channel_key=channel,
            source=MeltingStepSource.MANUAL,
            value=value,
            status=status,
            assigned_window=assigned_window,
        )
        self.steps.append(s)
        return s

    async def read(self, auth=None, run_id=None):  # type: ignore[no-untyped-def]
        return await self.uc(
            GetMeltingAnalysisQuery(workspace_id=WS, run_id=run_id or self.run.id),
            auth=auth or self.auth,
        )


async def test_returns_steps_windows_and_step_checks():
    h = Harness()
    h.step(h.sample, 70.0)
    h.step(h.ref, 71.0)
    h.step(h.ref, 36.0)
    out = (await h.read()).unwrap()

    assert out.run_id == h.run.id
    assert out.edit_refusal is None
    assert [(s.well_id, s.value) for s in out.steps] == [
        (h.ref.id, 36.0),
        (h.ref.id, 71.0),
        (h.sample.id, 70.0),
    ]
    assert [w.window for w in out.windows] == ["Low", "Main"]
    low, main = out.windows
    assert (low.channel_key, low.low, low.high) == (CH, 25.0, 50.0)
    by_name = {d.name: d.id for d in h.defs}
    assert main.tm_readout_id == by_name["Tm (Main)"]
    assert main.delta_tm_readout_id == by_name["ΔTm (Main)"]
    assert main.result.reference_tm == 71.0
    sample_main = next(p for p in main.result.positions if p.well_id == h.sample.id)
    assert (sample_main.tm, sample_main.delta_tm) == (70.0, -1.0)
    sample_low = next(p for p in low.result.positions if p.well_id == h.sample.id)
    assert sample_low.flags == (WindowFlag.NO_STEP,)
    assert [c.channel_key for c in out.step_checks] == [CH]
    assert out.step_checks[0].check.differs == frozenset({h.sample.id})


async def test_rejected_steps_are_listed_but_do_not_count():
    h = Harness()
    h.step(h.ref, 71.0)
    rejected = h.step(h.sample, 70.0, MeltingStepStatus.REJECTED)
    out = (await h.read()).unwrap()

    assert rejected in out.steps
    main = out.windows[1]
    sample = next(p for p in main.result.positions if p.well_id == h.sample.id)
    assert sample.tm is None
    assert sample.flags == (WindowFlag.NO_STEP,)


async def test_analysis_reports_how_each_tm_was_named():
    h = Harness()
    reference = h.step(h.ref, 71.0)
    assigned = h.step(h.sample, 40.0, assigned_window="Main")  # by temperature: in Low
    h.step(h.sample, 70.0)  # inside Main, but the assigned peak wins
    low, main = (await h.read()).unwrap().windows

    def named(window, well):  # type: ignore[no-untyped-def]
        p = next(p for p in window.result.positions if p.well_id == well.id)
        return (p.tm, p.named_by, p.step_id)

    assert named(main, h.sample) == (40.0, NamedBy.ASSIGNMENT, assigned.id)
    assert named(main, h.ref) == (71.0, NamedBy.RANGE, reference.id)
    assert named(low, h.sample) == (None, None, None)


async def test_analysis_lists_peaks_outside_every_window():
    h = Harness()
    h.step(h.ref, 71.0)
    h.step(h.sample, 70.0)
    unplaced = h.step(h.sample, 90.0)
    stale = h.step(h.sample, 92.0, assigned_window="Gone")
    h.step(h.sample, 94.0, assigned_window="Main")
    h.step(h.sample, 20.0, MeltingStepStatus.REJECTED)
    # A signal is judged against its own windows: this one has none.
    h.traced.add((h.sample.id, "330nm"))
    other_signal = h.step(h.sample, 70.0, channel="330nm")

    out = (await h.read()).unwrap()
    assert out.outside_every_window == (other_signal.id, unplaced.id, stale.id)


async def test_no_peak_is_outside_when_every_peak_is_in_a_window():
    h = Harness()
    h.step(h.ref, 71.0)
    h.step(h.sample, 36.0)
    assert (await h.read()).unwrap().outside_every_window == ()


@pytest.mark.parametrize(
    "status", [RunStatus.DRAFT, RunStatus.IN_PROGRESS, RunStatus.COMPLETED, RunStatus.REJECTED]
)
async def test_edit_refusal_is_none_on_a_completed_run(status):
    """Peaks can change on every run that can still be recalculated."""
    h = Harness(status=status)
    assert (await h.read()).unwrap().edit_refusal is None


async def test_edit_refusal_on_an_approved_run():
    h = Harness(status=RunStatus.APPROVED)
    refusal = (await h.read()).unwrap().edit_refusal
    assert refusal == NOT_EDITABLE


@pytest.mark.parametrize("status", [RunStatus.DRAFT, RunStatus.COMPLETED, RunStatus.APPROVED])
async def test_edit_refusal_on_a_locked_run(status):
    h = Harness(status=status, locked=True)
    assert (await h.read()).unwrap().edit_refusal == LOCKED


async def test_run_not_found():
    h = Harness()
    h.run_repo.find_by_id_in_workspace = AsyncMock(return_value=None)
    failure = (await h.read()).failure()
    assert isinstance(failure, NotFoundError)
    h.run_repo.find_by_id_in_workspace.assert_awaited_with(WS, h.run.id)
    h.step_repo.find_by_run.assert_not_awaited()


async def test_unauthenticated_raises_authorization_error():
    h = Harness()
    with pytest.raises(AuthorizationError):
        await h.read(auth=FakeAuth(role="guest", workspace_id=WS))
    h.run_repo.find_by_id_in_workspace.assert_not_awaited()


async def test_other_workspace_is_not_found():
    h = Harness()
    with pytest.raises(NotFoundError):
        await h.read(auth=FakeAuth(role="viewer"))
    h.run_repo.find_by_id_in_workspace.assert_not_awaited()


async def test_position_without_a_trace_on_the_channel_is_not_evaluated():
    h = Harness()
    h.step(h.ref, 71.0)
    h.traced = {(h.ref.id, CH), (h.sample.id, "other")}
    out = (await h.read()).unwrap()

    for w in out.windows:
        assert [p.well_id for p in w.result.positions] == [h.ref.id]
    (check,) = out.step_checks
    assert check.check.differs == frozenset()


def _series_rd(name: str, measure: MeltMeasure, **param) -> ReadoutDefinition:
    low, high = WINDOWS["Main"]
    return ReadoutDefinition(
        protocol_id=uuid.UUID(int=0),
        name=name,
        data_type=ReadoutDataType.NUMERIC,
        unit="°C",
        aggregation=ReadoutAggregation.MEAN,
        melt_config=MeltReadoutConfig(
            window="Main", measure=measure, channel_key=CH, low=low, high=high, **param
        ),
    )


async def test_series_values_listed_per_window_with_the_engine_numbers():
    h = Harness()
    extra = [
        _series_rd("Max ΔTm (Main)", MeltMeasure.MAX_DELTA_TM),
        _series_rd(
            "ΔTm at 10 µM (Main)", MeltMeasure.DELTA_TM_AT_CONCENTRATION, concentration=10.0
        ),
        _series_rd(
            "ΔTm at 50 µM (Main)", MeltMeasure.DELTA_TM_AT_CONCENTRATION, concentration=50.0
        ),
    ]
    for rd in extra:
        h.protocol.add_readout_definition(rd)
    batch = uuid.uuid4()
    h.sample.batch_id, h.sample.dose = batch, 10.0
    second = Well(
        plate_id=h.ref.plate_id,
        row="A",
        column=3,
        well_type=WellType.SAMPLE,
        batch_id=batch,
        dose=50.0,
    )
    h.run.wells.append(second)
    h.traced.add((second.id, CH))
    h.step(h.ref, 71.0)
    h.step(h.sample, 70.0)
    h.step(second, 63.0)

    main = next(w for w in (await h.read()).unwrap().windows if w.window == "Main")

    by_name = {d.name: d.id for d in h.defs}
    assert main.delta_tm_readout_id == by_name["ΔTm (Main)"]
    got = {s.readout_name: s for s in main.series}
    assert list(got) == ["Max ΔTm (Main)", "ΔTm at 10 µM (Main)", "ΔTm at 50 µM (Main)"]
    [mx] = got["Max ΔTm (Main)"].values
    assert (mx.batch_id, mx.value, mx.concentration) == (batch, -8.0, 50.0)
    assert got["ΔTm at 10 µM (Main)"].concentration == 10.0
    assert [v.value for v in got["ΔTm at 10 µM (Main)"].values] == [-1.0]
    assert got["Max ΔTm (Main)"].readout_id == extra[0].id
    assert got["Max ΔTm (Main)"].measure is MeltMeasure.MAX_DELTA_TM


async def test_window_without_series_readouts_has_no_series():
    h = Harness()
    h.step(h.ref, 71.0)
    assert all(w.series == () for w in (await h.read()).unwrap().windows)
