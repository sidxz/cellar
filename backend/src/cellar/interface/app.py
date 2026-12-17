"""FastAPI application factory with Duar auth, DI container, and error handlers."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware

from cellar.infrastructure.di.container import create_container
from cellar.infrastructure.duar.auth import get_duar
from cellar.infrastructure.logging import configure_logging
from cellar.interface.error_handlers import register_error_handlers
from cellar.interface.middleware.request_context import RequestContextMiddleware
from cellar.interface.middleware.security_headers import SecurityHeadersMiddleware
from cellar.version import build_info


def add_compression(app: FastAPI) -> None:
    """Gzip responses of 1 KiB or more (a workbench dataset runs to tens of MB).

    Starlette skips event streams and already-compressed media, and compresses
    large bodies in a worker thread.
    """
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)


def create_app() -> FastAPI:
    """Build the FastAPI application with auth, CORS, DI, and error handling."""
    duar = get_duar()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """App lifespan — initialize container, register Duar actions, cleanup."""
        # Structured logging (reads LOG_LEVEL / LOG_FORMAT / LOG_LEVEL_OVERRIDES)
        configure_logging()

        # File storage must be usable (and, in production, on a mounted volume)
        # before we serve a single request — otherwise attachments/exports are lost.
        from cellar.infrastructure.storage.fsspec_client import (
            StorageSettings,
            ensure_storage_root,
        )

        ensure_storage_root(StorageSettings())

        # Initialize DI container and attach to app state
        container = create_container()
        app.state.container = container

        # Schema must be at this image's migration head before we serve a request.
        # Migrations are the deploy job's work; this only refuses to run without them.
        from sqlalchemy.ext.asyncio import async_sessionmaker as _async_sm

        from cellar.infrastructure.persistence.schema_guard import ensure_schema_current

        await ensure_schema_current(container[_async_sm])

        # Wire audit event handler — catch-all for all domain events (same helper as the worker)
        from sqlalchemy.ext.asyncio import async_sessionmaker as async_sm

        from cellar.infrastructure.messaging.audit_event_handler import register_audit_handler
        from cellar.infrastructure.messaging.event_dispatcher import EventDispatcher

        register_audit_handler(container[EventDispatcher], container[async_sm])

        from cellar.infrastructure.di._screening import register_protocol_naming_handlers

        register_protocol_naming_handlers(container)

        # Temporal client — graceful fallback to None for local dev without Temporal
        from cellar.infrastructure.temporal import TemporalSettings, create_temporal_client

        try:
            temporal_settings = TemporalSettings()
            temporal_client = await create_temporal_client(temporal_settings)
            app.state.temporal_client = temporal_client
        except Exception:
            import structlog

            structlog.get_logger().warning(
                "temporal_unavailable",
                msg="Temporal not reachable — bulk ops will run synchronously",
            )
            app.state.temporal_client = None

        # Workflow orchestrators — bind concrete adapter or null stand-in based
        # on Temporal availability. Routes/use cases see only the application
        # Protocols and never reach into ``temporalio`` themselves.
        from cellar.application.cdd_import.cdd_molecule_import_orchestrator import (
            CddMoleculeImportOrchestrator,
        )
        from cellar.application.cdd_import.cdd_plate_import_orchestrator import (
            CddPlateImportOrchestrator,
        )
        from cellar.application.chemical_registration.bulk_registration_orchestrator import (
            BulkRegistrationOrchestrator,
        )
        from cellar.application.export.orchestration import ExportOrchestrator
        from cellar.application.sar_analysis.start_activity_projection import (
            SarActivityProjectionOrchestrator,
        )
        from cellar.application.sar_analysis.start_decomposition_run import (
            RGroupDecompositionOrchestrator,
        )
        from cellar.application.sar_analysis.start_scaffold_tree_job import (
            ScaffoldTreeOrchestrator,
        )
        from cellar.application.sar_analysis.start_umap_cluster_job import (
            UmapClusterOrchestrator,
        )
        from cellar.infrastructure.temporal.orchestrators import (
            NullBulkRegistrationOrchestrator,
            NullCddMoleculeImportOrchestrator,
            NullCddPlateImportOrchestrator,
            TemporalBulkRegistrationOrchestrator,
            TemporalCddMoleculeImportOrchestrator,
            TemporalCddPlateImportOrchestrator,
        )
        from cellar.infrastructure.temporal.orchestrators.export import (
            NullExportOrchestrator,
            TemporalExportOrchestrator,
        )
        from cellar.infrastructure.temporal.orchestrators.rgroup_decomposition import (
            NullRGroupDecompositionOrchestrator,
            TemporalRGroupDecompositionOrchestrator,
        )
        from cellar.infrastructure.temporal.orchestrators.sar_activity_projection import (
            NullSarActivityProjectionOrchestrator,
            TemporalSarActivityProjectionOrchestrator,
        )
        from cellar.infrastructure.temporal.orchestrators.scaffold_tree import (
            NullScaffoldTreeOrchestrator,
            TemporalScaffoldTreeOrchestrator,
        )
        from cellar.infrastructure.temporal.orchestrators.umap_cluster import (
            NullUmapClusterOrchestrator,
            TemporalUmapClusterOrchestrator,
        )

        if app.state.temporal_client is not None:
            mol_orch: CddMoleculeImportOrchestrator = TemporalCddMoleculeImportOrchestrator(
                app.state.temporal_client
            )
            plate_orch: CddPlateImportOrchestrator = TemporalCddPlateImportOrchestrator(
                app.state.temporal_client
            )
            bulk_orch: BulkRegistrationOrchestrator = TemporalBulkRegistrationOrchestrator(
                app.state.temporal_client
            )
            export_orch: ExportOrchestrator = TemporalExportOrchestrator(app.state.temporal_client)
            scaffold_orch: ScaffoldTreeOrchestrator = TemporalScaffoldTreeOrchestrator(
                app.state.temporal_client
            )
            rgroup_orch: RGroupDecompositionOrchestrator = TemporalRGroupDecompositionOrchestrator(
                app.state.temporal_client
            )
            activity_proj_orch: SarActivityProjectionOrchestrator = (
                TemporalSarActivityProjectionOrchestrator(app.state.temporal_client)
            )
            umap_orch: UmapClusterOrchestrator = TemporalUmapClusterOrchestrator(
                client=app.state.temporal_client
            )
        else:
            mol_orch = NullCddMoleculeImportOrchestrator()
            plate_orch = NullCddPlateImportOrchestrator()
            bulk_orch = NullBulkRegistrationOrchestrator()
            from cellar.application.export.render_export import RenderExport
            from cellar.application.sar_analysis.run_decomposition import RunDecomposition
            from cellar.application.sar_analysis.run_scaffold_tree import RunScaffoldTree
            from cellar.application.sar_analysis.run_umap_cluster import RunUmapCluster

            export_orch = NullExportOrchestrator(container[RenderExport])
            scaffold_orch = NullScaffoldTreeOrchestrator(container[RunScaffoldTree])
            rgroup_orch = NullRGroupDecompositionOrchestrator(container[RunDecomposition])
            from cellar.application.sar_analysis.run_activity_projection import (
                RunActivityProjection,
            )

            activity_proj_orch = NullSarActivityProjectionOrchestrator(
                container[RunActivityProjection]
            )
            umap_orch = NullUmapClusterOrchestrator(runner=container[RunUmapCluster].execute)

        from lagom import Singleton

        container.define(CddMoleculeImportOrchestrator, Singleton(lambda: mol_orch))
        container.define(CddPlateImportOrchestrator, Singleton(lambda: plate_orch))
        container.define(BulkRegistrationOrchestrator, Singleton(lambda: bulk_orch))
        container.define(ExportOrchestrator, Singleton(lambda: export_orch))
        container.define(ScaffoldTreeOrchestrator, Singleton(lambda: scaffold_orch))
        container.define(RGroupDecompositionOrchestrator, Singleton(lambda: rgroup_orch))
        container.define(SarActivityProjectionOrchestrator, Singleton(lambda: activity_proj_orch))
        container.define(UmapClusterOrchestrator, Singleton(lambda: umap_orch))

        # Delegate to Duar's lifespan (registers service actions, fetches JWKS)
        async with duar.lifespan(app):
            yield

        # Cleanup: close httpx client used by vault integration
        import httpx

        try:
            vault_http = container[httpx.AsyncClient]
            await vault_http.aclose()
        except Exception:
            import structlog

            structlog.get_logger().debug("lifespan.vault_http_close_failed", exc_info=True)

        # Cleanup: dispose the database engine
        from sqlalchemy.ext.asyncio import AsyncEngine

        engine = container[AsyncEngine]
        await engine.dispose()

    app = FastAPI(
        title="Cellar",
        version=build_info().version,
        docs_url="/docs",
        redoc_url=None,
        lifespan=lifespan,
    )
    # The lifespan-managed instance (it fetches Duar's key), for verifying realm m2m tokens.
    app.state.duar = duar

    # Auth middleware — validates IdP + Duar authz tokens
    duar.protect(
        app,
        # /api/v1/kiosk uses X-Kiosk-Token device auth (spec §10). SDK match is
        # exact-or-prefix-with-slash-boundary, so /api/v1/kiosk-devices (admin,
        # session-authed) is NOT excluded.
        exclude_paths=["/health", "/version", "/docs", "/openapi.json", "/api/v1/kiosk"],
    )

    add_compression(app)

    # CORS — added last so it runs first (LIFO)
    import os

    cors_origins = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in cors_origins],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Baseline security headers on every response (CORS preflights included).
    app.add_middleware(SecurityHeadersMiddleware)

    # Request context — outermost, so request_id wraps everything incl. CORS.
    app.add_middleware(RequestContextMiddleware)

    # Domain error → HTTP response mapping
    register_error_handlers(app)

    # Routes
    from cellar.interface.routes.audit import router as audit_router
    from cellar.interface.routes.batches import router as batch_router
    from cellar.interface.routes.bulk_registration import router as bulk_reg_router
    from cellar.interface.routes.disclosures import router as disclosure_router
    from cellar.interface.routes.merge import router as merge_router
    from cellar.interface.routes.molecules import router as mol_router
    from cellar.interface.routes.naming_labels import router as naming_labels_router
    from cellar.interface.routes.org_directory import router as org_directory_router
    from cellar.interface.routes.organizations import router as org_router
    from cellar.interface.routes.protocol_categories import router as protocol_categories_router
    from cellar.interface.routes.protocol_names import router as protocol_names_router
    from cellar.interface.routes.protocol_suggestions import router as protocol_suggestions_router
    from cellar.interface.routes.protocols import router as protocol_router
    from cellar.interface.routes.readout_data import router as readout_data_router
    from cellar.interface.routes.relationships import router as rel_router
    from cellar.interface.routes.runs import router as run_router
    from cellar.interface.routes.sample_requests import router as sample_request_router
    from cellar.interface.routes.samples import router as sample_router
    from cellar.interface.routes.settings import router as settings_router
    from cellar.interface.routes.shipments import router as shipment_router
    from cellar.interface.routes.storage import router as storage_router
    from cellar.interface.routes.synthesis_requests import router as synth_req_router
    from cellar.interface.routes.synthesis_routes import router as synth_route_router
    from cellar.interface.routes.targets import router as target_router
    from cellar.interface.routes.user import router as user_router
    from cellar.interface.routes.vocabularies import router as vocab_router
    from cellar.interface.routes.workspace_setup import router as workspace_setup_router

    app.include_router(user_router)
    app.include_router(org_router)
    app.include_router(org_directory_router)
    app.include_router(settings_router)
    app.include_router(vocab_router)
    app.include_router(protocol_categories_router)
    app.include_router(workspace_setup_router)
    app.include_router(naming_labels_router)
    app.include_router(protocol_names_router)
    app.include_router(protocol_suggestions_router)
    from cellar.interface.routes.export import legacy_router as export_legacy_router
    from cellar.interface.routes.export import router as export_router

    app.include_router(mol_router)
    app.include_router(export_router)
    app.include_router(export_legacy_router)
    app.include_router(disclosure_router)
    app.include_router(merge_router)
    app.include_router(rel_router)
    app.include_router(bulk_reg_router)
    app.include_router(batch_router)
    app.include_router(sample_router)
    app.include_router(storage_router)
    app.include_router(protocol_router)
    app.include_router(target_router)
    app.include_router(run_router)
    app.include_router(readout_data_router)
    from cellar.interface.routes.dose_response_curves import router as drc_batch_router

    app.include_router(drc_batch_router)
    app.include_router(audit_router)
    app.include_router(synth_route_router)
    app.include_router(sample_request_router)
    app.include_router(shipment_router)
    app.include_router(synth_req_router)

    from cellar.interface.routes.comments import router as comments_router
    from cellar.interface.routes.kiosk import router as kiosk_router
    from cellar.interface.routes.kiosk_devices import router as kiosk_device_router
    from cellar.interface.routes.org_plate_policies import router as org_plate_policy_router
    from cellar.interface.routes.plate_groups import router as plate_group_router
    from cellar.interface.routes.plate_loans import router as plate_loan_router
    from cellar.interface.routes.plate_templates import router as plate_template_router
    from cellar.interface.routes.registered_plates import router as registered_plates_router

    app.include_router(plate_template_router)
    app.include_router(registered_plates_router)
    app.include_router(plate_group_router)
    app.include_router(org_plate_policy_router)
    app.include_router(plate_loan_router)
    app.include_router(comments_router)
    app.include_router(kiosk_device_router)
    app.include_router(kiosk_router)

    from cellar.interface.routes.bulk_registration_mappings import (
        router as bulk_registration_mappings_router,
    )
    from cellar.interface.routes.campaigns import router as campaign_router
    from cellar.interface.routes.campaigns_channels import (
        router as campaign_channels_router,
    )
    from cellar.interface.routes.campaigns_collections import (
        router as campaign_collections_router,
    )
    from cellar.interface.routes.campaigns_publishing import (
        router as campaign_publishing_router,
    )
    from cellar.interface.routes.campaigns_results import (
        router as campaign_results_router,
    )
    from cellar.interface.routes.campaigns_stages import (
        router as campaign_stages_router,
    )
    from cellar.interface.routes.collection_import_previews import (
        router as collection_import_previews_router,
    )
    from cellar.interface.routes.collection_import_templates import (
        router as collection_import_templates_router,
    )
    from cellar.interface.routes.collections import router as collection_router
    from cellar.interface.routes.favorites import router as favorites_router
    from cellar.interface.routes.projects import router as project_router
    from cellar.interface.routes.recent_searches import router as recent_searches_router
    from cellar.interface.routes.saved_searches import router as saved_search_router
    from cellar.interface.routes.saved_visualizations import (
        router as saved_visualization_router,
    )

    app.include_router(project_router)
    app.include_router(favorites_router)
    app.include_router(recent_searches_router)
    app.include_router(collection_router)
    app.include_router(collection_import_previews_router)
    app.include_router(collection_import_templates_router)
    app.include_router(bulk_registration_mappings_router)
    app.include_router(saved_search_router)
    app.include_router(saved_visualization_router)
    app.include_router(campaign_router)
    app.include_router(campaign_channels_router)
    app.include_router(campaign_collections_router)
    app.include_router(campaign_stages_router)
    app.include_router(campaign_results_router)
    app.include_router(campaign_publishing_router)

    from cellar.interface.routes.search import router as search_router
    from cellar.interface.routes.search_algorithms import router as search_algorithms_router

    app.include_router(search_router)
    app.include_router(search_algorithms_router)

    from cellar.interface.routes.scaffold_tree import router as scaffold_tree_router

    app.include_router(scaffold_tree_router)

    from cellar.interface.routes.sar_analysis import router as sar_analysis_router

    app.include_router(sar_analysis_router)

    from cellar.interface.routes.umap_cluster import router as umap_cluster_router

    app.include_router(umap_cluster_router)

    from cellar.interface.routes.clusters import router as clusters_router

    app.include_router(clusters_router)

    from cellar.interface.routes.mcs import router as mcs_router

    app.include_router(mcs_router)

    from cellar.interface.routes.molecule_activity import router as molecule_activity_router

    app.include_router(molecule_activity_router)

    from cellar.interface.routes.plate_import import router as plate_import_router

    app.include_router(plate_import_router)

    from cellar.interface.routes.run_import import router as run_import_router

    app.include_router(run_import_router)

    from cellar.interface.routes.measured_curves import router as measured_curves_router

    app.include_router(measured_curves_router)

    from cellar.interface.routes.melting_steps import router as melting_steps_router

    app.include_router(melting_steps_router)

    from cellar.interface.routes.run_positions import router as run_positions_router

    app.include_router(run_positions_router)

    from cellar.interface.routes.attachments import router as attachment_router

    app.include_router(attachment_router)

    from cellar.interface.routes.dashboard import router as dashboard_router

    app.include_router(dashboard_router)

    from cellar.interface.routes.custom_fields import router as custom_fields_router

    app.include_router(custom_fields_router)

    from cellar.interface.routes.salt_catalog import router as salt_catalog_router

    app.include_router(salt_catalog_router)

    from cellar.interface.routes.registration_forms import router as registration_forms_router

    app.include_router(registration_forms_router)

    from cellar.interface.routes.api_keys import router as api_keys_router

    app.include_router(api_keys_router)

    from cellar.interface.routes.data_sources import router as data_sources_router

    app.include_router(data_sources_router)

    from cellar.interface.routes.ontology import router as ontology_router

    app.include_router(ontology_router)

    from cellar.interface.routes.protocol_forms import router as protocol_forms_router

    app.include_router(protocol_forms_router)

    from cellar.interface.routes.units import router as units_router

    app.include_router(units_router)

    from cellar.interface.routes.cdd_import import router as cdd_import_router

    app.include_router(cdd_import_router)

    from cellar.interface.routes.cdd_molecule_import import router as cdd_mol_import_router

    app.include_router(cdd_mol_import_router)

    from cellar.interface.routes.cdd_plate_import import router as cdd_plate_import_router

    app.include_router(cdd_plate_import_router)

    from cellar.interface.routes.plate_setup import router as plate_setup_router

    app.include_router(plate_setup_router)

    from cellar.interface.routes.inventory_hub import router as inventory_hub_router

    app.include_router(inventory_hub_router)

    from cellar.interface.routes.protocol_hub import router as protocol_hub_router

    app.include_router(protocol_hub_router)

    from cellar.interface.routes.visualization import router as visualization_router

    app.include_router(visualization_router)

    from cellar.interface.routes.compound_flags import router as compound_flags_router

    app.include_router(compound_flags_router)

    from cellar.interface.routes.admin_delete import router as admin_delete_router

    app.include_router(admin_delete_router)

    from cellar.interface.routes.tags import assignment_router as tag_assignment_router
    from cellar.interface.routes.tags import router as tags_router

    app.include_router(tags_router)
    app.include_router(tag_assignment_router)

    # Health check (unauthenticated)
    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    from cellar.interface.routes.version import router as version_router

    app.include_router(version_router)

    return app


app = create_app()
