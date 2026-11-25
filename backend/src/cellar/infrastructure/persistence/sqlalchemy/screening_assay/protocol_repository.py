"""SQLAlchemy repository for Protocol aggregates."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy import func, or_, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from cellar.application.screening._dose_response_config_serde import (
    deserialize_dose_response_config,
    serialize_dose_response_config,
)
from cellar.domain.screening_assay.dose_response_config import DoseResponseConfig
from cellar.domain.screening_assay.enums import (
    AliasKind,
    CalculationScope,
    ConditionDataType,
    NameFlag,
    PosControlSignal,
    ProtocolStatus,
    ProtocolType,
    ReadoutAggregation,
    ReadoutDataType,
    ReadoutNormalization,
)
from cellar.domain.screening_assay.melt_window import MeltReadoutConfig
from cellar.domain.screening_assay.protocol import (
    ConditionDefinition,
    Protocol,
    ProtocolAlias,
    ProtocolReference,
    ReadoutDefinition,
)
from cellar.domain.screening_assay.protocol_fingerprint import (
    compute_protocol_fingerprint,
    normalize_facet_id,
)
from cellar.domain.screening_assay.protocol_similarity import ProtocolSimilarityMatch
from cellar.domain.screening_assay.repository import (
    AnnotationTermUse,
    FlaggedProtocol,
    NameSibling,
    TargetLinkResult,
)
from cellar.domain.screening_assay.target import EffectiveTarget, TargetRef
from cellar.domain.shared.enums import ConcentrationUnit
from cellar.domain.shared.hit_criterion import HitCriterion
from cellar.domain.shared.ontology import OntologyTerm
from cellar.infrastructure.persistence.sqlalchemy._sql import any_id
from cellar.infrastructure.persistence.sqlalchemy.base_repository import (
    SQLAlchemyRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.models import (
    ConditionDefinitionModel,
    MeasuredCurveModel,
    ProtocolAliasModel,
    ProtocolModel,
    ReadoutDefinitionModel,
    RunModel,
    TargetModel,
    protocol_projects,
    protocol_targets,
    run_targets,
)
from cellar.infrastructure.persistence.sqlalchemy.tagging.models import (
    ProtocolTagLinkModel,
)
from cellar.infrastructure.persistence.sqlalchemy.tagging.tag_filter import (
    tag_filter_subquery,
)

# Similarity thresholds for find_similar (the tunable knobs; spec: "start conservative").
# blocking: word_similarity(stored_name, draft) must exceed this (OR share a target)
_NAME_BLOCK_FLOOR = 0.3
_RUN_READOUT_JACCARD = 0.5  # run-candidate (targets present): minimum readout-schema overlap
_RUN_NAME_FLOOR = 0.6  # run-candidate (no targets yet): minimum name match
# Below this a match has little beyond shared name words. Generated names share their
# category words across organisms ("growth inhibition"), so name overlap alone is noise.
# Measured on the ChEMBL fit test: other-organism matches <= 0.18, true siblings >= 0.30.
_MIN_SCORE = 0.3
_RUN_MIN_SHARED_READOUTS = 2  # run-candidate (no targets yet): minimum shared readout kinds


class SQLAlchemyProtocolRepository(SQLAlchemyRepository[Protocol, ProtocolModel]):
    model_class = ProtocolModel

    # ------------------------------------------------------------------
    # Custom query methods
    # ------------------------------------------------------------------

    async def find_active_by_lineage(
        self, workspace_id: uuid.UUID, parent_protocol_id: uuid.UUID
    ) -> Protocol | None:
        """Find the active protocol for a given lineage (parent)."""
        stmt = select(ProtocolModel).where(
            ProtocolModel.workspace_id == workspace_id,
            ProtocolModel.parent_protocol_id == parent_protocol_id,
            ProtocolModel.status == ProtocolStatus.ACTIVE.value,
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        if model is None:
            return None
        return self._to_domain_tracked(model)

    async def find_latest_active_by_code(
        self, workspace_id: uuid.UUID, code: str
    ) -> Protocol | None:
        """The active version of the protocol with this code (formula references)."""
        stmt = (
            select(ProtocolModel)
            .where(
                ProtocolModel.workspace_id == workspace_id,
                ProtocolModel.code == code,
                ProtocolModel.status == ProtocolStatus.ACTIVE.value,
            )
            .order_by(ProtocolModel.protocol_version.desc())
            .limit(1)
        )
        model = (await self._session.execute(stmt)).scalar_one_or_none()
        if model is None:
            return None
        return self._to_domain_tracked(model)

    async def list_annotation_terms(
        self, workspace_id: uuid.UUID, slots: Sequence[str]
    ) -> list[AnnotationTermUse]:
        rows = (
            await self._session.execute(
                text(
                    """
                    select a.key as slot, t->>'term_id' as term_id, min(t->>'label') as label,
                           min(t->>'ontology_source') as source, min(t->>'uri') as uri,
                           count(distinct p.id) as n
                    from protocols p
                    cross join lateral jsonb_each(p.ontology_annotations) as a(key, terms)
                    cross join lateral jsonb_array_elements(a.terms) as t
                    where p.workspace_id = :ws
                      and jsonb_typeof(p.ontology_annotations) = 'object'
                      and a.key = any(:slots)
                    group by a.key, t->>'term_id'
                    order by a.key, min(t->>'label')
                    """
                ),
                {"ws": workspace_id, "slots": list(slots)},
            )
        ).all()
        return [
            AnnotationTermUse(
                slot=r.slot,
                term_id=r.term_id,
                label=r.label,
                ontology_source=r.source,
                protocol_count=r.n,
                uri=r.uri,
            )
            for r in rows
        ]

    async def lock_naming(self, workspace_id: uuid.UUID) -> None:
        # Same key as next_protocol_code: one create-or-rename name check at a time per workspace.
        await self._session.execute(
            select(func.pg_advisory_xact_lock(func.hashtext(f"protocol_naming:{workspace_id}")))
        )

    async def find_name_siblings(
        self, workspace_id: uuid.UUID, *, base: str, exclude_code: str | None
    ) -> list[NameSibling]:
        stmt = select(
            ProtocolModel.id,
            ProtocolModel.code,
            ProtocolModel.name,
            ProtocolModel.discriminator,
            ProtocolModel.status,
            ProtocolModel.is_locked,
        ).where(
            ProtocolModel.workspace_id == workspace_id,
            func.lower(ProtocolModel.name_base) == base.strip().lower(),
        )
        if exclude_code is not None:
            stmt = stmt.where(ProtocolModel.code.is_distinct_from(exclude_code))
        seen: dict[str, NameSibling] = {}
        rows = await self._session.execute(stmt.order_by(ProtocolModel.protocol_version.desc()))
        for row in rows.all():
            seen.setdefault(
                row.code or str(row.id),
                NameSibling(
                    protocol_id=row.id,
                    code=row.code,
                    name=row.name,
                    discriminator=row.discriminator,
                    status=row.status,
                    is_locked=row.is_locked,
                ),
            )
        return list(seen.values())

    async def list_discriminators(
        self, workspace_id: uuid.UUID, *, base: str | None, q: str | None, limit: int = 20
    ) -> list[str]:
        stmt = select(ProtocolModel.discriminator).where(
            ProtocolModel.workspace_id == workspace_id, ProtocolModel.discriminator.is_not(None)
        )
        if base:
            stmt = stmt.where(func.lower(ProtocolModel.name_base) == base.strip().lower())
        if q:
            stmt = stmt.where(ProtocolModel.discriminator.ilike(f"%{q.strip()}%"))
        stmt = stmt.distinct().order_by(ProtocolModel.discriminator).limit(limit)
        return list((await self._session.execute(stmt)).scalars())

    def _latest_per_code(self, workspace_id: uuid.UUID) -> sa.Select:
        lineage = func.coalesce(ProtocolModel.code, sa.cast(ProtocolModel.id, sa.String))
        return (
            select(ProtocolModel)
            .where(ProtocolModel.workspace_id == workspace_id)
            .distinct(lineage)
            .order_by(lineage, ProtocolModel.protocol_version.desc())
        )

    async def find_flagged(self, workspace_id: uuid.UUID) -> list[FlaggedProtocol]:
        latest = self._latest_per_code(workspace_id).subquery()
        rows = await self._session.execute(
            select(latest.c.id, latest.c.code, latest.c.name, latest.c.name_flag)
            .where(latest.c.name_flag.is_not(None))
            .order_by(latest.c.code)
        )
        return [
            FlaggedProtocol(protocol_id=r.id, code=r.code, name=r.name, flag=r.name_flag)
            for r in rows.all()
        ]

    async def list_lineage_ids(self, workspace_id: uuid.UUID) -> list[uuid.UUID]:
        latest = self._latest_per_code(workspace_id).subquery()
        return list((await self._session.execute(select(latest.c.id))).scalars())

    async def list_ids(self, workspace_id: uuid.UUID) -> list[uuid.UUID]:
        stmt = select(ProtocolModel.id).where(ProtocolModel.workspace_id == workspace_id)
        return list((await self._session.execute(stmt)).scalars())

    async def count_by_category(self, workspace_id: uuid.UUID, label: str) -> int:
        stmt = select(func.count()).where(
            ProtocolModel.workspace_id == workspace_id,
            func.lower(ProtocolModel.category) == " ".join(label.split()).lower(),
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def next_protocol_code(self, workspace_id: uuid.UUID, *, prefix: str, width: int) -> str:
        # Serialize per workspace: the MAX+1 read and the INSERT share this transaction and the
        # advisory lock is held until commit. The same lock guards name checks
        # (ProtocolNameService).
        # ponytail: one protocol create at a time per workspace; a SEQUENCE if throughput matters.
        await self._session.execute(
            select(func.pg_advisory_xact_lock(func.hashtext(f"protocol_naming:{workspace_id}")))
        )
        stmt = select(
            func.coalesce(
                func.max(
                    func.cast(
                        func.substring(ProtocolModel.code, sa.literal(r"[0-9]+$")), sa.Integer
                    )
                ),
                0,
            )
        ).where(ProtocolModel.workspace_id == workspace_id)
        max_num: int = (await self._session.execute(stmt)).scalar_one()
        return f"{prefix}{max_num + 1:0{width}d}"

    @staticmethod
    def _aliases_to_model(aggregate: Protocol) -> list[ProtocolAliasModel]:
        return [
            ProtocolAliasModel(
                position=i,
                label=a.label,
                kind=a.kind.value,
                recorded_at=a.recorded_at,
                reason=a.reason,
            )
            for i, a in enumerate(aggregate.aliases)
        ]

    @staticmethod
    def _norm_readout(name: str) -> str:
        return " ".join(name.strip().lower().split())

    async def find_similar(
        self,
        workspace_id: uuid.UUID,
        *,
        name: str,
        protocol_type: str | None,
        target_ids: list[uuid.UUID],
        readout_names: list[str],
        facet_ids: list[str] = (),
        limit: int = 5,
    ) -> list[ProtocolSimilarityMatch]:
        draft_readouts = {self._norm_readout(n) for n in readout_names if n.strip()}
        draft_targets = set(target_ids)
        draft_facets = {normalize_facet_id(f) for f in facet_ids if f.strip()}

        # word_similarity(stored_name, query): measures how well the stored
        # protocol name appears as a contiguous substring of the query name.
        # This is the right function for "is this query a run of an existing
        # protocol?" — e.g. "RNAP core IC50 GSK4329-31 before plates" should
        # score 1.0 against stored "RNAP core IC50".
        name_sim = func.word_similarity(ProtocolModel.name, name)
        blocking = [name_sim > _NAME_BLOCK_FLOOR]
        if draft_targets:
            blocking.append(
                ProtocolModel.id.in_(
                    select(protocol_targets.c.protocol_id).where(
                        protocol_targets.c.target_id.in_(draft_targets)
                    )
                )
            )
        stmt = (
            select(ProtocolModel, name_sim.label("name_sim"))
            .where(ProtocolModel.workspace_id == workspace_id, or_(*blocking))
            .limit(200)  # candidate-set safety cap
        )
        rows = (await self._session.execute(stmt)).all()
        if not rows:
            return []

        candidate_ids = [m.id for m, _ in rows]
        tgt_rows = await self._session.execute(
            select(protocol_targets.c.protocol_id, protocol_targets.c.target_id).where(
                protocol_targets.c.protocol_id.in_(candidate_ids)
            )
        )
        targets_by_protocol: dict[uuid.UUID, set[uuid.UUID]] = {}
        for pid, tid in tgt_rows.all():
            targets_by_protocol.setdefault(pid, set()).add(tid)

        matches: list[ProtocolSimilarityMatch] = []
        for model, sim in rows:
            fp = model.fingerprint or {}
            cand_readouts = set(fp.get("readout_kinds", []))
            shared_readouts = draft_readouts & cand_readouts
            ro_union = draft_readouts | cand_readouts
            readout_jaccard = len(shared_readouts) / len(ro_union) if ro_union else 0.0

            cand_targets = targets_by_protocol.get(model.id, set())
            shared_targets = draft_targets & cand_targets
            tgt_union = draft_targets | cand_targets
            target_jaccard = len(shared_targets) / len(tgt_union) if tgt_union else 0.0

            cand_facets = {f for vals in (fp.get("facets") or {}).values() for f in vals}
            shared_facets = draft_facets & cand_facets
            facet_union = draft_facets | cand_facets
            facet_jaccard = len(shared_facets) / len(facet_union) if facet_union else 0.0

            type_match = 1.0 if protocol_type and fp.get("protocol_type") == protocol_type else 0.0
            name_score = float(sim)
            score = (
                0.40 * target_jaccard
                + 0.25 * readout_jaccard
                + 0.15 * facet_jaccard
                + 0.05 * type_match
                + 0.15 * name_score
            )
            # Conservative target-aware run-candidate rule:
            # • If the draft already has targets, require actual shared targets AND
            #   strong readout overlap — avoiding false positives from name alone.
            # • If the draft has no targets yet (common create-dialog case), fall
            #   back to name + readout count so we still surface likely matches
            #   without demanding a target that hasn't been picked yet.
            if draft_targets:
                is_run_candidate = bool(shared_targets) and readout_jaccard >= _RUN_READOUT_JACCARD
            else:
                is_run_candidate = (
                    name_score >= _RUN_NAME_FLOOR
                    and len(shared_readouts) >= _RUN_MIN_SHARED_READOUTS
                )
            matches.append(
                ProtocolSimilarityMatch(
                    protocol_id=model.id,
                    name=model.name,
                    protocol_type=model.protocol_type,
                    status=model.status,
                    score=round(score, 4),
                    is_run_candidate=is_run_candidate,
                    shared_target_ids=tuple(sorted(shared_targets)),
                    shared_readout_kinds=tuple(sorted(shared_readouts)),
                )
            )
        matches = [m for m in matches if m.score >= _MIN_SCORE or m.is_run_candidate]
        matches.sort(key=lambda m: m.score, reverse=True)
        return matches[:limit]

    async def list_distinct_values(
        self,
        workspace_id: uuid.UUID,
        *,
        field: str,
        q: str | None = None,
        limit: int = 10,
    ) -> list[str]:
        if field == "readout_name":
            src = (
                select(ReadoutDefinitionModel.name.label("v"))
                .join(ProtocolModel, ReadoutDefinitionModel.protocol_id == ProtocolModel.id)
                .where(
                    ProtocolModel.workspace_id == workspace_id,
                    func.trim(ReadoutDefinitionModel.name) != "",
                )
            )
        elif field == "category":
            src = select(ProtocolModel.category.label("v")).where(
                ProtocolModel.workspace_id == workspace_id,
                ProtocolModel.category.is_not(None),
                func.trim(ProtocolModel.category) != "",
            )
        else:
            return []

        sub = src.subquery()
        value = sub.c.v
        stmt = select(value).group_by(value)
        if q and q.strip():
            sim = func.similarity(value, q.strip())
            stmt = stmt.where(sim > 0.1).order_by(sim.desc(), func.count().desc())
        else:
            stmt = stmt.order_by(func.count().desc(), value.asc())
        rows = (await self._session.execute(stmt.limit(limit))).all()
        return [r[0] for r in rows]

    async def find_by_workspace(
        self,
        workspace_id: uuid.UUID,
        *,
        cursor_id: uuid.UUID | None = None,
        limit: int | None = None,
        tags: list[uuid.UUID] | None = None,
        tag_logic: str = "any",
    ) -> list[Protocol]:
        """List protocols in a workspace, ordered by id for stable cursor paging."""
        stmt = select(ProtocolModel).where(ProtocolModel.workspace_id == workspace_id)
        if tags:
            stmt = stmt.where(
                ProtocolModel.id.in_(
                    tag_filter_subquery(
                        ProtocolTagLinkModel, "protocol_id", tags, match_all=tag_logic == "all"
                    )
                )
            )
        stmt = stmt.order_by(ProtocolModel.id)
        if cursor_id is not None:
            stmt = stmt.where(ProtocolModel.id > cursor_id)
        if limit is not None:
            stmt = stmt.limit(limit)
        result = await self._session.execute(stmt)
        return [self._to_domain_tracked(m) for m in result.scalars().all()]

    async def find_by_ids(self, workspace_id: uuid.UUID, ids: list[uuid.UUID]) -> list[Protocol]:
        """Bulk-fetch protocols by a list of IDs within a workspace."""
        if not ids:
            return []
        stmt = select(ProtocolModel).where(
            ProtocolModel.workspace_id == workspace_id,
            ProtocolModel.id.in_(ids),
        )
        result = await self._session.execute(stmt)
        return [self._to_domain_tracked(m) for m in result.scalars().all()]

    async def find_ids_by_readout_definition_ids(
        self, workspace_id: uuid.UUID, readout_definition_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, uuid.UUID]:
        """``{readout_definition_id: protocol_id}`` for the workspace's readout
        definitions among ``readout_definition_ids``; others are dropped."""
        if not readout_definition_ids:
            return {}
        stmt = (
            select(ReadoutDefinitionModel.id, ReadoutDefinitionModel.protocol_id)
            .join(ProtocolModel, ReadoutDefinitionModel.protocol_id == ProtocolModel.id)
            .where(
                ProtocolModel.workspace_id == workspace_id,
                any_id(ReadoutDefinitionModel.id, readout_definition_ids),
            )
        )
        return {rd_id: p_id for rd_id, p_id in (await self._session.execute(stmt)).all()}

    async def find_usages(self, workspace_id: uuid.UUID, protocol_id: uuid.UUID) -> list[str]:
        """Every row that still points at the protocol and would not go with it.

        Readout/condition definitions and the project/target/tag links cascade,
        so they don't count. Campaign channels, campaign seed runs, compound
        flags and import-template defaults carry no FK (a delete would leave
        them dangling); runs, curves and child versions have an FK without
        cascade (a delete would fail on the constraint instead of refusing).
        """
        from cellar.infrastructure.persistence.sqlalchemy.inventory.models import (
            ImportTemplateModel,
        )
        from cellar.infrastructure.persistence.sqlalchemy.research_organization.models import (
            CampaignChannelModel,
            CampaignModel,
        )
        from cellar.infrastructure.persistence.sqlalchemy.screening_assay.compound_flag_model import (  # noqa: E501
            CompoundFlagModel,
        )
        from cellar.infrastructure.persistence.sqlalchemy.screening_assay.models import (
            DoseResponseCurveModel,
        )

        def plural(n: int, noun: str) -> str:
            return f"{n} {noun}{'' if n == 1 else 's'}"

        usages: list[str] = []
        rows = await self._session.execute(
            select(CampaignModel.name, func.count(CampaignChannelModel.id))
            .join(CampaignChannelModel, CampaignChannelModel.campaign_id == CampaignModel.id)
            .where(
                CampaignModel.workspace_id == workspace_id,
                CampaignChannelModel.protocol_id == protocol_id,
            )
            .group_by(CampaignModel.id, CampaignModel.name)
            .order_by(CampaignModel.name)
        )
        usages += [f'campaign "{name}" ({plural(n, "readout")})' for name, n in rows]

        seeded = await self._session.scalars(
            select(CampaignModel.name)
            .where(
                CampaignModel.workspace_id == workspace_id,
                CampaignModel.seed_runs.contains([{"protocol_id": str(protocol_id)}]),
            )
            .order_by(CampaignModel.name)
        )
        usages += [f'campaign "{name}" (seeded from its runs)' for name in seeded]

        templates = await self._session.scalars(
            select(ImportTemplateModel.name)
            .where(
                ImportTemplateModel.workspace_id == workspace_id,
                ImportTemplateModel.default_protocol_id == protocol_id,
            )
            .order_by(ImportTemplateModel.name)
        )
        usages += [f'import template "{name}"' for name in templates]

        children = await self._session.scalars(
            select(ProtocolModel.name)
            .where(
                ProtocolModel.workspace_id == workspace_id,
                ProtocolModel.parent_protocol_id == protocol_id,
            )
            .order_by(ProtocolModel.name)
        )
        usages += [f'newer version "{name}"' for name in children]

        for model, noun in (
            (RunModel, "run"),
            (DoseResponseCurveModel, "dose-response curve"),
            (CompoundFlagModel, "compound flag"),
        ):
            n = await self._session.scalar(
                select(func.count())
                .select_from(model)
                .where(model.workspace_id == workspace_id, model.protocol_id == protocol_id)
            )
            if n:
                usages.append(plural(n, noun))
        return usages

    async def delete(self, workspace_id: uuid.UUID, id: uuid.UUID) -> None:
        """Delete a protocol by ID (only for DRAFT protocols)."""
        model = await self._session.get(ProtocolModel, id)
        if model is not None and model.workspace_id == workspace_id:
            await self._session.delete(model)

    # ------------------------------------------------------------------
    # Project association methods
    # ------------------------------------------------------------------

    async def add_to_project(
        self, workspace_id: uuid.UUID, protocol_id: uuid.UUID, project_id: uuid.UUID
    ) -> None:
        """Link a protocol to a project (idempotent via ON CONFLICT DO NOTHING).

        Defense-in-depth: only inserts if BOTH the protocol AND the project
        belong to the workspace.
        """
        from cellar.infrastructure.persistence.sqlalchemy.research_organization.models import (
            ProjectModel,
        )

        # Verify protocol belongs to workspace
        ownership_stmt = select(ProtocolModel.id).where(
            ProtocolModel.id == protocol_id,
            ProtocolModel.workspace_id == workspace_id,
        )
        ownership_result = await self._session.execute(ownership_stmt)
        if ownership_result.scalar_one_or_none() is None:
            return

        # Verify project belongs to workspace
        project_stmt = select(ProjectModel.id).where(
            ProjectModel.id == project_id,
            ProjectModel.workspace_id == workspace_id,
        )
        project_result = await self._session.execute(project_stmt)
        if project_result.scalar_one_or_none() is None:
            return

        stmt = (
            pg_insert(protocol_projects)
            .values(protocol_id=protocol_id, project_id=project_id)
            .on_conflict_do_nothing()
        )
        await self._session.execute(stmt)

    async def remove_from_project(
        self, workspace_id: uuid.UUID, protocol_id: uuid.UUID, project_id: uuid.UUID
    ) -> None:
        """Unlink a protocol from a project.

        Defense-in-depth: only deletes if the protocol belongs to the workspace.
        """
        stmt = protocol_projects.delete().where(
            protocol_projects.c.protocol_id == protocol_id,
            protocol_projects.c.project_id == project_id,
            protocol_projects.c.protocol_id.in_(
                select(ProtocolModel.id).where(ProtocolModel.workspace_id == workspace_id)
            ),
        )
        await self._session.execute(stmt)

    async def find_by_project(
        self,
        workspace_id: uuid.UUID,
        project_id: uuid.UUID,
        *,
        cursor_id: uuid.UUID | None = None,
        limit: int | None = None,
        tags: list[uuid.UUID] | None = None,
        tag_logic: str = "any",
    ) -> list[Protocol]:
        """Return protocols linked to a project, ordered by id for stable cursor paging."""
        subq = select(protocol_projects.c.protocol_id).where(
            protocol_projects.c.project_id == project_id
        )
        stmt = select(ProtocolModel).where(
            ProtocolModel.workspace_id == workspace_id,
            ProtocolModel.id.in_(subq),
        )
        if tags:
            stmt = stmt.where(
                ProtocolModel.id.in_(
                    tag_filter_subquery(
                        ProtocolTagLinkModel, "protocol_id", tags, match_all=tag_logic == "all"
                    )
                )
            )
        stmt = stmt.order_by(ProtocolModel.id)
        if cursor_id is not None:
            stmt = stmt.where(ProtocolModel.id > cursor_id)
        if limit is not None:
            stmt = stmt.limit(limit)
        result = await self._session.execute(stmt)
        return [self._to_domain_tracked(m) for m in result.scalars().all()]

    async def find_protocol_ids_in_projects(
        self, workspace_id: uuid.UUID, project_ids: list[uuid.UUID]
    ) -> set[uuid.UUID]:
        """IDs of protocols linked to any of the given projects (workspace-scoped)."""
        if not project_ids:
            return set()
        stmt = select(protocol_projects.c.protocol_id).where(
            protocol_projects.c.project_id.in_(project_ids),
            protocol_projects.c.protocol_id.in_(
                select(ProtocolModel.id).where(ProtocolModel.workspace_id == workspace_id)
            ),
        )
        result = await self._session.execute(stmt)
        return set(result.scalars().all())

    async def find_project_ids(
        self, workspace_id: uuid.UUID, protocol_id: uuid.UUID
    ) -> list[uuid.UUID]:
        """Return all project IDs linked to a given protocol, scoped to workspace."""
        from cellar.infrastructure.persistence.sqlalchemy.research_organization.models import (
            ProjectModel,
        )

        stmt = (
            select(protocol_projects.c.project_id)
            .join(ProjectModel, protocol_projects.c.project_id == ProjectModel.id)
            .where(
                protocol_projects.c.protocol_id == protocol_id,
                ProjectModel.workspace_id == workspace_id,
            )
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    # ------------------------------------------------------------------
    # Target association methods (_owns lives on the shared base repository)
    # ------------------------------------------------------------------

    async def find_lock_state(
        self, workspace_id: uuid.UUID, protocol_id: uuid.UUID
    ) -> tuple[bool, str] | None:
        """Column-only guard query — avoids hydrating the full aggregate."""
        result = await self._session.execute(
            select(ProtocolModel.is_locked, ProtocolModel.status).where(
                ProtocolModel.id == protocol_id,
                ProtocolModel.workspace_id == workspace_id,
            )
        )
        row = result.one_or_none()
        if row is None:
            return None
        return bool(row.is_locked), row.status

    async def add_direct_target(
        self, workspace_id: uuid.UUID, protocol_id: uuid.UUID, target_id: uuid.UUID
    ) -> TargetLinkResult:
        """Link a direct target to a protocol (idempotent via ON CONFLICT DO NOTHING).

        Defense-in-depth: only inserts if BOTH the protocol AND the target
        belong to the workspace; the distinct not-found outcomes let callers
        surface a 404 instead of a silent success.
        """
        if not await self._owns(ProtocolModel, protocol_id, workspace_id):
            return TargetLinkResult.OWNER_NOT_FOUND
        if not await self._owns(TargetModel, target_id, workspace_id):
            return TargetLinkResult.TARGET_NOT_FOUND
        result = await self._session.execute(
            pg_insert(protocol_targets)
            .values(protocol_id=protocol_id, target_id=target_id)
            .on_conflict_do_nothing()
        )
        if result.rowcount:
            return TargetLinkResult.ADDED
        return TargetLinkResult.ALREADY_LINKED

    async def remove_direct_target(
        self, workspace_id: uuid.UUID, protocol_id: uuid.UUID, target_id: uuid.UUID
    ) -> bool:
        """Unlink a direct target. Defense-in-depth: workspace-scoped.

        Returns True if a link row was actually removed.
        """
        result = await self._session.execute(
            protocol_targets.delete().where(
                protocol_targets.c.protocol_id == protocol_id,
                protocol_targets.c.target_id == target_id,
                protocol_targets.c.protocol_id.in_(
                    select(ProtocolModel.id).where(ProtocolModel.workspace_id == workspace_id)
                ),
            )
        )
        return bool(result.rowcount)

    async def find_protocol_ids_by_direct_target(
        self, workspace_id: uuid.UUID, target_id: uuid.UUID
    ) -> list[uuid.UUID]:
        result = await self._session.execute(
            select(protocol_targets.c.protocol_id)
            .join(ProtocolModel, protocol_targets.c.protocol_id == ProtocolModel.id)
            .where(
                protocol_targets.c.target_id == target_id,
                ProtocolModel.workspace_id == workspace_id,
            )
        )
        return list(result.scalars().all())

    async def find_direct_target_ids(
        self, workspace_id: uuid.UUID, protocol_id: uuid.UUID
    ) -> list[uuid.UUID]:
        result = await self._session.execute(
            select(protocol_targets.c.target_id)
            .join(ProtocolModel, protocol_targets.c.protocol_id == ProtocolModel.id)
            .where(
                protocol_targets.c.protocol_id == protocol_id,
                ProtocolModel.workspace_id == workspace_id,
            )
        )
        return list(result.scalars().all())

    async def _direct_ids(self, workspace_id: uuid.UUID, protocol_id: uuid.UUID) -> set[uuid.UUID]:
        # Workspace-scoped via the owner join: tenant isolation must not rest
        # solely on the trailing TargetModel filter in the callers.
        result = await self._session.execute(
            select(protocol_targets.c.target_id)
            .join(ProtocolModel, protocol_targets.c.protocol_id == ProtocolModel.id)
            .where(
                protocol_targets.c.protocol_id == protocol_id,
                ProtocolModel.workspace_id == workspace_id,
            )
        )
        return set(result.scalars().all())

    async def find_effective_targets(
        self, workspace_id: uuid.UUID, protocol_id: uuid.UUID
    ) -> list[EffectiveTarget]:
        direct_ids = await self._direct_ids(workspace_id, protocol_id)

        run_count_rows = await self._session.execute(
            select(run_targets.c.target_id, func.count(run_targets.c.run_id))
            .select_from(run_targets.join(RunModel, run_targets.c.run_id == RunModel.id))
            .where(
                RunModel.protocol_id == protocol_id,
                RunModel.workspace_id == workspace_id,
            )
            .group_by(run_targets.c.target_id)
        )
        run_counts = {tid: count for tid, count in run_count_rows.all()}

        all_ids = direct_ids | set(run_counts)
        if not all_ids:
            return []

        target_rows = await self._session.execute(
            select(TargetModel).where(
                TargetModel.workspace_id == workspace_id,
                TargetModel.id.in_(all_ids),
            )
        )
        out = [
            EffectiveTarget(
                id=t.id,
                name=t.name,
                target_type=t.target_type,
                is_direct=t.id in direct_ids,
                run_count=run_counts.get(t.id, 0),
            )
            for t in target_rows.scalars().all()
        ]
        out.sort(key=lambda e: e.name.lower())
        return out

    async def find_ids_with_measured_curves(
        self, workspace_id: uuid.UUID, protocol_ids: list[uuid.UUID]
    ) -> set[uuid.UUID]:
        if not protocol_ids:
            return set()
        rows = await self._session.execute(
            select(RunModel.protocol_id)
            .distinct()
            .where(
                RunModel.workspace_id == workspace_id,
                RunModel.protocol_id.in_(protocol_ids),
                sa.exists().where(
                    MeasuredCurveModel.run_id == RunModel.id,
                    MeasuredCurveModel.workspace_id == workspace_id,
                ),
            )
        )
        return set(rows.scalars().all())

    async def find_effective_targets_for_protocols(
        self, workspace_id: uuid.UUID, protocol_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, list[TargetRef]]:
        if not protocol_ids:
            return {}

        # protocol_id -> set(target_id): direct. Workspace-scoped via the
        # owner join — tenant isolation must not rest solely on the trailing
        # TargetModel filter below.
        direct_rows = await self._session.execute(
            select(protocol_targets.c.protocol_id, protocol_targets.c.target_id)
            .join(ProtocolModel, protocol_targets.c.protocol_id == ProtocolModel.id)
            .where(
                protocol_targets.c.protocol_id.in_(protocol_ids),
                ProtocolModel.workspace_id == workspace_id,
            )
        )
        by_protocol: dict[uuid.UUID, set[uuid.UUID]] = {pid: set() for pid in protocol_ids}
        for pid, tid in direct_rows.all():
            by_protocol[pid].add(tid)

        # protocol_id -> set(target_id): inherited via runs
        inherited_rows = await self._session.execute(
            select(RunModel.protocol_id, run_targets.c.target_id)
            .select_from(run_targets.join(RunModel, run_targets.c.run_id == RunModel.id))
            .where(
                RunModel.protocol_id.in_(protocol_ids),
                RunModel.workspace_id == workspace_id,
            )
        )
        for pid, tid in inherited_rows.all():
            by_protocol.setdefault(pid, set()).add(tid)

        all_ids = {tid for ids in by_protocol.values() for tid in ids}
        if not all_ids:
            return {pid: [] for pid in protocol_ids}

        target_rows = await self._session.execute(
            select(TargetModel.id, TargetModel.name, TargetModel.target_type).where(
                TargetModel.workspace_id == workspace_id,
                TargetModel.id.in_(all_ids),
            )
        )
        ref_by_id = {
            tid: TargetRef(id=tid, name=name, target_type=tt)
            for tid, name, tt in target_rows.all()
        }
        return {
            pid: sorted(
                (ref_by_id[tid] for tid in ids if tid in ref_by_id),
                key=lambda r: r.name.lower(),
            )
            for pid, ids in by_protocol.items()
        }

    # ------------------------------------------------------------------
    # Mapping: SA model <-> domain aggregate
    # ------------------------------------------------------------------

    @staticmethod
    def _reconstruct_dose_response_config(
        data: dict | None,
    ) -> DoseResponseConfig | None:
        if data is None:
            return None
        return deserialize_dose_response_config(data)

    def _to_domain(self, model: ProtocolModel) -> Protocol:
        readout_defs = [
            ReadoutDefinition(
                id=rd.id,
                protocol_id=rd.protocol_id,
                name=rd.name,
                description=rd.description,
                data_type=ReadoutDataType(rd.data_type),
                unit=rd.unit,
                aggregation=ReadoutAggregation(rd.aggregation),
                precision=rd.precision,
                normalizations=frozenset(
                    ReadoutNormalization(v) for v in (rd.normalizations or [])
                ),
                is_calculated=rd.is_calculated,
                calculation_formula=rd.calculation_formula,
                calculation_scope=CalculationScope(rd.calculation_scope),
                best_direction=rd.best_direction,
                display_order=rd.display_order,
                pick_list_values=rd.pick_list_values,
                dose_response_config=self._reconstruct_dose_response_config(
                    rd.dose_response_config
                ),
                melt_config=(
                    MeltReadoutConfig.from_dict(rd.melt_config) if rd.melt_config else None
                ),
                created_at=rd.created_at,
                updated_at=rd.updated_at,
            )
            for rd in model.readout_definitions
        ]

        condition_defs = [
            ConditionDefinition.from_stored(
                id=cd.id,
                protocol_id=cd.protocol_id,
                name=cd.name,
                data_type=ConditionDataType(cd.data_type),
                unit=cd.unit,
                pick_list_values=cd.pick_list_values,
                fixed_value=cd.fixed_value,
                created_at=cd.created_at,
                updated_at=cd.updated_at,
            )
            for cd in model.condition_definitions
        ]

        # Reconstruct control_layouts: DB stores {format_str: uuid_str}
        control_layouts = None
        if model.control_layouts:
            control_layouts = {
                k: uuid.UUID(v) if isinstance(v, str) else v
                for k, v in model.control_layouts.items()
            }

        # Reconstruct ontology_annotations: DB stores {slot: [{term_id, label, ...}]}
        ontology_annotations = None
        if model.ontology_annotations:
            ontology_annotations = {
                slot: [
                    OntologyTerm(
                        term_id=t["term_id"],
                        label=t["label"],
                        ontology_source=t["ontology_source"],
                        uri=t.get("uri"),
                    )
                    for t in terms
                ]
                for slot, terms in model.ontology_annotations.items()
            }

        return Protocol(
            id=model.id,
            workspace_id=model.workspace_id,
            name=model.name,
            code=model.code,
            description=model.description,
            protocol_type=ProtocolType(model.protocol_type),
            category=model.category,
            protocol_version=model.protocol_version,
            parent_protocol_id=model.parent_protocol_id,
            status=ProtocolStatus(model.status),
            created_by=model.created_by,
            created_by_org_id=model.created_by_org_id,
            owner_org_id=model.owner_org_id,
            dose_unit=ConcentrationUnit(model.dose_unit),
            pos_control_signal=PosControlSignal(model.pos_control_signal),
            readout_definitions=readout_defs,
            condition_definitions=condition_defs,
            control_layouts=control_layouts,
            ontology_annotations=ontology_annotations,
            aliases=[
                ProtocolAlias(
                    label=a.label,
                    kind=AliasKind(a.kind),
                    recorded_at=a.recorded_at,
                    reason=a.reason,
                )
                for a in model.aliases
            ],
            references=[ProtocolReference.from_stored(r) for r in model.references or []],
            discriminator=model.discriminator,
            name_base=model.name_base,
            name_flag=NameFlag(model.name_flag) if model.name_flag else None,
            recommended_hit_criteria=[
                HitCriterion.from_dict(c) for c in (model.recommended_hit_criteria or [])
            ]
            or None,
            is_locked=model.is_locked,
            locked_by=model.locked_by,
            lock_reason=model.lock_reason,
            locked_at=model.locked_at,
            fingerprint=model.fingerprint,
            created_at=model.created_at,
            updated_at=model.updated_at,
            version=model.version,
        )

    @staticmethod
    def _serialize_control_layouts(
        layouts: dict[str, uuid.UUID] | None,
    ) -> dict[str, str] | None:
        if not layouts:
            return None
        return {k: str(v) for k, v in layouts.items()}

    @staticmethod
    def _serialize_ontology_annotations(
        annotations: dict[str, list[OntologyTerm]] | None,
    ) -> dict | None:
        if not annotations:
            return None
        return {
            slot: [
                {
                    "term_id": t.term_id,
                    "label": t.label,
                    "ontology_source": t.ontology_source,
                    "uri": t.uri,
                }
                for t in terms
            ]
            for slot, terms in annotations.items()
        }

    def _to_model(self, aggregate: Protocol) -> ProtocolModel:
        model = ProtocolModel(
            id=aggregate.id,
            workspace_id=aggregate.workspace_id,
            name=aggregate.name,
            code=aggregate.code,
            discriminator=aggregate.discriminator,
            name_base=aggregate.name_base,
            name_flag=aggregate.name_flag.value if aggregate.name_flag else None,
            description=aggregate.description,
            protocol_type=aggregate.protocol_type.value,
            category=aggregate.category,
            protocol_version=aggregate.protocol_version,
            parent_protocol_id=aggregate.parent_protocol_id,
            status=aggregate.status.value,
            created_by=aggregate.created_by,
            created_by_org_id=aggregate.created_by_org_id,
            owner_org_id=aggregate.owner_org_id,
            dose_unit=aggregate.dose_unit.value,
            pos_control_signal=aggregate.pos_control_signal.value,
            version=aggregate.version,
            control_layouts=self._serialize_control_layouts(aggregate.control_layouts),
            ontology_annotations=self._serialize_ontology_annotations(
                aggregate.ontology_annotations
            ),
            recommended_hit_criteria=[c.to_dict() for c in aggregate.recommended_hit_criteria]
            if aggregate.recommended_hit_criteria
            else None,
            is_locked=aggregate.is_locked,
            locked_by=aggregate.locked_by,
            lock_reason=aggregate.lock_reason,
            locked_at=aggregate.locked_at,
            fingerprint=compute_protocol_fingerprint(aggregate),
            references=[r.to_dict() for r in aggregate.references],
        )
        model.readout_definitions = [
            self._readout_def_to_model(rd) for rd in aggregate.readout_definitions
        ]
        model.condition_definitions = [
            self._condition_def_to_model(cd) for cd in aggregate.condition_definitions
        ]
        model.aliases = self._aliases_to_model(aggregate)
        return model

    def _update_model(self, model: ProtocolModel, aggregate: Protocol) -> None:
        model.name = aggregate.name
        model.code = aggregate.code
        model.discriminator = aggregate.discriminator
        model.name_base = aggregate.name_base
        model.name_flag = aggregate.name_flag.value if aggregate.name_flag else None
        model.description = aggregate.description
        model.protocol_type = aggregate.protocol_type.value
        model.category = aggregate.category
        model.owner_org_id = aggregate.owner_org_id
        model.protocol_version = aggregate.protocol_version
        model.parent_protocol_id = aggregate.parent_protocol_id
        model.status = aggregate.status.value
        model.dose_unit = aggregate.dose_unit.value
        model.pos_control_signal = aggregate.pos_control_signal.value
        model.control_layouts = self._serialize_control_layouts(aggregate.control_layouts)
        model.ontology_annotations = self._serialize_ontology_annotations(
            aggregate.ontology_annotations
        )
        model.recommended_hit_criteria = (
            [c.to_dict() for c in aggregate.recommended_hit_criteria]
            if aggregate.recommended_hit_criteria
            else None
        )
        model.is_locked = aggregate.is_locked
        model.locked_by = aggregate.locked_by
        model.lock_reason = aggregate.lock_reason
        model.locked_at = aggregate.locked_at
        model.fingerprint = compute_protocol_fingerprint(aggregate)
        model.references = [r.to_dict() for r in aggregate.references]

        # Replace owned entity collections
        model.readout_definitions = [
            self._readout_def_to_model(rd) for rd in aggregate.readout_definitions
        ]
        model.condition_definitions = [
            self._condition_def_to_model(cd) for cd in aggregate.condition_definitions
        ]
        model.aliases = self._aliases_to_model(aggregate)

    # ------------------------------------------------------------------
    # Owned entity mapping helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _readout_def_to_model(rd: ReadoutDefinition) -> ReadoutDefinitionModel:
        dose_response_dict = (
            serialize_dose_response_config(rd.dose_response_config)
            if rd.dose_response_config is not None
            else None
        )

        return ReadoutDefinitionModel(
            id=rd.id,
            protocol_id=rd.protocol_id,
            name=rd.name,
            description=rd.description,
            data_type=rd.data_type.value,
            unit=rd.unit,
            aggregation=rd.aggregation.value,
            precision=rd.precision,
            normalizations=sorted(n.value for n in rd.normalizations),
            is_calculated=rd.is_calculated,
            calculation_formula=rd.calculation_formula,
            calculation_scope=rd.calculation_scope.value,
            best_direction=rd.best_direction.value if rd.best_direction else None,
            display_order=rd.display_order,
            pick_list_values=(
                [v.to_dict() for v in rd.pick_list_values] if rd.pick_list_values else None
            ),
            dose_response_config=dose_response_dict,
            melt_config=rd.melt_config.to_dict() if rd.melt_config is not None else None,
        )

    @staticmethod
    def _condition_def_to_model(cd: ConditionDefinition) -> ConditionDefinitionModel:
        return ConditionDefinitionModel(
            id=cd.id,
            protocol_id=cd.protocol_id,
            name=cd.name,
            data_type=cd.data_type.value,
            unit=cd.unit,
            pick_list_values=cd.pick_list_values,
            fixed_value=cd.fixed_value,
        )
