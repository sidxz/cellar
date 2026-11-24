"use client";

import { DataGrid } from "@/shared/components/data-grid/data-grid";
import { EmptyState } from "@/shared/components/empty-state";
import { StatusBadge } from "@/shared/components/status-badge";
import { Badge } from "@/shared/components/ui/badge";
import { Button } from "@/shared/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/shared/components/ui/select";
import { useWorkspaceMembers } from "@/shared/hooks/use-workspace-members";
import { shortId } from "@/shared/lib/utils";
import type {
  ColDef,
  ColGroupDef,
  ICellRendererParams,
  SelectionChangedEvent,
} from "ag-grid-community";
import { FlaskConical } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useMemo, useState } from "react";
import { useCurvePositions } from "../../hooks/use-curve-positions";
import { useRunsByProtocol } from "../../hooks/use-runs";
import { deriveConditionColumns, readConditionCell } from "../../lib/conditions";
import { compareCurvesChoice } from "../../lib/curve-selection";
import { formatDelta, formatTm } from "../../lib/melt-results";
import { worstZPrime } from "../../lib/qc-metrics";
import { type Protocol, RUN_STATUS_LABELS, type Run } from "../../types";
import { RunColumnsMenu, useRunColumnChoices } from "./run-columns-menu";

const NO_FILTER = {};

interface RunsTabProps {
  protocol: Protocol;
  protocolId: string;
  /** "Compare curves": the selected runs that have curves. */
  onCompareCurves: (runIds: string[]) => void;
  /** Opens New run; absent when the protocol cannot take runs (draft, retired). */
  onNewRun?: () => void;
}

/** Coverage fraction (0–1, or null) → "42%" / "—". */
function coveragePct(fraction: number | null): string {
  return fraction == null ? "—" : `${Math.round(fraction * 100)}%`;
}

function zPrimeBadge(qcMetrics: Record<string, unknown> | null) {
  const zp = worstZPrime(qcMetrics);
  if (zp == null) return <span className="text-muted-foreground">&mdash;</span>;
  if (zp >= 0.5)
    return (
      <Badge variant="outline" className="border-success/40 text-success">
        {zp.toFixed(2)}
      </Badge>
    );
  if (zp >= 0)
    return (
      <Badge variant="outline" className="border-yellow-500/40 text-yellow-400">
        {zp.toFixed(2)}
      </Badge>
    );
  return (
    <Badge variant="outline" className="border-destructive/40 text-destructive">
      {zp.toFixed(2)}
    </Badge>
  );
}

