"""Protocol API routes."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field
from returns.result import Success

from cellar.application.screening._dose_response_config_serde import (
    serialize_dose_response_config,
)
from cellar.application.screening.correct_protocol import CorrectProtocolCommand
from cellar.application.screening.create_protocol import (
    CreateProtocolCommand,
    SiblingDiscriminator,
)
from cellar.application.screening.find_similar_protocols import FindSimilarProtocolsQuery
from cellar.application.screening.get_collection_gap import GetProtocolCollectionGapQuery
from cellar.application.screening.get_protocol import (
    GetProtocolQuery,
    ListProtocolsQuery,
)
from cellar.application.screening.list_protocol_summaries import (
    ListProtocolSummariesQuery,
)
from cellar.application.screening.list_protocol_vocabulary import ListProtocolVocabularyQuery
from cellar.application.screening.lock_protocol import (
    LockProtocolCommand,
    UnlockProtocolCommand,
)
from cellar.application.screening.manage_condition_definitions import (
    AddConditionDefinitionCommand,
    RemoveConditionDefinitionCommand,
    UpdateConditionDefinitionCommand,
)
from cellar.application.screening.manage_control_layouts import (
    RemoveControlLayoutCommand,
    SetControlLayoutCommand,
)
from cellar.application.screening.manage_ontology_annotations import (
    RemoveOntologyAnnotationCommand,
    SetOntologyAnnotationCommand,
)
from cellar.application.screening.manage_protocol import (
    AddProtocolTargetCommand,
    AddProtocolToProjectCommand,
    DeleteProtocolCommand,
    ListProtocolsByProjectQuery,
    PublishProtocolCommand,
    RemoveProtocolFromProjectCommand,
    RemoveProtocolTargetCommand,
    RetireProtocolCommand,
    SetProtocolDiscriminatorCommand,
    UpdateProtocolCommand,
    VersionProtocolCommand,
)
from cellar.application.screening.manage_protocol_aliases import ProtocolNicknameCommand
from cellar.application.screening.manage_protocol_references import (
    AddProtocolReferenceCommand,
    RemoveProtocolReferenceCommand,
)
from cellar.application.screening.manage_readout_definitions import (
    AddReadoutDefinitionCommand,
    AddTemperatureWindowCommand,
    GetReadoutUsageQuery,
    RemoveReadoutDefinitionCommand,
    UpdateReadoutDefinitionCommand,
)
from cellar.application.screening.preview_protocol_name import (
    ListDiscriminatorsQuery,
    NamePreview,
    PreviewProtocolNameQuery,
)
from cellar.application.screening.resolve_collection_coverage import (
    GetProtocolCollectionCoverageQuery,
)
from cellar.application.screening.resolve_target_links import (
    GetProtocolTargetsQuery,
    ResolveProtocolTargetsQuery,
)
from cellar.application.screening.transition_range import (
    ChangeTransitionRangeCommand,
    PreviewTransitionRangeQuery,
)
from cellar.application.screening.transition_readouts import TransitionSpec
from cellar.application.shared.change_owner import ChangeOwnerCommand
from cellar.application.shared.sentinel import UNSET
from cellar.domain.screening_assay.enums import ReferenceKind
from cellar.domain.screening_assay.melt_window import MeltMeasure
from cellar.domain.screening_assay.protocol import Protocol
from cellar.domain.screening_assay.repository import NameSibling
from cellar.interface.dependencies import (
    AddConditionDefinitionDep,
    AddProtocolNicknameDep,
    AddProtocolReferenceDep,
    AddProtocolTargetDep,
    AddProtocolToProjectDep,
    AddReadoutDefinitionDep,
    AddTemperatureWindowDep,
    AuthDep,
    ChangeProtocolOwnerDep,
    ChangeTransitionRangeDep,
    ConditionGroupingServiceDep,
    CorrectProtocolDep,
    CreateProtocolDep,
    DeleteProtocolDep,
    FindSimilarProtocolsDep,
    GetProtocolCollectionCoverageDep,
    GetProtocolCollectionGapDep,
    GetProtocolDep,
    GetProtocolTargetsDep,
    GetReadoutUsageDep,
    ListDiscriminatorsDep,
    ListProtocolsByProjectDep,
    ListProtocolsDep,
    ListProtocolSummariesDep,
    ListProtocolVocabularyDep,
    LockProtocolDep,
    PreviewProtocolNameDep,
    PreviewTransitionRangeDep,
    PublishProtocolDep,
    RemoveConditionDefinitionDep,
    RemoveControlLayoutDep,
    RemoveOntologyAnnotationDep,
    RemoveProtocolFromProjectDep,
    RemoveProtocolNicknameDep,
    RemoveProtocolReferenceDep,
    RemoveProtocolTargetDep,
    RemoveReadoutDefinitionDep,
    ResolveProtocolTargetsDep,
    RetireProtocolDep,
    SetControlLayoutDep,
    SetOntologyAnnotationDep,
    SetProtocolDiscriminatorDep,
    UnlockProtocolDep,
    UpdateConditionDefinitionDep,
    UpdateProtocolDep,
    UpdateReadoutDefinitionDep,
    VersionProtocolDep,
)
from cellar.interface.error_handlers import result_to_response
from cellar.interface.pagination import PaginatedResponse, clamp_limit, parse_cursor
from cellar.interface.routes._collection_coverage import EffectiveCollectionCoverageResponse
from cellar.interface.routes._target_refs import (
    ProtocolTargetRefResponse,
    TargetRefResponse,
)

router = APIRouter(prefix="/api/v1")


async def _protocol_response(targets_uc, auth, result) -> ProtocolResponse:
    """Build a ProtocolResponse from a mutation Result, resolving targets.

    Mutation responses must carry the same ``targets`` the GET endpoints do —
    a 201/200 with ``targets: []`` right after target_ids were linked misleads
    API consumers.
    """
    protocol = result_to_response(result)
    targets_by_protocol = result_to_response(
        await targets_uc(
            ResolveProtocolTargetsQuery(
                workspace_id=auth.workspace_id, protocol_ids=(protocol.id,)
            ),
            auth=auth,
        )
    )
    return ProtocolResponse.from_domain(
        protocol,
        targets=[TargetRefResponse.from_ref(t) for t in targets_by_protocol.get(protocol.id, [])],
    )


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class MeltConfigModel(BaseModel):
    """A readout computed from a temperature window: the window, the measure, its signal and
    limits, and the measure's parameter (series values only)."""

    window: str
    measure: MeltMeasure
    channel_key: str
    low: float
    high: float
    # Lowest shifting concentration: |ΔTm| above this (°C) counts as a shift.
    threshold: float | None = None
    # ΔTm at a stated concentration, in the protocol's dose unit.
    concentration: float | None = None


class ReadoutDefinitionResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None = None
    data_type: str
    unit: str | None = None
    aggregation: str
    precision: int | None = None
    # List of normalization formulas this readout def emits. Empty = raw / no normalization.
    normalizations: list[str] = []
    is_calculated: bool
    calculation_formula: str | None = None
    # "compound" (each compound's averaged values) or "well" (each well, with its plate's
    # control averages).
    calculation_scope: str = "compound"
    # Which of a compound's values stands for it: "high", "low" or "magnitude" (the largest
    # change either way). Null reads it as its kind implies (a potency low, a plain number
    # high, an instrument thermal shift by its size).
    best_direction: str | None = None
    display_order: int
    # Pick-list values for PICK_LIST data_type. Each is `{label, color}`
    # where color is a 7-char hex (#rrggbb) or null for "auto". The shape
    # diverges from ConditionDefinition (which stays list[str]) — colors
    # are only meaningful for measurement classifications, not condition
    # variables.
    pick_list_values: list[dict] | None = None
    dose_response_config: dict | None = None
    # Set on a temperature window's Tm / ΔTm readout.
    melt_config: MeltConfigModel | None


