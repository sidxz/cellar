"""Domain events for Screening & Assay context."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from cellar.domain.shared.events import DomainEvent

# ---------------------------------------------------------------------------
# Protocol events
# ---------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class ProtocolCreated(DomainEvent):
    name: str
    version: int
    protocol_type: str


@dataclass(frozen=True, kw_only=True)
class ProtocolVersionCreated(DomainEvent):
    parent_protocol_id: uuid.UUID
    version: int


@dataclass(frozen=True, kw_only=True)
class ProtocolPublished(DomainEvent):
    pass


@dataclass(frozen=True, kw_only=True)
class ProtocolRetired(DomainEvent):
    reason: str | None = None


@dataclass(frozen=True, kw_only=True)
class TargetRenamed(DomainEvent):
    """A registry target's name or organism changed on sync; its protocols' names follow."""

    old_name: str
    new_name: str
    old_organism: str | None
    new_organism: str | None


@dataclass(frozen=True, kw_only=True)
class ProtocolCorrected(DomainEvent):
    """A fact on a published protocol was corrected. Audited with the reason, whether or not
    the generated name changes."""

    field: str
    old_value: str | None
    new_value: str | None
    reason: str

    @property
    def audit_reason(self) -> str:
        return self.reason

    def audit_changes(self) -> list[tuple[str, str | None, str | None]]:
        return [(self.field, self.old_value, self.new_value)]


@dataclass(frozen=True, kw_only=True)
class ProtocolRenamed(DomainEvent):
    """The generated name changed. Audited with the old name, the new one and why."""

    old_name: str
    new_name: str
    reason: str
    user_id: uuid.UUID | None = None

    @property
    def audit_reason(self) -> str:
        return self.reason

    def audit_changes(self) -> list[tuple[str, str | None, str | None]]:
        return [("name", self.old_name, self.new_name)]


@dataclass(frozen=True, kw_only=True)
class ProtocolUpdated(DomainEvent):
    """A descriptive field changed (no correction needed): audited with the old and new value.
    ``old_value`` None means added; ``new_value`` None means removed."""

    field: str
    old_value: str | None
    new_value: str | None

    def audit_changes(self) -> list[tuple[str, str | None, str | None]]:
        return [(self.field, self.old_value, self.new_value)]


@dataclass(frozen=True, kw_only=True)
class ProtocolLocked(DomainEvent):
    locked_by: uuid.UUID
    lock_reason: str


@dataclass(frozen=True, kw_only=True)
class ProtocolUnlocked(DomainEvent):
    unlocked_by: uuid.UUID
    reason: str


@dataclass(frozen=True, kw_only=True)
class ProtocolTargetAdded(DomainEvent):
    """A direct target was attached to a protocol.

    Targets are an M2M association, not aggregate state, so these events are
    constructed by the use case (not registered on the aggregate) and emitted
    only when a link row was actually inserted — idempotent re-adds stay
    silent. ``user_id`` feeds actor attribution in the audit catch-all.
    """

    target_id: uuid.UUID
    user_id: uuid.UUID | None = None
    reason: str | None = None  # a correction on a published protocol

    @property
    def audit_reason(self) -> str | None:
        return self.reason


@dataclass(frozen=True, kw_only=True)
class ProtocolTargetRemoved(DomainEvent):
    target_id: uuid.UUID
    user_id: uuid.UUID | None = None
    reason: str | None = None  # a correction on a published protocol

    @property
    def audit_reason(self) -> str | None:
        return self.reason


# ---------------------------------------------------------------------------
# Run events
# ---------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class RunCreated(DomainEvent):
    protocol_id: uuid.UUID
    operator: uuid.UUID


@dataclass(frozen=True, kw_only=True)
class RunDateChanged(DomainEvent):
    """The run's date moved (an open run takes the day the experiment was recorded). Audited."""

    old_date: str
    new_date: str

    def audit_changes(self) -> list[tuple[str, str | None, str | None]]:
        return [("run_date", self.old_date, self.new_date)]


@dataclass(frozen=True, kw_only=True)
class RunCompleted(DomainEvent):
    plate_count: int
    data_point_count: int


@dataclass(frozen=True, kw_only=True)
class RunApproved(DomainEvent):
    approved_by: uuid.UUID


@dataclass(frozen=True, kw_only=True)
class RunRejected(DomainEvent):
    rejected_by: uuid.UUID
    reason: str


@dataclass(frozen=True, kw_only=True)
class RunLocked(DomainEvent):
    locked_by: uuid.UUID
    lock_reason: str


@dataclass(frozen=True, kw_only=True)
class RunUnlocked(DomainEvent):
    unlocked_by: uuid.UUID
    reason: str


