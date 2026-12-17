"""A collection managed by another app: only that app changes its contents or details."""

import uuid

import pytest

from cellar.domain.research_organization.collection import Collection
from cellar.domain.research_organization.events import (
    CollectionManagementSet,
    CollectionReleased,
)
from cellar.domain.research_organization.management import (
    CampaignManagedElsewhereError,
    CollectionManagedElsewhereError,
    Management,
)
from cellar.domain.shared.errors import ConflictError, DataLockedError, ValidationError

DAIKON = Management(
    managed_by="daikon", url="http://localhost:3002/hit-assessment/HA1", label="DAIKON"
)


def _collection() -> Collection:
    return Collection.create(
        workspace_id=uuid.uuid4(), name="Series A · evolution", created_by=uuid.uuid4()
    )


def _managed() -> Collection:
    c = _collection()
    c.set_management(DAIKON, user_id=uuid.uuid4())
    c.clear_events()
    return c


def test_unmanaged_collection_is_writable_by_anyone():
    _collection().ensure_writable_by(None)
    _collection().ensure_writable_by("daikon")


def test_managing_app_may_write():
    _managed().ensure_writable_by("daikon")


@pytest.mark.parametrize("acting", [None, "other-app"])
def test_others_are_refused_with_the_label_and_url(acting):
    with pytest.raises(CollectionManagedElsewhereError) as caught:
        _managed().ensure_writable_by(acting)
    error = caught.value
    assert isinstance(error, DataLockedError)
    assert not isinstance(error, CampaignManagedElsewhereError)
    assert error.message == "This collection is managed in DAIKON; change it there."
    assert error.body_extras() == {
        "managed_by": "daikon",
        "managed_label": "DAIKON",
        "managed_url": DAIKON.url,
    }


def test_set_management_registers_event():
    c = _collection()
    who = uuid.uuid4()
    c.set_management(DAIKON, user_id=who)
    assert c.management == DAIKON
    [event] = [e for e in c.collect_events() if isinstance(e, CollectionManagementSet)]
    assert (event.aggregate_type, event.managed_by, event.url, event.label, event.set_by) == (
        "Collection",
        "daikon",
        DAIKON.url,
        "DAIKON",
        who,
    )


def test_set_management_again_by_the_same_app_updates_it():
    c = _managed()
    moved = Management(managed_by="daikon", url="https://d.org/hit-assessment/HA2", label="DAIKON")
    c.set_management(moved, user_id=uuid.uuid4())
    assert c.management == moved


def test_set_management_by_another_app_conflicts():
    c = _managed()
    other = Management(managed_by="other-app", url="https://o.org/x", label="Other")
    with pytest.raises(ConflictError, match="This collection is already managed in DAIKON"):
        c.set_management(other, user_id=uuid.uuid4())
    assert c.management == DAIKON


def test_release_needs_a_reason_and_a_managed_collection():
    with pytest.raises(ValidationError):
        _managed().release_management(reason="  ", user_id=uuid.uuid4())
    with pytest.raises(ConflictError):
        _collection().release_management(reason="assessment closed", user_id=uuid.uuid4())


def test_release_clears_and_registers_event():
    c = _managed()
    who = uuid.uuid4()
    c.release_management(reason=" assessment closed ", user_id=who)
    assert c.management is None
    c.ensure_writable_by(None)
    [event] = [e for e in c.collect_events() if isinstance(e, CollectionReleased)]
    assert (event.previous_managed_by, event.previous_label, event.reason, event.released_by) == (
        "daikon",
        "DAIKON",
        "assessment closed",
        who,
    )
    assert event.audit_reason == "assessment closed"


def test_management_is_independent_of_the_freeze():
    """A frozen collection still refuses everyone; marking or releasing does not unfreeze it."""
    c = _managed()
    c.freeze(derived_from_campaign_id=uuid.uuid4())
    c.release_management(reason="assessment closed", user_id=None)
    assert c.is_frozen
