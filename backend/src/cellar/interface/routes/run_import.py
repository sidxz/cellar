"""Long-format run-file import routes + RunImportTemplate CRUD."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any

import structlog
from fastapi import APIRouter, File, Form, UploadFile
from pydantic import BaseModel, Field
from pydantic import ValidationError as PydanticValidationError

from cellar.application.screening.import_instrument_file import (
    ImportInstrumentFileCommand,
    InstrumentImportResult,
    InstrumentLabelling,
    PositionLabelling,
    SeriesMapping,
)
from cellar.application.screening.import_run_file import (
    ImportRunFileCommand,
    ImportRunFileResult,
    PreviewRunFileQuery,
    PreviewRunFileResult,
    RepreviewRunFileQuery,
)
from cellar.application.screening.import_run_file_preview_store import MAX_RUN_FILE_BYTES
from cellar.application.screening.import_summary_file import ImportSummaryFileCommand
from cellar.application.screening.instrument_export import MAX_INSTRUMENT_FILE_BYTES
from cellar.application.screening.list_instrument_file_formats import (
    InstrumentFileFormat,
    ListInstrumentFileFormatsQuery,
)
from cellar.application.screening.long_format_normalizer import (
    ColumnMapping,
    ReadoutColumn,
)
from cellar.application.screening.preview_instrument_file import (
    InstrumentFilePreview,
    PreviewInstrumentFileQuery,
)
from cellar.application.screening.preview_summary_import import PreviewSummaryImportCommand
from cellar.application.screening.run_import_templates import (
    CreateRunImportTemplateCommand,
    DeleteRunImportTemplateCommand,
    ListRunImportTemplatesQuery,
    UpdateRunImportTemplateCommand,
)
from cellar.application.screening.summary_import_models import (
    SummaryColumnMapping,
    SummaryImportPlanPreview,
    SummaryImportResult,
    SummaryPreviewResult,
    UnmatchedCompound,
)
from cellar.domain.shared.enums import WellType
from cellar.domain.shared.errors import ValidationError
from cellar.interface.dependencies import (
    AuthDep,
    CreateRunImportTemplateDep,
    DeleteRunImportTemplateDep,
    ImportInstrumentFileDep,
    ImportRunFileDep,
    ImportSummaryFileDep,
    ListInstrumentFileFormatsDep,
    ListRunImportTemplatesDep,
    PreviewInstrumentFileDep,
    PreviewRunFileDep,
    PreviewSummaryFileDep,
    PreviewSummaryImportDep,
    ReadoutCalculationEngineDep,
    RepreviewRunFileDep,
    UpdateRunImportTemplateDep,
)
from cellar.interface.error_handlers import result_to_response

router = APIRouter(prefix="/api/v1", tags=["run-import"])

LABELING_INVALID = (
    "The position labeling sent with the file is not valid. "
    "Reload the page and import the file again."
)


# ---------------------------------------------------------------------------
# Shared result vocabulary (plate + summary; preview + import)
# ---------------------------------------------------------------------------


class ImportRowErrorModel(BaseModel):
    """One row that could not be planned/written. ``row`` is a file row number
    on the summary path and ``"<plate> <well>"`` on the plate path."""

    row: str
    error: str


class ImportOutcomeModel(BaseModel):
    """Fields every importer returns from BOTH its preview and its import."""

    # Counts are REQUIRED (no defaults) so the generated client types them as
    # always-present numbers; lists default so the wire stays compact.
    total_rows: int
    matched_compound_count: int
    unmatched_compound_refs: list[str] = Field(default_factory=list)
    unmatched_batch_refs: list[str] = Field(default_factory=list)
    # Rows dropped before resolution (no well on the plate path; neither ref on
    # the summary path). Unmatched refs are NOT counted here — see errors/refs.
    rows_skipped: int
    errors: list[ImportRowErrorModel] = Field(default_factory=list)


class ImportForecastModel(ImportOutcomeModel):
    """Preview tier: what an import WOULD write. Nothing is written."""

    values_to_insert: int
    values_to_update: int


class ImportResultModel(ImportOutcomeModel):
    """Import tier: what was written, plus the raw-file attachment outcome."""

    values_inserted: int
    values_updated: int
    attachment_id: uuid.UUID | None = None
    attachment_warning: str | None = None


class UnmatchedCompoundModel(BaseModel):
    ref: str
    row: int
    structure: str | None = None


def _row_errors(errors: list[dict[str, str]]) -> list[ImportRowErrorModel]:
    return [ImportRowErrorModel(row=e.get("row", ""), error=e.get("error", "")) for e in errors]


def _unmatched_compounds(items: list[UnmatchedCompound]) -> list[UnmatchedCompoundModel]:
    return [UnmatchedCompoundModel(ref=u.ref, row=u.row, structure=u.structure) for u in items]


# ---------------------------------------------------------------------------
# Preview
# ---------------------------------------------------------------------------


class HeaderSuggestionModel(BaseModel):
    header: str
    role: str | None
    confidence: str
    reason: str = ""
    # Set when the header's normalized name matches a protocol-defined
    # readout (numeric or text). The wizard pre-binds the readout-def
    # select from this id; no FE-side name matching needed.
    readout_definition_id: uuid.UUID | None = None


class PlatePreviewModel(BaseModel):
    plate_name: str
    plate_format: str
    well_count: int
    # Wells by role, as the import would write them (file role column, else the
    # run's own layout, else the protocol default; a well nothing classifies
    # counts as a blank).
    sample_count: int
    positive_count: int
    negative_count: int
    reference_count: int
    blank_count: int
    # Where the roles come from, e.g. 'this run's layout "NadD 384"'; null = nowhere.
    roles_from: str | None = None


class WellConflictModel(BaseModel):
    plate_name: str
    well_position: str
    reason: str


class ReadoutConflictModel(BaseModel):
    plate_name: str
    well_position: str
    readout_definition_id: uuid.UUID
    readout_name: str = ""


class BatchOptionModel(BaseModel):
    batch_id: uuid.UUID
    batch_number: str
    salt_form: str | None = None
    purity: float | None = None
    created_at: datetime


class AmbiguousCompoundModel(BaseModel):
    compound_ref: str
    molecule_id: uuid.UUID
    molecule_name: str
    batch_options: list[BatchOptionModel] = Field(default_factory=list)
    affected_row_count: int


class PreviewRunFileResponse(ImportForecastModel):
    """Plate-file preview. Shared vocabulary from ``ImportForecastModel`` plus the
    plate-specific extras. ``values_to_update`` stays 0: the plate importer never
    overwrites — a cell that already exists lands in ``readout_conflicts``."""

    preview_id: uuid.UUID
    headers: list[str]
    suggestions: list[HeaderSuggestionModel]
    sample_rows: list[dict[str, str]]
    plates: list[PlatePreviewModel]
    matched_batch_count: int
    expires_in_seconds: int
    validation_errors: list[str] = Field(default_factory=list)
    will_create_plates: int = 0
    will_create_wells: int = 0
    well_conflicts: list[WellConflictModel] = Field(default_factory=list)
    readout_conflicts: list[ReadoutConflictModel] = Field(default_factory=list)
    ambiguous_compounds: list[AmbiguousCompoundModel] = Field(default_factory=list)
    # Number of placeholder batches that would be auto-created if
    # auto_create_unmatched_batches=True is passed to the import step.
    # Always 0 when the preview query doesn't set that flag.
    auto_created_batches: int = 0
    # Non-blocking notes, e.g. role sources (file column, run layout, protocol
    # default) that differ from one another.
    warnings: list[str] = Field(default_factory=list)
    # Plates whose controls read the wrong way round for the protocol's
    # pos_control_signal. The wizard makes the chemist acknowledge them.
    swapped_controls: list[str] = Field(default_factory=list)


@router.post(
    "/runs/{run_id}/preview-file",
    response_model=PreviewRunFileResponse,
    status_code=200,
)
async def preview_run_file(
    run_id: uuid.UUID,
    auth: AuthDep,
    file: Annotated[UploadFile, File()],
    uc: PreviewRunFileDep,
) -> PreviewRunFileResponse:
    """Parse a long-format run file and return a preview + ``preview_id``.

    Accepts ``.xlsx`` or ``.csv`` uploads. The returned ``preview_id`` is
    valid for 30 minutes from its last use (``expires_in_seconds``) and must
    be passed to ``POST /import-file`` to actually persist the data. A 404
    for it means the server no longer holds the file: upload it again.

    The dose unit is sourced from the run's protocol (``protocol.dose_unit``)
    — the wizard does not need to ask. Wells in the file are interpreted in
    that unit.
    """
    # One byte past the limit is enough to refuse the file.
    content = await file.read(MAX_RUN_FILE_BYTES + 1)
    if len(content) > MAX_RUN_FILE_BYTES:
        raise ValidationError(
            f"The file is larger than {MAX_RUN_FILE_BYTES // (1024 * 1024)} MB; "
            "split it into several imports"
        )
    query = PreviewRunFileQuery(
        workspace_id=auth.workspace_id,
        run_id=run_id,
        file_content=content,
        filename=file.filename or "",
        content_type=file.content_type or "",
    )
    result = await uc(query, auth=auth)
    preview: PreviewRunFileResult = result_to_response(result)
    return _to_preview_response(preview)


# ---------------------------------------------------------------------------
# Re-preview (after the chemist refines the column mapping)
# ---------------------------------------------------------------------------


class ReadoutColumnRequest(BaseModel):
    header: str
    readout_definition_id: uuid.UUID


class ColumnMappingRequest(BaseModel):
    well: str
    plate_name: str | None = None
    concentration: str | None = None
    batch_ref: str | None = None
    compound_ref: str | None = None
    # The file's per-well role column ("Control State"); when set it decides
    # every well's role instead of the protocol's control layout.
    well_role: str | None = None
    readout_columns: list[ReadoutColumnRequest] = Field(default_factory=list)

    def to_domain(self) -> ColumnMapping:
        return ColumnMapping(
            well=self.well,
            plate_name=self.plate_name,
            concentration=self.concentration,
            batch_ref=self.batch_ref,
            compound_ref=self.compound_ref,
            well_role=self.well_role,
            readout_columns=tuple(
                ReadoutColumn(header=rc.header, readout_definition_id=rc.readout_definition_id)
                for rc in self.readout_columns
            ),
        )


class RepreviewRunFileRequest(BaseModel):
    preview_id: uuid.UUID
    mapping: ColumnMappingRequest


def _to_preview_response(preview: PreviewRunFileResult) -> PreviewRunFileResponse:
    return PreviewRunFileResponse(
        preview_id=preview.preview_id,
        headers=list(preview.headers),
        suggestions=[
            HeaderSuggestionModel(
                header=s.header,
                role=s.role,
                confidence=s.confidence,
                reason=s.reason,
                readout_definition_id=s.readout_definition_id,
            )
            for s in preview.suggestions
        ],
        sample_rows=list(preview.sample_rows),
        plates=[
            PlatePreviewModel(
                plate_name=p.plate_name,
                plate_format=p.plate_format,
                well_count=p.well_count,
                sample_count=p.sample_count,
                positive_count=p.positive_count,
                negative_count=p.negative_count,
                reference_count=p.reference_count,
                blank_count=p.blank_count,
                roles_from=p.roles_from,
            )
            for p in preview.plates
        ],
        matched_batch_count=preview.matched_batch_count,
        unmatched_batch_refs=list(preview.unmatched_batch_refs),
        total_rows=preview.total_rows,
        expires_in_seconds=preview.expires_in_seconds,
        validation_errors=list(preview.validation_errors),
        will_create_plates=preview.will_create_plates,
        will_create_wells=preview.will_create_wells,
        values_to_insert=preview.values_to_insert,
        values_to_update=0,  # plate import never overwrites; see readout_conflicts
        well_conflicts=[
            WellConflictModel(
                plate_name=c.plate_name,
                well_position=c.well_position,
                reason=c.reason,
            )
            for c in preview.well_conflicts
        ],
        readout_conflicts=[
            ReadoutConflictModel(
                plate_name=c.plate_name,
                well_position=c.well_position,
                readout_definition_id=c.readout_definition_id,
                readout_name=c.readout_name,
            )
            for c in preview.readout_conflicts
        ],
        matched_compound_count=preview.matched_compound_count,
        unmatched_compound_refs=list(preview.unmatched_compound_refs),
        ambiguous_compounds=[
            AmbiguousCompoundModel(
                compound_ref=a.compound_ref,
                molecule_id=a.molecule_id,
                molecule_name=a.molecule_name,
                batch_options=[
                    BatchOptionModel(
                        batch_id=b.batch_id,
                        batch_number=b.batch_number,
                        salt_form=b.salt_form,
                        purity=b.purity,
                        created_at=b.created_at,
                    )
                    for b in a.batch_options
                ],
                affected_row_count=a.affected_row_count,
            )
            for a in preview.ambiguous_compounds
        ],
        errors=_row_errors(list(preview.errors)),
        rows_skipped=preview.rows_skipped,
        auto_created_batches=preview.auto_created_batches,
        warnings=list(preview.warnings),
        swapped_controls=list(preview.swapped_controls),
    )


@router.post(
    "/runs/{run_id}/repreview-file",
    response_model=PreviewRunFileResponse,
    status_code=200,
)
async def repreview_run_file(
    run_id: uuid.UUID,
    auth: AuthDep,
    body: RepreviewRunFileRequest,
    uc: RepreviewRunFileDep,
) -> PreviewRunFileResponse:
    """Re-resolve a cached preview using the chemist's refined mapping.

    Called by the wizard when the chemist changes a column role in the
    mapping step (e.g. Batch Ref → Compound Ref). The original preview
    is reused without re-uploading the file; the response shape mirrors
    ``preview_run_file`` so the wizard can swap state in place.
    """
    mapping = body.mapping.to_domain()
    query = RepreviewRunFileQuery(
        workspace_id=auth.workspace_id,
        run_id=run_id,
        preview_id=body.preview_id,
        mapping=mapping,
    )
    result = await uc(query, auth=auth)
    preview: PreviewRunFileResult = result_to_response(result)
    return _to_preview_response(preview)


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------


class CompoundBatchOverrideRequest(BaseModel):
    """One disambiguation pick. ``molecule_id`` -> ``batch_id``."""

    molecule_id: uuid.UUID
    batch_id: uuid.UUID


class ImportRunFileRequest(BaseModel):
    preview_id: uuid.UUID
    mapping: ColumnMappingRequest
    compound_batch_overrides: list[CompoundBatchOverrideRequest] = Field(default_factory=list)
    # When True, auto-create placeholder batches for unmatched batch refs
    # whose compound resolves to a known molecule. Defaults to False so the
    # chemist must explicitly opt in.
    auto_create_unmatched_batches: bool = False


class ImportRunFileResponse(ImportResultModel):
    """Plate-file import outcome. Shared vocabulary from ``ImportResultModel`` plus
    the plate-specific extras. ``values_updated`` stays 0 (never overwrites) and
    ``errors`` is empty: a conflicting or ambiguous file is refused before any write."""

    plates_created: int
    wells_created: int
    controls_from_template: int
    controls_from_file: int
    controls_unclassified: int
    well_conflicts: list[WellConflictModel] = Field(default_factory=list)
    readout_conflicts: list[ReadoutConflictModel] = Field(default_factory=list)
    compute_warning: str | None = None
    fit_warnings: list[str] = Field(default_factory=list)
    fit_notes: list[str] = Field(default_factory=list)
    # Number of placeholder batches auto-created during this import.
    # Always 0 when auto_create_unmatched_batches=False on the request.
    auto_created_batches: int = 0


@router.post(
    "/runs/{run_id}/import-file",
    response_model=ImportRunFileResponse,
    status_code=201,
)
async def import_run_file(
    run_id: uuid.UUID,
    auth: AuthDep,
    body: ImportRunFileRequest,
    uc: ImportRunFileDep,
) -> ImportRunFileResponse:
    """Persist a previously-previewed long-format run file to the run."""
    mapping = body.mapping.to_domain()
    overrides = {o.molecule_id: o.batch_id for o in body.compound_batch_overrides}
    cmd = ImportRunFileCommand(
        workspace_id=auth.workspace_id,
        run_id=run_id,
        preview_id=body.preview_id,
        mapping=mapping,
        compound_batch_overrides=overrides,
        auto_create_unmatched_batches=body.auto_create_unmatched_batches,
    )
    result = await uc(cmd, auth=auth)
    out: ImportRunFileResult = result_to_response(result)
    return ImportRunFileResponse(
        total_rows=out.total_rows,
        plates_created=out.plates_created,
        wells_created=out.wells_created,
        values_inserted=out.values_inserted,
        values_updated=0,  # plate import never overwrites; see readout_conflicts
        matched_compound_count=out.matched_compound_count,
        unmatched_batch_refs=out.unmatched_batch_refs,
        unmatched_compound_refs=out.unmatched_compound_refs,
        controls_from_template=out.controls_from_template,
        controls_from_file=out.controls_from_file,
        controls_unclassified=out.controls_unclassified,
        rows_skipped=out.rows_skipped,
        well_conflicts=[
            WellConflictModel(
                plate_name=c.plate_name,
                well_position=c.well_position,
                reason=c.reason,
            )
            for c in out.well_conflicts
        ],
        readout_conflicts=[
            ReadoutConflictModel(
                plate_name=c.plate_name,
                well_position=c.well_position,
                readout_definition_id=c.readout_definition_id,
                readout_name=c.readout_name,
            )
            for c in out.readout_conflicts
        ],
        attachment_id=out.attachment_id,
        compute_warning=out.compute_warning,
        attachment_warning=out.attachment_warning,
        fit_warnings=out.fit_warnings,
        fit_notes=out.fit_notes,
        auto_created_batches=out.auto_created_batches,
    )


# ---------------------------------------------------------------------------
# RunImportTemplate CRUD
# ---------------------------------------------------------------------------


class RunImportTemplateResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    description: str | None
    column_mapping: dict[str, Any]
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime | None


class CreateRunImportTemplateRequest(BaseModel):
    name: str
    description: str | None = None
    column_mapping: dict[str, Any]


class UpdateRunImportTemplateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    column_mapping: dict[str, Any] | None = None


def _to_response(template) -> RunImportTemplateResponse:  # type: ignore[no-untyped-def]
    return RunImportTemplateResponse(
        id=template.id,
        workspace_id=template.workspace_id,
        name=template.name,
        description=template.description,
        column_mapping=template.column_mapping,
        created_by=template.created_by,
        created_at=template.created_at,
        updated_at=template.updated_at,
    )


@router.get("/run-import-templates", response_model=list[RunImportTemplateResponse])
async def list_run_import_templates(
    auth: AuthDep, uc: ListRunImportTemplatesDep
) -> list[RunImportTemplateResponse]:
    result = await uc(
        ListRunImportTemplatesQuery(workspace_id=auth.workspace_id),
        auth=auth,
    )
    templates = result_to_response(result)
    return [_to_response(t) for t in templates]


@router.post(
    "/run-import-templates",
    response_model=RunImportTemplateResponse,
    status_code=201,
)
async def create_run_import_template(
    auth: AuthDep,
    body: CreateRunImportTemplateRequest,
    uc: CreateRunImportTemplateDep,
) -> RunImportTemplateResponse:
    cmd = CreateRunImportTemplateCommand(
        workspace_id=auth.workspace_id,
        name=body.name,
        description=body.description,
        column_mapping=body.column_mapping,
        created_by=auth.user_id,
    )
    result = await uc(cmd, auth=auth)
    return _to_response(result_to_response(result))


@router.put("/run-import-templates/{template_id}", response_model=RunImportTemplateResponse)
async def update_run_import_template(
    template_id: uuid.UUID,
    auth: AuthDep,
    body: UpdateRunImportTemplateRequest,
    uc: UpdateRunImportTemplateDep,
) -> RunImportTemplateResponse:
    cmd = UpdateRunImportTemplateCommand(
        workspace_id=auth.workspace_id,
        template_id=template_id,
        name=body.name,
        description=body.description,
        column_mapping=body.column_mapping,
    )
    result = await uc(cmd, auth=auth)
    return _to_response(result_to_response(result))


@router.delete("/run-import-templates/{template_id}", status_code=204)
async def delete_run_import_template(
    template_id: uuid.UUID,
    auth: AuthDep,
    uc: DeleteRunImportTemplateDep,
) -> None:
    cmd = DeleteRunImportTemplateCommand(
        workspace_id=auth.workspace_id,
        template_id=template_id,
    )
    result = await uc(cmd, auth=auth)
    result_to_response(result)


# ---------------------------------------------------------------------------
# Summary-results import (wide format: one value per compound x readout)
# ---------------------------------------------------------------------------


class SummaryHeaderSuggestionModel(BaseModel):
    header: str
    role: str
    confidence: str
    # Set when role == "readout" and the header's name matched a protocol
    # readout definition; the wizard pre-binds the select from this id.
    readout_definition_id: uuid.UUID | None = None
    note: str = ""


class SummaryPreviewResponse(BaseModel):
    headers: list[str]
    suggestions: list[SummaryHeaderSuggestionModel]
    sample_rows: list[dict[str, str]]
    total_rows: int
    matched_refs: int = 0
    unmatched_refs: list[str] = Field(default_factory=list)
    validation_errors: list[str] = Field(default_factory=list)

    @classmethod
    def from_result(cls, preview: SummaryPreviewResult) -> SummaryPreviewResponse:
        return cls(
            headers=list(preview.headers),
            suggestions=[
                SummaryHeaderSuggestionModel(
                    header=s.header,
                    role=s.role.value,
                    confidence=s.confidence,
                    readout_definition_id=s.readout_definition_id,
                    note=s.note,
                )
                for s in preview.suggestions
            ],
            sample_rows=list(preview.sample_rows),
            total_rows=preview.total_rows,
            matched_refs=preview.matched_refs,
            unmatched_refs=list(preview.unmatched_refs),
            validation_errors=list(preview.validation_errors),
        )


class SummaryImportResponse(ImportResultModel):
    """Outcome of a committed summary import. Same shape as the preview forecast."""

    unmatched_compounds: list[UnmatchedCompoundModel] = Field(default_factory=list)

    @classmethod
    def from_result(cls, out: SummaryImportResult) -> SummaryImportResponse:
        return cls(
            total_rows=out.total_rows,
            matched_compound_count=out.matched_compound_count,
            unmatched_compound_refs=list(out.unmatched_compound_refs),
            unmatched_batch_refs=list(out.unmatched_batch_refs),
            unmatched_compounds=_unmatched_compounds(out.unmatched_compounds),
            values_inserted=out.values_inserted,
            values_updated=out.values_updated,
            rows_skipped=out.rows_skipped,
            errors=_row_errors(out.errors),
            attachment_id=out.attachment_id,
            attachment_warning=out.attachment_warning,
        )


class SummaryResolveResponse(ImportForecastModel):
    """Dry-run forecast of a summary import — resolve refs + count writes (no writes)."""

    unmatched_compounds: list[UnmatchedCompoundModel] = Field(default_factory=list)

    @classmethod
    def from_result(cls, result: SummaryImportPlanPreview) -> SummaryResolveResponse:
        return cls(
            total_rows=result.total_rows,
            matched_compound_count=result.matched_compound_count,
            unmatched_compound_refs=list(result.unmatched_compound_refs),
            unmatched_batch_refs=list(result.unmatched_batch_refs),
            unmatched_compounds=_unmatched_compounds(result.unmatched_compounds),
            values_to_insert=result.values_to_insert,
            values_to_update=result.values_to_update,
            rows_skipped=result.rows_skipped,
            errors=_row_errors(result.errors),
        )


class SummaryColumnMappingRequest(BaseModel):
    """Confirmed column mapping the chemist sends back on import.

    ``readout_columns`` maps a file header to the readout-definition UUID the
    FE already holds (we never ask the user to type a UUID; the wizard picks a
    readout def by name and sends its id). Pydantic coerces the values to UUID.
    """

    compound_ref: str | None = None
    batch_ref: str | None = None
    # SMILES column: fallback resolution for compound refs that miss the
    # identifier lookup. Never stored, never registers.
    structure: str | None = None
    readout_columns: dict[str, uuid.UUID] = Field(default_factory=dict)
    # Replicates behind each value: a per-row column, and/or one number for the file.
    replicates: str | None = None
    replicates_constant: int | None = Field(default=None, ge=1)

    def to_domain(self) -> SummaryColumnMapping:
        return SummaryColumnMapping(
            compound_ref=self.compound_ref,
            batch_ref=self.batch_ref,
            structure=self.structure,
            readout_columns=dict(self.readout_columns),
            replicates=self.replicates,
            replicates_constant=self.replicates_constant,
        )


@router.post(
    "/runs/{run_id}/preview-summary-file",
    response_model=SummaryPreviewResponse,
    status_code=200,
)
async def preview_summary_file(
    run_id: uuid.UUID,
    auth: AuthDep,
    uc: PreviewSummaryFileDep,
    file: Annotated[UploadFile, File()],
) -> SummaryPreviewResponse:
    """Parse a wide-format summary file and suggest a per-column role mapping.

    Accepts ``.xlsx`` or ``.csv`` uploads. Returns the headers, a suggested
    role per column (compound_ref / batch_ref / structure / readout / ignore, with the
    matched ``readout_definition_id`` when a header name lines up with a
    protocol readout), and a few sample rows. No writes — the chemist confirms
    the mapping and POSTs ``import-summary-file`` to commit.
    """
    content = await file.read()
    result = await uc(
        workspace_id=auth.workspace_id,
        run_id=run_id,
        filename=file.filename or "upload",
        content=content,
        auth=auth,
    )
    preview: SummaryPreviewResult = result_to_response(result)
    return SummaryPreviewResponse.from_result(preview)


@router.post(
    "/runs/{run_id}/import-summary-file",
    response_model=SummaryImportResponse,
    status_code=201,
)
async def import_summary_file(
    run_id: uuid.UUID,
    auth: AuthDep,
    uc: ImportSummaryFileDep,
    engine: ReadoutCalculationEngineDep,
    file: Annotated[UploadFile, File()],
    mapping: Annotated[str, Form()],
) -> SummaryImportResponse:
    """Commit wide-format summary endpoint values for a run (upsert, well-less).

    The ``mapping`` form field is the confirmed
    ``SummaryColumnMappingRequest`` JSON. After a successful import we trigger
    the readout calculation engine for the run so calculated readouts and
    dose-response artifacts refresh (mirrors ``/readout-data/bulk``).
    """
    content = await file.read()
    # Parse the mapping form field here so malformed JSON / non-UUID readout ids
    # surface as a domain ValidationError (HTTP 422) instead of a raw pydantic
    # ValidationError bubbling out as a 500.
    try:
        parsed_map = SummaryColumnMappingRequest.model_validate_json(mapping)
    except PydanticValidationError as exc:
        raise ValidationError(f"Invalid mapping: {exc}") from exc
    # NOTE: the use case's inserted/updated accounting compares a well-less-key
    # snapshot taken before/after the bulk upsert; this relies on READ COMMITTED
    # isolation (the default). A stricter isolation level would break the diff.
    cmd = ImportSummaryFileCommand(
        workspace_id=auth.workspace_id,
        run_id=run_id,
        filename=file.filename or "upload",
        content=content,
        content_type=file.content_type,
        mapping=parsed_map.to_domain(),
    )
    result = await uc(cmd, auth=auth)
    out: SummaryImportResult = result_to_response(result)

    # Refresh calculated readouts / DR artifacts only when raw values actually
    # changed. compute_for_run deletes-and-recomputes the run's computed/DR rows,
    # so triggering it for a zero-write import (empty file, all rows unmatched)
    # would needlessly churn artifacts — and can fail on a run with no raw data.
    if out.values_inserted + out.values_updated > 0:
        await engine.compute_for_run(run_id, workspace_id=auth.workspace_id)

    return SummaryImportResponse.from_result(out)


@router.post(
    "/runs/{run_id}/resolve-summary-file",
    response_model=SummaryResolveResponse,
    status_code=200,
)
async def resolve_summary_file(
    run_id: uuid.UUID,
    auth: AuthDep,
    uc: PreviewSummaryImportDep,
    file: Annotated[UploadFile, File()],
    mapping: Annotated[str, Form()],
) -> SummaryResolveResponse:
    """Dry-run a wide-format summary import: resolve refs + forecast writes (no writes).

    The Preview step (step 3 of the wizard) calls this with the confirmed
    ``SummaryColumnMappingRequest`` JSON in the ``mapping`` form field. It
    resolves every compound/batch ref the SAME way the real import would and
    forecasts insert-vs-update counts WITHOUT writing anything (no calc engine,
    no readout-data rows). Mirrors ``import-summary-file`` minus the commit.
    """
    content = await file.read()
    # Parse the mapping form field here so malformed JSON / non-UUID readout ids
    # surface as a domain ValidationError (HTTP 422) instead of a raw pydantic
    # ValidationError bubbling out as a 500.
    try:
        parsed_map = SummaryColumnMappingRequest.model_validate_json(mapping)
    except PydanticValidationError as exc:
        raise ValidationError(f"Invalid mapping: {exc}") from exc
    cmd = PreviewSummaryImportCommand(
        workspace_id=auth.workspace_id,
        run_id=run_id,
        filename=file.filename or "upload",
        content=content,
        mapping=parsed_map.to_domain(),
    )
    result = await uc(cmd, auth=auth)
    out: SummaryImportPlanPreview = result_to_response(result)
    return SummaryResolveResponse.from_result(out)


# ---------------------------------------------------------------------------
# Instrument file import (curves + reported values from an instrument export)
# ---------------------------------------------------------------------------


class HolderModel(BaseModel):
    kind: str
    rows: int | None
    columns: int | None
    label: str


class CurveChannelModel(BaseModel):
    key: str
    label: str
    x_unit: str
    y_unit: str | None
    # Name of the x quantity (for example "Temperature"); null when the file gives none.
    x_label: str | None


class InstrumentBatchOptionModel(BaseModel):
    batch_id: uuid.UUID
    batch_number: str


class PositionSuggestionModel(BaseModel):
    molecule_id: uuid.UUID
    molecule_name: str
    registration_number: str
    batches: list[InstrumentBatchOptionModel]
    # Pre-selected only when the molecule has exactly one batch.
    batch_id: uuid.UUID | None


class InstrumentPositionModel(BaseModel):
    row: int
    column: int
    position_label: str
    label: str
    suggestion: PositionSuggestionModel | None


class ReportedSeriesModel(BaseModel):
    channel: str
    kind: str
    ordinal: int
    label: str
    unit: str
    count: int
    suggested_readout_definition_id: uuid.UUID | None


class ReadoutOptionModel(BaseModel):
    id: uuid.UUID
    name: str
    unit: str | None


class InstrumentPreviewResponse(BaseModel):
    reader: str
    reader_label: str
    holder: HolderModel
    dose_unit: str
    positions: list[InstrumentPositionModel]
    channels: list[CurveChannelModel]
    series: list[ReportedSeriesModel]
    readouts: list[ReadoutOptionModel]
    settings: dict[str, str]
    warnings: list[str]
    # The day the instrument ran, when the file says: offered as the run's date.
    recorded_on: date | None = None

    @classmethod
    def from_result(cls, p: InstrumentFilePreview) -> InstrumentPreviewResponse:
        return cls(
            reader=p.reader,
            reader_label=p.reader_label,
            holder=HolderModel(
                kind=p.holder_kind.value,
                rows=p.holder_rows,
                columns=p.holder_columns,
                label=p.holder_label,
            ),
            dose_unit=p.dose_unit,
            positions=[
                InstrumentPositionModel(
                    row=pos.row,
                    column=pos.column,
                    position_label=pos.position_label,
                    label=pos.label,
                    suggestion=(
                        PositionSuggestionModel(
                            molecule_id=pos.suggestion.molecule_id,
                            molecule_name=pos.suggestion.molecule_name,
                            registration_number=pos.suggestion.registration_number,
                            batches=[
                                InstrumentBatchOptionModel(
                                    batch_id=b.batch_id, batch_number=b.batch_number
                                )
                                for b in pos.suggestion.batches
                            ],
                            batch_id=pos.suggestion.batch_id,
                        )
                        if pos.suggestion
                        else None
                    ),
                )
                for pos in p.positions
            ],
            channels=[
                CurveChannelModel(
                    key=c.key, label=c.label, x_unit=c.x_unit, y_unit=c.y_unit, x_label=c.x_label
                )
                for c in p.channels
            ],
            series=[
                ReportedSeriesModel(
                    channel=s.series.channel,
                    kind=s.series.kind,
                    ordinal=s.series.ordinal,
                    label=s.series.label,
                    unit=s.series.unit,
                    count=s.series.count,
                    suggested_readout_definition_id=s.suggested_readout_definition_id,
                )
                for s in p.series
            ],
            readouts=[ReadoutOptionModel(id=r.id, name=r.name, unit=r.unit) for r in p.readouts],
            settings=dict(p.settings),
            warnings=list(p.warnings),
            recorded_on=p.recorded_on,
        )


class InstrumentPositionLabellingRequest(BaseModel):
    row: int
    column: int
    used: bool = True
    label: str = Field("", max_length=200)
    note: str = Field("", max_length=1000)
    well_type: WellType = WellType.SAMPLE
    batch_id: uuid.UUID | None = None
    # In the protocol's dose unit.
    dose: float | None = Field(None, ge=0)


class InstrumentSeriesMappingRequest(BaseModel):
    channel: str
    kind: str
    ordinal: int
    readout_definition_id: uuid.UUID


class InstrumentLabellingRequest(BaseModel):
    """The user's labelling of the file's positions, sent as the ``labelling`` form field."""

    positions: list[InstrumentPositionLabellingRequest]
    series: list[InstrumentSeriesMappingRequest] = Field(default_factory=list)

    def to_domain(self) -> InstrumentLabelling:
        return InstrumentLabelling(
            positions=tuple(
                PositionLabelling(
                    row=p.row,
                    column=p.column,
                    used=p.used,
                    label=p.label,
                    note=p.note,
                    well_type=p.well_type,
                    batch_id=p.batch_id,
                    dose=p.dose,
                )
                for p in self.positions
            ),
            series=tuple(
                SeriesMapping(
                    channel=m.channel,
                    kind=m.kind,
                    ordinal=m.ordinal,
                    readout_definition_id=m.readout_definition_id,
                )
                for m in self.series
            ),
        )


class InstrumentImportResponse(BaseModel):
    reader: str
    positions_created: int
    curves_created: int
    values_inserted: int
    warnings: list[str]
    compute_warning: str | None
    file_attached: bool
    attachment_id: uuid.UUID | None
    attachment_warning: str | None
    stored_file_name: str | None
    """The name the file was attached under, when it differs from the uploaded name."""

    @classmethod
    def from_result(cls, out: InstrumentImportResult) -> InstrumentImportResponse:
        return cls(
            reader=out.reader,
            positions_created=out.positions_created,
            curves_created=out.curves_created,
            values_inserted=out.values_inserted,
            warnings=list(out.warnings),
            compute_warning=out.compute_warning,
            file_attached=out.attachment_id is not None,
            attachment_id=out.attachment_id,
            attachment_warning=out.attachment_warning,
            stored_file_name=out.stored_file_name,
        )


class InstrumentSignalModel(BaseModel):
    # Stable within the format; a transition names its signal by this key.
    key: str
    label: str


class InstrumentFileFormatModel(BaseModel):
    id: str
    # The format's name, printed as given.
    label: str
    # One sentence telling the user which export to make, printed as given.
    hint: str
    # The signals its files can carry, in display order.
    signals: list[InstrumentSignalModel] = []


class InstrumentFileFormatsResponse(BaseModel):
    formats: list[InstrumentFileFormatModel]

    @classmethod
    def from_domain(
        cls, formats: tuple[InstrumentFileFormat, ...]
    ) -> InstrumentFileFormatsResponse:
        return cls(
            formats=[
                InstrumentFileFormatModel(
                    id=f.id,
                    label=f.label,
                    hint=f.hint,
                    signals=[InstrumentSignalModel(key=g.key, label=g.label) for g in f.signals],
                )
                for f in formats
            ]
        )


@router.get("/instrument-file-formats", response_model=InstrumentFileFormatsResponse)
async def list_instrument_file_formats(
    auth: AuthDep, uc: ListInstrumentFileFormatsDep
) -> InstrumentFileFormatsResponse:
    """The instrument files the import reads, in the order it tries them."""
    result = await uc(ListInstrumentFileFormatsQuery(workspace_id=auth.workspace_id), auth=auth)
    return InstrumentFileFormatsResponse.from_domain(result_to_response(result))


@router.post(
    "/runs/{run_id}/preview-instrument-file",
    response_model=InstrumentPreviewResponse,
    status_code=200,
)
async def preview_instrument_file(
    run_id: uuid.UUID,
    auth: AuthDep,
    uc: PreviewInstrumentFileDep,
    file: Annotated[UploadFile, File()],
) -> InstrumentPreviewResponse:
    """Read an instrument file and propose a labelling of its positions. Writes nothing."""
    # One byte past the limit is enough for the use case to refuse the file.
    content = await file.read(MAX_INSTRUMENT_FILE_BYTES + 1)
    query = PreviewInstrumentFileQuery(
        workspace_id=auth.workspace_id,
        run_id=run_id,
        filename=file.filename or "upload",
        content=content,
    )
    result = await uc(query, auth=auth)
    return InstrumentPreviewResponse.from_result(result_to_response(result))


@router.post(
    "/runs/{run_id}/import-instrument-file",
    response_model=InstrumentImportResponse,
    status_code=201,
)
async def import_instrument_file(
    run_id: uuid.UUID,
    auth: AuthDep,
    uc: ImportInstrumentFileDep,
    file: Annotated[UploadFile, File()],
    labelling: Annotated[str, Form()],
) -> InstrumentImportResponse:
    """Store the file's curves and mapped reported values on the run.

    The ``labelling`` form field is the ``InstrumentLabellingRequest`` JSON.
    """
    # One byte past the limit is enough for the use case to refuse the file.
    content = await file.read(MAX_INSTRUMENT_FILE_BYTES + 1)
    # Parsed here so malformed JSON surfaces as a domain ValidationError (HTTP 422).
    try:
        parsed = InstrumentLabellingRequest.model_validate_json(labelling)
    except PydanticValidationError as exc:
        # The wizard checks every field before sending; the details are for the log only.
        structlog.get_logger(__name__).warning(
            "instrument_import.labeling_invalid",
            run_id=str(run_id),
            workspace_id=str(auth.workspace_id),
            errors=exc.errors(include_url=False, include_context=False, include_input=False),
        )
        raise ValidationError(LABELING_INVALID) from exc
    cmd = ImportInstrumentFileCommand(
        workspace_id=auth.workspace_id,
        run_id=run_id,
        filename=file.filename or "upload",
        content=content,
        content_type=file.content_type,
        labelling=parsed.to_domain(),
    )
    result = await uc(cmd, auth=auth)
    return InstrumentImportResponse.from_result(result_to_response(result))