@dataclass(frozen=True, kw_only=True)
class RunHitCriteriaSet(DomainEvent):
    """A screener recorded this run's hit criteria — an attributable per-run
    analytical decision. ``rule_count == 0`` means the recorded decision was
    "no threshold — show all compounds"."""

    set_by: uuid.UUID
    rule_count: int


@dataclass(frozen=True, kw_only=True)
class RunHitCriteriaCleared(DomainEvent):
    """A screener cleared this run's hit criteria, reverting to "unset" (the
    protocol recommendation is shown again as a suggestion)."""

    cleared_by: uuid.UUID


@dataclass(frozen=True, kw_only=True)
class RunTargetAdded(DomainEvent):
    """A target was attached to a run. See ``ProtocolTargetAdded`` for the
    use-case-constructed emission convention."""

    target_id: uuid.UUID
    user_id: uuid.UUID | None = None


@dataclass(frozen=True, kw_only=True)
class RunTargetRemoved(DomainEvent):
    target_id: uuid.UUID
    user_id: uuid.UUID | None = None


@dataclass(frozen=True, kw_only=True)
class RunCollectionAdded(DomainEvent):
    """A collection was attached to a run. Use-case-constructed, emitted only
    when a link row was actually inserted (idempotent re-adds stay silent)."""

    collection_id: uuid.UUID
    user_id: uuid.UUID | None = None


@dataclass(frozen=True, kw_only=True)
class RunCollectionRemoved(DomainEvent):
    collection_id: uuid.UUID
    user_id: uuid.UUID | None = None


@dataclass(frozen=True, kw_only=True)
class RunDataReset(DomainEvent):
    """Emitted when a run's plates/wells/readouts/curves/QC are wiped.

    The run row, its metadata, and any uploaded file attachments are
    preserved — this is the destructive escape hatch for a chemist who
    needs to redo an import from scratch without losing the run audit
    history.
    """

    plates_deleted: int
    wells_deleted: int
    readouts_deleted: int
    curves_deleted: int
    measured_curves_deleted: int = 0


@dataclass(frozen=True, kw_only=True)
class RunInstrumentFileImported(DomainEvent):
    """Emitted when an instrument file's curves and readout values were stored on a run."""

    reader: str
    file_name: str
    positions: int
    curves: int
    readout_values: int

    def audit_changes(self) -> list[tuple[str, str | None, str | None]]:
        return [
            ("file_name", None, self.file_name),
            ("reader", None, self.reader),
            ("positions", None, str(self.positions)),
            ("curves", None, str(self.curves)),
            ("readout_values", None, str(self.readout_values)),
        ]


_CALCULATION_FIELDS = frozenset({"role", "batch", "concentration"})


@dataclass(frozen=True)
class FieldChange:
    """One changed field of a position, as display text.

    ``field`` is one of "label", "note", "role", "batch", "concentration".
    """

    field: str
    old: str | None
    new: str | None


@dataclass(frozen=True)
class PositionChange:
    """The fields that changed on one position, in the order label, note, role, batch,
    concentration. ``position_label`` names it with its holder ("Plate 2 · A1")."""

    well_id: uuid.UUID
    position_label: str
    fields: tuple[FieldChange, ...]
    plate_id: uuid.UUID | None = None

    @property
    def batch_changed(self) -> bool:
        return any(f.field == "batch" for f in self.fields)

    @property
    def touches_calculation(self) -> bool:
        """A role, batch or concentration change: the run's calculations must run again."""
        return any(f.field in _CALCULATION_FIELDS for f in self.fields)


@dataclass(frozen=True, kw_only=True)
class RunPositionsRelabelled(DomainEvent):
    """Positions of a run were edited after import. Audited with the old and new value of
    every changed field, and the reason when one was given."""

    positions: tuple[PositionChange, ...]
    reason: str | None = None

    @property
    def audit_reason(self) -> str | None:
        return self.reason

    def audit_changes(self) -> list[tuple[str, str | None, str | None]]:
        return [
            (f"{p.position_label}: {f.field}", f.old, f.new)
            for p in self.positions
            for f in p.fields
        ]


@dataclass(frozen=True)
class FlaggedPosition:
    """A well whose outlier flag changed, named with its holder ("Plate 2 · A1")."""

    plate_id: uuid.UUID
    well_id: uuid.UUID
    label: str


@dataclass(frozen=True, kw_only=True)
class RunOutliersFlagged(DomainEvent):
    """Wells of a run were flagged as outliers (``outlier``), or their flag was removed.
    Audited per position, with the reason when one was given."""

    positions: tuple[FlaggedPosition, ...]
    outlier: bool
    reason: str | None = None

    @property
    def audit_reason(self) -> str | None:
        return self.reason

    def audit_changes(self) -> list[tuple[str, str | None, str | None]]:
        old, new = ("no", "yes") if self.outlier else ("yes", "no")
        return [(f"{p.label}: outlier", old, new) for p in self.positions]
