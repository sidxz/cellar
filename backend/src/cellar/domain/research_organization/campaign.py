"""Campaign aggregate root — research_organization context.

Owns CampaignChannel[], CampaignResult[] (and CampaignMeasurement[] via results).
Lifecycle: draft -> closed -> superseded.

Campaigns are curated workspaces. Compounds are added incrementally via
add_results (bulk) or add_result (single). Each CampaignResult carries its
own ``added_from: SourceRef | None`` attribution. No compound_source on the
aggregate — provenance is per-row.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from cellar.domain.research_organization.campaign_channel import CampaignChannel
from cellar.domain.research_organization.campaign_measurement import ND_UNIT_PLACEHOLDER
from cellar.domain.research_organization.campaign_result import CampaignResult
from cellar.domain.research_organization.campaign_stage import (
    MAX_STAGE_CRITERIA,
    UNSET,
    CampaignStage,
    StageCriterion,
    normalize_stage_name,
)
from cellar.domain.research_organization.enums import CampaignStatus, StageKind
from cellar.domain.research_organization.events import (
    CampaignClosed,
    CampaignCreated,
    CampaignManagementSet,
    CampaignReleased,
    CampaignReopened,
    CampaignSuperseded,
)
from cellar.domain.research_organization.management import (
    CampaignManagedElsewhereError,
    Management,
    ensure_writable_by,
)
from cellar.domain.research_organization.source_ref import SeedRun
from cellar.domain.shared.entity import AggregateRoot
from cellar.domain.shared.errors import ConflictError, NotFoundError, ValidationError


class Campaign(AggregateRoot):
    """A curated, immutable per-compound result snapshot.

    Owns channels and results (results own their measurements).
    Lifecycle: draft -> closed -> superseded. Closed and superseded
    campaigns reject all mutating operations on the aggregate.

    Empty campaigns (no results) are first-class — valid until close, which
    requires at least one result and one channel.
    """

    def __init__(
        self,
        *,
        id: uuid.UUID | None = None,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID,
        name: str,
        description: str | None = None,
        status: CampaignStatus = CampaignStatus.DRAFT,
        source_protocols: list[dict[str, Any]] | None = None,
        closed_at: datetime | None = None,
        closed_by: uuid.UUID | None = None,
        supersedes_campaign_id: uuid.UUID | None = None,
        superseded_by_campaign_id: uuid.UUID | None = None,
        created_by: uuid.UUID,
        created_at: datetime | None = None,
        updated_at: datetime | None = None,
        version: int = 1,
        channels: list[CampaignChannel] | None = None,
        results: list[CampaignResult] | None = None,
        stages: list[CampaignStage] | None = None,
        close_note: str | None = None,
        seed_runs: list[SeedRun] | None = None,
        management: Management | None = None,
    ) -> None:
        super().__init__(id=id, created_at=created_at, updated_at=updated_at, version=version)
        if not name or not name.strip():
            raise ValidationError("Campaign.name must not be empty")
        self.workspace_id = workspace_id
        self.project_id = project_id
        self.name = name.strip()
        self.description = description
        self.status = status
        self.source_protocols: list[dict[str, Any]] = source_protocols or []
        self.closed_at = closed_at
        self.closed_by = closed_by
        self.supersedes_campaign_id = supersedes_campaign_id
        self.superseded_by_campaign_id = superseded_by_campaign_id
        self.created_by = created_by
        self.channels: list[CampaignChannel] = channels or []
        self.results: list[CampaignResult] = results or []
        self.stages: list[CampaignStage] = stages or []
        self.close_note = close_note
        self.seed_runs: list[SeedRun] = seed_runs or []
        # The app that manages this campaign (only it changes lifecycle and structure), or None.
        self.management = management

    # ----- factory -----

    @classmethod
    def create(
        cls,
        *,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID,
        name: str,
        description: str | None,
        created_by: uuid.UUID,
        supersedes_campaign_id: uuid.UUID | None = None,
    ) -> Campaign:
        c = cls(
            workspace_id=workspace_id,
            project_id=project_id,
            name=name,
            description=description,
            supersedes_campaign_id=supersedes_campaign_id,
            created_by=created_by,
        )
        c.register_event(
            CampaignCreated(
                aggregate_id=c.id,
                aggregate_type="Campaign",
                workspace_id=workspace_id,
                project_id=project_id,
                name=c.name,
            )
        )
        return c

    # ----- mutation guards -----

    def _ensure_draft(self, action: str) -> None:
        if self.status != CampaignStatus.DRAFT:
            raise ValidationError(f"Cannot {action}: campaign is {self.status.value}")

    # ----- channels -----

    def add_channel(self, channel: CampaignChannel) -> None:
        self._ensure_draft("add channel")
        if channel.campaign_id != self.id:
            raise ValidationError(
                f"channel.campaign_id ({channel.campaign_id}) does not match "
                f"Campaign.id ({self.id})"
            )
        if any(c.id == channel.id for c in self.channels):
            raise ValidationError(f"Channel {channel.id} already on campaign")
        if channel.stage_id is not None and self.find_stage(channel.stage_id) is None:
            raise ValidationError(
                f"Channel stage {channel.stage_id} is not a stage of this campaign"
            )
        self.channels.append(channel)
        self.updated_at = datetime.now(UTC)

    def remove_channel(self, channel_id: uuid.UUID) -> None:
        self._ensure_draft("remove channel")
        self.channels = [c for c in self.channels if c.id != channel_id]
        for r in self.results:
            r.remove_measurement_for_channel(channel_id)
        for stage in self.stages:
            stage.criteria = [c for c in stage.criteria if c.channel_id != channel_id]
        self.updated_at = datetime.now(UTC)

    # ----- results -----

    def add_result(self, result: CampaignResult) -> None:
        self._ensure_draft("add result")
        if result.campaign_id != self.id:
            raise ValidationError(
                f"result.campaign_id ({result.campaign_id}) does not match Campaign.id ({self.id})"
            )
        if any(r.molecule_id == result.molecule_id for r in self.results):
            raise ValidationError(f"Campaign already contains molecule {result.molecule_id}")
        self.results.append(result)
        self.updated_at = datetime.now(UTC)

    def remove_result_by_molecule(self, molecule_id: uuid.UUID) -> None:
        self._ensure_draft("remove result")
        self.results = [r for r in self.results if r.molecule_id != molecule_id]
        self.updated_at = datetime.now(UTC)

    def add_results(self, results: list[CampaignResult]) -> tuple[int, int]:
        """Bulk add. Idempotent on (campaign_id, molecule_id).

        Returns (added_count, skipped_count). Existing rows are not touched.
        Raises ValidationError if any result's campaign_id doesn't match self.id.
        """
        self._ensure_draft("add results")
        existing_molecule_ids = {r.molecule_id for r in self.results}
        added = 0
        skipped = 0
        for r in results:
            if r.campaign_id != self.id:
                raise ValidationError("result.campaign_id mismatch")
            if r.molecule_id in existing_molecule_ids:
                skipped += 1
                continue
            self.results.append(r)
            existing_molecule_ids.add(r.molecule_id)
            added += 1
        if added > 0:
            self.updated_at = datetime.now(UTC)
        return added, skipped

    # ----- seed runs (spec D4) -----

    def add_runs_to_stage(self, runs: Iterable[SeedRun], stage_id: uuid.UUID | None) -> None:
        """Union ``stage_id`` into each run's stages; unknown runs are appended.
        ``stage_id=None`` only appends. Insertion order is kept. Draft only."""
        self._ensure_draft("add runs to stage")
        if stage_id is not None and self.find_stage(stage_id) is None:
            raise NotFoundError("CampaignStage", str(stage_id))
        by_id = {s.run_id: i for i, s in enumerate(self.seed_runs)}
        changed = False
        for run in runs:
            i = by_id.get(run.run_id)
            if i is None:
                ids = run.stage_ids
                if stage_id is not None and stage_id not in ids:
                    ids = (*ids, stage_id)
                self.seed_runs.append(replace(run, stage_ids=ids))
                by_id[run.run_id] = len(self.seed_runs) - 1
                changed = True
            elif stage_id is not None and stage_id not in self.seed_runs[i].stage_ids:
                cur = self.seed_runs[i]
                self.seed_runs[i] = replace(cur, stage_ids=(*cur.stage_ids, stage_id))
                changed = True
        if changed:
            self.updated_at = datetime.now(UTC)

    def remove_run_from_stage(self, stage_id: uuid.UUID, run_id: uuid.UUID) -> None:
        """Drop the run from the stage; it stays a run of the campaign. A run that
        is not on the stage, or not in the campaign, is a no-op."""
        self._ensure_draft("remove run from stage")
        if self.find_stage(stage_id) is None:
            raise NotFoundError("CampaignStage", str(stage_id))
        for i, s in enumerate(self.seed_runs):
            if s.run_id == run_id and stage_id in s.stage_ids:
                self.seed_runs[i] = replace(
                    s, stage_ids=tuple(x for x in s.stage_ids if x != stage_id)
                )
                self.updated_at = datetime.now(UTC)
                return

    def stage_run_ids(self, stage_id: uuid.UUID, protocol_id: uuid.UUID) -> list[uuid.UUID]:
        return [
            s.run_id
            for s in self.seed_runs
            if s.protocol_id == protocol_id and stage_id in s.stage_ids
        ]

    def campaign_run_ids(self, protocol_id: uuid.UUID) -> list[uuid.UUID]:
        """Every campaign run of the protocol, whatever its stages."""
        return [s.run_id for s in self.seed_runs if s.protocol_id == protocol_id]

    def channels_of_stage(self, stage_id: uuid.UUID) -> list[CampaignChannel]:
        return [c for c in self.channels if c.stage_id == stage_id]

    # ----- stages -----

    def find_stage(self, stage_id: uuid.UUID) -> CampaignStage | None:
        for s in self.stages:
            if s.id == stage_id:
                return s
        return None

    def _check_stage_name_available(
        self, name: str, *, exclude_stage_id: uuid.UUID | None
    ) -> None:
        normalized = name.lower()
        for other in self.stages:
            if other.id == exclude_stage_id:
                continue
            if other.name.lower() == normalized:
                raise ValidationError(f"CampaignStage name '{name}' already used on this campaign")

    def _check_stage_parent(
        self, parent_stage_id: uuid.UUID | None, *, stage_id: uuid.UUID
    ) -> None:
        if parent_stage_id is None:
            return
        if parent_stage_id == stage_id:
            raise ValidationError("CampaignStage cannot be its own parent")
        parent = self.find_stage(parent_stage_id)
        if parent is None:
            raise ValidationError(
                f"CampaignStage parent {parent_stage_id} not found on this campaign"
            )
        # Walk the parent chain upward from the proposed parent; if it leads
        # back to stage_id, attaching here would create a cycle.
        current: CampaignStage | None = parent
        while current is not None:
            if current.id == stage_id:
                raise ValidationError("stage parent would create a cycle")
            current = self.find_stage(current.parent_stage_id) if current.parent_stage_id else None

    def _check_stage_criteria_channels(
        self, stage_id: uuid.UUID, criteria: list[StageCriterion]
    ) -> None:
        channels = {c.id: c for c in self.channels}
        for criterion in criteria:
            channel = channels.get(criterion.channel_id)
            if channel is None:
                raise ValidationError(
                    f"StageCriterion channel {criterion.channel_id} is not a channel "
                    "of this campaign"
                )
            if channel.stage_id != stage_id:
                raise ValidationError(
                    f"StageCriterion channel {criterion.channel_id} belongs to another stage"
                )

    def add_stage(self, stage: CampaignStage) -> None:
        self._ensure_draft("add stage")
        if stage.campaign_id != self.id:
            raise ValidationError(
                f"stage.campaign_id ({stage.campaign_id}) does not match Campaign.id ({self.id})"
            )
        if any(s.id == stage.id for s in self.stages):
            raise ValidationError(f"CampaignStage {stage.id} already on campaign")
        self._check_stage_name_available(stage.name, exclude_stage_id=None)
        self._check_stage_parent(stage.parent_stage_id, stage_id=stage.id)
        self._check_stage_criteria_channels(stage.id, stage.criteria)
        self.stages.append(stage)
        self.updated_at = datetime.now(UTC)

    def update_stage(
        self,
        stage_id: uuid.UUID,
        *,
        name: str | object = UNSET,
        parent_stage_id: uuid.UUID | object | None = UNSET,
        criteria: list[StageCriterion] | object = UNSET,
        display_order: int | object = UNSET,
        kind: StageKind | object = UNSET,
    ) -> CampaignStage:
        """Update a stage's mutable fields. `criteria` is replaced whole — never
        patched per item. Unsupplied (UNSET) fields are left as-is; `None` is a
        meaningful value only for `parent_stage_id` (clears it).

        Switching to `StageKind.MANUAL` requires the resulting criteria to be
        empty — send `criteria=[]` alongside the switch."""
        self._ensure_draft("update stage")
        stage = self.find_stage(stage_id)
        if stage is None:
            raise NotFoundError("CampaignStage", str(stage_id))

        new_name = stage.name if name is UNSET else normalize_stage_name(name)  # type: ignore[arg-type]
        new_parent = stage.parent_stage_id if parent_stage_id is UNSET else parent_stage_id
        new_criteria = stage.criteria if criteria is UNSET else criteria
        new_display_order = stage.display_order if display_order is UNSET else display_order
        new_kind = stage.kind if kind is UNSET else kind

        if new_display_order < 0:  # type: ignore[operator]
            raise ValidationError("CampaignStage.display_order must be >= 0")
        if len(new_criteria) > MAX_STAGE_CRITERIA:  # type: ignore[arg-type]
            raise ValidationError(
                f"Maximum {MAX_STAGE_CRITERIA} stage criteria allowed, got {len(new_criteria)}"  # type: ignore[arg-type]
            )
        self._check_stage_name_available(new_name, exclude_stage_id=stage.id)
        self._check_stage_parent(new_parent, stage_id=stage.id)  # type: ignore[arg-type]
        self._check_stage_criteria_channels(stage.id, new_criteria)  # type: ignore[arg-type]
        if new_kind == StageKind.MANUAL and new_criteria:
            raise ValidationError(
                "A manual stage has no criteria; clear them or use a criteria stage"
            )

        stage.name = new_name
        stage.parent_stage_id = new_parent  # type: ignore[assignment]
        stage.criteria = new_criteria  # type: ignore[assignment]
        stage.display_order = new_display_order  # type: ignore[assignment]
        stage.kind = new_kind  # type: ignore[assignment]
        self.updated_at = datetime.now(UTC)
        return stage

    def remove_stage(self, stage_id: uuid.UUID) -> None:
        self._ensure_draft("remove stage")
        stage = self.find_stage(stage_id)
        if stage is None:
            raise NotFoundError("CampaignStage", str(stage_id))
        if any(s.parent_stage_id == stage_id for s in self.stages):
            raise ConflictError(f"CampaignStage {stage_id} has child stages; remove them first")
        for channel in self.channels_of_stage(stage_id):
            self.remove_channel(channel.id)
        self.seed_runs = [
            replace(s, stage_ids=tuple(x for x in s.stage_ids if x != stage_id))
            for s in self.seed_runs
        ]
        self.stages = [s for s in self.stages if s.id != stage_id]
        for result in self.results:
            result.clear_stage_override(stage_id)
        self.updated_at = datetime.now(UTC)

    # ----- maintenance helpers -----

    def repair_placeholder_units(
        self,
        readout_unit_by_channel: dict[uuid.UUID, str],
    ) -> None:
        """Replace ``"-"`` placeholder units on non-override measurements.

        Used at close-time after re-resolution: if the resolver wrote a
        placeholder unit ("-") because the upstream source didn't carry
        one, swap in the protocol's readout-definition unit. Manual
        overrides are left alone.

        Parameters
        ----------
        readout_unit_by_channel
            Channel id -> resolved unit string. Channels with no mapping or
            an empty/whitespace unit are skipped.
        """
        for result in self.results:
            for channel in self.channels:
                measurement = result.find_measurement(channel.id)
                if measurement is None or measurement.is_manual_override:
                    continue
                if measurement.unit != ND_UNIT_PLACEHOLDER:
                    continue
                unit = readout_unit_by_channel.get(channel.id)
                if not unit or not unit.strip():
                    continue
                measurement.unit = unit.strip()

    # ----- close / publish / supersede -----

    def close(
        self,
        *,
        closed_by: uuid.UUID,
        note: str | None,
        source_protocols: list[dict[str, Any]],
    ) -> None:
        self._ensure_draft("close")
        if not self.results:
            raise ValidationError("Cannot close campaign with no results")
        if not self.channels:
            raise ValidationError("Cannot close campaign with no channels")
        self.status = CampaignStatus.CLOSED
        self.closed_at = datetime.now(UTC)
        self.closed_by = closed_by
        self.close_note = note
        self.source_protocols = source_protocols
        self.updated_at = self.closed_at
        self.register_event(
            CampaignClosed(
                aggregate_id=self.id,
                aggregate_type="Campaign",
                workspace_id=self.workspace_id,
                closed_by=closed_by,
                note=note,
            )
        )

    # ----- managed by another app -----

    def ensure_writable_by(self, acting_service: str | None) -> None:
        """Refuse a lifecycle or structural change unless the caller manages the campaign."""
        ensure_writable_by(self.management, acting_service, CampaignManagedElsewhereError)

    def set_management(self, management: Management, *, user_id: uuid.UUID | None) -> None:
        """Hand the campaign to the app that manages it (that app again: update where it lives)."""
        if self.management is not None and self.management.managed_by != management.managed_by:
            raise ConflictError(f"This campaign is already managed in {self.management.label}")
        self.management = management
        self.updated_at = datetime.now(UTC)
        self.register_event(
            CampaignManagementSet(
                aggregate_id=self.id,
                aggregate_type="Campaign",
                workspace_id=self.workspace_id,
                managed_by=management.managed_by,
                url=management.url,
                label=management.label,
                set_by=user_id,
            )
        )

    def release_management(self, *, reason: str, user_id: uuid.UUID | None) -> None:
        """Give a managed campaign back to ChemCellar (an admin's call, with a reason)."""
        if not reason or not reason.strip():
            raise ValidationError("Releasing a campaign needs a reason")
        if self.management is None:
            raise ConflictError("This campaign is not managed by another app")
        previous = self.management
        self.management = None
        self.updated_at = datetime.now(UTC)
        self.register_event(
            CampaignReleased(
                aggregate_id=self.id,
                aggregate_type="Campaign",
                workspace_id=self.workspace_id,
                previous_managed_by=previous.managed_by,
                previous_label=previous.label,
                reason=reason.strip(),
                released_by=user_id,
            )
        )

    def reopen(self, *, reopened_by: uuid.UUID, reason: str) -> None:
        if self.status != CampaignStatus.CLOSED:
            raise ValidationError(f"Cannot reopen: campaign is {self.status.value}")
        if not reason or not reason.strip():
            raise ValidationError("Campaign.reopen requires a reason")
        self.status = CampaignStatus.DRAFT
        self.closed_at = None
        self.closed_by = None
        self.close_note = None
        self.updated_at = datetime.now(UTC)
        self.register_event(
            CampaignReopened(
                aggregate_id=self.id,
                aggregate_type="Campaign",
                workspace_id=self.workspace_id,
                reopened_by=reopened_by,
                reason=reason.strip(),
            )
        )

    def mark_superseded_by(self, new_campaign_id: uuid.UUID) -> None:
        if self.status != CampaignStatus.CLOSED:
            raise ValidationError(
                f"Only closed campaigns can be superseded — current status is {self.status.value}"
            )
        self.status = CampaignStatus.SUPERSEDED
        self.superseded_by_campaign_id = new_campaign_id
        self.updated_at = datetime.now(UTC)
        self.register_event(
            CampaignSuperseded(
                aggregate_id=self.id,
                aggregate_type="Campaign",
                workspace_id=self.workspace_id,
                superseded_by_campaign_id=new_campaign_id,
            )
        )
