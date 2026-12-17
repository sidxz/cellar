"""Research-organization (projects, collections, saved searches) + campaign deps."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from lagom import Container
from sqlalchemy.ext.asyncio import async_sessionmaker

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
from cellar.application.screening.get_dose_response_curves_batch import (
    GetDoseResponseCurvesBatch,
)
from cellar.domain.research_organization.repository import (
    CampaignRepository,
    CollectionRepository,
)
from cellar.infrastructure.persistence.sqlalchemy.research_organization.collection_repository import (  # noqa: E501
    SQLAlchemyCollectionRepository,
)
from cellar.infrastructure.persistence.unit_of_work import AsyncUnitOfWork

from ._core import _get_use_case, get_container

__all__ = [
    "AddCampaignChannelDep",
    "AddCampaignCollectionDep",
    "AddCampaignStageDep",
    "AddMoleculesToCollectionDep",
    "AddMoleculesToProjectDep",
    # Project members + molecule-project links
    "AddProjectMemberDep",
    "AddResultRowDep",
    "AddResultsFromCampaignDep",
    "AddResultsFromCollectionDep",
    "AddResultsFromRunsDep",
    "ArchiveProjectDep",
    "BulkAddToCollectionDep",
    "CampaignRepositoryDep",
    "ChangeCollectionOwnerDep",
    "ChangeProjectOwnerDep",
    "CloseCampaignDep",
    "CollectionRepoUoWDep",
    # Collections
    "ComposeCollectionsDep",
    "CountSearchDep",
    "CreateCampaignDep",
    "CreateCollectionDep",
    "CreateCollectionImportTemplateDep",
    # Research org — projects
    "CreateProjectDep",
    # Saved searches
    "CreateSavedSearchDep",
    "CreateSavedVisualizationDep",
    "DeleteCollectionDep",
    "DeleteCollectionImportTemplateDep",
    "DeleteSavedSearchDep",
    "DeleteSavedVisualizationDep",
    "ExecuteSearchDep",
    "GetCampaignCollectionCoverageDep",
    "GetCampaignCollectionGapDep",
    "GetCampaignDep",
    "GetCollectionDep",
    "GetDoseResponseCurvesBatchDep",
    "GetProjectDep",
    "GetProjectScopeStatsDep",
    "GetPublishedCampaignDep",
    "GetResultNoteHistoryDep",
    "GetSavedSearchDep",
    "GetSavedVisualizationDep",
    "ListCampaignResultsDep",
    "ListCampaignsDep",
    "ListCollectionImportTemplatesDep",
    "ListCollectionMoleculesDep",
    "ListCollectionsDep",
    "ListCollectionsForMoleculeDep",
    "ListMoleculeProjectsDep",
    "ListProjectMembersDep",
    "ListProjectsDep",
    "ListSavedSearchesDep",
    "ListSavedVisualizationsDep",
    "MirrorProtocolChannelsDep",
    "OverrideResultCellDep",
    "PreviewRunImportDep",
    "RecomputeChannelDep",
    "RefreshFromSourcesDep",
    "ReleaseCampaignDep",
    "ReleaseCollectionDep",
    "RemoveCampaignChannelDep",
    "RemoveCampaignCollectionDep",
    "RemoveCampaignStageDep",
    "RemoveMoleculeFromProjectDep",
    "RemoveMoleculesFromCollectionDep",
    "RemoveProjectMemberDep",
    "RemoveResultRowDep",
    "RemoveRunFromStageDep",
    "ReopenCampaignDep",
    "SetCampaignManagementDep",
    "SetCellQcVerdictsDep",
    "SetCollectionManagementDep",
    "SetResultNotesDep",
    "SetStageOverrideDep",
    "SupersedeCampaignDep",
    "UpdateCampaignChannelDep",
    "UpdateCampaignMetadataDep",
    "UpdateCampaignStageDep",
    "UpdateCollectionDep",
    "UpdateCollectionImportTemplateDep",
    "UpdateProjectDep",
    "UpdateProjectMemberRoleDep",
    "UpdateSavedSearchDep",
    "UpdateSavedVisualizationDep",
    # Campaigns
    "get_campaign_repo",
    # Collection repository (for the unregistered-rows handoff endpoint)
    "get_collection_repo_uow",
]

# --- Research Organization dependencies ---
CreateProjectDep = Annotated[CreateProject, Depends(_get_use_case(CreateProject))]
UpdateProjectDep = Annotated[UpdateProject, Depends(_get_use_case(UpdateProject))]
ArchiveProjectDep = Annotated[ArchiveProject, Depends(_get_use_case(ArchiveProject))]
GetProjectDep = Annotated[GetProject, Depends(_get_use_case(GetProject))]
ListProjectsDep = Annotated[ListProjects, Depends(_get_use_case(ListProjects))]
GetProjectScopeStatsDep = Annotated[
    GetProjectScopeStats, Depends(_get_use_case(GetProjectScopeStats))
]
ComposeCollectionsDep = Annotated[ComposeCollections, Depends(_get_use_case(ComposeCollections))]
CreateCollectionDep = Annotated[CreateCollection, Depends(_get_use_case(CreateCollection))]
UpdateCollectionDep = Annotated[UpdateCollection, Depends(_get_use_case(UpdateCollection))]
ChangeCollectionOwnerDep = Annotated[
    ChangeCollectionOwner, Depends(_get_use_case(ChangeCollectionOwner))
]
ChangeProjectOwnerDep = Annotated[ChangeProjectOwner, Depends(_get_use_case(ChangeProjectOwner))]
DeleteCollectionDep = Annotated[DeleteCollection, Depends(_get_use_case(DeleteCollection))]
GetCollectionDep = Annotated[GetCollection, Depends(_get_use_case(GetCollection))]
ListCollectionsDep = Annotated[ListCollections, Depends(_get_use_case(ListCollections))]
AddMoleculesToCollectionDep = Annotated[
    AddMoleculesToCollection, Depends(_get_use_case(AddMoleculesToCollection))
]
RemoveMoleculesFromCollectionDep = Annotated[
    RemoveMoleculesFromCollection, Depends(_get_use_case(RemoveMoleculesFromCollection))
]
ListCollectionMoleculesDep = Annotated[
    ListCollectionMolecules, Depends(_get_use_case(ListCollectionMolecules))
]
ListCollectionsForMoleculeDep = Annotated[
    ListCollectionsForMolecule, Depends(_get_use_case(ListCollectionsForMolecule))
]
BulkAddToCollectionDep = Annotated[
    BulkAddToCollection, Depends(_get_use_case(BulkAddToCollection))
]
CreateCollectionImportTemplateDep = Annotated[
    CreateCollectionImportTemplate, Depends(_get_use_case(CreateCollectionImportTemplate))
]
UpdateCollectionImportTemplateDep = Annotated[
    UpdateCollectionImportTemplate, Depends(_get_use_case(UpdateCollectionImportTemplate))
]
DeleteCollectionImportTemplateDep = Annotated[
    DeleteCollectionImportTemplate, Depends(_get_use_case(DeleteCollectionImportTemplate))
]
ListCollectionImportTemplatesDep = Annotated[
    ListCollectionImportTemplates, Depends(_get_use_case(ListCollectionImportTemplates))
]
CreateSavedSearchDep = Annotated[CreateSavedSearch, Depends(_get_use_case(CreateSavedSearch))]
UpdateSavedSearchDep = Annotated[UpdateSavedSearch, Depends(_get_use_case(UpdateSavedSearch))]
DeleteSavedSearchDep = Annotated[DeleteSavedSearch, Depends(_get_use_case(DeleteSavedSearch))]
GetSavedSearchDep = Annotated[GetSavedSearch, Depends(_get_use_case(GetSavedSearch))]
ListSavedSearchesDep = Annotated[ListSavedSearches, Depends(_get_use_case(ListSavedSearches))]
CreateSavedVisualizationDep = Annotated[
    CreateSavedVisualization, Depends(_get_use_case(CreateSavedVisualization))
]
UpdateSavedVisualizationDep = Annotated[
    UpdateSavedVisualization, Depends(_get_use_case(UpdateSavedVisualization))
]
DeleteSavedVisualizationDep = Annotated[
    DeleteSavedVisualization, Depends(_get_use_case(DeleteSavedVisualization))
]
GetSavedVisualizationDep = Annotated[
    GetSavedVisualization, Depends(_get_use_case(GetSavedVisualization))
]
ListSavedVisualizationsDep = Annotated[
    ListSavedVisualizations, Depends(_get_use_case(ListSavedVisualizations))
]
ExecuteSearchDep = Annotated[ExecuteSearch, Depends(_get_use_case(ExecuteSearch))]
CountSearchDep = Annotated[CountSearch, Depends(_get_use_case(CountSearch))]
AddProjectMemberDep = Annotated[AddProjectMember, Depends(_get_use_case(AddProjectMember))]
RemoveProjectMemberDep = Annotated[
    RemoveProjectMember, Depends(_get_use_case(RemoveProjectMember))
]
UpdateProjectMemberRoleDep = Annotated[
    UpdateProjectMemberRole, Depends(_get_use_case(UpdateProjectMemberRole))
]
ListProjectMembersDep = Annotated[ListProjectMembers, Depends(_get_use_case(ListProjectMembers))]
AddMoleculesToProjectDep = Annotated[
    AddMoleculesToProject, Depends(_get_use_case(AddMoleculesToProject))
]
RemoveMoleculeFromProjectDep = Annotated[
    RemoveMoleculeFromProject, Depends(_get_use_case(RemoveMoleculeFromProject))
]
ListMoleculeProjectsDep = Annotated[
    ListMoleculeProjects, Depends(_get_use_case(ListMoleculeProjects))
]


# --- Collection repository (route-managed UoW) ---
def get_collection_repo_uow(
    container: Annotated[Container, Depends(get_container)],
) -> tuple[CollectionRepository, AsyncUnitOfWork]:
    """Fresh ``(CollectionRepository, AsyncUnitOfWork)`` pair.

    The route handler is responsible for entering the UoW context::

        repo, uow = collection_repo_uow
        async with uow:
            collection = await repo.find_by_id_in_workspace(...)
    """
    uow = AsyncUnitOfWork(container[async_sessionmaker])
    return SQLAlchemyCollectionRepository(uow), uow


CollectionRepoUoWDep = Annotated[
    tuple[CollectionRepository, AsyncUnitOfWork], Depends(get_collection_repo_uow)
]


# --- Campaign dependencies ---
def get_campaign_repo(
    container: Annotated[Container, Depends(get_container)],
) -> CampaignRepository:
    """Campaign repository — used directly by list/get routes."""
    return container[CampaignRepository]


CampaignRepositoryDep = Annotated[CampaignRepository, Depends(get_campaign_repo)]

CreateCampaignDep = Annotated[CreateCampaignUC, Depends(_get_use_case(CreateCampaignUC))]
AddResultsFromCollectionDep = Annotated[
    AddResultsFromCollectionUC, Depends(_get_use_case(AddResultsFromCollectionUC))
]
AddResultsFromCampaignDep = Annotated[
    AddResultsFromCampaignUC, Depends(_get_use_case(AddResultsFromCampaignUC))
]
AddResultsFromRunsDep = Annotated[
    AddResultsFromRunsUC, Depends(_get_use_case(AddResultsFromRunsUC))
]
PreviewRunImportDep = Annotated[PreviewRunImport, Depends(_get_use_case(PreviewRunImport))]
AddCampaignChannelDep = Annotated[AddCampaignChannel, Depends(_get_use_case(AddCampaignChannel))]
UpdateCampaignChannelDep = Annotated[
    UpdateCampaignChannel, Depends(_get_use_case(UpdateCampaignChannel))
]
MirrorProtocolChannelsDep = Annotated[
    MirrorProtocolChannels, Depends(_get_use_case(MirrorProtocolChannels))
]
RemoveCampaignChannelDep = Annotated[
    RemoveCampaignChannel, Depends(_get_use_case(RemoveCampaignChannel))
]
AddCampaignStageDep = Annotated[AddCampaignStage, Depends(_get_use_case(AddCampaignStage))]
UpdateCampaignStageDep = Annotated[
    UpdateCampaignStage, Depends(_get_use_case(UpdateCampaignStage))
]
RemoveCampaignStageDep = Annotated[
    RemoveCampaignStage, Depends(_get_use_case(RemoveCampaignStage))
]
RemoveRunFromStageDep = Annotated[RemoveRunFromStage, Depends(_get_use_case(RemoveRunFromStage))]
SetStageOverrideDep = Annotated[SetStageOverride, Depends(_get_use_case(SetStageOverride))]
SetCellQcVerdictsDep = Annotated[SetCellQcVerdicts, Depends(_get_use_case(SetCellQcVerdicts))]
SetResultNotesDep = Annotated[SetResultNotes, Depends(_get_use_case(SetResultNotes))]
GetResultNoteHistoryDep = Annotated[
    GetResultNoteHistory, Depends(_get_use_case(GetResultNoteHistory))
]
OverrideResultCellDep = Annotated[OverrideResultCell, Depends(_get_use_case(OverrideResultCell))]
AddResultRowDep = Annotated[AddResultRow, Depends(_get_use_case(AddResultRow))]
RemoveResultRowDep = Annotated[RemoveResultRow, Depends(_get_use_case(RemoveResultRow))]
RefreshFromSourcesDep = Annotated[RefreshFromSources, Depends(_get_use_case(RefreshFromSources))]
CloseCampaignDep = Annotated[CloseCampaign, Depends(_get_use_case(CloseCampaign))]
ReopenCampaignDep = Annotated[ReopenCampaign, Depends(_get_use_case(ReopenCampaign))]
ReleaseCampaignDep = Annotated[ReleaseCampaign, Depends(_get_use_case(ReleaseCampaign))]
ReleaseCollectionDep = Annotated[ReleaseCollection, Depends(_get_use_case(ReleaseCollection))]
SetCollectionManagementDep = Annotated[
    SetCollectionManagement, Depends(_get_use_case(SetCollectionManagement))
]
SetCampaignManagementDep = Annotated[
    SetCampaignManagement, Depends(_get_use_case(SetCampaignManagement))
]
SupersedeCampaignDep = Annotated[SupersedeCampaignUC, Depends(_get_use_case(SupersedeCampaignUC))]
GetPublishedCampaignDep = Annotated[
    GetPublishedCampaign, Depends(_get_use_case(GetPublishedCampaign))
]
ListCampaignsDep = Annotated[ListCampaigns, Depends(_get_use_case(ListCampaigns))]
GetCampaignDep = Annotated[GetCampaign, Depends(_get_use_case(GetCampaign))]
ListCampaignResultsDep = Annotated[
    ListCampaignResults, Depends(_get_use_case(ListCampaignResults))
]
GetDoseResponseCurvesBatchDep = Annotated[
    GetDoseResponseCurvesBatch, Depends(_get_use_case(GetDoseResponseCurvesBatch))
]
RecomputeChannelDep = Annotated[RecomputeChannel, Depends(_get_use_case(RecomputeChannel))]
UpdateCampaignMetadataDep = Annotated[
    UpdateCampaignMetadata, Depends(_get_use_case(UpdateCampaignMetadata))
]
AddCampaignCollectionDep = Annotated[
    AddCampaignCollection, Depends(_get_use_case(AddCampaignCollection))
]
RemoveCampaignCollectionDep = Annotated[
    RemoveCampaignCollection, Depends(_get_use_case(RemoveCampaignCollection))
]
GetCampaignCollectionCoverageDep = Annotated[
    GetCampaignCollectionCoverage, Depends(_get_use_case(GetCampaignCollectionCoverage))
]
GetCampaignCollectionGapDep = Annotated[
    GetCampaignCollectionGap, Depends(_get_use_case(GetCampaignCollectionGap))
]
