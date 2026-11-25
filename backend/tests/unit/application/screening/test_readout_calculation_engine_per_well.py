"""A calculated readout worked out for each well, against the same plate's controls."""

from __future__ import annotations

import uuid
from datetime import date
from unittest.mock import AsyncMock

import pytest
from returns.result import Success

from cellar.application.screening.readout_calculation_engine import ReadoutCalculationEngine
from cellar.domain.screening_assay.enums import (
    CalculationScope,
    PlateFormat,
    ProtocolType,
    ReadoutAggregation,
    ReadoutDataType,
    WellType,
)
from cellar.domain.screening_assay.plate_normalizer import PlateNormalizer
from cellar.domain.screening_assay.protocol import Protocol, ReadoutDefinition
from cellar.domain.screening_assay.readout_data import ReadoutData
from cellar.domain.screening_assay.replicate_aggregator import ReplicateAggregator
from cellar.domain.screening_assay.run import Plate, Run, Well
from cellar.domain.shared.value_objects import QualifiedValue, Qualifier
from cellar.infrastructure.computation.asteval_evaluator import AstevalFormulaEvaluator

WS = uuid.uuid4()
_PH = uuid.UUID(int=0)
NEG, SAMPLE, BLANK, POS = (
    WellType.NEGATIVE_CONTROL,
    WellType.SAMPLE,
    WellType.BLANK,
    WellType.POSITIVE_CONTROL,
)


def _rd(name: str, formula: str | None = None, *, well: bool = True) -> ReadoutDefinition:
    return ReadoutDefinition(
        protocol_id=_PH,
        name=name,
        data_type=ReadoutDataType.NUMERIC,
        aggregation=ReadoutAggregation.MEAN,
        is_calculated=formula is not None,
        calculation_formula=formula,
        calculation_scope=(
            CalculationScope.WELL if formula is not None and well else CalculationScope.COMPOUND
        ),
    )


TM = _rd("Tm")
DTM = _rd("ΔTm", "[Tm] - neg_mean([Tm])")


