"""Which of a compound's values stands for it: the direction a readout is read in."""

from __future__ import annotations

import pytest

from cellar.domain.screening_assay.readout_best import BestDirection, best_direction, pick_best
from cellar.domain.shared.enums import Qualifier

EQ, GT = Qualifier.EQUAL, Qualifier.GREATER_THAN


@pytest.mark.parametrize(
    ("data_type", "measure", "expected"),
    [
        ("numeric", None, BestDirection.HIGH),
        ("dose_response", None, BestDirection.LOW),
        ("numeric", "tm", BestDirection.MAGNITUDE),
        ("numeric", "delta_tm", BestDirection.MAGNITUDE),
        ("numeric", "max_delta_tm", BestDirection.MAGNITUDE),
        ("numeric", "delta_tm_at_concentration", BestDirection.MAGNITUDE),
        ("numeric", "lowest_shift_concentration", BestDirection.LOW),
    ],
)
def test_best_direction(data_type, measure, expected):
    assert best_direction(data_type, measure) is expected


def test_magnitude_keeps_the_sign_of_the_largest_shift():
    # CC-014538's ΔTm: a -8.5 shift must not lose to +1.4.
    values = [(-8.5, EQ), (-7.8, EQ), (-6.3, EQ), (1.4, EQ)]
    assert pick_best(values, BestDirection.MAGNITUDE) == (-8.5, EQ)


def test_high_and_low():
    values = [(3.0, EQ), (50.0, GT), (6.25, EQ)]
    assert pick_best(values, BestDirection.HIGH) == (50.0, GT)
    assert pick_best(values, BestDirection.LOW) == (3.0, EQ)


def test_no_values():
    assert pick_best([], BestDirection.HIGH) is None


def test_best_of_min_max_matches_pick_best():
    from cellar.domain.screening_assay.readout_best import best_of_range

    assert best_of_range(-8.5, 1.4, BestDirection.MAGNITUDE) == -8.5
    assert best_of_range(-1.0, 4.0, BestDirection.MAGNITUDE) == 4.0
    assert best_of_range(-1.0, 4.0, BestDirection.HIGH) == 4.0
    assert best_of_range(-1.0, 4.0, BestDirection.LOW) == -1.0
    assert best_of_range(None, None, BestDirection.MAGNITUDE) is None


def test_a_chosen_direction_wins_over_the_one_derived_from_the_readout():
    assert best_direction("numeric", None, "magnitude") is BestDirection.MAGNITUDE
    assert best_direction("numeric", "delta_tm", "high") is BestDirection.HIGH
    assert best_direction("numeric", None, None) is BestDirection.HIGH


def _plate_protocol(delta):
    import uuid

    from cellar.domain.screening_assay.enums import ProtocolType, ReadoutDataType
    from cellar.domain.screening_assay.protocol import Protocol, ReadoutDefinition

    tm = ReadoutDefinition(protocol_id=uuid.uuid4(), name="Tm", data_type=ReadoutDataType.NUMERIC)
    return Protocol.create(
        workspace_id=uuid.uuid4(),
        name="Plate thermal shift",
        protocol_type=ProtocolType.BIOCHEMICAL,
        created_by=uuid.uuid4(),
        readout_definitions=[tm, delta],
    )


def _delta(**kwargs):
    import uuid

    from cellar.domain.screening_assay.enums import ReadoutDataType
    from cellar.domain.screening_assay.protocol import ReadoutDefinition

    return ReadoutDefinition(
        protocol_id=uuid.uuid4(), name="Shift", data_type=ReadoutDataType.NUMERIC, **kwargs
    )


def test_a_readout_keeps_the_best_value_chosen_for_it_and_none_means_as_derived():
    assert _delta().best_direction is None
    assert _delta(best_direction=BestDirection.MAGNITUDE).best_direction is BestDirection.MAGNITUDE


def test_the_best_value_of_a_readout_in_use_changes_without_a_new_version():
    from cellar.domain.screening_assay.protocol import ReadoutUsage

    delta = _delta()
    protocol = _plate_protocol(delta)
    protocol.publish()
    used = ReadoutUsage(reasons=("has values in 3 runs",))
    protocol.update_readout_definition(
        delta.id, best_direction=BestDirection.MAGNITUDE, usage=used
    )
    assert protocol.readout_definitions[1].best_direction is BestDirection.MAGNITUDE


def test_a_new_version_keeps_the_best_value():
    from cellar.domain.screening_assay.protocol_versioning_service import (
        ProtocolVersioningService,
    )

    protocol = _plate_protocol(_delta(best_direction=BestDirection.MAGNITUDE))
    protocol.publish()
    successor = ProtocolVersioningService().create_new_version(protocol)
    assert successor.readout_definitions[1].best_direction is BestDirection.MAGNITUDE


def test_an_unknown_best_value_is_refused():
    from cellar.domain.shared.errors import ValidationError

    with pytest.raises(ValidationError, match="Largest absolute value"):
        _delta(best_direction="best")
