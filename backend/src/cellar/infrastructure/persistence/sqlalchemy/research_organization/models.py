"""SQLAlchemy models for research organization context."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY as PG_ARRAY
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

import cellar.infrastructure.persistence.sqlalchemy.chemical_registration.models

# Import models referenced by ForeignKeys so they are registered in
# Base.metadata before the mapper resolves cross-context FK targets.
import cellar.infrastructure.persistence.sqlalchemy.workspace_config.models  # noqa: F401
from cellar.infrastructure.persistence.sqlalchemy.base import (
    Base,
    EntityModelMixin,
    VersionMixin,
    WorkspaceIdMixin,
)

# ---------------------------------------------------------------------------
# Association tables
# ---------------------------------------------------------------------------

molecule_projects = Table(
    "molecule_projects",
    Base.metadata,
    Column(
        "molecule_id",
        Uuid(as_uuid=True),
        ForeignKey("molecules.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)

# Migration 080 — the libraries a campaign screened. Pure association (never
# aggregate state), mirroring ``run_collections``: the collection side is
# RESTRICT so a library a campaign points at cannot be deleted out from under it.
campaign_collections = Table(
    "campaign_collections",
    Base.metadata,
    Column(
        "campaign_id",
        Uuid(as_uuid=True),
        ForeignKey("campaign.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "collection_id",
        Uuid(as_uuid=True),
        ForeignKey("collections.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Index("ix_campaign_collections_collection", "collection_id"),
)


class ProjectModel(Base, EntityModelMixin, WorkspaceIdMixin, VersionMixin):
    """Project — workspace-level research project."""

    __tablename__ = "projects"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    # Duar org ids (no FK — orgs live in Duar).
    created_by_org_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    owner_org_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    archived_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (UniqueConstraint("workspace_id", "name", name="uq_project_ws_name"),)


class CollectionModel(Base, EntityModelMixin, WorkspaceIdMixin, VersionMixin):
    """Collection — curated set of molecules."""

    __tablename__ = "collections"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="SET NULL")
    )
    # Duar org ids (no FK — orgs live in Duar).
    owner_org_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_by_org_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    visibility: Mapped[str] = mapped_column(String(20), nullable=False, server_default="private")
    type: Mapped[str] = mapped_column(String(32), nullable=False, server_default="generic")
    is_frozen: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    derived_from_campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    # Migration 124 — the realm app that manages the collection (only it changes details or
    # members); all three or none.
    managed_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    managed_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    managed_label: Mapped[str | None] = mapped_column(String(100), nullable=True)

    __table_args__ = (
        UniqueConstraint("workspace_id", "name", name="uq_collection_ws_name"),
        CheckConstraint(
            "(managed_by IS NULL) = (managed_url IS NULL) "
            "AND (managed_url IS NULL) = (managed_label IS NULL)",
            name="ck_collections_managed_all_or_none",
        ),
    )


class CollectionMoleculeModel(Base):
    """Join table — collection membership (no entity mixins, pure join)."""

    __tablename__ = "collection_molecules"

    collection_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("collections.id", ondelete="CASCADE"),
        primary_key=True,
    )
    molecule_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("molecules.id", ondelete="CASCADE"),
        primary_key=True,
    )
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("ix_collection_molecules_molecule_id", "molecule_id"),)


class SavedSearchModel(Base, EntityModelMixin, WorkspaceIdMixin, VersionMixin):
    """SavedSearch — persisted search criteria for re-execution."""

    __tablename__ = "saved_searches"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="SET NULL")
    )
    query: Mapped[dict] = mapped_column(JSONB, nullable=False)
    columns: Mapped[dict | None] = mapped_column(JSONB)
    visibility: Mapped[str] = mapped_column(String(20), nullable=False, default="private")
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result_count: Mapped[int | None] = mapped_column()

    __table_args__ = (Index("ix_saved_searches_ws_creator", "workspace_id", "created_by"),)


class SavedVisualizationModel(Base, EntityModelMixin, WorkspaceIdMixin, VersionMixin):
    """SavedVisualization — a named workbench view (source, level, plots, filters)."""

    __tablename__ = "saved_visualizations"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    source: Mapped[dict] = mapped_column(JSONB, nullable=False)
    protocol_ids: Mapped[list[uuid.UUID]] = mapped_column(PG_ARRAY(Uuid), nullable=False)
    level: Mapped[str] = mapped_column(String(20), nullable=False)
    config: Mapped[dict] = mapped_column(JSONB, nullable=False)
    visibility: Mapped[str] = mapped_column(String(20), nullable=False, default="private")
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)

    __table_args__ = (
        Index("ix_saved_visualizations_ws_creator", "workspace_id", "created_by"),
        Index("ix_saved_visualizations_protocol_ids", "protocol_ids", postgresql_using="gin"),
    )


class ProjectMemberModel(Base):
    """Project membership — who can access a project and at what role."""

    __tablename__ = "project_members"

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("projects.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="viewer")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (Index("ix_project_members_user", "user_id"),)


# -----------------------------------------------------------------------------
# Screen Campaign aggregate (Task 3.1)
# -----------------------------------------------------------------------------


class CampaignModel(Base, EntityModelMixin, WorkspaceIdMixin, VersionMixin):
    """Campaign — aggregate root for a screening campaign."""

    __tablename__ = "campaign"

    project_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="draft")
    source_protocols: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    supersedes_campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    superseded_by_campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    # Migration 074 — freeform note recorded by CloseCampaign, cleared by ReopenCampaign.
    close_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The realm app that manages the campaign (only it changes structure); all three or none.
    managed_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    managed_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    managed_label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Migration 079 — runs the campaign was seeded from, [{run_id, protocol_id}]
    # in insertion order (spec D4). Appended by every add-from-runs call.
    seed_runs: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )

    channels: Mapped[list[CampaignChannelModel]] = relationship(
        "CampaignChannelModel",
        cascade="all, delete-orphan",
        lazy="selectin",
        # id breaks display_order ties deterministically — the two-PATCH
        # reorder swap leaves a tie if its second call fails.
        order_by="CampaignChannelModel.display_order, CampaignChannelModel.id",
    )
    results: Mapped[list[CampaignResultModel]] = relationship(
        "CampaignResultModel",
        cascade="all, delete-orphan",
        lazy="selectin",
        # Without an explicit order rows come back in Postgres heap order, so
        # editing one row moves it in the grid on the next load. No display
        # order column exists; id is deterministic and needs no migration.
        order_by="CampaignResultModel.id",
    )
    stages: Mapped[list[CampaignStageModel]] = relationship(
        "CampaignStageModel",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="CampaignStageModel.display_order, CampaignStageModel.id",
    )

    __table_args__ = (
        Index("ix_campaign_workspace_project", "workspace_id", "project_id"),
        Index("ix_campaign_supersedes", "supersedes_campaign_id"),
    )


class CampaignChannelModel(Base, EntityModelMixin):
    """CampaignChannel — owned child of Campaign (one per protocol/readout)."""

    __tablename__ = "campaign_channel"

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("campaign.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    protocol_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    readout_definition_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    selection_rule: Mapped[str] = mapped_column(String(32), nullable=False)
    qualifier_handling: Mapped[str] = mapped_column(String(32), nullable=False)
    qc_filter: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Picks which `normalization_applied` layer the channel reads from
    # readout_data. NULL = raw layer; any string filters to that formula
    # (e.g. "percent_inhibition"). Ignored when source_kind="dose_response_curve".
    normalization_applied: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Identifies which intercept of a DR curve this channel surfaces (e.g.
    # EC90 on a curve that also reports EC50). NULL = primary intercept.
    # JSONB shape: {"kind": "ec"|"ic", "level": float}. Channel identity —
    # including which intercept it targets — is fixed at creation; it is
    # not affected by later import-time hit-threshold changes (hit_threshold
    # is import-time-only, on ChannelImportConfig, and never persisted here).
    intercept_key: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Opt out of the campaign's run scope (spec D4). A campaign seeded from
    # runs resolves its channels against only those runs; a channel with this
    # flag set resolves protocol-wide instead.
    resolve_from_all_runs: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    # Migration 104 — the stage owning this column; NULL for a campaign column.
    stage_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("campaign_stage.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    # Never read. It only tells the unit of work to insert a stage before the
    # columns it owns (and delete them before it) when both change in one flush.
    stage: Mapped[CampaignStageModel | None] = relationship(lazy="raise")
    # Migration 104 — {"value": float, "unit": str} the column is pinned to, or NULL.
    test_concentration: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )


class CampaignResultModel(Base, EntityModelMixin):
    """CampaignResult — owned child of Campaign (one per molecule)."""

    __tablename__ = "campaign_result"

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("campaign.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    molecule_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    representative_batch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes_edited_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    notes_edited_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    notes_version_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    added_from: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    measurements: Mapped[list[CampaignMeasurementModel]] = relationship(
        "CampaignMeasurementModel",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    stage_overrides: Mapped[list[CampaignStageOverrideModel]] = relationship(
        "CampaignStageOverrideModel",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    __table_args__ = (
        Index(
            "uq_campaign_result_molecule",
            "campaign_id",
            "molecule_id",
            unique=True,
        ),
    )


class CollectionImportTemplateModel(Base, EntityModelMixin, WorkspaceIdMixin):
    """Saved column mapping for the collection bulk-import wizard."""

    __tablename__ = "collection_import_templates"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    column_mapping: Mapped[dict] = mapped_column(JSONB, nullable=False)
    # Append-only list of collection ids this template has been applied to
    # (stored as JSONB list of stringy UUIDs; round-trip via the repo).
    used_in_collections: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)

    __table_args__ = (
        UniqueConstraint("workspace_id", "name", name="uq_collection_import_template_ws_name"),
        Index("ix_collection_import_template_ws", "workspace_id"),
    )


class CampaignMeasurementModel(Base, EntityModelMixin):
    """CampaignMeasurement — owned grandchild (one per result x channel)."""

    __tablename__ = "campaign_measurement"

    result_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("campaign_result.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("campaign_channel.id", ondelete="CASCADE"),
        nullable=False,
    )
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    value_qualifier: Mapped[str] = mapped_column(String(16), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    is_manual_override: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    source_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_curve_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_readout_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    protocol_name_snapshot: Mapped[str] = mapped_column(String(400), nullable=False)
    protocol_version_snapshot: Mapped[int] = mapped_column(Integer, nullable=False)
    run_date_snapshot: Mapped[date | None] = mapped_column(Date, nullable=True)

    # Migration 029 — report-grade audit + snapshot fields
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    test_concentration_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    test_concentration_unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    replicate_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    qc_verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)
    qc_verdict_by: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    qc_verdict_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    qc_verdict_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    contributing_run_ids: Mapped[list[uuid.UUID] | None] = mapped_column(
        PG_ARRAY(PG_UUID(as_uuid=True)), nullable=True
    )
    # Migration 031 — frozen copy of the upstream dose-response curve.
    curve_snapshot: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Migration 104 — per-value facts (spec §6.2).
    batch_ids: Mapped[list[uuid.UUID] | None] = mapped_column(
        PG_ARRAY(PG_UUID(as_uuid=True)), nullable=True
    )
    basis: Mapped[str | None] = mapped_column(String(16), nullable=True)
    concentration_series: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    unresolved_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # [{"value": float, "unit": str}, ...]
    concentrations_found: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )

    __table_args__ = (
        Index(
            "uq_campaign_measurement_result_channel",
            "result_id",
            "channel_id",
            unique=True,
        ),
        Index("ix_campaign_measurement_source_run", "source_run_id"),
    )


# -----------------------------------------------------------------------------
# Migration 074 — Campaign hit stages
# -----------------------------------------------------------------------------


class CampaignStageModel(Base, EntityModelMixin):
    """CampaignStage — owned child of Campaign; a named AND-combination of
    numeric rules over the campaign's channels. Stages form a forest via
    ``parent_stage_id``."""

    __tablename__ = "campaign_stage"

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("campaign.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    parent_stage_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("campaign_stage.id", ondelete="RESTRICT"),
        nullable=True,
    )
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    kind: Mapped[str] = mapped_column(String(16), nullable=False, server_default="criteria")
    criteria: Mapped[list] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )

    __table_args__ = (
        Index("uq_campaign_stage_name", "campaign_id", text("lower(name)"), unique=True),
    )


class CampaignStageOverrideModel(Base, EntityModelMixin):
    """CampaignStageOverride — owned child of CampaignResult; a manual
    per-(result, stage) hit/miss override with an audited reason."""

    __tablename__ = "campaign_stage_override"

    result_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("campaign_result.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    stage_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("campaign_stage.id", ondelete="CASCADE"),
        nullable=False,
    )
    forced_outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    overridden_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    overridden_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        Index(
            "uq_campaign_stage_override_result_stage",
            "result_id",
            "stage_id",
            unique=True,
        ),
    )
