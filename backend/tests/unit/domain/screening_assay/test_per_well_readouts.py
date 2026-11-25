"""A calculated readout worked out for each well: what a protocol accepts."""

from __future__ import annotations

import uuid

import pytest

from cellar.domain.screening_assay.enums import (
    CalculationScope,
    ProtocolType,
    ReadoutAggregation,
    ReadoutDataType,
)
from cellar.domain.screening_assay.melt_window import MeltMeasure, MeltReadoutConfig
from cellar.domain.screening_assay.protocol import Protocol, ReadoutDefinition, ReadoutUsage
from cellar.domain.shared.errors import ConflictError, ValidationError

WELL = CalculationScope.WELL


def _rd(name: str, **kwargs) -> ReadoutDefinition:
    kwargs.setdefault("data_type", ReadoutDataType.NUMERIC)
    return ReadoutDefinition(protocol_id=uuid.uuid4(), name=name, **kwargs)


def _per_well(name: str, formula: str) -> ReadoutDefinition:
    return _rd(
        name,
        is_calculated=True,
        calculation_formula=formula,
        calculation_scope=WELL,
        aggregation=ReadoutAggregation.MEAN,
    )


def _protocol(*readouts: ReadoutDefinition) -> Protocol:
    return Protocol.create(
        workspace_id=uuid.uuid4(),
        name="Plate thermal shift",
        protocol_type=ProtocolType.BIOCHEMICAL,
        created_by=uuid.uuid4(),
        readout_definitions=list(readouts),
    )


def test_existing_readouts_are_worked_out_per_compound() -> None:
    assert _rd("Tm").calculation_scope is CalculationScope.COMPOUND


def test_well_scope_requires_a_calculated_readout() -> None:
    with pytest.raises(ValidationError, match="calculated"):
        _rd("Tm", calculation_scope=WELL)


def test_a_per_well_readout_says_how_a_compounds_wells_combine() -> None:
    with pytest.raises(ValidationError, match="combine"):
        _rd(
            "ΔTm",
            is_calculated=True,
            calculation_formula="[Tm] - neg_mean([Tm])",
            calculation_scope=WELL,
        )


def test_a_control_function_needs_the_well_scope() -> None:
    with pytest.raises(ValidationError, match="worked out for each well"):
        _rd("ΔTm", is_calculated=True, calculation_formula="[Tm] - neg_mean([Tm])")


def test_a_per_well_formula_names_no_other_protocol() -> None:
    with pytest.raises(ValidationError, match="another protocol"):
        _per_well("ΔTm", "@{PRT-00001}.Tm - 1")


def test_a_per_well_formula_reads_values_measured_per_well() -> None:
    window = MeltReadoutConfig(
        window="Unfolding", measure=MeltMeasure.TM, channel_key="ratio", low=20, high=95
    )
    protocol = _protocol(
        _rd("Tm", unit="°C"),
        _rd("Tm (Unfolding)", unit="°C", melt_config=window),
        _rd("Avg", is_calculated=True, calculation_formula="[Tm] * 1"),
    )
    protocol.add_readout_definition(_per_well("ΔTm", "[Tm] - neg_mean([Tm])"))
    protocol.add_readout_definition(_per_well("ΔTm x2", "[ΔTm] * 2"))
    with pytest.raises(ValidationError, match="Tm \\(Unfolding\\)"):
        protocol.add_readout_definition(_per_well("Shift", "[Tm (Unfolding)] - 1"))
    with pytest.raises(ValidationError, match="'Avg'"):
        protocol.add_readout_definition(_per_well("From avg", "[Avg] - neg_mean([Tm])"))


def test_the_check_runs_when_a_protocol_is_created() -> None:
    with pytest.raises(ValidationError, match="'Avg'"):
        _protocol(
            _rd("Tm"),
            _rd("Avg", is_calculated=True, calculation_formula="[Tm] * 1"),
            _per_well("From avg", "[Avg] - neg_mean([Avg])"),
        )


def test_changing_the_scope_of_a_readout_in_use_needs_a_new_version() -> None:
    calc = _rd(
        "Doubled",
        is_calculated=True,
        calculation_formula="[Tm] * 2",
        aggregation=ReadoutAggregation.MEAN,
    )
    protocol = _protocol(_rd("Tm"), calc)
    protocol.publish()
    used = ReadoutUsage(reasons=("has values in 3 runs",))
    with pytest.raises(ConflictError, match="calculation_scope"):
        protocol.update_readout_definition(calc.id, calculation_scope=WELL, usage=used)


def test_a_new_version_keeps_the_scope() -> None:
    from cellar.domain.screening_assay.protocol_versioning_service import (
        ProtocolVersioningService,
    )

    protocol = _protocol(_rd("Tm"), _per_well("ΔTm", "[Tm] - neg_mean([Tm])"))
    protocol.publish()
    successor = ProtocolVersioningService().create_new_version(protocol)
    assert [rd.calculation_scope for rd in successor.readout_definitions] == [
        CalculationScope.COMPOUND,
        WELL,
    ]


def test_a_per_well_formula_names_only_readouts_of_the_protocol() -> None:
    protocol = _protocol(_rd("Tm"))
    with pytest.raises(ValidationError, match="'TM'"):
        protocol.add_readout_definition(_per_well("ΔTm", "[Tm] - neg_mean([TM])"))
    with pytest.raises(ValidationError, match="'Tmm'"):
        protocol.add_readout_definition(_per_well("ΔTm", "[Tmm] - 1"))
    with pytest.raises(ValidationError, match="'Tmm'"):
        _protocol(_rd("Tm"), _per_well("ΔTm", "[Tmm] - neg_mean([Tmm])"))


def test_a_per_well_formula_reads_numbers() -> None:
    protocol = _protocol(_rd("Tm"), _rd("Note", data_type=ReadoutDataType.TEXT))
    with pytest.raises(ValidationError, match="'Note'"):
        protocol.add_readout_definition(_per_well("Shift", "[Note] - neg_mean([Note])"))


def test_an_edit_that_breaks_a_per_well_formula_reading_it_is_refused() -> None:
    first = _per_well("Scaled", "[Tm] * 2")
    tm = _rd("Tm")
    protocol = _protocol(tm, first, _per_well("Scaled + 1", "[Scaled] + 1"))
    with pytest.raises(ValidationError, match="'Scaled'"):
        protocol.update_readout_definition(first.id, calculation_scope=CalculationScope.COMPOUND)
    with pytest.raises(ValidationError, match="'Tm'"):
        protocol.update_readout_definition(tm.id, is_calculated=True, calculation_formula="1 + 1")


def test_per_well_formulas_may_not_go_round_in_a_circle() -> None:
    with pytest.raises(ValidationError, match="circle"):
        _protocol(_rd("Tm"), _per_well("A", "[B] * 2"), _per_well("B", "[A] + [Tm]"))
    a = _per_well("A", "[Tm] * 2")
    protocol = _protocol(_rd("Tm"), a, _per_well("B", "[A] + 1"))
    with pytest.raises(ValidationError, match="circle"):
        protocol.update_readout_definition(a.id, calculation_formula="[B] * 2")
