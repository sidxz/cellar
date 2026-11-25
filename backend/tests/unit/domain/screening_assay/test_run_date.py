"""A run's date follows the experiment: it can change while the run is open, audited."""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from cellar.domain.screening_assay.events import RunDateChanged
from cellar.domain.shared.errors import ConflictError
from tests.unit.domain.screening_assay.test_run import _make_run


def _run():
    return _make_run(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), run_date=date(2026, 11, 24))


def test_a_draft_run_takes_the_date_it_was_recorded_and_says_so() -> None:
    run = _run()
    run.clear_events()
    run.change_run_date(date(2026, 11, 2))
    assert run.run_date == date(2026, 11, 2)
    (event,) = [e for e in run.collect_events() if isinstance(e, RunDateChanged)]
    assert event.audit_changes() == [("run_date", "2026-11-24", "2026-11-02")]


def test_the_same_date_changes_nothing() -> None:
    run = _run()
    run.clear_events()
    run.change_run_date(date(2026, 11, 24))
    assert run.collect_events() == []


def test_an_in_progress_run_can_change_its_date() -> None:
    run = _run()
    run.start()
    run.change_run_date(date(2026, 11, 2))
    assert run.run_date == date(2026, 11, 2)


def test_a_completed_run_keeps_its_date() -> None:
    run = _run()
    run.start()
    run.complete(plate_count=0, data_point_count=0)
    with pytest.raises(ConflictError, match="draft or in progress"):
        run.change_run_date(date(2026, 11, 2))