class FindSimilarProtocolsRequest(BaseModel):
    name: str
    protocol_type: str | None = None
    target_ids: list[uuid.UUID] = []
    readout_names: list[str] = []
    facet_ids: list[str] = []
    limit: int = 5


class SimilarProtocolResponse(BaseModel):
    id: uuid.UUID
    name: str
    protocol_type: str
    status: str
    score: float
    is_run_candidate: bool
    shared_readout_kinds: list[str]
    targets: list[TargetRefResponse] = []


class ConditionDefinitionResponse(BaseModel):
    id: uuid.UUID
    name: str
    data_type: str
    unit: str | None
    pick_list_values: list[str] | None
    # The value that defines the protocol (Hypoxia: yes, 72 h); runs that give none take it.
    fixed_value: str | None


class ProtocolReferenceResponse(BaseModel):
    """A validated reference; ``<kind>:<value>`` is its key for DELETE."""

    kind: ReferenceKind
    value: str


class ProtocolAliasResponse(BaseModel):
    label: str
    kind: str
    recorded_at: datetime
    reason: str | None = None


class ProtocolResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    code: str | None = None
    discriminator: str | None = None
    # needs_facts | needs_discriminator | name_conflict
    name_flag: str | None = None
    description: str | None = None
    protocol_type: str
    # Effective targets (direct union run-derived), lightweight for display.
    # The design tab fetches the richer provenance list via
    # GET /protocols/{id}/targets.
    targets: list[TargetRefResponse] = []
    category: str | None = None
    protocol_version: int
    parent_protocol_id: uuid.UUID | None = None
    status: str
    created_at: datetime | None = None
    created_by: uuid.UUID
    # Duar org ids: the creator's org when it was made, and who owns it now.
    created_by_org_id: uuid.UUID | None = None
    owner_org_id: uuid.UUID | None = None
    # Canonical dose unit for all wells + IC50 fits of runs of this protocol.
    dose_unit: str
    # POS control signal direction — "high" (uninhibited reference) or
    # "low" (known-inhibitor reference). Drives normalization formula.
    pos_control_signal: str
    readout_definitions: list[ReadoutDefinitionResponse]
    condition_definitions: list[ConditionDefinitionResponse]
    control_layouts: dict[str, str] | None = None
    ontology_annotations: dict[str, list[dict]] | None = None
    project_ids: list[uuid.UUID] = []
    recommended_hit_criteria: list[dict] | None = None
    # Lock state — orthogonal to status. Mirrors RunResponse lock fields.
    is_locked: bool = False
    locked_by: uuid.UUID | None = None
    lock_reason: str | None = None
    locked_at: datetime | None = None
    # Whether the caller could delete it right now: a draft they created (or
    # any draft, for an admin) that nothing still uses. Filled only by
    # GET /protocols/{id}; null on every other response means "not computed".
    can_delete: bool | None = None
    # Whether any of its runs has measured curves. True or false from GET /protocols
    # and GET /protocols/{id}; null on every other response means "not computed".
    has_measured_curves: bool | None
    aliases: list[ProtocolAliasResponse] = []
    references: list[ProtocolReferenceResponse] = []

    @classmethod
    def from_domain(
        cls,
        p: Protocol,
        *,
        project_ids: list[uuid.UUID] | None = None,
        targets: list[TargetRefResponse] | None = None,
        can_delete: bool | None = None,
        has_measured_curves: bool | None = None,
    ) -> ProtocolResponse:
        # Serialize ontology_annotations
        onto_annots = None
        if p.ontology_annotations:
            onto_annots = {
                slot: [
                    {
                        "term_id": t.term_id,
                        "label": t.label,
                        "ontology_source": t.ontology_source,
                        "uri": t.uri,
                    }
                    for t in terms
                ]
                for slot, terms in p.ontology_annotations.items()
            }

        return cls(
            id=p.id,
            workspace_id=p.workspace_id,
            name=p.name,
            code=p.code,
            discriminator=p.discriminator,
            name_flag=p.name_flag.value if p.name_flag else None,
            description=p.description,
            protocol_type=p.protocol_type.value,
            targets=targets or [],
            category=p.category,
            protocol_version=p.protocol_version,
            parent_protocol_id=p.parent_protocol_id,
            status=p.status.value,
            created_at=p.created_at,
            created_by=p.created_by,
            created_by_org_id=p.created_by_org_id,
            owner_org_id=p.owner_org_id,
            dose_unit=p.dose_unit.value,
            pos_control_signal=p.pos_control_signal.value,
            readout_definitions=[
                ReadoutDefinitionResponse(
                    id=rd.id,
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
                    dose_response_config=(
                        serialize_dose_response_config(rd.dose_response_config)
                        if rd.dose_response_config is not None
                        else None
                    ),
                    melt_config=(
                        MeltConfigModel(**rd.melt_config.to_dict()) if rd.melt_config else None
                    ),
                )
                for rd in p.readout_definitions
            ],
            condition_definitions=[
                ConditionDefinitionResponse(
                    id=cd.id,
                    name=cd.name,
                    data_type=cd.data_type.value,
                    unit=cd.unit,
                    pick_list_values=cd.pick_list_values,
                    fixed_value=cd.fixed_value,
                )
                for cd in p.condition_definitions
            ],
            control_layouts=(
                {k: str(v) for k, v in p.control_layouts.items()} if p.control_layouts else None
            ),
            ontology_annotations=onto_annots,
            project_ids=project_ids or [],
            recommended_hit_criteria=(
                [c.to_dict() for c in p.recommended_hit_criteria]
                if p.recommended_hit_criteria
                else None
            ),
            is_locked=p.is_locked,
            locked_by=p.locked_by,
            lock_reason=p.lock_reason,
            locked_at=p.locked_at,
            can_delete=can_delete,
            has_measured_curves=has_measured_curves,
            aliases=[
                ProtocolAliasResponse(
                    label=a.label, kind=a.kind.value, recorded_at=a.recorded_at, reason=a.reason
                )
                for a in p.aliases
            ],
            references=[
                ProtocolReferenceResponse(kind=r.kind, value=r.value) for r in p.references
            ],
        )


class ConditionGroupReadoutResponse(BaseModel):
    readout_definition_id: uuid.UUID
    name: str
    value: float
    unit: str | None = None
    aggregation: str
    count: int


class ConditionGroupResponse(BaseModel):
    condition_value: str
    run_count: int
    aggregated_readouts: list[ConditionGroupReadoutResponse]


class ConditionGroupsResponse(BaseModel):
    condition_name: str
    groups: list[ConditionGroupResponse]


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------


class OntologyTermRequest(BaseModel):
    """An ontology-annotation term as it arrives over the wire. Mirrors
    `OntologyTermResponse` so the facet boundary is symmetric and typed —
    a malformed term is a clean 422 instead of a KeyError deep in the use
    case. Routes convert these to plain dicts before building commands so
    the application layer stays framework-agnostic."""

    term_id: str
    label: str
    ontology_source: str
    uri: str | None = None


class SiblingDiscriminatorRequest(BaseModel):
    """A discriminator for a bare sibling that has to be renamed alongside a new protocol."""

    protocol_id: uuid.UUID
    discriminator: str
    reason: str | None = None


class ProtocolReferenceRequest(BaseModel):
    """Raw input; the domain strips prefixes (``AID``, ``https://doi.org/``) and validates."""

    kind: ReferenceKind
    value: str
    model_config = {"extra": "forbid"}


class AddConditionDefinitionRequest(BaseModel):
    name: str
    data_type: str
    unit: str | None = None
    pick_list_values: list[str] | None = None
    fixed_value: str | None = None