class Plates:
    """A run with plates of wells, and the raw rows given to them."""

    def __init__(self, protocol: Protocol) -> None:
        self.run = Run.create(
            workspace_id=WS, protocol_id=protocol.id, run_date=date(2026, 11, 24), operator=_PH
        )
        self.rows: list[ReadoutData] = []
        self.molecule: dict[uuid.UUID, uuid.UUID] = {}

    def plate(self, number: int) -> uuid.UUID:
        plate = Plate(run_id=self.run.id, plate_number=number, format=PlateFormat.F96)
        self.run.plates.append(plate)
        return plate.id

    def well(
        self,
        plate_id: uuid.UUID,
        role: WellType,
        tm: float,
        *,
        molecule: uuid.UUID | None = None,
        qualifier: Qualifier = Qualifier.EQUAL,
        outlier: bool = False,
    ) -> uuid.UUID:
        n = len(self.run.wells)
        mol = molecule or (uuid.uuid4() if role == SAMPLE else None)
        well = Well(
            plate_id=plate_id,
            row="ABCDEFGH"[n // 12],
            column=n % 12 + 1,
            well_type=role,
            batch_id=uuid.uuid4() if mol else None,
        )
        self.run.wells.append(well)
        if mol:
            self.molecule[well.id] = mol
        self.rows.append(
            ReadoutData(
                workspace_id=WS,
                run_id=self.run.id,
                well_id=well.id,
                molecule_id=mol,
                batch_id=well.batch_id,
                readout_definition_id=TM.id,
                value=QualifiedValue(value=tm, qualifier=qualifier),
                is_outlier=outlier,
            )
        )
        return well.id


async def _compute(protocol: Protocol, plates: Plates):
    readout_repo, run_repo, protocol_repo = AsyncMock(), AsyncMock(), AsyncMock()
    run_repo.find_by_id_in_workspace = AsyncMock(return_value=plates.run)
    protocol_repo.find_by_id_in_workspace = AsyncMock(return_value=protocol)
    readout_repo.find_by_run.return_value = plates.rows
    readout_repo.delete_computed_for_run.return_value = 0
    uow = AsyncMock()
    uow.is_active = True
    engine = ReadoutCalculationEngine(
        uow=uow,
        formula_evaluator=AstevalFormulaEvaluator(),
        plate_normalizer=PlateNormalizer(),
        replicate_aggregator=ReplicateAggregator(),
        readout_data_repo=readout_repo,
        run_repo=run_repo,
        protocol_repo=protocol_repo,
        dispatcher=AsyncMock(),
    )
    result = await engine.compute_for_run(plates.run.id, workspace_id=WS)
    assert isinstance(result, Success), result
    return result.unwrap()


def _protocol(*readouts: ReadoutDefinition) -> Protocol:
    return Protocol.create(
        workspace_id=WS,
        name="Plate thermal shift",
        protocol_type=ProtocolType.BIOCHEMICAL,
        created_by=_PH,
        readout_definitions=[TM, *readouts],
    )


def _per_well(out, rd: ReadoutDefinition) -> dict[uuid.UUID, float]:
    return {
        r.well_id: r.value.value
        for r in out.computed_readouts
        if r.readout_definition_id == rd.id and r.well_id is not None
    }


def _per_compound(out, rd: ReadoutDefinition) -> dict[uuid.UUID, float]:
    return {
        r.molecule_id: r.value.value
        for r in out.computed_readouts
        if r.readout_definition_id == rd.id and r.well_id is None
    }


@pytest.mark.asyncio
async def test_delta_tm_per_well_against_the_plates_dmso() -> None:
    protocol = _protocol(DTM)
    p = Plates(protocol)
    plate = p.plate(1)
    d1, d2 = p.well(plate, NEG, 57.0), p.well(plate, NEG, 57.4)
    a, b = p.well(plate, SAMPLE, 63.6), p.well(plate, SAMPLE, 55.0)
    blank = p.well(plate, BLANK, 30.0)
    out = await _compute(protocol, p)
    got = _per_well(out, DTM)
    assert got[a] == pytest.approx(6.4)
    assert got[b] == pytest.approx(-2.2)
    assert got[d1] == pytest.approx(-0.2) and got[d2] == pytest.approx(0.2)
    assert blank not in got
    rows = {r.well_id: r for r in out.computed_readouts if r.readout_definition_id == DTM.id}
    assert rows[a].is_computed and rows[a].normalization_applied is None
    assert rows[a].molecule_id == p.molecule[a]
    assert out.fit_warnings == []


@pytest.mark.asyncio
async def test_an_outlier_control_is_left_out_of_the_mean() -> None:
    protocol = _protocol(DTM)
    p = Plates(protocol)
    plate = p.plate(1)
    p.well(plate, NEG, 57.0)
    p.well(plate, NEG, 70.0, outlier=True)
    a = p.well(plate, SAMPLE, 63.0)
    out = await _compute(protocol, p)
    assert _per_well(out, DTM)[a] == pytest.approx(6.0)


@pytest.mark.asyncio
async def test_a_plate_without_controls_gets_no_value_and_a_warning() -> None:
    avg = _rd("ΔTm x2", "[ΔTm] * 2", well=False)
    protocol = _protocol(DTM, avg)
    p = Plates(protocol)
    one, two = p.plate(1), p.plate(2)
    p.well(one, NEG, 57.0)
    a = p.well(one, SAMPLE, 63.0)
    b = p.well(two, SAMPLE, 60.0)
    out = await _compute(protocol, p)
    negs = {w.id for w in p.run.wells if w.well_type == NEG}
    assert set(_per_well(out, DTM)) == {a} | negs
    assert b not in _per_well(out, DTM)
    # The compound on plate 2 has no ΔTm: its per-compound formula is skipped, not fatal.
    compounds = _per_compound(out, avg)
    assert compounds == {p.molecule[a]: pytest.approx(12.0)}
    assert "ΔTm: plate 2 has no negative-control wells with Tm; no ΔTm there." in out.fit_warnings
    assert "ΔTm x2: 1 compound skipped (no ΔTm)." in out.fit_warnings


@pytest.mark.asyncio
async def test_a_censored_source_gives_no_value() -> None:
    protocol = _protocol(DTM)
    p = Plates(protocol)
    plate = p.plate(1)
    p.well(plate, NEG, 57.0)
    hot = p.well(plate, SAMPLE, 95.0, qualifier=Qualifier.GREATER_THAN)
    out = await _compute(protocol, p)
    assert hot not in _per_well(out, DTM)
    assert "ΔTm: 1 well had no value (censored Tm)." in out.fit_warnings


@pytest.mark.asyncio
async def test_per_well_readouts_follow_their_dependencies() -> None:
    double = _rd("Double ΔTm", "[ΔTm] * 2")
    protocol = _protocol(double, DTM)  # listed before what it reads
    p = Plates(protocol)
    plate = p.plate(1)
    p.well(plate, NEG, 57.0)
    a = p.well(plate, SAMPLE, 60.0)
    out = await _compute(protocol, p)
    assert _per_well(out, double)[a] == pytest.approx(6.0)


@pytest.mark.asyncio
async def test_division_by_a_zero_mean_skips_the_well() -> None:
    fold = _rd("Fold", "[Tm] / neg_mean([Tm])")
    protocol = _protocol(fold)
    p = Plates(protocol)
    plate = p.plate(1)
    p.well(plate, NEG, 0.0)
    a = p.well(plate, SAMPLE, 60.0)
    out = await _compute(protocol, p)
    assert a not in _per_well(out, fold)
    assert any(
        w.startswith("Fold: ") and "the formula could not be worked out" in w
        for w in out.fit_warnings
    )


@pytest.mark.asyncio
async def test_a_chain_follows_names_with_symbols_whatever_the_order() -> None:
    pct = _rd("% of DMSO", "100 * [Tm] / neg_mean([Tm])")
    inhibition = _rd("% inhibition", "100 - [% of DMSO]")
    protocol = _protocol(inhibition, pct)  # listed before what it reads
    p = Plates(protocol)
    plate = p.plate(1)
    p.well(plate, NEG, 50.0)
    a = p.well(plate, SAMPLE, 40.0)
    out = await _compute(protocol, p)
    assert _per_well(out, inhibition)[a] == pytest.approx(20.0)


@pytest.mark.asyncio
async def test_a_readout_named_only_in_a_control_average_is_not_needed_in_each_well() -> None:
    background = _rd("Background")
    corrected = _rd("Corrected", "[Tm] - blank_mean([Background])")
    protocol = _protocol(background, corrected)
    p = Plates(protocol)
    plate = p.plate(1)
    blank = p.well(plate, BLANK, 0.0)
    p.rows.append(
        ReadoutData(
            workspace_id=WS,
            run_id=p.run.id,
            well_id=blank,
            molecule_id=None,
            batch_id=None,
            readout_definition_id=background.id,
            value=QualifiedValue(value=2.0),
        )
    )
    a = p.well(plate, SAMPLE, 60.0)
    out = await _compute(protocol, p)
    assert _per_well(out, corrected)[a] == pytest.approx(58.0)
