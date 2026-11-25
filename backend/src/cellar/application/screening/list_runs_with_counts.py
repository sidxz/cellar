"""ListRunsWithCounts query — runs by protocol enriched with molecule counts and, for a
thermal shift protocol, each ΔTm transition's reference Tm and control ΔTm.

Target refs are resolved in the SAME unit of work as the run rows, so a
response never mixes two snapshots.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from returns.result import Result, Success

from cellar.application.auth import AuthContext, require_same_workspace, require_workspace_role
from cellar.application.shared.query import Query
from cellar.application.shared.unit_of_work import UnitOfWork
from cellar.domain.screening_assay.collection_coverage import CollectionCoverage
from cellar.domain.screening_assay.melt_window import (
    DeltaTmSummary,
    MeltMeasure,
    delta_tm_summaries,
)
from cellar.domain.screening_assay.repository import (
    CollectionCoverageReader,
    MeasuredCurveRepository,
    MeltingStepRepository,
    ProtocolRepository,
    ReadoutDataRepository,
    RunRepository,
)
from cellar.domain.screening_assay.run import Run
from cellar.domain.screening_assay.target import TargetRef
from cellar.domain.shared.errors import DomainError


@dataclass(frozen=True, kw_only=True)
class ListRunsWithCountsQuery(Query):
    workspace_id: uuid.UUID
    protocol_id: uuid.UUID
    tags: list[uuid.UUID] | None = None
    tag_logic: str = "any"


@dataclass(frozen=True)
class RunWithCounts:
    run: Run
    molecule_count: int
    targets: list[TargetRef] = field(default_factory=list)
    collections: list[CollectionCoverage] = field(default_factory=list)
    delta_tm: tuple[DeltaTmSummary, ...] = ()


class ListRunsWithCounts:
    """Return runs for a protocol with molecule counts and targets per run."""

    def __init__(
        self,
        uow: UnitOfWork,
        run_repo: RunRepository,
        readout_data_repo: ReadoutDataRepository,
        coverage_reader: CollectionCoverageReader,
        protocol_repo: ProtocolRepository,
        step_repo: MeltingStepRepository,
        curve_repo: MeasuredCurveRepository,
    ) -> None:
        self._uow = uow
        self._run_repo = run_repo
        self._rd_repo = readout_data_repo
        self._coverage_reader = coverage_reader
        self._protocol_repo = protocol_repo
        self._step_repo = step_repo
        self._curve_repo = curve_repo

    async def __call__(
        self,
        input: ListRunsWithCountsQuery,
        auth: AuthContext | None = None,
    ) -> Result[list[RunWithCounts], DomainError]:
        require_workspace_role(auth, "viewer")
        require_same_workspace(auth, input.workspace_id)
        async with self._uow:
            runs = await self._run_repo.find_by_protocol(
                input.workspace_id,
                input.protocol_id,
                tags=input.tags,
                tag_logic=input.tag_logic,
            )
            counts = await self._rd_repo.get_molecule_counts(
                input.workspace_id, [r.id for r in runs]
            )
            targets = await self._run_repo.find_target_refs_for_runs(
                input.workspace_id, [r.id for r in runs]
            )
            coverage = await self._coverage_reader.run_coverage(
                input.workspace_id, [r.id for r in runs]
            )
            protocol = await self._protocol_repo.find_by_id_in_workspace(
                input.workspace_id, input.protocol_id
            )
            configs = [
                rd.melt_config
                for rd in (protocol.readout_definitions if protocol else [])
                if rd.melt_config is not None
            ]
            delta_tm: dict[uuid.UUID, tuple[DeltaTmSummary, ...]] = {}
            if any(c.measure is MeltMeasure.DELTA_TM for c in configs):
                # ponytail: two queries per run; cassette protocols hold few runs. Batch by
                # run ids if a protocol's run list grows slow.
                for r in runs:
                    steps = await self._step_repo.find_by_run(input.workspace_id, r.id)
                    traced = await self._curve_repo.list_traced(input.workspace_id, r.id)
                    delta_tm[r.id] = delta_tm_summaries(
                        configs,
                        [(w.id, w.well_type) for w in r.wells],
                        [st.fact for st in steps],
                        traced,
                    )
            return Success(
                [
                    RunWithCounts(
                        run=r,
                        molecule_count=counts.get(r.id, 0),
                        targets=targets.get(r.id, []),
                        collections=coverage.get(r.id, []),
                        delta_tm=delta_tm.get(r.id, ()),
                    )
                    for r in runs
                ]
            )