class TransitionRequest(BaseModel):
    """A transition: a named temperature range on a signal, and the values it reports."""

    window: str = Field(min_length=1, max_length=60)
    channel_key: str = Field(min_length=1)
    low: float
    high: float
    measures: list[MeltMeasure] = Field(min_length=1)
    # Required with, and only with, lowest_shift_concentration (°C).
    lowest_shift_threshold: float | None = None
    # Required with, and only with, delta_tm_at_concentration (protocol dose unit).
    delta_tm_at_concentration: float | None = None

    def to_spec(self) -> TransitionSpec:
        return TransitionSpec(
            window=self.window,
            channel_key=self.channel_key,
            low=self.low,
            high=self.high,
            measures=tuple(self.measures),
            threshold=self.lowest_shift_threshold,
            concentration=self.delta_tm_at_concentration,
        )


class CreateProtocolRequest(BaseModel):
    # No name: it is generated from the category pattern and the facts below.
    description: str | None = None
    protocol_type: str
    target_ids: list[uuid.UUID] = []
    category: str | None = None
    dose_unit: str = "uM"
    pos_control_signal: str = "high"
    readout_definitions: list[dict[str, Any]]
    condition_definitions: list[AddConditionDefinitionRequest] | None = None
    # Facets supplied at create time, keyed by slot name. Persisted atomically
    # with the protocol so multi-slot facet sets can't race/drop (the per-slot
    # PUT endpoint remains for interactive single-slot edits).
    ontology_annotations: dict[str, list[OntologyTermRequest]] | None = None
    # The free part of the name (method or fixed condition), needed when names collide.
    discriminator: str | None = None
    # The form the dialog started from; decides whether the assay format follows the targets.
    form_id: uuid.UUID | None = None
    # Discriminators for bare siblings (same base name), set in the same save; while siblings
    # share the base name the new protocol carries a discriminator too.
    sibling_discriminators: list[SiblingDiscriminatorRequest] = []
    nicknames: list[str] = []
    references: list[ProtocolReferenceRequest] = []
    # Transitions set up with the protocol (thermal shift); their Tm/ΔTm readouts are built here.
    transitions: list[TransitionRequest] = []

    # The single target_id field was replaced by target_ids (migration 051);
    # forbid extras so a client still sending it gets a 422 instead of a
    # silent no-op.
    model_config = {"extra": "forbid"}


class RetireRequest(BaseModel):
    reason: str | None = None


class AddReadoutDefinitionRequest(BaseModel):
    name: str
    description: str | None = None
    data_type: str
    unit: str | None = None
    aggregation: str = "none"
    precision: int | None = None
    # List of normalization formula names. Empty list = no normalization.
    normalizations: list[str] = []
    is_calculated: bool = False
    calculation_formula: str | None = None
    calculation_scope: Literal["compound", "well"] = "compound"
    best_direction: Literal["high", "low", "magnitude"] | None = None
    display_order: int = 0
    # Pick-list values: each item is either a `{label, color?}` dict
    # (preferred) or a bare string (legacy). The use case lifts strings
    # to `{label}` automatically.
    pick_list_values: list[dict | str] | None = None
    dose_response_config: dict | None = None


class UpdateReadoutDefinitionRequest(BaseModel):
    """Partial-update payload. Only fields present in the JSON are applied."""

    name: str | None = None
    description: str | None = None
    data_type: str | None = None
    unit: str | None = None
    aggregation: str | None = None
    precision: int | None = None
    # List of normalization formulas. Sending [] clears all formulas.
    normalizations: list[str] | None = None
    is_calculated: bool | None = None
    calculation_formula: str | None = None
    calculation_scope: Literal["compound", "well"] | None = None
    best_direction: Literal["high", "low", "magnitude"] | None = None
    display_order: int | None = None
    pick_list_values: list[dict | str] | None = None
    dose_response_config: dict | None = None
    # Null clears it.
    melt_config: MeltConfigModel | None = None


class AddTemperatureWindowRequest(TransitionRequest):
    pass


class TransitionRangeRequest(BaseModel):
    low: float
    high: float


class TransitionRangeChangedResponse(BaseModel):
    protocol: ProtocolResponse
    # Runs of the protocol (with traces, not approved or locked) recalculated after the change.
    runs_recalculated: int
    # Runs that could not be recalculated and keep their old values (each needs Recompute).
    runs_not_recalculated: int = 0


class TransitionRangePreviewResponse(BaseModel):
    allowed: bool
    # Why the change is refused (approved or locked runs use the transition); null when allowed.
    refusal: str | None
    # Other runs a change would recalculate, and how many of them would lose their ΔTm.
    runs_recalculated: int
    runs_losing_delta_tm: int


# ---------------------------------------------------------------------------
# Protocol routes
# ---------------------------------------------------------------------------


@router.post("/protocols", response_model=ProtocolResponse, status_code=201, tags=["protocols"])
async def create_protocol(
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    body: CreateProtocolRequest,
    uc: CreateProtocolDep,
) -> ProtocolResponse:
    cmd = CreateProtocolCommand(
        workspace_id=auth.workspace_id,
        description=body.description,
        protocol_type=body.protocol_type,
        target_ids=body.target_ids,
        category=body.category,
        dose_unit=body.dose_unit,
        pos_control_signal=body.pos_control_signal,
        readout_definitions=body.readout_definitions,
        condition_definitions=[cd.model_dump() for cd in body.condition_definitions or []],
        ontology_annotations={
            slot: [t.model_dump() for t in terms]
            for slot, terms in (body.ontology_annotations or {}).items()
        },
        discriminator=body.discriminator,
        form_id=body.form_id,
        sibling_discriminators=[
            SiblingDiscriminator(
                protocol_id=s.protocol_id, discriminator=s.discriminator, reason=s.reason
            )
            for s in body.sibling_discriminators
        ],
        nicknames=body.nicknames,
        references=[r.model_dump(mode="json") for r in body.references],
        transitions=[t.to_spec() for t in body.transitions],
    )
    result = await uc(cmd, auth=auth)
    return await _protocol_response(targets_uc, auth, result)


class ProtocolSummaryResponse(BaseModel):
    """Lightweight row for the protocol picker — name + status + run stats."""

    id: uuid.UUID
    name: str
    code: str | None = None
    aliases: list[str] = []
    status: str
    protocol_type: str
    description: str | None = None
    targets: list[TargetRefResponse] = []
    run_count: int = 0
    last_run_date: date | None = None


@router.get(
    "/protocols/summary",
    response_model=list[ProtocolSummaryResponse],
    tags=["protocols"],
)
async def list_protocol_summaries(
    auth: AuthDep,
    uc: ListProtocolSummariesDep,
    project_ids: list[uuid.UUID] | None = Query(default=None),
) -> list[ProtocolSummaryResponse]:
    """List protocols enriched with run_count + last_run_date for the picker.

    When ``project_ids`` is provided, the summaries are restricted to protocols
    linked to any of those projects (union). Empty/omitted ⇒ workspace-wide.
    """
    result = await uc(
        ListProtocolSummariesQuery(
            workspace_id=auth.workspace_id,
            project_ids=tuple(project_ids) if project_ids else None,
        ),
        auth=auth,
    )
    summaries = result_to_response(result)
    return [
        ProtocolSummaryResponse(
            id=s.id,
            name=s.name,
            code=s.code,
            aliases=s.aliases,
            status=s.status,
            protocol_type=s.protocol_type,
            description=s.description,
            targets=[TargetRefResponse.from_ref(t) for t in s.targets],
            run_count=s.run_count,
            last_run_date=s.last_run_date,
        )
        for s in summaries
    ]