export function RunsTab({ protocol, protocolId, onCompareCurves, onNewRun }: RunsTabProps) {
  const router = useRouter();
  const { data: runs, isLoading } = useRunsByProtocol(protocolId);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const { choices, toggle: toggleColumn, reset: resetColumns } = useRunColumnChoices(protocolId);
  // Ticked rows (the checkbox column); a row click still opens the run.
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const hasCurves = protocol.has_measured_curves === true;
  // A run in this list does not say whether it has curves; the curve positions'
  // run list (no filter, so no positions) does.
  const { data: curveRuns } = useCurvePositions(protocolId, NO_FILTER, hasCurves);
  const choice = useMemo(
    () => compareCurvesChoice(selectedIds, new Set(curveRuns?.runs.map((r) => r.run_id))),
    [selectedIds, curveRuns],
  );
  const handleSelectionChanged = useCallback((e: SelectionChangedEvent<Run>) => {
    setSelectedIds(e.api.getSelectedRows().map((r) => r.id));
  }, []);
  const { data: members } = useWorkspaceMembers();

  const memberName = useCallback(
    (userId: string) => members?.find((m) => m.user_id === userId)?.name ?? null,
    [members],
  );

  const filteredRuns = useMemo(() => {
    if (!runs) return [];
    if (statusFilter === "all") return runs;
    return runs.filter((r) => r.status === statusFilter);
  }, [runs, statusFilter]);

  // One column per condition variable any run records, typed from the protocol's
  // definitions. Derived from all runs (not the status-filtered subset) so the
  // column set is stable as the status filter changes.
  const conditionGroup = useMemo<ColGroupDef<Run> | null>(() => {
    const specs = deriveConditionColumns(runs, protocol.condition_definitions ?? []);
    if (specs.length === 0) return null;
    return {
      headerName: "Conditions",
      children: specs.map((spec) => ({
        colId: `cond:${spec.key}`,
        headerName:
          spec.type === "numeric" && spec.unit ? `${spec.label} (${spec.unit})` : spec.label,
        headerTooltip: spec.unit ? `${spec.label} (${spec.unit})` : spec.label,
        width: 170,
        minWidth: 150,
        wrapText: true,
        autoHeight: true,
        // Per-column override: the grid sets suppressFilters, but condition
        // columns are sortable + filterable via the header menu.
        sortable: true,
        filter: spec.type === "numeric" ? "agNumberColumnFilter" : "agTextColumnFilter",
        valueGetter: (p) => readConditionCell(p.data?.conditions, spec),
        valueFormatter: (p) => (p.value == null || p.value === "" ? "—" : String(p.value)),
      })),
    };
  }, [runs, protocol.condition_definitions]);

  // Targets / collections are run associations — show each column only when at
  // least one run carries the data (mirrors the conditions rule). Derived from
  // all runs so the column set is stable across the status filter.
  const hasTargets = useMemo(() => (runs ?? []).some((r) => (r.targets?.length ?? 0) > 0), [runs]);
  const hasCollections = useMemo(
    () => (runs ?? []).some((r) => (r.collections?.length ?? 0) > 0),
    [runs],
  );

  const associationColumns = useMemo<ColDef<Run>[]>(() => {
    const cols: ColDef<Run>[] = [];
    if (hasTargets) {
      cols.push({
        colId: "targets",
        headerName: "Target",
        flex: 1,
        minWidth: 150,
        wrapText: true,
        autoHeight: true,
        cellClass: "text-sm",
        filter: "agTextColumnFilter",
        // Keep associations as wrapping text; chips stay on the run-detail header.
        valueGetter: (p) => (p.data?.targets ?? []).map((t) => t.name).join(", "),
        valueFormatter: (p) => p.value || "—",
        tooltipValueGetter: (p) => (p.value as string) || null,
      });
    }
    if (hasCollections) {
      cols.push({
        colId: "collections",
        headerName: "Collection",
        flex: 1,
        minWidth: 170,
        wrapText: true,
        autoHeight: true,
        cellClass: "text-sm",
        filter: "agTextColumnFilter",
        // "<library> (<coverage>%)" — names the library and keeps the coverage
        // number; full covered/total rides in the tooltip.
        valueGetter: (p) =>
          (p.data?.collections ?? [])
            .map((c) => `${c.name} (${coveragePct(c.fraction)})`)
            .join(", "),
        valueFormatter: (p) => p.value || "—",
        tooltipValueGetter: (p) => {
          const runCols = p.data?.collections ?? [];
          if (runCols.length === 0) return null;
          return runCols
            .map((c) => `${c.name}: ${c.covered}/${c.total} (${coveragePct(c.fraction)})`)
            .join(", ");
        },
      });
    }
    return cols;
  }, [hasTargets, hasCollections]);

  // A thermal shift run's quality is its reference Tm and its control's ΔTm, per ΔTm
  // transition; plates and Z′ mean nothing for a cassette.
  const transitions = useMemo(
    () => [
      ...new Set((runs ?? []).flatMap((r) => (r.delta_tm_summaries ?? []).map((d) => d.window))),
    ],
    [runs],
  );
  const qualityColumns = useMemo<ColDef<Run>[]>(() => {
    if (transitions.length === 0)
      return [
        {
          headerName: "Plates",
          field: "plate_count",
          width: 90,
          minWidth: 90,
          cellClass: "tabular-nums",
        },
        {
          headerName: "Z\u2032",
          field: "qc_metrics",
          width: 90,
          minWidth: 90,
          cellRenderer: (params: ICellRendererParams<Run>) => zPrimeBadge(params.value),
        },
      ];
    const named = (label: string, window: string) =>
      transitions.length > 1 ? `${label} · ${window} (°C)` : `${label} (°C)`;
    const summary = (r: Run | undefined, window: string) =>
      r?.delta_tm_summaries?.find((d) => d.window === window);
    return transitions.flatMap((window) => [
      {
        colId: `reference-tm:${window}`,
        headerName: named("Reference Tm", window),
        width: 150,
        minWidth: 130,
        cellClass: "tabular-nums",
        valueGetter: (p) => summary(p.data, window)?.reference_tm ?? null,
        valueFormatter: (p) => (p.value == null ? "\u2014" : formatTm(p.value)),
      },
      {
        colId: `control-delta-tm:${window}`,
        headerName: named("Positive control ΔTm", window),
        width: 150,
        minWidth: 130,
        cellClass: "tabular-nums",
        valueGetter: (p) => summary(p.data, window)?.control_delta_tm ?? null,
        valueFormatter: (p) => (p.value == null ? "\u2014" : formatDelta(p.value)),
      },
    ]);
  }, [transitions]);

  const columnDefs = useMemo<(ColDef<Run> | ColGroupDef<Run>)[]>(
    () => [
      {
        headerName: "Run Date",
        field: "run_date",
        width: 140,
        minWidth: 140,
        pinned: "left",
        cellClass: "tabular-nums",
      },
      {
        headerName: "Scientist",
        field: "operator",
        width: 180,
        minWidth: 180,
        wrapText: true,
        autoHeight: true,
        filter: "agTextColumnFilter",
        valueGetter: (p) =>
          p.data ? (memberName(p.data.operator) ?? shortId(p.data.operator)) : null,
      },
      ...associationColumns,
      ...(conditionGroup ? [conditionGroup] : []),
      {
        headerName: "Molecules",
        field: "molecule_count",
        width: 110,
        minWidth: 110,
        cellClass: "tabular-nums",
        valueFormatter: (p) => (p.value != null && p.value > 0 ? String(p.value) : "\u2014"),
      },
      ...qualityColumns,
      {
        headerName: "Status",
        field: "status",
        width: 110,
        minWidth: 110,
        cellRenderer: (params: ICellRendererParams<Run>) => <StatusBadge status={params.value} />,
      },
      {
        headerName: "Notes",
        field: "notes",
        pinned: "right",
        width: 360,
        minWidth: 320,
        wrapText: true,
        autoHeight: true,
        cellRenderer: (params: ICellRendererParams<Run>) => {
          const text = params.value as string | null;
          if (!text) return <span className="text-muted-foreground">&mdash;</span>;
          return (
            <span className="block whitespace-pre-wrap break-words text-sm leading-relaxed">
              {text}
            </span>
          );
        },
      },
    ],
    [memberName, conditionGroup, associationColumns, qualityColumns],
  );

  const { visibleColumns, columnOptions } = useMemo(() => {
    const options: { id: string; label: string; visible: boolean; locked: boolean }[] = [];
    const configure = (column: ColDef<Run>, group?: string): ColDef<Run> => {
      const id = column.colId ?? column.field ?? "";
      const locked = id === "run_date";
      const optional = id === "targets" || id === "collections" || id.startsWith("cond:");
      const visible = locked || (choices[id] ?? !optional);
      options.push({
        id,
        label: group ? `${group} · ${column.headerName}` : (column.headerName ?? id),
        visible,
        locked,
      });
      return { ...column, hide: !visible, lockVisible: locked };
    };
    const columns = columnDefs.map((column) =>
      "children" in column
        ? {
            ...column,
            children: column.children.map((child) =>
              configure(child as ColDef<Run>, column.headerName),
            ),
          }
        : configure(column),
    );
    return { visibleColumns: columns, columnOptions: options };
  }, [columnDefs, choices]);

  return (
    <DataGrid<Run>
      rowData={filteredRuns}
      columnDefs={visibleColumns}
      loading={isLoading}
      height="min(70vh, 48rem)"
      rowHeight={52}
      defaultColDef={{
        sortable: true,
        resizable: true,
        suppressMovable: true,
        filter: false,
        minWidth: 100,
        wrapHeaderText: true,
        autoHeaderHeight: true,
        cellStyle: { lineHeight: "1.5", paddingTop: 12, paddingBottom: 12 },
      }}
      suppressFilters
      enableMultiSelect
      onSelectionChanged={handleSelectionChanged}
      // Keeps the ticks across a refetch.
      getRowId={(p) => p.data.id}
      // Compare curves and the status filter share the grid's toolbar row,
      // right of the quick filter.
      toolbarActions={
        <>
          {hasCurves && (
            <>
              {choice.note && <span className="text-sm text-muted-foreground">{choice.note}</span>}
              <span className="text-sm text-muted-foreground">{selectedIds.length} selected</span>
              <Button
                size="sm"
                variant="outline"
                disabled={!curveRuns || !!choice.disabledReason}
                title={choice.disabledReason ?? undefined}
                onClick={() => onCompareCurves(choice.runIds)}
              >
                Compare traces
              </Button>
            </>
          )}
          <RunColumnsMenu columns={columnOptions} onToggle={toggleColumn} onReset={resetColumns} />
          <Select value={statusFilter} onValueChange={setStatusFilter}>
            <SelectTrigger className="w-[160px]">
              <SelectValue placeholder="Filter by status" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Statuses</SelectItem>
              {Object.entries(RUN_STATUS_LABELS).map(([v, l]) => (
                <SelectItem key={v} value={v}>
                  {l}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </>
      }
      onRowClick={(run) => router.push(`/assays/runs/${run.id}`)}
      emptyState={
        <EmptyState
          icon={FlaskConical}
          title="No runs"
          description="Create a run to start collecting screening data."
          action={onNewRun ? { label: "New run", onClick: onNewRun } : undefined}
        />
      }
    />
  );
}
