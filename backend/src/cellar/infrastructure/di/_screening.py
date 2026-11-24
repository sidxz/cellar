"""Screening & assay bindings: protocols, targets, runs, readout data, dose response,
plate templates, registered plates, read models, molecule activity, computation
primitives, plate map, fit curves, ontology search/annotations, import run readouts.
"""

from __future__ import annotations

import uuid

import httpx
from lagom import Container, Singleton
from sqlalchemy.ext.asyncio import async_sessionmaker

from cellar.application.admin.admin_delete_registry import register_admin_delete
from cellar.application.attachment.upload_attachment import UploadAttachment
from cellar.application.audit.audit_recording_service import AuditRecordingService
from cellar.application.chemical_registration.protocols import StructureProcessorProtocol
from cellar.application.inventory.ensure_batch_exists import EnsureBatchExists
from cellar.application.inventory.export_plate_layout import ExportPlateLayout
from cellar.application.inventory.plate_read_model import PlateReadModelService
from cellar.application.inventory.plate_visibility import PlateVisibilityService
from cellar.application.inventory.registered_plates import (
    ChangeStatus,
    DeletePlate,
    DerivePlate,
    GetPlate,
    ListChildren,
    ListPlates,
    MapWells,
    RegisterPlate,
    UpdatePlate,
)
from cellar.application.screening.bulk_create_readout_data import BulkCreateReadoutData
from cellar.application.screening.change_protocol_owner import ChangeProtocolOwner
from cellar.application.screening.classify_dose_response import ClassifyDoseResponseCurve
from cellar.application.screening.compound_curves_reader import CompoundCurvesReader
from cellar.application.screening.condition_grouping_service import ConditionGroupingService
from cellar.application.screening.correct_protocol import CorrectProtocol
from cellar.application.screening.create_compound_flag import CreateCompoundFlag
from cellar.application.screening.create_dose_response import CreateDoseResponseCurve
from cellar.application.screening.create_protocol import CreateProtocol
from cellar.application.screening.create_readout_data import CreateReadoutData
from cellar.application.screening.create_run import CreateRun
from cellar.application.screening.cross_protocol_resolver import CrossProtocolResolver
from cellar.application.screening.curve_position_reader import CurvePositionReader
from cellar.application.screening.delete_compound_flag import DeleteCompoundFlag
from cellar.application.screening.delete_run import DeleteRun
from cellar.application.screening.dose_response_enriched_reader import (
    DoseResponseEnrichedReader,
)
from cellar.application.screening.find_curve_positions import FindCurvePositions
from cellar.application.screening.find_similar_protocols import FindSimilarProtocols
from cellar.application.screening.fit_dose_response import FitDoseResponseCurves
from cellar.application.screening.flag_run_outliers import FlagRunOutliers
from cellar.application.screening.get_collection_gap import (
    GetProtocolCollectionGap,
    GetRunCollectionGap,
)
from cellar.application.screening.get_compound_curves import GetCompoundCurves
from cellar.application.screening.get_curve_edit_history import GetCurveEditHistory
from cellar.application.screening.get_curve_fitted_layers import GetCurveFittedLayers
from cellar.application.screening.get_dose_response import ListDoseResponseByRun
from cellar.application.screening.get_dose_response_curves_batch import (
    GetDoseResponseCurvesBatch,
)
from cellar.application.screening.get_measured_curves_batch import GetMeasuredCurvesBatch
from cellar.application.screening.get_melting_analysis import GetMeltingAnalysis
from cellar.application.screening.get_molecule_activity_detail import GetMoleculeActivityDetail
from cellar.application.screening.get_molecule_test_counts import GetMoleculeTestCounts
from cellar.application.screening.get_peak_candidates import GetPeakCandidates
from cellar.application.screening.get_plate_map import GetPlateMap
from cellar.application.screening.get_protocol import GetProtocol, ListProtocols
from cellar.application.screening.get_protocol_activity import GetProtocolActivitySummary
from cellar.application.screening.get_protocol_plate_qc_averages import (
    GetProtocolPlateQcAverages,
)
from cellar.application.screening.get_protocol_stats import GetProtocolStats
from cellar.application.screening.get_readout_data import ListReadoutDataByRun
from cellar.application.screening.get_run import GetRun, ListRunsByProtocol
from cellar.application.screening.get_run_curves import GetRunCurves
from cellar.application.screening.get_target import GetTarget, ListTargets
from cellar.application.screening.import_instrument_file import ImportInstrumentFile
from cellar.application.screening.import_run_file import (
    ImportRunFile,
    InMemoryPreviewStore,
    PreviewRunFile,
    RepreviewRunFile,
)
from cellar.application.screening.import_run_readouts import ImportRunReadouts
from cellar.application.screening.import_summary_file import ImportSummaryFile
from cellar.application.screening.instrument_export import InstrumentReaders
from cellar.application.screening.link_run_plate import LinkRunPlate, UnlinkRunPlate
from cellar.application.screening.list_compound_flags import ListCompoundFlags
from cellar.application.screening.list_dose_response_enriched import ListDoseResponseEnriched
from cellar.application.screening.list_instrument_file_formats import ListInstrumentFileFormats
from cellar.application.screening.list_protocol_summaries import ListProtocolSummaries
from cellar.application.screening.list_protocol_vocabulary import ListProtocolVocabulary
from cellar.application.screening.list_readout_data_enriched import ListReadoutDataEnriched
from cellar.application.screening.list_runs_with_counts import ListRunsWithCounts
from cellar.application.screening.list_terms_in_use import ListTermsInUse
from cellar.application.screening.list_units import ListUnits
from cellar.application.screening.lock_protocol import (
    LockProtocol,
    UnlockProtocol,
)
from cellar.application.screening.lock_run import LockRun, UnlockRun
from cellar.application.screening.manage_condition_definitions import (
    AddConditionDefinition,
    RemoveConditionDefinition,
    UpdateConditionDefinition,
)
from cellar.application.screening.manage_control_layouts import (
    RemoveControlLayout,
    SetControlLayout,
)
from cellar.application.screening.manage_melting_steps import (
    AcceptMeltingSteps,
    AddMeltingStep,
    AssignMeltingStep,
    ReviewMeltingStep,
)
from cellar.application.screening.manage_ontology_annotations import (
    RemoveOntologyAnnotation,
    SetOntologyAnnotation,
)
from cellar.application.screening.manage_protocol import (
    AddProtocolTarget,
    AddProtocolToProject,
    DeleteProtocol,
    ListProtocolsByProject,
    PublishProtocol,
    RemoveProtocolFromProject,
    RemoveProtocolTarget,
    RetireProtocol,
    SetProtocolDiscriminator,
    UpdateProtocol,
    VersionProtocol,
)
from cellar.application.screening.manage_protocol_aliases import (
    AddProtocolNickname,
    RemoveProtocolNickname,
)
from cellar.application.screening.manage_protocol_references import (
    AddProtocolReference,
    RemoveProtocolReference,
)
from cellar.application.screening.manage_readout_definitions import (
    AddReadoutDefinition,
    AddTemperatureWindow,
    GetReadoutUsage,
    RemoveReadoutDefinition,
    UpdateReadoutDefinition,
)
from cellar.application.screening.manage_run import (
    ApproveRun,
    CompleteRun,
    RejectRun,
    StartRun,
)
from cellar.application.screening.manage_run_collections import (
    AddRunCollection,
    RemoveRunCollection,
)
from cellar.application.screening.manage_run_targets import (
    AddRunTarget,
    RemoveRunTarget,
)
from cellar.application.screening.molecule_activity_service import MoleculeActivityService
from cellar.application.screening.plate_map_reader import PlateMapReader
from cellar.application.screening.plate_setup import ParsePlateMapFile, SetUpRunPlate
from cellar.application.screening.plate_templates import (
    CreatePlateTemplate,
    DeletePlateTemplate,
    GetPlateTemplate,
    ListPlateTemplates,
    UpdatePlateTemplate,
)
from cellar.application.screening.preview_instrument_file import PreviewInstrumentFile
from cellar.application.screening.preview_protocol_name import (
    ListDiscriminators,
    PreviewProtocolName,
)
from cellar.application.screening.preview_summary_file import PreviewSummaryFile
from cellar.application.screening.preview_summary_import import PreviewSummaryImport
from cellar.application.screening.protocol_activity_reader import ProtocolActivityReader
from cellar.application.screening.protocol_naming_service import ProtocolNameService
from cellar.application.screening.protocol_stats_reader import ProtocolStatsReader
from cellar.application.screening.readout_calculation_engine import ReadoutCalculationEngine
from cellar.application.screening.readout_data_enriched_reader import ReadoutDataEnrichedReader
from cellar.application.screening.recompute_run import RecomputeRun
from cellar.application.screening.rederive_protocol_names import (
    ListNameFlags,
    RederiveAllProtocolNames,
    RederiveProtocolNames,
)
from cellar.application.screening.refit_curves_keeping_edits import RefitCurvesKeepingEdits
from cellar.application.screening.refit_dose_response import RefitDoseResponseCurve
from cellar.application.screening.refit_dose_response_preview import (
    RefitDoseResponseCurvePreview,
)
from cellar.application.screening.relabel_run_positions import RelabelRunPositions
from cellar.application.screening.request_target import RequestTarget
from cellar.application.screening.reset_run_data import ResetRunData
from cellar.application.screening.resolve_collection_coverage import (
    GetProtocolCollectionCoverage,
    ResolveRunCollections,
)
from cellar.application.screening.resolve_layout_file import ResolveLayoutFile
from cellar.application.screening.resolve_position_labels import ResolvePositionLabels
from cellar.application.screening.resolve_target_links import (
    GetProtocolTargets,
    ResolveProtocolTargets,
    ResolveRunTargets,
)
from cellar.application.screening.run_import_templates import (
    CreateRunImportTemplate,
    DeleteRunImportTemplate,
    ListRunImportTemplates,
    UpdateRunImportTemplate,
)
from cellar.application.screening.search_ontology import ListOntologyDescendants, SearchOntology
from cellar.application.screening.set_run_hit_criteria import (
    ResetRunHitCriteria,
    SetRunHitCriteria,
)
from cellar.application.screening.suggest_from_method import MethodReader, SuggestFromMethod
from cellar.application.screening.sync_targets import SyncFreshness, SyncTargetsFromProtCellar
from cellar.application.screening.target_renamed_handler import TargetRenamedHandler
from cellar.application.screening.target_source import TargetSource
from cellar.application.screening.transition_range import (
    ChangeTransitionRange,
    PreviewTransitionRange,
)
from cellar.application.screening.update_run import UpdateRun
from cellar.application.shared.molecule_resolver import MoleculeResolver
from cellar.application.shared.org_directory import OrgDirectoryPort
from cellar.application.shared.parsers import TabularParser
from cellar.application.visualization.dataset_reader import VisualizationDatasetReader
from cellar.application.visualization.get_dataset import GetVisualizationDataset
from cellar.application.visualization.get_run_row_counts import GetRunRowCounts
from cellar.application.visualization.match_substructure import MatchSubstructure
from cellar.domain.audit_compliance.repository import AuditRepository
from cellar.domain.screening_assay.curve_derivative import CurveDerivativeService
from cellar.domain.screening_assay.curve_fitting import CurveFittingService
from cellar.domain.screening_assay.data_lock_guard import DataLockGuard
from cellar.domain.screening_assay.formula_evaluator import FormulaEvaluator
from cellar.domain.screening_assay.peak_detection import PeakDetectionService
from cellar.domain.screening_assay.plate_normalizer import PlateNormalizer
from cellar.domain.screening_assay.plate_quality import PlateQualityCalculator
from cellar.domain.screening_assay.replicate_aggregator import ReplicateAggregator
from cellar.domain.shared.secret_provider import SecretProvider
from cellar.infrastructure.computation.asteval_evaluator import AstevalFormulaEvaluator
from cellar.infrastructure.external.assay_classifier import (
    AssayClassifierSettings,
    HttpMethodReader,
)
from cellar.infrastructure.external.bioportal.client import BioPortalClient
from cellar.infrastructure.instrument_readers import default_readers
from cellar.infrastructure.messaging.event_dispatcher import EventDispatcher
from cellar.infrastructure.parsers.tabular_file import TabularFileParser
from cellar.infrastructure.persistence.sqlalchemy.attachment.attachment_repository import (
    SQLAlchemyAttachmentRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.chemical_registration.molecule_repository import (  # noqa: E501
    SQLAlchemyMoleculeRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.inventory.batch_repository import (
    SQLAlchemyBatchRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.inventory.plate_loan_repository import (
    SQLAlchemyPlateLoanRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.inventory.plate_read_model_reader import (
    SQLAlchemyPlateReadModelService,
)
from cellar.infrastructure.persistence.sqlalchemy.inventory.registered_plate_repository import (
    SQLAlchemyRegisteredPlateRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.research_organization.campaign_repository import (  # noqa: E501
    SQLAlchemyCampaignRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.research_organization.collection_repository import (  # noqa: E501
    SQLAlchemyCollectionRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.compound_curves_reader import (
    SQLAlchemyCompoundCurvesReader,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.compound_flag_repository import (
    SQLAlchemyCompoundFlagRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.coverage_query import (
    SQLAlchemyCollectionCoverageQuery,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.curve_position_reader import (
    SQLAlchemyCurvePositionReader,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.dose_response_curve_repository import (  # noqa: E501
    SQLAlchemyDoseResponseCurveRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.dose_response_enriched_reader import (  # noqa: E501
    SQLAlchemyDoseResponseEnrichedReader,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.measured_curve_repository import (  # noqa: E501
    SQLAlchemyMeasuredCurveRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.melting_step_repository import (
    SQLAlchemyMeltingStepRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.plate_map_reader import (
    SQLAlchemyPlateMapReader,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.plate_template_repository import (  # noqa: E501
    SQLAlchemyPlateTemplateRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.protocol_activity_reader import (
    SQLAlchemyProtocolActivityReader,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.protocol_repository import (
    SQLAlchemyProtocolRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.protocol_stats_reader import (
    SQLAlchemyProtocolStatsReader,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.readout_data_enriched_reader import (  # noqa: E501
    SQLAlchemyReadoutDataEnrichedReader,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.readout_data_repository import (
    SQLAlchemyReadoutDataRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.readout_usage_reader import (
    SQLAlchemyReadoutUsageReader,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.run_import_template_repository import (  # noqa: E501
    SQLAlchemyRunImportTemplateRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.run_repository import (
    SQLAlchemyRunRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.target_repository import (
    SQLAlchemyTargetRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.transition_runs_reader import (
    SQLAlchemyTransitionRunsReader,
)
from cellar.infrastructure.persistence.sqlalchemy.visualization.dataset_reader import (
    SQLAlchemyVisualizationDatasetReader,
)
from cellar.infrastructure.persistence.sqlalchemy.visualization.substructure_matcher import (
    SQLAlchemySubstructureMatcher,
)
from cellar.infrastructure.persistence.sqlalchemy.workspace_config.naming_label_repository import (
    SQLAlchemyNamingLabelRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.workspace_config.protocol_category_repository import (  # noqa: E501
    SQLAlchemyProtocolCategoryRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.workspace_config.protocol_form_repository import (  # noqa: E501
    SQLAlchemyProtocolFormRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.workspace_config.workspace_settings_repository import (  # noqa: E501
    SQLAlchemyWorkspaceSettingsRepository,
)
from cellar.infrastructure.persistence.unit_of_work import AsyncUnitOfWork
from cellar.infrastructure.prot_cellar.settings import ProtCellarSettings
from cellar.infrastructure.prot_cellar.target_source import HttpTargetSource


def _name_service(uow) -> ProtocolNameService:
    """The one name deriver every protocol use case shares (all repos on the same unit of work)."""
    return ProtocolNameService(
        protocol_repo=SQLAlchemyProtocolRepository(uow),
        target_repo=SQLAlchemyTargetRepository(uow),
        category_repo=SQLAlchemyProtocolCategoryRepository(uow),
        label_repo=SQLAlchemyNamingLabelRepository(uow),
        settings_repo=SQLAlchemyWorkspaceSettingsRepository(uow),
        collection_repo=SQLAlchemyCollectionRepository(uow),
    )


def register_protocol_naming_handlers(container: Container) -> None:
    """Registry renames re-derive linked protocol names (after the sync commits)."""
    from cellar.domain.screening_assay.events import TargetRenamed

    session_factory = container[async_sessionmaker]

    async def _ids_for_target(workspace_id: uuid.UUID, target_id: uuid.UUID) -> list[uuid.UUID]:
        uow = AsyncUnitOfWork(session_factory)
        async with uow:
            return await SQLAlchemyProtocolRepository(uow).find_protocol_ids_by_direct_target(
                workspace_id, target_id
            )

    container[EventDispatcher].register(
        TargetRenamed,
        TargetRenamedHandler(lambda: container[RederiveProtocolNames], _ids_for_target),
    )


def register_screening(container: Container) -> None:
    # Force cascade rules to register at DI bootstrap.
    import cellar.infrastructure.cascade.rules_screening_assay  # noqa: F401

    # --- Protocol use cases ---
    def _protocol_cmd(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(uow, SQLAlchemyProtocolRepository(uow), c[EventDispatcher])

        return _f

    def _protocol_named(uc_cls: type):
        """Protocol commands that re-derive the generated name (name service on the same uow)."""

        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(
                uow,
                SQLAlchemyProtocolRepository(uow),
                c[EventDispatcher],
                names=_name_service(uow),
            )

        return _f

    def _protocol_query(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(uow, SQLAlchemyProtocolRepository(uow))

        return _f

    def _find_similar_protocols(c: Container) -> FindSimilarProtocols:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return FindSimilarProtocols(uow, SQLAlchemyProtocolRepository(uow))

    def _create_protocol(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return CreateProtocol(
            uow,
            SQLAlchemyProtocolRepository(uow),
            c[EventDispatcher],
            names=_name_service(uow),
            settings_repo=SQLAlchemyWorkspaceSettingsRepository(uow),
            form_repo=SQLAlchemyProtocolFormRepository(uow),
            target_repo=SQLAlchemyTargetRepository(uow),
        )

    container.define(CreateProtocol, _create_protocol)

    def _preview_name(c: Container) -> PreviewProtocolName:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return PreviewProtocolName(
            uow,
            SQLAlchemyProtocolRepository(uow),
            _name_service(uow),
            form_repo=SQLAlchemyProtocolFormRepository(uow),
            target_repo=SQLAlchemyTargetRepository(uow),
        )

    container.define(PreviewProtocolName, _preview_name)
    container.define(ListDiscriminators, _protocol_query(ListDiscriminators))
    container.define(GetProtocol, _protocol_query(GetProtocol))
    container.define(ListProtocols, _protocol_query(ListProtocols))
    container.define(ListProtocolVocabulary, _protocol_query(ListProtocolVocabulary))
    container.define(ListUnits, lambda c: ListUnits())
    container.define(FindSimilarProtocols, _find_similar_protocols)
    container.define(PublishProtocol, _protocol_cmd(PublishProtocol))
    container.define(RetireProtocol, _protocol_cmd(RetireProtocol))
    container.define(LockProtocol, _protocol_cmd(LockProtocol))
    container.define(UnlockProtocol, _protocol_cmd(UnlockProtocol))
    container.define(VersionProtocol, _protocol_cmd(VersionProtocol))
    container.define(UpdateProtocol, _protocol_named(UpdateProtocol))

    def _change_protocol_owner(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ChangeProtocolOwner(
            uow, SQLAlchemyProtocolRepository(uow), c[EventDispatcher], c[OrgDirectoryPort]
        )

    container.define(ChangeProtocolOwner, _change_protocol_owner)
    container.define(SetProtocolDiscriminator, _protocol_named(SetProtocolDiscriminator))
    container.define(CorrectProtocol, _protocol_named(CorrectProtocol))
    container.define(
        RederiveProtocolNames,
        lambda c: RederiveProtocolNames(
            uow_factory=lambda: AsyncUnitOfWork(c[async_sessionmaker]),
            names_factory=_name_service,
            repo_factory=SQLAlchemyProtocolRepository,
            dispatcher=c[EventDispatcher],
        ),
    )
    container.define(
        RederiveAllProtocolNames,
        lambda c: RederiveAllProtocolNames(
            uow_factory=lambda: AsyncUnitOfWork(c[async_sessionmaker]),
            names_factory=_name_service,
            repo_factory=SQLAlchemyProtocolRepository,
            rederive=c[RederiveProtocolNames],
        ),
    )
    container.define(ListNameFlags, _protocol_query(ListNameFlags))
    container.define(AddProtocolNickname, _protocol_cmd(AddProtocolNickname))
    container.define(RemoveProtocolNickname, _protocol_cmd(RemoveProtocolNickname))
    container.define(AddProtocolReference, _protocol_cmd(AddProtocolReference))
    container.define(RemoveProtocolReference, _protocol_cmd(RemoveProtocolReference))
    container.define(DeleteProtocol, _protocol_cmd(DeleteProtocol))
    container.define(ListProtocolsByProject, _protocol_query(ListProtocolsByProject))

    def _list_protocol_summaries(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ListProtocolSummaries(
            uow=uow,
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            run_repo=SQLAlchemyRunRepository(uow),
        )

    container.define(ListProtocolSummaries, _list_protocol_summaries)
    container.define(AddProtocolToProject, _protocol_cmd(AddProtocolToProject))
    container.define(RemoveProtocolFromProject, _protocol_cmd(RemoveProtocolFromProject))
    container.define(AddProtocolTarget, _protocol_named(AddProtocolTarget))
    container.define(RemoveProtocolTarget, _protocol_named(RemoveProtocolTarget))
    container.define(GetProtocolTargets, _protocol_query(GetProtocolTargets))
    container.define(ResolveProtocolTargets, _protocol_query(ResolveProtocolTargets))

    def _resolve_run_targets(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ResolveRunTargets(uow, SQLAlchemyRunRepository(uow))

    container.define(ResolveRunTargets, _resolve_run_targets)

    # --- Computation Primitives ---
    container.define(AstevalFormulaEvaluator, Singleton(AstevalFormulaEvaluator))
    container.define(FormulaEvaluator, lambda c: c[AstevalFormulaEvaluator])
    container.define(PlateNormalizer, Singleton(PlateNormalizer))
    container.define(ReplicateAggregator, Singleton(ReplicateAggregator))
    container.define(PlateQualityCalculator, Singleton(PlateQualityCalculator))
    container.define(TabularFileParser, Singleton(TabularFileParser))
    container.define(TabularParser, lambda c: c[TabularFileParser])
    container.define(InstrumentReaders, Singleton(default_readers))
    container.define(ParsePlateMapFile, lambda c: ParsePlateMapFile(c[TabularParser]))

    def _add_readout_def(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return AddReadoutDefinition(
            uow, SQLAlchemyProtocolRepository(uow), c[EventDispatcher], c[FormulaEvaluator]
        )

    container.define(AddReadoutDefinition, _add_readout_def)

    # The usage reader shares the use case's unit of work: the check and the
    # change it allows are one transaction.
    def _remove_readout_def(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return RemoveReadoutDefinition(
            uow,
            SQLAlchemyProtocolRepository(uow),
            c[EventDispatcher],
            usage_reader=SQLAlchemyReadoutUsageReader(uow),
        )

    container.define(RemoveReadoutDefinition, _remove_readout_def)

    def _update_readout_def(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return UpdateReadoutDefinition(
            uow,
            SQLAlchemyProtocolRepository(uow),
            c[EventDispatcher],
            c[FormulaEvaluator],
            usage_reader=SQLAlchemyReadoutUsageReader(uow),
        )

    container.define(UpdateReadoutDefinition, _update_readout_def)

    def _get_readout_usage(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return GetReadoutUsage(
            uow, SQLAlchemyProtocolRepository(uow), SQLAlchemyReadoutUsageReader(uow)
        )

    container.define(GetReadoutUsage, _get_readout_usage)
    container.define(AddTemperatureWindow, _protocol_cmd(AddTemperatureWindow))

    def _change_transition_range(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ChangeTransitionRange(
            uow=uow,
            repo=SQLAlchemyProtocolRepository(uow),
            runs=SQLAlchemyTransitionRunsReader(uow),
            recompute=c[RecomputeRun],
            dispatcher=c[EventDispatcher],
        )

    container.define(ChangeTransitionRange, _change_transition_range)

    def _preview_transition_range(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return PreviewTransitionRange(
            uow=uow,
            repo=SQLAlchemyProtocolRepository(uow),
            runs=SQLAlchemyTransitionRunsReader(uow),
            run_repo=SQLAlchemyRunRepository(uow),
            step_repo=SQLAlchemyMeltingStepRepository(uow),
            curve_repo=SQLAlchemyMeasuredCurveRepository(uow),
        )

    container.define(PreviewTransitionRange, _preview_transition_range)

    container.define(AddConditionDefinition, _protocol_cmd(AddConditionDefinition))
    container.define(RemoveConditionDefinition, _protocol_cmd(RemoveConditionDefinition))
    container.define(UpdateConditionDefinition, _protocol_cmd(UpdateConditionDefinition))

    def _set_control_layout(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return SetControlLayout(
            uow,
            SQLAlchemyProtocolRepository(uow),
            c[EventDispatcher],
            plate_template_repo=SQLAlchemyPlateTemplateRepository(uow),
        )

    container.define(SetControlLayout, _set_control_layout)
    container.define(RemoveControlLayout, _protocol_cmd(RemoveControlLayout))

    # --- Targets (read-only mirror of prot-cellar) ---
    container.define(
        TargetSource,
        Singleton(lambda c: HttpTargetSource(c[httpx.AsyncClient], ProtCellarSettings())),
    )
    container.define(SyncFreshness, Singleton(SyncFreshness))

    def _sync_targets(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return SyncTargetsFromProtCellar(
            uow,
            SQLAlchemyTargetRepository(uow),
            c[TargetSource],
            c[SyncFreshness],
            c[EventDispatcher],
        )

    def _list_targets(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ListTargets(uow, SQLAlchemyTargetRepository(uow), sync=c[SyncTargetsFromProtCellar])

    def _get_target(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return GetTarget(uow, SQLAlchemyTargetRepository(uow))

    def _request_target(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return RequestTarget(uow, SQLAlchemyTargetRepository(uow), c[TargetSource])

    container.define(SyncTargetsFromProtCellar, _sync_targets)
    container.define(RequestTarget, _request_target)
    container.define(ListTargets, _list_targets)
    container.define(GetTarget, _get_target)

    # --- Compound Flags ---
    def _compound_flag_uc(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(uow, SQLAlchemyCompoundFlagRepository(uow))

        return _f

    container.define(ListCompoundFlags, _compound_flag_uc(ListCompoundFlags))
    container.define(CreateCompoundFlag, _compound_flag_uc(CreateCompoundFlag))
    container.define(DeleteCompoundFlag, _compound_flag_uc(DeleteCompoundFlag))

    # --- Runs ---
    def _run_cmd(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(uow, SQLAlchemyRunRepository(uow), c[EventDispatcher])

        return _f

    def _run_query(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(uow, SQLAlchemyRunRepository(uow))

        return _f

    def _create_run(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return CreateRun(
            uow,
            SQLAlchemyRunRepository(uow),
            SQLAlchemyProtocolRepository(uow),
            c[EventDispatcher],
            plate_template_repo=SQLAlchemyPlateTemplateRepository(uow),
        )

    container.define(CreateRun, _create_run)

    def _delete_run(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return DeleteRun(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            readout_data_repo=SQLAlchemyReadoutDataRepository(uow),
            curve_repo=SQLAlchemyDoseResponseCurveRepository(uow),
            dispatcher=c[EventDispatcher],
        )

    container.define(DeleteRun, _delete_run)

    def _reset_run_data(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ResetRunData(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            readout_data_repo=SQLAlchemyReadoutDataRepository(uow),
            curve_repo=SQLAlchemyDoseResponseCurveRepository(uow),
            measured_curve_repo=SQLAlchemyMeasuredCurveRepository(uow),
            melting_step_repo=SQLAlchemyMeltingStepRepository(uow),
            dispatcher=c[EventDispatcher],
        )

    container.define(ResetRunData, _reset_run_data)

    container.define(GetRun, _run_query(GetRun))
    container.define(ListRunsByProtocol, _run_query(ListRunsByProtocol))
    container.define(StartRun, _run_cmd(StartRun))
    container.define(CompleteRun, _run_cmd(CompleteRun))
    container.define(ApproveRun, _run_cmd(ApproveRun))
    container.define(RejectRun, _run_cmd(RejectRun))
    container.define(UpdateRun, _run_cmd(UpdateRun))
    container.define(LockRun, _run_cmd(LockRun))
    container.define(UnlockRun, _run_cmd(UnlockRun))

    def _set_run_hit_criteria(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return SetRunHitCriteria(
            uow,
            SQLAlchemyRunRepository(uow),
            c[EventDispatcher],
            protocol_repo=SQLAlchemyProtocolRepository(uow),
        )

    container.define(SetRunHitCriteria, _set_run_hit_criteria)
    container.define(ResetRunHitCriteria, _run_cmd(ResetRunHitCriteria))
    container.define(AddRunTarget, _run_cmd(AddRunTarget))
    container.define(RemoveRunTarget, _run_cmd(RemoveRunTarget))
    container.define(AddRunCollection, _run_cmd(AddRunCollection))
    container.define(RemoveRunCollection, _run_cmd(RemoveRunCollection))

    def _resolve_run_collections(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ResolveRunCollections(uow, SQLAlchemyCollectionCoverageQuery(uow))

    container.define(ResolveRunCollections, _resolve_run_collections)

    def _protocol_collection_coverage(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return GetProtocolCollectionCoverage(
            uow, SQLAlchemyProtocolRepository(uow), SQLAlchemyCollectionCoverageQuery(uow)
        )

    container.define(GetProtocolCollectionCoverage, _protocol_collection_coverage)

    def _run_collection_gap(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return GetRunCollectionGap(
            uow, SQLAlchemyRunRepository(uow), SQLAlchemyCollectionCoverageQuery(uow)
        )

    container.define(GetRunCollectionGap, _run_collection_gap)

    def _protocol_collection_gap(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return GetProtocolCollectionGap(
            uow, SQLAlchemyProtocolRepository(uow), SQLAlchemyCollectionCoverageQuery(uow)
        )

    container.define(GetProtocolCollectionGap, _protocol_collection_gap)

    def _list_runs_with_counts(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ListRunsWithCounts(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            readout_data_repo=SQLAlchemyReadoutDataRepository(uow),
            coverage_reader=SQLAlchemyCollectionCoverageQuery(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            step_repo=SQLAlchemyMeltingStepRepository(uow),
            curve_repo=SQLAlchemyMeasuredCurveRepository(uow),
        )

    container.define(ListRunsWithCounts, _list_runs_with_counts)

    # --- Readout Data ---
    def _readout_create(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        run_repo = SQLAlchemyRunRepository(uow)
        guard = DataLockGuard(run_repo)
        return CreateReadoutData(
            uow,
            SQLAlchemyReadoutDataRepository(uow),
            guard,
            c[EventDispatcher],
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            run_repo=run_repo,
        )

    def _readout_query(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(uow, SQLAlchemyReadoutDataRepository(uow))

        return _f

    def _readout_bulk_create(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        run_repo = SQLAlchemyRunRepository(uow)
        guard = DataLockGuard(run_repo)
        return BulkCreateReadoutData(
            uow,
            SQLAlchemyReadoutDataRepository(uow),
            guard,
            c[EventDispatcher],
            molecule_repo=SQLAlchemyMoleculeRepository(uow),
            batch_repo=SQLAlchemyBatchRepository(uow),
            run_repo=run_repo,
            protocol_repo=SQLAlchemyProtocolRepository(uow),
        )

    container.define(CreateReadoutData, _readout_create)
    container.define(BulkCreateReadoutData, _readout_bulk_create)
    container.define(ListReadoutDataByRun, _readout_query(ListReadoutDataByRun))

    container.define(
        ReadoutDataEnrichedReader,
        lambda c: SQLAlchemyReadoutDataEnrichedReader(c[async_sessionmaker]),
    )

    def _readout_enriched(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ListReadoutDataEnriched(
            uow, SQLAlchemyReadoutDataRepository(uow), c[ReadoutDataEnrichedReader]
        )

    container.define(ListReadoutDataEnriched, _readout_enriched)

    # --- Dose Response ---
    def _dose_response_create(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        run_repo = SQLAlchemyRunRepository(uow)
        guard = DataLockGuard(run_repo)
        return CreateDoseResponseCurve(
            uow,
            SQLAlchemyDoseResponseCurveRepository(uow),
            guard,
            c[EventDispatcher],
            run_repo=run_repo,
        )

    def _dose_response_query(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(uow, SQLAlchemyDoseResponseCurveRepository(uow))

        return _f

    container.define(CreateDoseResponseCurve, _dose_response_create)
    container.define(ListDoseResponseByRun, _dose_response_query(ListDoseResponseByRun))
    container.define(GetDoseResponseCurvesBatch, _dose_response_query(GetDoseResponseCurvesBatch))

    container.define(
        DoseResponseEnrichedReader,
        lambda c: SQLAlchemyDoseResponseEnrichedReader(c[async_sessionmaker]),
    )

    def _dose_response_enriched(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ListDoseResponseEnriched(
            uow,
            SQLAlchemyDoseResponseCurveRepository(uow),
            c[DoseResponseEnrichedReader],
            run_repo=SQLAlchemyRunRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
        )

    container.define(ListDoseResponseEnriched, _dose_response_enriched)

    def _fit_curves_on(c: Container, uow: AsyncUnitOfWork) -> FitDoseResponseCurves:
        return FitDoseResponseCurves(
            uow=uow,
            curve_repo=SQLAlchemyDoseResponseCurveRepository(uow),
            curve_fitter=c[CurveFittingService],
            molecules=c[DoseResponseEnrichedReader],
        )

    container.define(
        FitDoseResponseCurves, lambda c: _fit_curves_on(c, AsyncUnitOfWork(c[async_sessionmaker]))
    )

    def _refit_dose_response_curve(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        run_repo = SQLAlchemyRunRepository(uow)
        return RefitDoseResponseCurve(
            uow=uow,
            curve_repo=SQLAlchemyDoseResponseCurveRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            curve_fitter=c[CurveFittingService],
            guard=DataLockGuard(run_repo),
            audit=c[AuditRecordingService],
        )

    container.define(RefitDoseResponseCurve, _refit_dose_response_curve)

    def _refit_dose_response_curve_preview(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return RefitDoseResponseCurvePreview(
            uow=uow,
            curve_repo=SQLAlchemyDoseResponseCurveRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            curve_fitter=c[CurveFittingService],
        )

    container.define(RefitDoseResponseCurvePreview, _refit_dose_response_curve_preview)

    def _classify_dose_response_curve(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ClassifyDoseResponseCurve(
            uow=uow,
            curve_repo=SQLAlchemyDoseResponseCurveRepository(uow),
            audit=c[AuditRecordingService],
        )

    container.define(ClassifyDoseResponseCurve, _classify_dose_response_curve)

    def _get_curve_fitted_layers(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return GetCurveFittedLayers(uow=uow, protocol_repo=SQLAlchemyProtocolRepository(uow))

    container.define(GetCurveFittedLayers, _get_curve_fitted_layers)

    def _get_curve_edit_history(c: Container):
        return GetCurveEditHistory(audit_repository=c[AuditRepository])

    container.define(GetCurveEditHistory, _get_curve_edit_history)

    # --- Plate Map + Fit Curves for Run ---
    container.define(
        PlateMapReader,
        lambda c: SQLAlchemyPlateMapReader(c[async_sessionmaker]),
    )
    container.define(
        CurvePositionReader,
        lambda c: SQLAlchemyCurvePositionReader(c[async_sessionmaker]),
    )

    def _get_plate_map(c: Container):
        return GetPlateMap(reader=c[PlateMapReader])

    container.define(GetPlateMap, _get_plate_map)

    # --- Plate Templates ---
    def _pt_cmd(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(uow, SQLAlchemyPlateTemplateRepository(uow), c[EventDispatcher])

        return _f

    def _pt_query(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(uow, SQLAlchemyPlateTemplateRepository(uow))

        return _f

    container.define(CreatePlateTemplate, _pt_cmd(CreatePlateTemplate))
    container.define(UpdatePlateTemplate, _pt_cmd(UpdatePlateTemplate))
    container.define(DeletePlateTemplate, _pt_cmd(DeletePlateTemplate))
    container.define(GetPlateTemplate, _pt_query(GetPlateTemplate))
    container.define(ListPlateTemplates, _pt_query(ListPlateTemplates))

    # --- Readout Calculation Engine + Plate Setup ---
    def _calc_engine_on(
        c: Container, uow: AsyncUnitOfWork, fit: FitDoseResponseCurves | None
    ) -> ReadoutCalculationEngine:
        """An engine working in ``uow`` (a use case's own, to commit with it)."""
        return ReadoutCalculationEngine(
            uow=uow,
            formula_evaluator=c[FormulaEvaluator],
            plate_normalizer=c[PlateNormalizer],
            replicate_aggregator=c[ReplicateAggregator],
            readout_data_repo=SQLAlchemyReadoutDataRepository(uow),
            run_repo=SQLAlchemyRunRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            dispatcher=c[EventDispatcher],
            fit_dose_response=fit,
            plate_quality=c[PlateQualityCalculator],
            melting_step_repo=SQLAlchemyMeltingStepRepository(uow),
            measured_curve_repo=SQLAlchemyMeasuredCurveRepository(uow),
            batch_repo=SQLAlchemyBatchRepository(uow),
            curve_fitter=c[CurveFittingService],
            curve_repo=SQLAlchemyDoseResponseCurveRepository(uow),
        )

    container.define(
        ReadoutCalculationEngine,
        lambda c: _calc_engine_on(
            c, AsyncUnitOfWork(c[async_sessionmaker]), c[FitDoseResponseCurves]
        ),
    )

    def _recompute_run(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return RecomputeRun(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            calculation_engine=_calc_engine_on(c, uow, _fit_curves_on(c, uow)),
            dispatcher=c[EventDispatcher],
        )

    container.define(RecomputeRun, _recompute_run)

    def _set_up_run_plate(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        resolver = MoleculeResolver(
            SQLAlchemyMoleculeRepository(uow), c[StructureProcessorProtocol]
        )
        return SetUpRunPlate(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            batch_repo=SQLAlchemyBatchRepository(uow),
            molecule_resolver=resolver,
            dispatcher=c[EventDispatcher],
            readout_data_repo=SQLAlchemyReadoutDataRepository(uow),
        )

    container.define(SetUpRunPlate, _set_up_run_plate)

    # `_plate_visibility` is defined further down in this function; closures
    # bind it by the time the container resolves these.
    def _link_run_plate(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return LinkRunPlate(
            uow,
            SQLAlchemyRunRepository(uow),
            SQLAlchemyRegisteredPlateRepository(uow),
            _plate_visibility(c, uow),
            c[EventDispatcher],
        )

    def _unlink_run_plate(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return UnlinkRunPlate(uow, SQLAlchemyRunRepository(uow), c[EventDispatcher])

    container.define(LinkRunPlate, _link_run_plate)
    container.define(UnlinkRunPlate, _unlink_run_plate)

    def _import_run_readouts(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ImportRunReadouts(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            readout_data_repo=SQLAlchemyReadoutDataRepository(uow),
            batch_repo=SQLAlchemyBatchRepository(uow),
            parser=c[TabularParser],
        )

    container.define(ImportRunReadouts, _import_run_readouts)

    # --- Run-file import (long format) ---
    container[InMemoryPreviewStore] = Singleton(lambda: InMemoryPreviewStore())

    def _preview_run_file(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return PreviewRunFile(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            readout_data_repo=SQLAlchemyReadoutDataRepository(uow),
            batch_repo=SQLAlchemyBatchRepository(uow),
            molecule_repo=SQLAlchemyMoleculeRepository(uow),
            preview_store=c[InMemoryPreviewStore],
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            plate_template_repo=SQLAlchemyPlateTemplateRepository(uow),
            parser=c[TabularParser],
            ensure_batch_exists=c[EnsureBatchExists],
        )

    container.define(PreviewRunFile, _preview_run_file)

    def _repreview_run_file(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return RepreviewRunFile(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            readout_data_repo=SQLAlchemyReadoutDataRepository(uow),
            batch_repo=SQLAlchemyBatchRepository(uow),
            molecule_repo=SQLAlchemyMoleculeRepository(uow),
            preview_store=c[InMemoryPreviewStore],
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            plate_template_repo=SQLAlchemyPlateTemplateRepository(uow),
        )

    container.define(RepreviewRunFile, _repreview_run_file)

    def _import_run_file(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ImportRunFile(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            readout_data_repo=SQLAlchemyReadoutDataRepository(uow),
            batch_repo=SQLAlchemyBatchRepository(uow),
            molecule_repo=SQLAlchemyMoleculeRepository(uow),
            preview_store=c[InMemoryPreviewStore],
            plate_template_repo=SQLAlchemyPlateTemplateRepository(uow),
            upload_attachment=c[UploadAttachment],
            dispatcher=c[EventDispatcher],
            calculation_engine=c[ReadoutCalculationEngine],
            ensure_batch_exists=c[EnsureBatchExists],
            plate_repo=SQLAlchemyRegisteredPlateRepository(uow),
            plate_visibility=_plate_visibility(c, uow),
        )

    container.define(ImportRunFile, _import_run_file)

    # --- Summary-file import (wide format) ---
    def _preview_summary_file(c: Container):
        # The use case owns + enters this read UoW (mirrors PreviewRunFile),
        # giving its repos an active session for the request.
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return PreviewSummaryFile(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            parser=c[TabularParser],
        )

    container.define(PreviewSummaryFile, _preview_summary_file)

    def _import_summary_file(c: Container):
        # The use case owns + enters this read UoW for run/protocol/snapshot
        # reads; ``bulk_uc`` resolves its own write UoW (it commits + closes its
        # session), so they are NOT shared.
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ImportSummaryFile(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            readout_repo=SQLAlchemyReadoutDataRepository(uow),
            molecule_repo=SQLAlchemyMoleculeRepository(uow),
            batch_repo=SQLAlchemyBatchRepository(uow),
            parser=c[TabularParser],
            bulk_uc=c[BulkCreateReadoutData],
            upload_attachment=c[UploadAttachment],
            molecule_resolver=MoleculeResolver(
                SQLAlchemyMoleculeRepository(uow), c[StructureProcessorProtocol]
            ),
        )

    container.define(ImportSummaryFile, _import_summary_file)

    def _preview_instrument_file(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return PreviewInstrumentFile(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            readout_repo=SQLAlchemyReadoutDataRepository(uow),
            molecule_repo=SQLAlchemyMoleculeRepository(uow),
            batch_repo=SQLAlchemyBatchRepository(uow),
            readers=c[InstrumentReaders],
        )

    container.define(PreviewInstrumentFile, _preview_instrument_file)

    def _import_instrument_file(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ImportInstrumentFile(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            readout_repo=SQLAlchemyReadoutDataRepository(uow),
            curve_repo=SQLAlchemyMeasuredCurveRepository(uow),
            step_repo=SQLAlchemyMeltingStepRepository(uow),
            batch_repo=SQLAlchemyBatchRepository(uow),
            readers=c[InstrumentReaders],
            attachment_repo=SQLAlchemyAttachmentRepository(uow),
            upload_attachment=c[UploadAttachment],
            calculation_engine=c[ReadoutCalculationEngine],
            dispatcher=c[EventDispatcher],
        )

    container.define(ImportInstrumentFile, _import_instrument_file)

    def _relabel_run_positions(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return RelabelRunPositions(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            readout_repo=SQLAlchemyReadoutDataRepository(uow),
            curve_repo=SQLAlchemyMeasuredCurveRepository(uow),
            batch_repo=SQLAlchemyBatchRepository(uow),
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            calculation_engine=c[ReadoutCalculationEngine],
            dispatcher=c[EventDispatcher],
        )

    container.define(RelabelRunPositions, _relabel_run_positions)

    def _flag_run_outliers(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return FlagRunOutliers(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            readout_repo=SQLAlchemyReadoutDataRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            calculation_engine=_calc_engine_on(c, uow, None),
            curves=RefitCurvesKeepingEdits(
                curve_repo=SQLAlchemyDoseResponseCurveRepository(uow),
                curve_fitter=c[CurveFittingService],
            ),
            dispatcher=c[EventDispatcher],
        )

    container.define(FlagRunOutliers, _flag_run_outliers)

    def _melting_step_uc(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(
                uow=uow,
                run_repo=SQLAlchemyRunRepository(uow),
                protocol_repo=SQLAlchemyProtocolRepository(uow),
                curve_repo=SQLAlchemyMeasuredCurveRepository(uow),
                step_repo=SQLAlchemyMeltingStepRepository(uow),
                audit=c[AuditRecordingService],
                calculation_engine=c[ReadoutCalculationEngine],
            )

        return _f

    container.define(AddMeltingStep, _melting_step_uc(AddMeltingStep))
    container.define(ReviewMeltingStep, _melting_step_uc(ReviewMeltingStep))
    container.define(AssignMeltingStep, _melting_step_uc(AssignMeltingStep))
    container.define(AcceptMeltingSteps, _melting_step_uc(AcceptMeltingSteps))

    def _get_melting_analysis(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return GetMeltingAnalysis(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            step_repo=SQLAlchemyMeltingStepRepository(uow),
            curve_repo=SQLAlchemyMeasuredCurveRepository(uow),
            runs=SQLAlchemyTransitionRunsReader(uow),
        )

    container.define(GetMeltingAnalysis, _get_melting_analysis)

    def _get_peak_candidates(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return GetPeakCandidates(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            curve_repo=SQLAlchemyMeasuredCurveRepository(uow),
            detection=c[PeakDetectionService],
        )

    container.define(GetPeakCandidates, _get_peak_candidates)
    container.define(
        ListInstrumentFileFormats,
        lambda c: ListInstrumentFileFormats(readers=c[InstrumentReaders]),
    )

    def _resolve_layout_file(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ResolveLayoutFile(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            molecule_repo=SQLAlchemyMoleculeRepository(uow),
            batch_repo=SQLAlchemyBatchRepository(uow),
            parser=c[TabularParser],
        )

    container.define(ResolveLayoutFile, _resolve_layout_file)

    def _resolve_position_labels(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ResolvePositionLabels(
            uow=uow,
            run_repo=SQLAlchemyRunRepository(uow),
            molecule_repo=SQLAlchemyMoleculeRepository(uow),
            batch_repo=SQLAlchemyBatchRepository(uow),
        )

    container.define(ResolvePositionLabels, _resolve_position_labels)

    def _get_run_curves(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return GetRunCurves(
            uow=uow,
            curve_repo=SQLAlchemyMeasuredCurveRepository(uow),
            plate_map_reader=c[PlateMapReader],
            derivative=c[CurveDerivativeService],
        )

    container.define(GetRunCurves, _get_run_curves)

    def _find_curve_positions(c: Container):
        return FindCurvePositions(reader=c[CurvePositionReader])

    container.define(FindCurvePositions, _find_curve_positions)

    def _get_measured_curves_batch(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return GetMeasuredCurvesBatch(
            uow=uow,
            curve_repo=SQLAlchemyMeasuredCurveRepository(uow),
            derivative=c[CurveDerivativeService],
        )

    container.define(GetMeasuredCurvesBatch, _get_measured_curves_batch)

    def _preview_summary_import(c: Container):
        # Dry-run forecast: owns + enters its own read UoW (no bulk_uc, no
        # writes). Mirrors ``_import_summary_file`` minus the bulk write path.
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return PreviewSummaryImport(
            run_repo=SQLAlchemyRunRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            readout_repo=SQLAlchemyReadoutDataRepository(uow),
            molecule_repo=SQLAlchemyMoleculeRepository(uow),
            batch_repo=SQLAlchemyBatchRepository(uow),
            parser=c[TabularParser],
            uow=uow,
            molecule_resolver=MoleculeResolver(
                SQLAlchemyMoleculeRepository(uow), c[StructureProcessorProtocol]
            ),
        )

    container.define(PreviewSummaryImport, _preview_summary_import)

    # --- Run import templates (CRUD) ---
    def _run_import_template_cmd(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(uow, SQLAlchemyRunImportTemplateRepository(uow), c[EventDispatcher])

        return _f

    def _list_run_import_templates(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ListRunImportTemplates(uow, SQLAlchemyRunImportTemplateRepository(uow))

    container.define(CreateRunImportTemplate, _run_import_template_cmd(CreateRunImportTemplate))
    container.define(UpdateRunImportTemplate, _run_import_template_cmd(UpdateRunImportTemplate))
    container.define(DeleteRunImportTemplate, _run_import_template_cmd(DeleteRunImportTemplate))
    container.define(ListRunImportTemplates, _list_run_import_templates)

    def _cross_protocol_resolver(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return CrossProtocolResolver(
            uow=uow,
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            readout_data_repo=SQLAlchemyReadoutDataRepository(uow),
        )

    container.define(CrossProtocolResolver, _cross_protocol_resolver)

    def _condition_grouping_service(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ConditionGroupingService(
            uow=uow,
            readout_data_repo=SQLAlchemyReadoutDataRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
        )

    container.define(ConditionGroupingService, _condition_grouping_service)

    # --- Registered Plates ---
    def _reg_plate_cmd(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(uow, SQLAlchemyRegisteredPlateRepository(uow), c[EventDispatcher])

        return _f

    def _plate_visibility(c: Container, uow: AsyncUnitOfWork) -> PlateVisibilityService:
        # Loan repo wired uniformly across this section (Task 7 / spec §5):
        # only GetPlate/ListPlates/ListChildren actually consume a borrowed
        # set, but the arg is inert for the write paths below (they never
        # call borrowed_plate_ids or pass a non-default `borrowed` to
        # can_view) — one shape for the whole section beats a special case.
        return PlateVisibilityService(c[OrgDirectoryPort], SQLAlchemyPlateLoanRepository(uow))

    def _reg_plate_query_with_visibility(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            visibility = _plate_visibility(c, uow)
            return uc_cls(uow, SQLAlchemyRegisteredPlateRepository(uow), visibility)

        return _f

    def _reg_plate_cmd_with_visibility(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            visibility = _plate_visibility(c, uow)
            return uc_cls(
                uow, SQLAlchemyRegisteredPlateRepository(uow), c[EventDispatcher], visibility
            )

        return _f

    def _map_wells(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        visibility = _plate_visibility(c, uow)
        return MapWells(
            uow,
            SQLAlchemyRegisteredPlateRepository(uow),
            SQLAlchemyBatchRepository(uow),
            c[EventDispatcher],
            visibility,
        )

    container.define(RegisterPlate, _reg_plate_cmd(RegisterPlate))
    container.define(UpdatePlate, _reg_plate_cmd_with_visibility(UpdatePlate))
    container.define(MapWells, _map_wells)
    container.define(ChangeStatus, _reg_plate_cmd_with_visibility(ChangeStatus))
    container.define(DerivePlate, _reg_plate_cmd_with_visibility(DerivePlate))
    container.define(GetPlate, _reg_plate_query_with_visibility(GetPlate))
    container.define(ListPlates, _reg_plate_query_with_visibility(ListPlates))
    container.define(ListChildren, _reg_plate_query_with_visibility(ListChildren))

    def _export_plate_layout(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        visibility = _plate_visibility(c, uow)
        return ExportPlateLayout(
            uow,
            SQLAlchemyRegisteredPlateRepository(uow),
            SQLAlchemyBatchRepository(uow),
            visibility,
        )

    container.define(ExportPlateLayout, _export_plate_layout)
    container.define(DeletePlate, _reg_plate_cmd_with_visibility(DeletePlate))

    # --- Plate Read Model ---
    container.define(
        PlateReadModelService,
        lambda c: SQLAlchemyPlateReadModelService(c[async_sessionmaker]),
    )

    # --- Visualization workbench ---
    container.define(
        VisualizationDatasetReader,
        lambda c: SQLAlchemyVisualizationDatasetReader(c[async_sessionmaker]),
    )
    container.define(
        GetVisualizationDataset,
        lambda c: GetVisualizationDataset(
            reader=c[VisualizationDatasetReader], activity_reader=c[ProtocolActivityReader]
        ),
    )
    container.define(
        GetRunRowCounts,
        lambda c: GetRunRowCounts(reader=c[VisualizationDatasetReader]),
    )
    container.define(
        MatchSubstructure,
        lambda c: MatchSubstructure(SQLAlchemySubstructureMatcher(c[async_sessionmaker])),
    )

    # --- Screening Read Models ---
    container.define(
        ProtocolActivityReader,
        lambda c: SQLAlchemyProtocolActivityReader(c[async_sessionmaker]),
    )
    container.define(
        GetProtocolActivitySummary,
        lambda c: GetProtocolActivitySummary(reader=c[ProtocolActivityReader]),
    )

    container.define(
        CompoundCurvesReader,
        lambda c: SQLAlchemyCompoundCurvesReader(c[async_sessionmaker]),
    )

    def _get_compound_curves(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return GetCompoundCurves(
            reader=c[CompoundCurvesReader],
            uow=uow,
            protocol_repo=SQLAlchemyProtocolRepository(uow),
        )

    container.define(GetCompoundCurves, _get_compound_curves)

    container.define(
        ProtocolStatsReader,
        lambda c: SQLAlchemyProtocolStatsReader(c[async_sessionmaker]),
    )
    container.define(
        GetProtocolStats,
        lambda c: GetProtocolStats(reader=c[ProtocolStatsReader]),
    )
    container.define(
        GetProtocolPlateQcAverages,
        lambda c: GetProtocolPlateQcAverages(reader=c[ProtocolStatsReader]),
    )

    # --- Molecule Activity Service ---
    def _molecule_activity_service(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return MoleculeActivityService(
            uow=uow,
            readout_repo=SQLAlchemyReadoutDataRepository(uow),
            curve_repo=SQLAlchemyDoseResponseCurveRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            run_repo=SQLAlchemyRunRepository(uow),
        )

    container.define(MoleculeActivityService, _molecule_activity_service)

    def _get_molecule_activity_detail(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return GetMoleculeActivityDetail(
            uow=uow,
            curve_repo=SQLAlchemyDoseResponseCurveRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            run_repo=SQLAlchemyRunRepository(uow),
        )

    container.define(GetMoleculeActivityDetail, _get_molecule_activity_detail)

    def _get_molecule_test_counts(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return GetMoleculeTestCounts(
            uow=uow,
            dr_curve_repo=SQLAlchemyDoseResponseCurveRepository(uow),
        )

    container.define(GetMoleculeTestCounts, _get_molecule_test_counts)

    # --- Suggestions from the method (off unless ASSAY_CLASSIFIER_URL is set; tests
    # turn them on with create_container(overrides={MethodReader: stub})) ---
    classifier = AssayClassifierSettings()
    if classifier.url:
        container.define(
            MethodReader,
            Singleton(lambda c: HttpMethodReader(c[httpx.AsyncClient], classifier)),
        )
    container.define(
        SuggestFromMethod,
        Singleton(
            lambda c: SuggestFromMethod(
                c[MethodReader] if MethodReader in c.defined_types else None
            )
        ),
    )

    # --- Ontology Search & Annotations ---
    container.define(BioPortalClient, lambda c: BioPortalClient(c[SecretProvider]))
    container.define(SearchOntology, lambda c: SearchOntology(c[BioPortalClient]))
    container.define(
        ListOntologyDescendants, lambda c: ListOntologyDescendants(c[BioPortalClient])
    )

    def _list_terms_in_use(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ListTermsInUse(
            uow, SQLAlchemyProtocolRepository(uow), SQLAlchemyNamingLabelRepository(uow)
        )

    container.define(ListTermsInUse, _list_terms_in_use)

    def _set_ontology_annotation(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return SetOntologyAnnotation(
            uow, SQLAlchemyProtocolRepository(uow), c[EventDispatcher], names=_name_service(uow)
        )

    def _remove_ontology_annotation(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return RemoveOntologyAnnotation(
            uow, SQLAlchemyProtocolRepository(uow), c[EventDispatcher], names=_name_service(uow)
        )

    container.define(SetOntologyAnnotation, _set_ontology_annotation)
    container.define(RemoveOntologyAnnotation, _remove_ontology_annotation)

    # --- Admin Hard-Delete Registry (Tier 1) ---
    register_admin_delete(
        entity_type="protocol",
        table="protocols",
        label_field="name",
    )
    register_admin_delete(
        entity_type="run",
        table="runs",
        label_field="notes",
    )
    register_admin_delete(
        entity_type="plate_template",
        table="plate_templates",
        label_field="name",
    )
    register_admin_delete(
        entity_type="run_import_template",
        table="run_import_templates",
        label_field="name",
    )


def build_screening_admin_repos(uow) -> dict:
    """Build the repo map for screening Tier-1 admin deletes."""
    from cellar.application.admin._adapter import RepoAdapter

    return {
        "protocol": RepoAdapter(SQLAlchemyProtocolRepository(uow), find="find_by_id_in_workspace"),
        "run": RepoAdapter(SQLAlchemyRunRepository(uow), find="find_by_id_in_workspace"),
        "plate_template": RepoAdapter(
            SQLAlchemyPlateTemplateRepository(uow), find="find_by_id_in_workspace"
        ),
        "run_import_template": RepoAdapter(
            SQLAlchemyRunImportTemplateRepository(uow), find="find_by_id_in_workspace"
        ),
    }