@router.post(
    "/protocols/similar",
    response_model=list[SimilarProtocolResponse],
    tags=["protocols"],
)
async def find_similar_protocols(
    body: FindSimilarProtocolsRequest,
    auth: AuthDep,
    uc: FindSimilarProtocolsDep,
) -> list[SimilarProtocolResponse]:
    """Suggest structurally-similar existing protocols for a draft. Never blocks."""
    results = result_to_response(
        await uc(
            FindSimilarProtocolsQuery(
                workspace_id=auth.workspace_id,
                name=body.name,
                protocol_type=body.protocol_type,
                target_ids=body.target_ids,
                readout_names=body.readout_names,
                facet_ids=body.facet_ids,
                limit=body.limit,
            ),
            auth=auth,
        )
    )
    return [
        SimilarProtocolResponse(
            id=r.match.protocol_id,
            name=r.match.name,
            protocol_type=r.match.protocol_type,
            status=r.match.status,
            score=r.match.score,
            is_run_candidate=r.match.is_run_candidate,
            shared_readout_kinds=r.match.shared_readout_kinds,
            targets=[TargetRefResponse.from_ref(t) for t in r.targets],
        )
        for r in results
    ]


@router.get(
    "/protocols/vocabulary",
    response_model=list[str],
    tags=["protocols"],
)
async def list_protocol_vocabulary(
    auth: AuthDep,
    uc: ListProtocolVocabularyDep,
    field: str,
    q: str | None = None,
    limit: int = 10,
) -> list[str]:
    """Distinct existing readout names / categories for autocomplete-at-entry."""
    return result_to_response(
        await uc(
            ListProtocolVocabularyQuery(
                workspace_id=auth.workspace_id, field=field, q=q, limit=limit
            ),
            auth=auth,
        )
    )


@router.get("/protocols", response_model=PaginatedResponse[ProtocolResponse], tags=["protocols"])
async def list_protocols(
    auth: AuthDep,
    uc: ListProtocolsDep,
    uc_by_project: ListProtocolsByProjectDep,
    project_id: uuid.UUID | None = Query(default=None),
    cursor: str | None = None,
    limit: int | None = None,
    tags: list[uuid.UUID] | None = Query(default=None),
    tag_logic: Literal["any", "all"] = Query(default="any"),
) -> PaginatedResponse[ProtocolResponse]:
    parsed_cursor = parse_cursor(cursor)
    clamped_limit = clamp_limit(limit)
    if project_id is not None:
        result = await uc_by_project(
            ListProtocolsByProjectQuery(
                workspace_id=auth.workspace_id,
                project_id=project_id,
                cursor_id=parsed_cursor,
                limit=clamped_limit,
                tags=tags,
                tag_logic=tag_logic,
            ),
            auth=auth,
        )
        page = result_to_response(result)
    else:
        result = await uc(
            ListProtocolsQuery(
                workspace_id=auth.workspace_id,
                cursor_id=parsed_cursor,
                limit=clamped_limit,
                tags=tags,
                tag_logic=tag_logic,
            ),
            auth=auth,
        )
        page = result_to_response(result)

    # Targets ride along from the use case — same transaction as the rows.
    return PaginatedResponse(
        items=[
            ProtocolResponse.from_domain(
                item.protocol,
                targets=[TargetRefResponse.from_ref(t) for t in item.targets],
                has_measured_curves=item.has_measured_curves,
            )
            for item in page.items
        ],
        next_cursor=page.next_cursor,
    )


class NamePreviewRequest(BaseModel):
    category: str | None = None
    target_ids: list[uuid.UUID] = []
    ontology_annotations: dict[str, list[OntologyTermRequest]] = {}
    discriminator: str | None = None
    # The protocol being corrected, so it does not clash with itself.
    protocol_id: uuid.UUID | None = None
    # Discriminators proposed for the bare siblings, to preview their new names.
    sibling_discriminators: list[SiblingDiscriminatorRequest] = []
    # The form the dialog started from; its assay format may follow the targets, as at create.
    form_id: uuid.UUID | None = None
    model_config = {"extra": "forbid"}


class NameSiblingResponse(BaseModel):
    protocol_id: uuid.UUID
    code: str | None
    name: str
    discriminator: str | None
    status: str | None
    is_locked: bool

    @classmethod
    def from_domain(cls, s: NameSibling) -> NameSiblingResponse:
        return cls(
            protocol_id=s.protocol_id,
            code=s.code,
            name=s.name,
            discriminator=s.discriminator,
            status=s.status,
            is_locked=s.is_locked,
        )


class SiblingRenameResponse(BaseModel):
    protocol_id: uuid.UUID
    code: str | None
    name: str | None
    error: str | None


class NamePreviewResponse(BaseModel):
    name: str
    base: str
    missing: list[str]
    missing_labels: list[str]
    clash: NameSiblingResponse | None
    siblings: list[NameSiblingResponse]
    needs_discriminator: bool
    discriminator_error: str | None
    discriminator_in_pattern: bool
    sibling_renames: list[SiblingRenameResponse]

    @classmethod
    def from_domain(cls, p: NamePreview) -> NamePreviewResponse:
        return cls(
            name=p.name,
            base=p.base,
            missing=p.missing,
            missing_labels=p.missing_labels,
            clash=NameSiblingResponse.from_domain(p.clash) if p.clash else None,
            siblings=[NameSiblingResponse.from_domain(s) for s in p.siblings],
            needs_discriminator=p.needs_discriminator,
            discriminator_error=p.discriminator_error,
            discriminator_in_pattern=p.discriminator_in_pattern,
            sibling_renames=[SiblingRenameResponse(**asdict(r)) for r in p.sibling_renames],
        )


@router.post("/protocols/name-preview", response_model=NamePreviewResponse, tags=["protocols"])
async def preview_protocol_name(
    body: NamePreviewRequest, auth: AuthDep, uc: PreviewProtocolNameDep
) -> NamePreviewResponse:
    """The name these facts would generate, what is missing, and any collision."""
    query = PreviewProtocolNameQuery(
        workspace_id=auth.workspace_id,
        category=body.category,
        target_ids=body.target_ids,
        ontology_annotations={
            slot: [t.model_dump() for t in terms]
            for slot, terms in body.ontology_annotations.items()
        },
        discriminator=body.discriminator,
        protocol_id=body.protocol_id,
        sibling_discriminators={
            s.protocol_id: s.discriminator for s in body.sibling_discriminators
        },
        form_id=body.form_id,
    )
    return NamePreviewResponse.from_domain(result_to_response(await uc(query, auth=auth)))


@router.get("/protocols/discriminators", response_model=list[str], tags=["protocols"])
async def list_protocol_discriminators(
    auth: AuthDep,
    uc: ListDiscriminatorsDep,
    base: str | None = Query(None),
    q: str | None = Query(None),
) -> list[str]:
    """Discriminators already in use (for the picker); ``base`` narrows to one base name."""
    query = ListDiscriminatorsQuery(workspace_id=auth.workspace_id, base=base, q=q)
    return result_to_response(await uc(query, auth=auth))


@router.get("/protocols/{protocol_id}", response_model=ProtocolResponse, tags=["protocols"])
async def get_protocol(
    protocol_id: uuid.UUID,
    auth: AuthDep,
    uc: GetProtocolDep,
) -> ProtocolResponse:
    result = await uc(
        GetProtocolQuery(workspace_id=auth.workspace_id, protocol_id=protocol_id),
        auth=auth,
    )
    item = result_to_response(result)
    return ProtocolResponse.from_domain(
        item.protocol,
        targets=[TargetRefResponse.from_ref(t) for t in item.targets],
        can_delete=item.can_delete,
        has_measured_curves=item.has_measured_curves,
    )


