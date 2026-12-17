"""Research organization bindings: projects, members, molecule-project,
collections, saved searches, execute search.
"""

from __future__ import annotations

from lagom import Container, Singleton
from sqlalchemy.ext.asyncio import async_sessionmaker

from cellar.application.admin.admin_delete_registry import register_admin_delete
from cellar.application.audit.audit_recording_service import AuditRecordingService
from cellar.application.chemical_registration.molecule_reader import MoleculeReader
from cellar.application.chemical_registration.protocols import StructureProcessorProtocol
from cellar.application.research_organization.add_campaign_channel import AddCampaignChannel
from cellar.application.research_organization.add_campaign_stage import AddCampaignStage
from cellar.application.research_organization.add_result_row import AddResultRow
from cellar.application.research_organization.add_results_from_campaign import (
    AddResultsFromCampaign as AddResultsFromCampaignUC,
)
from cellar.application.research_organization.add_results_from_collection import (
    AddResultsFromCollection as AddResultsFromCollectionUC,
)
from cellar.application.research_organization.add_results_from_runs import (
    AddResultsFromRuns as AddResultsFromRunsUC,
)
from cellar.application.research_organization.archive_project import ArchiveProject
from cellar.application.research_organization.bulk_add_to_collection import BulkAddToCollection
from cellar.application.research_organization.campaign_collection_coverage import (
    GetCampaignCollectionCoverage,
    GetCampaignCollectionGap,
)
from cellar.application.research_organization.campaign_scientist_reader import (
    CampaignScientistReader,
)
from cellar.application.research_organization.change_owner import (
    ChangeCollectionOwner,
    ChangeProjectOwner,
)
from cellar.application.research_organization.close_campaign import CloseCampaign
from cellar.application.research_organization.collection_import_templates import (
    CreateCollectionImportTemplate,
    DeleteCollectionImportTemplate,
    ListCollectionImportTemplates,
    UpdateCollectionImportTemplate,
)
from cellar.application.research_organization.collection_membership import (
    AddMoleculesToCollection,
    ListCollectionMolecules,
    RemoveMoleculesFromCollection,
)
from cellar.application.research_organization.compose_collections import ComposeCollections
from cellar.application.research_organization.count_search import CountSearch
from cellar.application.research_organization.create_campaign import (
    CreateCampaign as CreateCampaignUC,
)
from cellar.application.research_organization.create_collection import CreateCollection
from cellar.application.research_organization.create_project import CreateProject
from cellar.application.research_organization.create_saved_search import CreateSavedSearch
from cellar.application.research_organization.delete_collection import DeleteCollection
from cellar.application.research_organization.delete_saved_search import DeleteSavedSearch
from cellar.application.research_organization.execute_search import ExecuteSearch
from cellar.application.research_organization.get_campaign import GetCampaign
from cellar.application.research_organization.get_collection import (
    GetCollection,
    ListCollections,
)
from cellar.application.research_organization.get_collections_for_molecule import (
    ListCollectionsForMolecule,
)
from cellar.application.research_organization.get_project import GetProject, ListProjects
from cellar.application.research_organization.get_project_scope_stats import (
    GetProjectScopeStats,
)
from cellar.application.research_organization.get_published_campaign import GetPublishedCampaign
from cellar.application.research_organization.get_result_note_history import (
    GetResultNoteHistory,
)
from cellar.application.research_organization.get_saved_search import (
    GetSavedSearch,
    ListSavedSearches,
)
from cellar.application.research_organization.list_campaign_results import (
    ListCampaignResults,
)
from cellar.application.research_organization.list_campaigns import ListCampaigns
from cellar.application.research_organization.manage_campaign_collections import (
    AddCampaignCollection,
    RemoveCampaignCollection,
)
from cellar.application.research_organization.manage_molecule_projects import (
    AddMoleculesToProject,
    ListMoleculeProjects,
    RemoveMoleculeFromProject,
)
from cellar.application.research_organization.manage_project_members import (
    AddProjectMember,
    ListProjectMembers,
    RemoveProjectMember,
    UpdateProjectMemberRole,
)
from cellar.application.research_organization.mirror_protocol_channels import (
    MirrorProtocolChannels,
)
from cellar.application.research_organization.override_result_cell import OverrideResultCell
from cellar.application.research_organization.preview_run_import import PreviewRunImport
from cellar.application.research_organization.project_links import ProjectAccess
from cellar.application.research_organization.recompute_channel import RecomputeChannel
from cellar.application.research_organization.refresh_campaign_from_sources import (
    RefreshFromSources,
)
from cellar.application.research_organization.release_campaign import ReleaseCampaign
from cellar.application.research_organization.release_collection import ReleaseCollection
from cellar.application.research_organization.remove_campaign_channel import RemoveCampaignChannel
from cellar.application.research_organization.remove_campaign_stage import RemoveCampaignStage
from cellar.application.research_organization.remove_result_row import RemoveResultRow
from cellar.application.research_organization.remove_run_from_stage import RemoveRunFromStage
from cellar.application.research_organization.reopen_campaign import ReopenCampaign
from cellar.application.research_organization.saved_visualizations import (
    CreateSavedVisualization,
    DeleteSavedVisualization,
    GetSavedVisualization,
    ListSavedVisualizations,
    UpdateSavedVisualization,
)
from cellar.application.research_organization.search_reference_resolution import (
    SearchReferenceResolver,
)
from cellar.application.research_organization.set_campaign_management import (
    SetCampaignManagement,
)
from cellar.application.research_organization.set_cell_qc_verdicts import SetCellQcVerdicts
from cellar.application.research_organization.set_collection_management import (
    SetCollectionManagement,
)
from cellar.application.research_organization.set_result_notes import SetResultNotes
from cellar.application.research_organization.set_stage_override import SetStageOverride
from cellar.application.research_organization.supersede_campaign import (
    SupersedeCampaign as SupersedeCampaignUC,
)
from cellar.application.research_organization.update_campaign_channel import UpdateCampaignChannel
from cellar.application.research_organization.update_campaign_metadata import (
    UpdateCampaignMetadata,
)
from cellar.application.research_organization.update_campaign_stage import UpdateCampaignStage
from cellar.application.research_organization.update_collection import UpdateCollection
from cellar.application.research_organization.update_project import UpdateProject
from cellar.application.research_organization.update_saved_search import UpdateSavedSearch
from cellar.application.screening.molecule_activity_service import MoleculeActivityService
from cellar.application.shared.molecule_resolver import MoleculeResolver
from cellar.application.shared.org_directory import OrgDirectoryPort
from cellar.application.visualization.dataset_reader import VisualizationDatasetReader
from cellar.domain.audit_compliance.repository import AuditRepository
from cellar.domain.research_organization.repository import (
    CampaignRepository,
    CollectionImportTemplateRepository,
)
from cellar.infrastructure.messaging.event_dispatcher import EventDispatcher
from cellar.infrastructure.persistence.sqlalchemy.chemical_registration.molecule_repository import (  # noqa: E501
    SQLAlchemyMoleculeRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.inventory.batch_repository import (
    SQLAlchemyBatchRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.research_organization.campaign_identity import (
    SQLAlchemyCampaignIdentityReader,
)
from cellar.infrastructure.persistence.sqlalchemy.research_organization.campaign_repository import (  # noqa: E501
    SQLAlchemyCampaignRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.research_organization.campaign_scientist_reader import (  # noqa: E501
    SQLAlchemyCampaignScientistReader,
)
from cellar.infrastructure.persistence.sqlalchemy.research_organization.collection_import_template_repository import (  # noqa: E501
    SQLAlchemyCollectionImportTemplateRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.research_organization.collection_repository import (  # noqa: E501
    SQLAlchemyCollectionRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.research_organization.column_candidate_query import (  # noqa: E501
    SQLAlchemyColumnCandidateQuery,
)
from cellar.infrastructure.persistence.sqlalchemy.research_organization.project_member_repository import (  # noqa: E501
    SQLAlchemyProjectMemberRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.research_organization.project_repository import (
    SQLAlchemyProjectRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.research_organization.saved_search_repository import (  # noqa: E501
    SQLAlchemySavedSearchRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.research_organization.saved_visualization_repository import (  # noqa: E501
    SQLAlchemySavedVisualizationRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.coverage_query import (
    SQLAlchemyCollectionCoverageQuery,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.dose_response_curve_repository import (  # noqa: E501
    SQLAlchemyDoseResponseCurveRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.protocol_repository import (
    SQLAlchemyProtocolRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.readout_data_repository import (
    SQLAlchemyReadoutDataRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.screening_assay.run_repository import (
    SQLAlchemyRunRepository,
)
from cellar.infrastructure.persistence.unit_of_work import AsyncUnitOfWork


def register_research_organization(container: Container) -> None:
    # Force cascade rules to register at DI bootstrap.
    import cellar.infrastructure.cascade.rules_research_organization  # noqa: F401

    # --- Projects ---
    def _project_cmd(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(uow, SQLAlchemyProjectRepository(uow), c[EventDispatcher])

        return _f

    def _project_query(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(uow, SQLAlchemyProjectRepository(uow))

        return _f

    def _create_project(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return CreateProject(
            uow,
            SQLAlchemyProjectRepository(uow),
            c[EventDispatcher],
            member_repo=SQLAlchemyProjectMemberRepository(uow),
        )

    def _change_project_owner(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ChangeProjectOwner(
            uow, SQLAlchemyProjectRepository(uow), c[EventDispatcher], c[OrgDirectoryPort]
        )

    container.define(CreateProject, _create_project)
    container.define(ChangeProjectOwner, _change_project_owner)
    container.define(UpdateProject, _project_cmd(UpdateProject))
    container.define(ArchiveProject, _project_cmd(ArchiveProject))
    container.define(GetProject, _project_query(GetProject))
    container.define(ListProjects, _project_query(ListProjects))
    container.define(GetProjectScopeStats, _project_query(GetProjectScopeStats))

    # --- Project members ---
    def _member_cmd(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(
                uow,
                SQLAlchemyProjectRepository(uow),
                SQLAlchemyProjectMemberRepository(uow),
                c[EventDispatcher],
            )

        return _f

    def _member_query(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(
                uow,
                SQLAlchemyProjectRepository(uow),
                SQLAlchemyProjectMemberRepository(uow),
            )

        return _f

    container.define(AddProjectMember, _member_cmd(AddProjectMember))
    container.define(RemoveProjectMember, _member_cmd(RemoveProjectMember))
    container.define(UpdateProjectMemberRole, _member_cmd(UpdateProjectMemberRole))
    container.define(ListProjectMembers, _member_query(ListProjectMembers))

    # --- Molecule-project association ---
    def _mol_project_cmd(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(
                uow,
                SQLAlchemyProjectRepository(uow),
                SQLAlchemyMoleculeRepository(uow),
                SQLAlchemyProjectMemberRepository(uow),
                c[EventDispatcher],
            )

        return _f

    def _add_molecules_to_project(c: Container) -> AddMoleculesToProject:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        mol_repo = SQLAlchemyMoleculeRepository(uow)
        return AddMoleculesToProject(
            uow,
            MoleculeResolver(mol_repo, c[StructureProcessorProtocol]),
            mol_repo,
            ProjectAccess(
                SQLAlchemyProjectRepository(uow), SQLAlchemyProjectMemberRepository(uow)
            ),
            c[EventDispatcher],
        )

    container.define(AddMoleculesToProject, _add_molecules_to_project)
    container.define(RemoveMoleculeFromProject, _mol_project_cmd(RemoveMoleculeFromProject))

    def _list_mol_projects(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ListMoleculeProjects(uow, SQLAlchemyMoleculeRepository(uow))

    container.define(ListMoleculeProjects, _list_mol_projects)

    # --- Collections ---
    def _collection_cmd(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(uow, SQLAlchemyCollectionRepository(uow), c[EventDispatcher])

        return _f

    def _collection_query(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(uow, SQLAlchemyCollectionRepository(uow))

        return _f

    def _delete_collection(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return DeleteCollection(uow, SQLAlchemyCollectionRepository(uow), c[EventDispatcher])

    def _create_collection(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return CreateCollection(
            uow,
            SQLAlchemyCollectionRepository(uow),
            c[EventDispatcher],
            MoleculeResolver(SQLAlchemyMoleculeRepository(uow), c[StructureProcessorProtocol]),
            org_directory=c[OrgDirectoryPort],
        )

    def _change_collection_owner(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ChangeCollectionOwner(
            uow, SQLAlchemyCollectionRepository(uow), c[EventDispatcher], c[OrgDirectoryPort]
        )

    def _set_collection_management(c: Container) -> SetCollectionManagement:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return SetCollectionManagement(
            uow=uow,
            collection_repo=SQLAlchemyCollectionRepository(uow),
            dispatcher=c[EventDispatcher],
        )

    def _release_collection(c: Container) -> ReleaseCollection:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ReleaseCollection(
            uow=uow,
            collection_repo=SQLAlchemyCollectionRepository(uow),
            dispatcher=c[EventDispatcher],
        )

    container.define(CreateCollection, _create_collection)
    container.define(ChangeCollectionOwner, _change_collection_owner)
    container.define(SetCollectionManagement, _set_collection_management)
    container.define(ReleaseCollection, _release_collection)
    container.define(ComposeCollections, _collection_cmd(ComposeCollections))
    container.define(UpdateCollection, _collection_cmd(UpdateCollection))
    container.define(DeleteCollection, _delete_collection)
    container.define(GetCollection, _collection_query(GetCollection))
    container.define(ListCollections, _collection_query(ListCollections))
    container.define(ListCollectionMolecules, _collection_query(ListCollectionMolecules))
    container.define(ListCollectionsForMolecule, _collection_query(ListCollectionsForMolecule))

    def _add_molecules(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        resolver = MoleculeResolver(
            SQLAlchemyMoleculeRepository(uow), c[StructureProcessorProtocol]
        )
        return AddMoleculesToCollection(
            uow,
            SQLAlchemyCollectionRepository(uow),
            resolver,
            c[EventDispatcher],
        )

    def _remove_molecules(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return RemoveMoleculesFromCollection(
            uow,
            SQLAlchemyCollectionRepository(uow),
            c[EventDispatcher],
        )

    container.define(AddMoleculesToCollection, _add_molecules)
    container.define(RemoveMoleculesFromCollection, _remove_molecules)

    # --- Collection Import Templates (CRUD) ---
    def _collection_import_template_repo(c: Container) -> CollectionImportTemplateRepository:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return SQLAlchemyCollectionImportTemplateRepository(uow)

    container.define(CollectionImportTemplateRepository, _collection_import_template_repo)

    def _collection_import_template_cmd(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(
                uow,
                SQLAlchemyCollectionImportTemplateRepository(uow),
                c[EventDispatcher],
            )

        return _f

    def _list_collection_import_templates(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ListCollectionImportTemplates(
            uow, SQLAlchemyCollectionImportTemplateRepository(uow)
        )

    container.define(
        CreateCollectionImportTemplate,
        _collection_import_template_cmd(CreateCollectionImportTemplate),
    )
    container.define(
        UpdateCollectionImportTemplate,
        _collection_import_template_cmd(UpdateCollectionImportTemplate),
    )
    container.define(
        DeleteCollectionImportTemplate,
        _collection_import_template_cmd(DeleteCollectionImportTemplate),
    )
    container.define(ListCollectionImportTemplates, _list_collection_import_templates)

    # --- BulkAddToCollection — SINGLETON (stash dict lives on the instance) ---
    # The in-memory preview-id stash for unregistered rows lives on
    # ``self._stash``. Binding transiently would lose the stash between the
    # preview POST and the handoff GET. The use case enters/exits a fresh
    # ``async with self._uow`` per call, so a process-stable instance is safe
    # as long as concurrent calls don't collide on the shared UoW session —
    # acceptable for a low-traffic wizard endpoint.
    def _bulk_add_to_collection(c: Container) -> BulkAddToCollection:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        molecule_repo = SQLAlchemyMoleculeRepository(uow)
        resolver = MoleculeResolver(molecule_repo, c[StructureProcessorProtocol])
        return BulkAddToCollection(
            uow,
            resolver,
            SQLAlchemyCollectionRepository(uow),
            molecule_repo,
            SQLAlchemyCollectionImportTemplateRepository(uow),
        )

    container[BulkAddToCollection] = Singleton(_bulk_add_to_collection)

    # --- Saved Searches ---
    def _ss_cmd(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(uow, SQLAlchemySavedSearchRepository(uow), c[EventDispatcher])

        return _f

    def _ss_query(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return uc_cls(uow, SQLAlchemySavedSearchRepository(uow))

        return _f

    def _delete_saved_search(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return DeleteSavedSearch(uow, SQLAlchemySavedSearchRepository(uow), c[EventDispatcher])

    container.define(CreateSavedSearch, _ss_cmd(CreateSavedSearch))
    container.define(UpdateSavedSearch, _ss_cmd(UpdateSavedSearch))
    container.define(DeleteSavedSearch, _delete_saved_search)
    container.define(GetSavedSearch, _ss_query(GetSavedSearch))
    container.define(ListSavedSearches, _ss_query(ListSavedSearches))

    # --- Saved Visualizations ---
    def _saved_visualization(uc_cls: type):
        def _f(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            members = SQLAlchemyProjectMemberRepository(uow)
            return uc_cls(
                uow,
                SQLAlchemySavedVisualizationRepository(uow),
                members,
                ProjectAccess(SQLAlchemyProjectRepository(uow), members),
                c[VisualizationDatasetReader],
                c[EventDispatcher],
            )

        return _f

    for uc_cls in (
        CreateSavedVisualization,
        UpdateSavedVisualization,
        DeleteSavedVisualization,
        GetSavedVisualization,
        ListSavedVisualizations,
    ):
        container.define(uc_cls, _saved_visualization(uc_cls))

    # --- Execute Search ---
    def _search_reference_resolver(c: Container) -> SearchReferenceResolver:
        return SearchReferenceResolver(c[StructureProcessorProtocol])

    def _execute_search(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ExecuteSearch(
            uow,
            c[MoleculeReader],
            SQLAlchemySavedSearchRepository(uow),
            activity_service=MoleculeActivityService(
                uow=uow,
                readout_repo=SQLAlchemyReadoutDataRepository(uow),
                curve_repo=SQLAlchemyDoseResponseCurveRepository(uow),
                protocol_repo=SQLAlchemyProtocolRepository(uow),
                run_repo=SQLAlchemyRunRepository(uow),
            ),
            reference_resolver=_search_reference_resolver(c),
        )

    container.define(ExecuteSearch, _execute_search)

    # --- Count Search (live "Search N compounds" preview) ---
    def _count_search(c: Container):
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return CountSearch(
            uow,
            c[MoleculeReader],
            SQLAlchemySavedSearchRepository(uow),
            reference_resolver=_search_reference_resolver(c),
        )

    container.define(CountSearch, _count_search)

    # --- Campaigns ---
    def _column_candidate_query(c: Container) -> SQLAlchemyColumnCandidateQuery:
        return SQLAlchemyColumnCandidateQuery(c[async_sessionmaker])

    container.define(SQLAlchemyColumnCandidateQuery, _column_candidate_query)

    def _campaign_repo(c: Container) -> SQLAlchemyCampaignRepository:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return SQLAlchemyCampaignRepository(uow)

    container.define(SQLAlchemyCampaignRepository, _campaign_repo)

    def _campaign_repo_protocol(c: Container) -> CampaignRepository:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return SQLAlchemyCampaignRepository(uow)  # type: ignore[return-value]

    container.define(CampaignRepository, _campaign_repo_protocol)

    def _create_campaign(c: Container) -> CreateCampaignUC:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return CreateCampaignUC(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            dispatcher=c[EventDispatcher],
        )

    def _add_results_from_collection(c: Container) -> AddResultsFromCollectionUC:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return AddResultsFromCollectionUC(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            collection_repo=SQLAlchemyCollectionRepository(uow),
            query=c[SQLAlchemyColumnCandidateQuery],
            dispatcher=c[EventDispatcher],
        )

    def _add_results_from_campaign(c: Container) -> AddResultsFromCampaignUC:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return AddResultsFromCampaignUC(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            query=c[SQLAlchemyColumnCandidateQuery],
            dispatcher=c[EventDispatcher],
        )

    def _add_results_from_runs(c: Container) -> AddResultsFromRunsUC:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return AddResultsFromRunsUC(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            run_repo=SQLAlchemyRunRepository(uow),
            query=c[SQLAlchemyColumnCandidateQuery],
            dispatcher=c[EventDispatcher],
        )

    def _preview_run_import(c: Container) -> PreviewRunImport:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return PreviewRunImport(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            run_repo=SQLAlchemyRunRepository(uow),
            molecule_repo=SQLAlchemyMoleculeRepository(uow),
            query=c[SQLAlchemyColumnCandidateQuery],
        )

    def _add_channel(c: Container) -> AddCampaignChannel:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return AddCampaignChannel(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            query=c[SQLAlchemyColumnCandidateQuery],
            dispatcher=c[EventDispatcher],
        )

    def _update_channel(c: Container) -> UpdateCampaignChannel:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return UpdateCampaignChannel(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            query=c[SQLAlchemyColumnCandidateQuery],
            dispatcher=c[EventDispatcher],
        )

    def _remove_channel(c: Container) -> RemoveCampaignChannel:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return RemoveCampaignChannel(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            dispatcher=c[EventDispatcher],
        )

    def _add_stage(c: Container) -> AddCampaignStage:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return AddCampaignStage(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            dispatcher=c[EventDispatcher],
        )

    def _update_stage(c: Container) -> UpdateCampaignStage:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return UpdateCampaignStage(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            dispatcher=c[EventDispatcher],
        )

    def _remove_stage(c: Container) -> RemoveCampaignStage:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return RemoveCampaignStage(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            dispatcher=c[EventDispatcher],
        )

    def _remove_run_from_stage(c: Container) -> RemoveRunFromStage:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return RemoveRunFromStage(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            query=c[SQLAlchemyColumnCandidateQuery],
            dispatcher=c[EventDispatcher],
        )

    def _set_stage_override(c: Container) -> SetStageOverride:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return SetStageOverride(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            dispatcher=c[EventDispatcher],
        )

    def _set_cell_qc_verdicts(c: Container) -> SetCellQcVerdicts:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return SetCellQcVerdicts(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            identity_reader=SQLAlchemyCampaignIdentityReader(uow),
            dispatcher=c[EventDispatcher],
        )

    def _mirror_protocol_channels(c: Container) -> MirrorProtocolChannels:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return MirrorProtocolChannels(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            query=c[SQLAlchemyColumnCandidateQuery],
            dispatcher=c[EventDispatcher],
        )

    def _set_result_notes(c: Container) -> SetResultNotes:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return SetResultNotes(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            audit=c[AuditRecordingService],
            dispatcher=c[EventDispatcher],
        )

    def _get_result_note_history(c: Container) -> GetResultNoteHistory:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return GetResultNoteHistory(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            audit_repository=c[AuditRepository],
        )

    def _override_cell(c: Container) -> OverrideResultCell:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return OverrideResultCell(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            dispatcher=c[EventDispatcher],
        )

    def _add_result_row(c: Container) -> AddResultRow:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return AddResultRow(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            query=c[SQLAlchemyColumnCandidateQuery],
            dispatcher=c[EventDispatcher],
        )

    def _remove_result_row(c: Container) -> RemoveResultRow:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return RemoveResultRow(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            dispatcher=c[EventDispatcher],
        )

    def _recompute_channel(c: Container) -> RecomputeChannel:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return RecomputeChannel(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            query=c[SQLAlchemyColumnCandidateQuery],
            dispatcher=c[EventDispatcher],
        )

    def _update_campaign_metadata(c: Container) -> UpdateCampaignMetadata:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return UpdateCampaignMetadata(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            dispatcher=c[EventDispatcher],
        )

    def _refresh(c: Container) -> RefreshFromSources:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return RefreshFromSources(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            query=c[SQLAlchemyColumnCandidateQuery],
            dispatcher=c[EventDispatcher],
        )

    def _close_campaign(c: Container) -> CloseCampaign:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return CloseCampaign(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            query=c[SQLAlchemyColumnCandidateQuery],
            dispatcher=c[EventDispatcher],
        )

    def _reopen_campaign(c: Container) -> ReopenCampaign:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ReopenCampaign(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            dispatcher=c[EventDispatcher],
        )

    def _set_campaign_management(c: Container) -> SetCampaignManagement:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return SetCampaignManagement(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            dispatcher=c[EventDispatcher],
        )

    def _release_campaign(c: Container) -> ReleaseCampaign:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ReleaseCampaign(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            dispatcher=c[EventDispatcher],
        )

    def _supersede(c: Container) -> SupersedeCampaignUC:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return SupersedeCampaignUC(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            dispatcher=c[EventDispatcher],
        )

    def _get_published(c: Container) -> GetPublishedCampaign:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return GetPublishedCampaign(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            project_repo=SQLAlchemyProjectRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
            molecule_repo=SQLAlchemyMoleculeRepository(uow),
            batch_repo=SQLAlchemyBatchRepository(uow),
        )

    def _list_campaigns(c: Container) -> ListCampaigns:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ListCampaigns(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
        )

    def _campaign_scientist_reader(c: Container) -> CampaignScientistReader:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return SQLAlchemyCampaignScientistReader(uow)

    def _get_campaign(c: Container) -> GetCampaign:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return GetCampaign(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            scientist_reader=SQLAlchemyCampaignScientistReader(uow),
            protocol_repo=SQLAlchemyProtocolRepository(uow),
        )

    def _list_campaign_results(c: Container) -> ListCampaignResults:
        uow = AsyncUnitOfWork(c[async_sessionmaker])
        return ListCampaignResults(
            uow=uow,
            campaign_repo=SQLAlchemyCampaignRepository(uow),
            identity_reader=SQLAlchemyCampaignIdentityReader(uow),
        )

    def _campaign_collection_cmd(cls):
        def factory(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return cls(uow, SQLAlchemyCampaignRepository(uow), c[EventDispatcher])

        return factory

    def _campaign_collection_read(cls):
        def factory(c: Container):
            uow = AsyncUnitOfWork(c[async_sessionmaker])
            return cls(
                uow,
                SQLAlchemyCampaignRepository(uow),
                SQLAlchemyCollectionCoverageQuery(uow),
            )

        return factory

    container.define(CreateCampaignUC, _create_campaign)
    container.define(AddResultsFromCollectionUC, _add_results_from_collection)
    container.define(AddResultsFromCampaignUC, _add_results_from_campaign)
    container.define(AddResultsFromRunsUC, _add_results_from_runs)
    container.define(PreviewRunImport, _preview_run_import)
    container.define(AddCampaignChannel, _add_channel)
    container.define(UpdateCampaignChannel, _update_channel)
    container.define(RemoveCampaignChannel, _remove_channel)
    container.define(AddCampaignStage, _add_stage)
    container.define(UpdateCampaignStage, _update_stage)
    container.define(RemoveCampaignStage, _remove_stage)
    container.define(RemoveRunFromStage, _remove_run_from_stage)
    container.define(SetStageOverride, _set_stage_override)
    container.define(SetCellQcVerdicts, _set_cell_qc_verdicts)
    container.define(MirrorProtocolChannels, _mirror_protocol_channels)
    container.define(SetResultNotes, _set_result_notes)
    container.define(GetResultNoteHistory, _get_result_note_history)
    container.define(OverrideResultCell, _override_cell)
    container.define(AddResultRow, _add_result_row)
    container.define(RemoveResultRow, _remove_result_row)
    container.define(RecomputeChannel, _recompute_channel)
    container.define(UpdateCampaignMetadata, _update_campaign_metadata)
    container.define(RefreshFromSources, _refresh)
    container.define(CloseCampaign, _close_campaign)
    container.define(ReopenCampaign, _reopen_campaign)
    container.define(SetCampaignManagement, _set_campaign_management)
    container.define(ReleaseCampaign, _release_campaign)
    container.define(SupersedeCampaignUC, _supersede)
    container.define(GetPublishedCampaign, _get_published)
    container.define(CampaignScientistReader, _campaign_scientist_reader)
    container.define(ListCampaigns, _list_campaigns)
    container.define(GetCampaign, _get_campaign)
    container.define(ListCampaignResults, _list_campaign_results)
    container.define(AddCampaignCollection, _campaign_collection_cmd(AddCampaignCollection))
    container.define(RemoveCampaignCollection, _campaign_collection_cmd(RemoveCampaignCollection))
    container.define(
        GetCampaignCollectionCoverage,
        _campaign_collection_read(GetCampaignCollectionCoverage),
    )
    container.define(GetCampaignCollectionGap, _campaign_collection_read(GetCampaignCollectionGap))

    # --- Admin Hard-Delete Registry (Tier 1) ---
    register_admin_delete(
        entity_type="project",
        table="projects",
        label_field="name",
    )
    register_admin_delete(
        entity_type="collection",
        table="collections",
        label_field="name",
    )
    register_admin_delete(
        entity_type="saved_search",
        table="saved_searches",
        label_field="name",
    )


def build_research_org_admin_repos(uow) -> dict:
    """Build the repo map for research-organization Tier-1 admin deletes."""
    from cellar.application.admin._adapter import RepoAdapter

    return {
        "project": RepoAdapter(SQLAlchemyProjectRepository(uow), find="find_by_id_in_workspace"),
        "collection": RepoAdapter(
            SQLAlchemyCollectionRepository(uow), find="find_by_id_in_workspace"
        ),
        "saved_search": RepoAdapter(
            SQLAlchemySavedSearchRepository(uow), find="find_by_id_in_workspace"
        ),
    }
