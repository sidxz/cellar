"""A transition's readouts: one per measure, named, united and aggregated for what it measures.

The one place a transition (a named temperature window on a signal) becomes readout
definitions, whether it is added to a protocol later or set up when the protocol is created.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from cellar.domain.screening_assay.enums import ReadoutAggregation, ReadoutDataType
from cellar.domain.screening_assay.melt_window import MeltMeasure, MeltReadoutConfig
from cellar.domain.screening_assay.protocol import ReadoutDefinition
from cellar.domain.shared.enums import ConcentrationUnit
from cellar.domain.shared.errors import ValidationError
from cellar.domain.shared.units import canonical_unit


@dataclass(frozen=True)
class TransitionSpec:
    window: str
    channel_key: str
    low: float
    high: float
    measures: tuple[MeltMeasure, ...]  # at least one, no repeats
    # Each parameter goes with, and only with, its measure.
    threshold: float | None = None
    concentration: float | None = None


def transition_readouts(
    spec: TransitionSpec,
    *,
    protocol_id: uuid.UUID,
    dose_unit: ConcentrationUnit,
    first_order: int,
) -> list[ReadoutDefinition]:
    """One readout per measure, in declaration order (Tm, ΔTm, then series values).

    Raises ValidationError for no measure, a repeated one, or a parameter without its measure
    (and the limits' own checks, through ``MeltReadoutConfig``)."""
    if not spec.measures or len(set(spec.measures)) != len(spec.measures):
        raise ValidationError("Choose at least one value to report. Choose each value only once.")
    if (spec.threshold is not None) != (
        MeltMeasure.LOWEST_SHIFT_CONCENTRATION in spec.measures
    ) or (spec.concentration is not None) != (
        MeltMeasure.DELTA_TM_AT_CONCENTRATION in spec.measures
    ):
        raise ValidationError(
            "If you choose lowest shifting concentration, enter a shift threshold. If you "
            "choose ΔTm at a stated concentration, enter that concentration. Leave each "
            "blank otherwise."
        )
    dose = canonical_unit(dose_unit.value) or dose_unit.value
    readouts: list[ReadoutDefinition] = []
    for i, measure in enumerate(m for m in MeltMeasure if m in spec.measures):
        cfg = MeltReadoutConfig(
            window=spec.window,
            measure=measure,
            channel_key=spec.channel_key,
            low=spec.low,
            high=spec.high,
            threshold=spec.threshold
            if measure is MeltMeasure.LOWEST_SHIFT_CONCENTRATION
            else None,
            concentration=(
                spec.concentration if measure is MeltMeasure.DELTA_TM_AT_CONCENTRATION else None
            ),
        )
        readouts.append(_readout(cfg, protocol_id, dose, first_order + i))
    return readouts


def _readout(
    cfg: MeltReadoutConfig, protocol_id: uuid.UUID, dose: str, display_order: int
) -> ReadoutDefinition:
    unit, aggregation = "°C", ReadoutAggregation.MEAN
    match cfg.measure:
        case MeltMeasure.TM:
            name = f"Tm ({cfg.window})"
        case MeltMeasure.DELTA_TM:
            name = f"ΔTm ({cfg.window})"
        case MeltMeasure.MAX_DELTA_TM:
            name = f"Max ΔTm ({cfg.window})"
        case MeltMeasure.LOWEST_SHIFT_CONCENTRATION:
            name = f"Lowest shifting conc. ({cfg.window}, ±{cfg.threshold:g} °C)"
            # Concentrations are log-spaced, as potencies are.
            unit, aggregation = dose, ReadoutAggregation.GEOMETRIC_MEAN
        case MeltMeasure.DELTA_TM_AT_CONCENTRATION:
            name = f"ΔTm at {cfg.concentration:g} {dose} ({cfg.window})"
    return ReadoutDefinition(
        protocol_id=protocol_id,
        name=name,
        data_type=ReadoutDataType.NUMERIC,
        unit=unit,
        aggregation=aggregation,
        display_order=display_order,
        melt_config=cfg,
    )