@router.post(
    "/protocols/{protocol_id}/publish", response_model=ProtocolResponse, tags=["protocols"]
)
async def publish_protocol(
    protocol_id: uuid.UUID,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: PublishProtocolDep,
) -> ProtocolResponse:
    result = await uc(
        PublishProtocolCommand(workspace_id=auth.workspace_id, protocol_id=protocol_id), auth=auth
    )
    return await _protocol_response(targets_uc, auth, result)


@router.post(
    "/protocols/{protocol_id}/retire", response_model=ProtocolResponse, tags=["protocols"]
)
async def retire_protocol(
    protocol_id: uuid.UUID,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    body: RetireRequest,
    uc: RetireProtocolDep,
) -> ProtocolResponse:
    result = await uc(
        RetireProtocolCommand(
            workspace_id=auth.workspace_id, protocol_id=protocol_id, reason=body.reason
        ),
        auth=auth,
    )
    return await _protocol_response(targets_uc, auth, result)


class LockProtocolRequest(BaseModel):
    reason: str


@router.post(
    "/protocols/{protocol_id}/lock",
    response_model=ProtocolResponse,
    tags=["protocols"],
)
async def lock_protocol(
    protocol_id: uuid.UUID,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    body: LockProtocolRequest,
    uc: LockProtocolDep,
) -> ProtocolResponse:
    """Freeze the protocol's metadata. While locked, every mutation
    method raises until ``unlock`` is called. Workflow gate, orthogonal
    to status — see ``Protocol.lock`` for invariants."""
    result = await uc(
        LockProtocolCommand(
            workspace_id=auth.workspace_id,
            protocol_id=protocol_id,
            reason=body.reason,
        ),
        auth=auth,
    )
    return await _protocol_response(targets_uc, auth, result)


@router.post(
    "/protocols/{protocol_id}/unlock",
    response_model=ProtocolResponse,
    tags=["protocols"],
)
async def unlock_protocol(
    protocol_id: uuid.UUID,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    body: LockProtocolRequest,
    uc: UnlockProtocolDep,
) -> ProtocolResponse:
    """Release the lock. Reason is required for the audit log."""
    result = await uc(
        UnlockProtocolCommand(
            workspace_id=auth.workspace_id,
            protocol_id=protocol_id,
            reason=body.reason,
        ),
        auth=auth,
    )
    return await _protocol_response(targets_uc, auth, result)


@router.post(
    "/protocols/{protocol_id}/version",
    response_model=ProtocolResponse,
    status_code=201,
    tags=["protocols"],
)
async def version_protocol(
    protocol_id: uuid.UUID,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: VersionProtocolDep,
) -> ProtocolResponse:
    result = await uc(
        VersionProtocolCommand(workspace_id=auth.workspace_id, protocol_id=protocol_id), auth=auth
    )
    return await _protocol_response(targets_uc, auth, result)


class UpdateProtocolRequest(BaseModel):
    description: str | None = None
    category: str | None = None
    discriminator: str | None = None
    recommended_hit_criteria: list[dict] | None = None
    # Allowed on ACTIVE protocols (unlike the other fields above which are
    # DRAFT-only). The use case applies it via Protocol.set_pos_control_signal.
    pos_control_signal: str | None = None

    # The single target_id field was replaced by the /targets sub-resource
    # (migration 051); forbid extras so an old client PATCHing target_id gets
    # a 422 instead of a silent 200 no-op.
    model_config = {"extra": "forbid"}


class ChangeProtocolOwnerRequest(BaseModel):
    owner_org_id: uuid.UUID


@router.put("/protocols/{protocol_id}/owner", response_model=ProtocolResponse, tags=["protocols"])
async def change_protocol_owner(
    protocol_id: uuid.UUID,
    body: ChangeProtocolOwnerRequest,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: ChangeProtocolOwnerDep,
) -> ProtocolResponse:
    """Hand the protocol to another Duar org (an admin or its creator), in any status."""
    cmd = ChangeOwnerCommand(
        workspace_id=auth.workspace_id, entity_id=protocol_id, owner_org_id=body.owner_org_id
    )
    return await _protocol_response(targets_uc, auth, await uc(cmd, auth=auth))


@router.patch("/protocols/{protocol_id}", response_model=ProtocolResponse, tags=["protocols"])
async def update_protocol(
    protocol_id: uuid.UUID,
    body: UpdateProtocolRequest,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: UpdateProtocolDep,
) -> ProtocolResponse:
    """Update a DRAFT protocol's metadata."""

    # ``pos_control_signal`` is typed as ``str | None`` on the
    # command — None means "leave unchanged". The other fields are nullable
    # and use UNSET to distinguish omission from "set to null".
    cmd = UpdateProtocolCommand(
        workspace_id=auth.workspace_id,
        protocol_id=protocol_id,
        description=body.description if "description" in body.model_fields_set else UNSET,
        category=body.category if "category" in body.model_fields_set else UNSET,
        discriminator=body.discriminator if "discriminator" in body.model_fields_set else UNSET,
        recommended_hit_criteria=body.recommended_hit_criteria
        if "recommended_hit_criteria" in body.model_fields_set
        else UNSET,
        pos_control_signal=body.pos_control_signal,
    )
    result = await uc(cmd, auth=auth)
    return await _protocol_response(targets_uc, auth, result)


class SetDiscriminatorRequest(BaseModel):
    discriminator: str | None
    reason: str | None = None  # required to correct a published protocol
    model_config = {"extra": "forbid"}


@router.put(
    "/protocols/{protocol_id}/discriminator", response_model=ProtocolResponse, tags=["protocols"]
)
async def set_protocol_discriminator(
    protocol_id: uuid.UUID,
    body: SetDiscriminatorRequest,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: SetProtocolDiscriminatorDep,
) -> ProtocolResponse:
    """Set the free part of the generated name; the name re-derives."""
    cmd = SetProtocolDiscriminatorCommand(
        workspace_id=auth.workspace_id,
        protocol_id=protocol_id,
        discriminator=body.discriminator,
        reason=body.reason,
    )
    result = await uc(cmd, auth=auth)
    return await _protocol_response(targets_uc, auth, result)


class CorrectProtocolRequest(BaseModel):
    reason: str
    category: str | None = None
    discriminator: str | None = None
    # slot -> full replacement; an empty list clears the slot
    ontology_annotations: dict[str, list[OntologyTermRequest]] | None = None
    # the full set of direct targets
    target_ids: list[uuid.UUID] | None = None
    # condition definition id -> its fixed value (null clears it)
    condition_fixed_values: dict[uuid.UUID, str | None] | None = None
    # the method (description); null clears it
    description: str | None = None
    model_config = {"extra": "forbid"}


@router.post(
    "/protocols/{protocol_id}/correct", response_model=ProtocolResponse, tags=["protocols"]
)
async def correct_protocol(
    protocol_id: uuid.UUID,
    body: CorrectProtocolRequest,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: CorrectProtocolDep,
) -> ProtocolResponse:
    """Fix a published protocol's recorded facts (same code); the name re-derives once."""
    sent = body.model_fields_set
    cmd = CorrectProtocolCommand(
        workspace_id=auth.workspace_id,
        protocol_id=protocol_id,
        reason=body.reason,
        category=body.category if "category" in sent else UNSET,
        discriminator=body.discriminator if "discriminator" in sent else UNSET,
        ontology_annotations={
            slot: [t.model_dump() for t in terms]
            for slot, terms in (body.ontology_annotations or {}).items()
        }
        if "ontology_annotations" in sent
        else UNSET,
        target_ids=(body.target_ids or []) if "target_ids" in sent else UNSET,
        condition_fixed_values=(body.condition_fixed_values or {})
        if "condition_fixed_values" in sent
        else UNSET,
        description=body.description if "description" in sent else UNSET,
    )
    result = await uc(cmd, auth=auth)
    return await _protocol_response(targets_uc, auth, result)


class AddNicknameRequest(BaseModel):
    label: str
    model_config = {"extra": "forbid"}


@router.post(
    "/protocols/{protocol_id}/nicknames", response_model=ProtocolResponse, tags=["protocols"]
)
async def add_protocol_nickname(
    protocol_id: uuid.UUID,
    body: AddNicknameRequest,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: AddProtocolNicknameDep,
) -> ProtocolResponse:
    """Add a name people use for this protocol. Searchable; never its name."""
    cmd = ProtocolNicknameCommand(
        workspace_id=auth.workspace_id, protocol_id=protocol_id, label=body.label
    )
    return await _protocol_response(targets_uc, auth, await uc(cmd, auth=auth))


@router.delete(
    "/protocols/{protocol_id}/nicknames", response_model=ProtocolResponse, tags=["protocols"]
)
async def remove_protocol_nickname(
    protocol_id: uuid.UUID,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: RemoveProtocolNicknameDep,
    label: str = Query(..., min_length=1),
) -> ProtocolResponse:
    cmd = ProtocolNicknameCommand(
        workspace_id=auth.workspace_id, protocol_id=protocol_id, label=label
    )
    return await _protocol_response(targets_uc, auth, await uc(cmd, auth=auth))


@router.post(
    "/protocols/{protocol_id}/references", response_model=ProtocolResponse, tags=["protocols"]
)
async def add_protocol_reference(
    protocol_id: uuid.UUID,
    body: ProtocolReferenceRequest,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: AddProtocolReferenceDep,
) -> ProtocolResponse:
    """Add where the protocol comes from. Draft and active; locked and retired refuse (409)."""
    cmd = AddProtocolReferenceCommand(
        workspace_id=auth.workspace_id,
        protocol_id=protocol_id,
        kind=body.kind.value,
        value=body.value,
    )
    return await _protocol_response(targets_uc, auth, await uc(cmd, auth=auth))


@router.delete(
    "/protocols/{protocol_id}/references/{key:path}",
    response_model=ProtocolResponse,
    tags=["protocols"],
)
async def remove_protocol_reference(
    protocol_id: uuid.UUID,
    key: str,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: RemoveProtocolReferenceDep,
) -> ProtocolResponse:
    """Remove by key ``<kind>:<value>`` (URL-encoded), stable where an index would shift. The
    path converter keeps a DOI's slash."""
    cmd = RemoveProtocolReferenceCommand(
        workspace_id=auth.workspace_id, protocol_id=protocol_id, key=key
    )
    return await _protocol_response(targets_uc, auth, await uc(cmd, auth=auth))


@router.delete("/protocols/{protocol_id}", status_code=204, tags=["protocols"])
async def delete_protocol(
    protocol_id: uuid.UUID,
    auth: AuthDep,
    uc: DeleteProtocolDep,
) -> None:
    """Delete a DRAFT protocol: its creator or an admin, and only while nothing
    still uses it (409 names what does)."""
    result_to_response(
        await uc(
            DeleteProtocolCommand(workspace_id=auth.workspace_id, protocol_id=protocol_id),
            auth=auth,
        )
    )


# ---------------------------------------------------------------------------
# Readout definition routes
# ---------------------------------------------------------------------------


@router.post(
    "/protocols/{protocol_id}/readout-definitions",
    response_model=ProtocolResponse,
    status_code=201,
    tags=["protocols"],
)
async def add_readout_definition(
    protocol_id: uuid.UUID,
    body: AddReadoutDefinitionRequest,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: AddReadoutDefinitionDep,
) -> ProtocolResponse:
    """Add a readout definition to a DRAFT protocol."""
    cmd = AddReadoutDefinitionCommand(
        workspace_id=auth.workspace_id,
        protocol_id=protocol_id,
        name=body.name,
        description=body.description,
        data_type=body.data_type,
        unit=body.unit,
        aggregation=body.aggregation,
        precision=body.precision,
        normalizations=body.normalizations,
        is_calculated=body.is_calculated,
        calculation_formula=body.calculation_formula,
        calculation_scope=body.calculation_scope,
        best_direction=body.best_direction,
        display_order=body.display_order,
        pick_list_values=body.pick_list_values,
        dose_response_config=body.dose_response_config,
    )
    result = await uc(cmd, auth=auth)
    return await _protocol_response(targets_uc, auth, result)


@router.put(
    "/protocols/{protocol_id}/readout-definitions/{definition_id}",
    response_model=ProtocolResponse,
    tags=["protocols"],
)
async def update_readout_definition(
    protocol_id: uuid.UUID,
    definition_id: uuid.UUID,
    body: UpdateReadoutDefinitionRequest,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: UpdateReadoutDefinitionDep,
) -> ProtocolResponse:
    """Edit a readout definition. Partial-update semantics. Once published, cosmetic
    fields always; structural ones only while nothing uses the readout (409 names
    what does)."""
    sent = body.model_fields_set
    cmd_kwargs: dict = {}
    # Mandatory IDs
    cmd_kwargs["workspace_id"] = auth.workspace_id
    cmd_kwargs["protocol_id"] = protocol_id
    cmd_kwargs["definition_id"] = definition_id
    # Only forward keys explicitly present in the request body. Otherwise
    # the use case keeps its sentinel default ("leave unchanged").
    for key in (
        "name",
        "data_type",
        "aggregation",
        "is_calculated",
        "calculation_scope",
        "best_direction",
        "display_order",
    ):
        if key in sent:
            cmd_kwargs[key] = getattr(body, key)
    for key in (
        "unit",
        "precision",
        "calculation_formula",
        "description",
        "normalizations",
        "pick_list_values",
        "dose_response_config",
    ):
        if key in sent:
            cmd_kwargs[key] = getattr(body, key)
    if "melt_config" in sent:
        mc = body.melt_config
        cmd_kwargs["melt_config"] = mc.model_dump(mode="json") if mc is not None else None

    cmd = UpdateReadoutDefinitionCommand(**cmd_kwargs)
    result = await uc(cmd, auth=auth)
    return await _protocol_response(targets_uc, auth, result)


@router.post(
    "/protocols/{protocol_id}/temperature-windows",
    response_model=ProtocolResponse,
    status_code=201,
    tags=["protocols"],
)
async def add_temperature_window(
    protocol_id: uuid.UUID,
    body: AddTemperatureWindowRequest,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: AddTemperatureWindowDep,
) -> ProtocolResponse:
    """Add a temperature window's readouts (Tm, ΔTm, series values) in one change."""
    cmd = AddTemperatureWindowCommand(
        workspace_id=auth.workspace_id,
        protocol_id=protocol_id,
        window=body.window,
        channel_key=body.channel_key,
        low=body.low,
        high=body.high,
        measures=tuple(body.measures),
        lowest_shift_threshold=body.lowest_shift_threshold,
        delta_tm_at_concentration=body.delta_tm_at_concentration,
    )
    result = await uc(cmd, auth=auth)
    return await _protocol_response(targets_uc, auth, result)


@router.patch(
    "/protocols/{protocol_id}/temperature-windows/{window}",
    response_model=TransitionRangeChangedResponse,
    tags=["protocols"],
)
async def change_transition_range(
    protocol_id: uuid.UUID,
    window: str,
    body: TransitionRangeRequest,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: ChangeTransitionRangeDep,
) -> TransitionRangeChangedResponse:
    """Move a transition's range; the protocol's open runs with traces are recalculated."""
    cmd = ChangeTransitionRangeCommand(
        workspace_id=auth.workspace_id,
        protocol_id=protocol_id,
        window=window,
        low=body.low,
        high=body.high,
    )
    changed = result_to_response(await uc(cmd, auth=auth))
    return TransitionRangeChangedResponse(
        protocol=await _protocol_response(targets_uc, auth, Success(changed.protocol)),
        runs_recalculated=changed.runs_recalculated,
        runs_not_recalculated=changed.runs_not_recalculated,
    )


@router.get(
    "/protocols/{protocol_id}/temperature-windows/{window}/range-change",
    response_model=TransitionRangePreviewResponse,
    tags=["protocols"],
)
async def preview_transition_range(
    protocol_id: uuid.UUID,
    window: str,
    low: float,
    high: float,
    auth: AuthDep,
    uc: PreviewTransitionRangeDep,
    run_id: uuid.UUID | None = None,
) -> TransitionRangePreviewResponse:
    """What moving a transition's range would do, without doing it."""
    preview = result_to_response(
        await uc(
            PreviewTransitionRangeQuery(
                workspace_id=auth.workspace_id,
                protocol_id=protocol_id,
                window=window,
                low=low,
                high=high,
                run_id=run_id,
            ),
            auth=auth,
        )
    )
    return TransitionRangePreviewResponse(
        allowed=preview.allowed,
        refusal=preview.refusal,
        runs_recalculated=preview.runs_recalculated,
        runs_losing_delta_tm=preview.runs_losing_delta_tm,
    )


@router.delete(
    "/protocols/{protocol_id}/readout-definitions/{definition_id}",
    response_model=ProtocolResponse,
    tags=["protocols"],
)
async def remove_readout_definition(
    protocol_id: uuid.UUID,
    definition_id: uuid.UUID,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: RemoveReadoutDefinitionDep,
) -> ProtocolResponse:
    """Remove a readout definition: any on a DRAFT, an unused one once published
    (409 names what uses it)."""
    cmd = RemoveReadoutDefinitionCommand(
        workspace_id=auth.workspace_id,
        protocol_id=protocol_id,
        definition_id=definition_id,
    )
    result = await uc(cmd, auth=auth)
    return await _protocol_response(targets_uc, auth, result)


class ReadoutUsageResponse(BaseModel):
    readout_definition_id: uuid.UUID
    in_use: bool
    #: Why, as short phrases ("has values in 3 runs"); empty when unused.
    reasons: list[str]


@router.get(
    "/protocols/{protocol_id}/readout-usage",
    response_model=list[ReadoutUsageResponse],
    tags=["protocols"],
)
async def get_readout_usage(
    protocol_id: uuid.UUID,
    auth: AuthDep,
    uc: GetReadoutUsageDep,
) -> list[ReadoutUsageResponse]:
    """What uses each readout of a protocol. On a published, unlocked protocol a
    readout nothing uses can still be renamed, restructured or removed."""
    usage = result_to_response(
        await uc(
            GetReadoutUsageQuery(workspace_id=auth.workspace_id, protocol_id=protocol_id),
            auth=auth,
        )
    )
    return [
        ReadoutUsageResponse(readout_definition_id=rd_id, in_use=u.in_use, reasons=list(u.reasons))
        for rd_id, u in usage.items()
    ]


# ---------------------------------------------------------------------------
# Condition definition routes
# ---------------------------------------------------------------------------


@router.post(
    "/protocols/{protocol_id}/condition-definitions",
    response_model=ProtocolResponse,
    status_code=201,
    tags=["protocols"],
)
async def add_condition_definition(
    protocol_id: uuid.UUID,
    body: AddConditionDefinitionRequest,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: AddConditionDefinitionDep,
) -> ProtocolResponse:
    """Add a condition definition to a DRAFT protocol."""
    cmd = AddConditionDefinitionCommand(
        workspace_id=auth.workspace_id,
        protocol_id=protocol_id,
        name=body.name,
        data_type=body.data_type,
        unit=body.unit,
        pick_list_values=body.pick_list_values,
        fixed_value=body.fixed_value,
    )
    result = await uc(cmd, auth=auth)
    return await _protocol_response(targets_uc, auth, result)


class UpdateConditionDefinitionRequest(BaseModel):
    """Partial-update payload."""

    name: str | None = None
    data_type: str | None = None
    unit: str | None = None
    pick_list_values: list[str] | None = None
    fixed_value: str | None = None


@router.put(
    "/protocols/{protocol_id}/condition-definitions/{definition_id}",
    response_model=ProtocolResponse,
    tags=["protocols"],
)
async def update_condition_definition(
    protocol_id: uuid.UUID,
    definition_id: uuid.UUID,
    body: UpdateConditionDefinitionRequest,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: UpdateConditionDefinitionDep,
) -> ProtocolResponse:
    """Edit a condition definition on a DRAFT protocol. Partial-update semantics."""
    sent = body.model_fields_set
    cmd_kwargs: dict = {
        "workspace_id": auth.workspace_id,
        "protocol_id": protocol_id,
        "definition_id": definition_id,
    }
    for key in ("name", "data_type", "unit", "pick_list_values", "fixed_value"):
        if key in sent:
            cmd_kwargs[key] = getattr(body, key)

    cmd = UpdateConditionDefinitionCommand(**cmd_kwargs)
    result = await uc(cmd, auth=auth)
    return await _protocol_response(targets_uc, auth, result)


@router.delete(
    "/protocols/{protocol_id}/condition-definitions/{definition_id}",
    response_model=ProtocolResponse,
    tags=["protocols"],
)
async def remove_condition_definition(
    protocol_id: uuid.UUID,
    definition_id: uuid.UUID,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: RemoveConditionDefinitionDep,
) -> ProtocolResponse:
    """Remove a condition definition from a DRAFT protocol."""
    cmd = RemoveConditionDefinitionCommand(
        workspace_id=auth.workspace_id,
        protocol_id=protocol_id,
        definition_id=definition_id,
    )
    result = await uc(cmd, auth=auth)
    return await _protocol_response(targets_uc, auth, result)


# ---------------------------------------------------------------------------
# Control layout routes
# ---------------------------------------------------------------------------


class SetControlLayoutRequest(BaseModel):
    plate_format: str
    template_id: uuid.UUID


@router.put(
    "/protocols/{protocol_id}/control-layouts",
    response_model=ProtocolResponse,
    tags=["protocols"],
)
async def set_control_layout(
    protocol_id: uuid.UUID,
    body: SetControlLayoutRequest,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: SetControlLayoutDep,
) -> ProtocolResponse:
    """Set a default control layout (plate template) for a plate format on a DRAFT protocol."""
    cmd = SetControlLayoutCommand(
        workspace_id=auth.workspace_id,
        protocol_id=protocol_id,
        plate_format=body.plate_format,
        template_id=body.template_id,
    )
    result = await uc(cmd, auth=auth)
    return await _protocol_response(targets_uc, auth, result)


@router.delete(
    "/protocols/{protocol_id}/control-layouts/{plate_format}",
    response_model=ProtocolResponse,
    tags=["protocols"],
)
async def remove_control_layout(
    protocol_id: uuid.UUID,
    plate_format: str,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: RemoveControlLayoutDep,
) -> ProtocolResponse:
    """Remove the default control layout for a plate format from a DRAFT protocol."""
    cmd = RemoveControlLayoutCommand(
        workspace_id=auth.workspace_id,
        protocol_id=protocol_id,
        plate_format=plate_format,
    )
    result = await uc(cmd, auth=auth)
    return await _protocol_response(targets_uc, auth, result)


# ---------------------------------------------------------------------------
# Ontology annotation routes
# ---------------------------------------------------------------------------


class SetOntologyAnnotationRequest(BaseModel):
    slot: str
    terms: list[OntologyTermRequest]
    reason: str | None = None  # required to correct a published protocol


@router.put(
    "/protocols/{protocol_id}/ontology-annotations",
    response_model=ProtocolResponse,
    tags=["protocols"],
)
async def set_ontology_annotation(
    protocol_id: uuid.UUID,
    body: SetOntologyAnnotationRequest,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: SetOntologyAnnotationDep,
) -> ProtocolResponse:
    """Set ontology terms for a slot on a DRAFT protocol."""
    cmd = SetOntologyAnnotationCommand(
        workspace_id=auth.workspace_id,
        protocol_id=protocol_id,
        slot=body.slot,
        terms=[t.model_dump() for t in body.terms],
        reason=body.reason,
    )
    result = await uc(cmd, auth=auth)
    return await _protocol_response(targets_uc, auth, result)


@router.delete(
    "/protocols/{protocol_id}/ontology-annotations/{slot}",
    response_model=ProtocolResponse,
    tags=["protocols"],
)
async def remove_ontology_annotation(
    protocol_id: uuid.UUID,
    slot: str,
    auth: AuthDep,
    targets_uc: ResolveProtocolTargetsDep,
    uc: RemoveOntologyAnnotationDep,
    reason: str | None = Query(None),
) -> ProtocolResponse:
    """Remove all ontology terms for a slot (a published protocol needs a reason)."""
    cmd = RemoveOntologyAnnotationCommand(
        workspace_id=auth.workspace_id,
        protocol_id=protocol_id,
        slot=slot,
        reason=reason,
    )
    result = await uc(cmd, auth=auth)
    return await _protocol_response(targets_uc, auth, result)


# ---------------------------------------------------------------------------
# Protocol-Project association routes
# ---------------------------------------------------------------------------


@router.post(
    "/protocols/{protocol_id}/projects/{project_id}",
    status_code=204,
    tags=["protocols"],
)
async def add_protocol_to_project(
    protocol_id: uuid.UUID,
    project_id: uuid.UUID,
    auth: AuthDep,
    uc: AddProtocolToProjectDep,
) -> Response:
    """Link a protocol to a project (idempotent)."""
    result = await uc(
        AddProtocolToProjectCommand(
            workspace_id=auth.workspace_id,
            protocol_id=protocol_id,
            project_id=project_id,
        ),
        auth=auth,
    )
    result_to_response(result)
    return Response(status_code=204)


@router.delete(
    "/protocols/{protocol_id}/projects/{project_id}",
    status_code=204,
    tags=["protocols"],
)
async def remove_protocol_from_project(
    protocol_id: uuid.UUID,
    project_id: uuid.UUID,
    auth: AuthDep,
    uc: RemoveProtocolFromProjectDep,
) -> Response:
    """Unlink a protocol from a project."""
    result = await uc(
        RemoveProtocolFromProjectCommand(
            workspace_id=auth.workspace_id,
            protocol_id=protocol_id,
            project_id=project_id,
        ),
        auth=auth,
    )
    result_to_response(result)
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Protocol-Target association routes
# ---------------------------------------------------------------------------


@router.get(
    "/protocols/{protocol_id}/targets",
    response_model=list[ProtocolTargetRefResponse],
    tags=["protocols"],
)
async def list_protocol_targets(
    protocol_id: uuid.UUID,
    auth: AuthDep,
    uc: GetProtocolTargetsDep,
) -> list[ProtocolTargetRefResponse]:
    """Effective targets for a protocol with provenance (direct vs from-runs)."""
    result = await uc(
        GetProtocolTargetsQuery(workspace_id=auth.workspace_id, protocol_id=protocol_id),
        auth=auth,
    )
    return [ProtocolTargetRefResponse.from_effective(t) for t in result_to_response(result)]


@router.post(
    "/protocols/{protocol_id}/targets/{target_id}",
    status_code=204,
    tags=["protocols"],
)
async def add_protocol_target(
    protocol_id: uuid.UUID,
    target_id: uuid.UUID,
    auth: AuthDep,
    uc: AddProtocolTargetDep,
    reason: str | None = Query(None),
) -> Response:
    """Attach a direct target to a protocol (idempotent; a published one needs a reason)."""
    result = await uc(
        AddProtocolTargetCommand(
            workspace_id=auth.workspace_id,
            protocol_id=protocol_id,
            target_id=target_id,
            reason=reason,
        ),
        auth=auth,
    )
    result_to_response(result)
    return Response(status_code=204)


@router.delete(
    "/protocols/{protocol_id}/targets/{target_id}",
    status_code=204,
    tags=["protocols"],
)
async def remove_protocol_target(
    protocol_id: uuid.UUID,
    target_id: uuid.UUID,
    auth: AuthDep,
    uc: RemoveProtocolTargetDep,
    reason: str | None = Query(None),
) -> Response:
    """Remove a direct target from a protocol (a published one needs a reason)."""
    result = await uc(
        RemoveProtocolTargetCommand(
            workspace_id=auth.workspace_id,
            protocol_id=protocol_id,
            target_id=target_id,
            reason=reason,
        ),
        auth=auth,
    )
    result_to_response(result)
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Protocol collection-coverage routes
# ---------------------------------------------------------------------------


@router.get(
    "/protocols/{protocol_id}/collection-coverage",
    response_model=list[EffectiveCollectionCoverageResponse],
    tags=["protocols"],
)
async def list_protocol_collection_coverage(
    protocol_id: uuid.UUID,
    auth: AuthDep,
    uc: GetProtocolCollectionCoverageDep,
) -> list[EffectiveCollectionCoverageResponse]:
    """Cumulative coverage per attached collection across the protocol's runs."""
    result = await uc(
        GetProtocolCollectionCoverageQuery(
            workspace_id=auth.workspace_id, protocol_id=protocol_id
        ),
        auth=auth,
    )
    return [
        EffectiveCollectionCoverageResponse.from_effective(e) for e in result_to_response(result)
    ]


@router.get(
    "/protocols/{protocol_id}/collections/{collection_id}/gap",
    response_model=list[uuid.UUID],
    tags=["protocols"],
)
async def protocol_collection_gap(
    protocol_id: uuid.UUID,
    collection_id: uuid.UUID,
    auth: AuthDep,
    uc: GetProtocolCollectionGapDep,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
) -> list[uuid.UUID]:
    """Collection members not yet screened by any attaching run (paginated)."""
    result = await uc(
        GetProtocolCollectionGapQuery(
            workspace_id=auth.workspace_id,
            protocol_id=protocol_id,
            collection_id=collection_id,
            offset=offset,
            limit=limit,
        ),
        auth=auth,
    )
    return result_to_response(result)


# ---------------------------------------------------------------------------
# Condition grouping routes
# ---------------------------------------------------------------------------


@router.get(
    "/protocols/{protocol_id}/condition-groups",
    response_model=ConditionGroupsResponse,
    tags=["protocols"],
)
async def get_condition_groups(
    protocol_id: uuid.UUID,
    auth: AuthDep,
    condition_name: Annotated[str, Query(...)],
    svc: ConditionGroupingServiceDep,
) -> ConditionGroupsResponse:
    """Aggregate readout data grouped by a condition value."""
    result = await svc.group_by_condition(auth.workspace_id, protocol_id, condition_name)
    groups = result_to_response(result)
    return ConditionGroupsResponse(
        condition_name=condition_name,
        groups=[
            ConditionGroupResponse(
                condition_value=g.condition_value,
                run_count=g.run_count,
                aggregated_readouts=[
                    ConditionGroupReadoutResponse(
                        readout_definition_id=ar.readout_definition_id,
                        name=ar.name,
                        value=ar.value,
                        unit=ar.unit,
                        aggregation=ar.aggregation,
                        count=ar.count,
                    )
                    for ar in g.aggregated_readouts
                ],
            )
            for g in groups
        ],
    )
