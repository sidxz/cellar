import { fireEvent, render, screen } from "@testing-library/react";
import type { ColDef, ColGroupDef } from "ag-grid-community";
import type { ReactElement, ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Protocol, Run } from "../../types";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/shared/hooks/use-workspace-members", () => ({
  useWorkspaceMembers: () => ({ data: [] }),
}));
vi.mock("@/features/workspace-config/hooks/use-organizations", () => ({
  useOrganizations: () => ({ data: [] }),
}));

const runs = [
  {
    id: "r1",
    run_date: "2026-11-05",
    operator: "u1",
    status: "completed",
    conditions: { Strain: "H37Rv" },
  },
  { id: "r2", run_date: "2026-11-04", operator: "u1", status: "draft" },
  { id: "r3", run_date: "2026-11-03", operator: "u1", status: "approved" },
] as unknown as Run[];
const listed = { runs };
vi.mock("../../hooks/use-runs", () => ({
  useRunsByProtocol: () => ({ data: listed.runs, isLoading: false }),
}));

const positionCalls: unknown[][] = [];
vi.mock("../../hooks/use-curve-positions", () => ({
  useCurvePositions: (...args: unknown[]) => {
    positionCalls.push(args);
    return { data: { runs: [{ run_id: "r1" }, { run_id: "r3" }], positions: [] } };
  },
}));

// AG Grid needs a layout engine; the stub shows the toolbar and lets a test
// tick rows the way the grid's checkbox column reports them.
const gridProps: Record<string, unknown>[] = [];
vi.mock("@/shared/components/data-grid/data-grid", () => ({
  DataGrid: (props: {
    rowData: Run[];
    toolbarActions?: ReactNode;
    onSelectionChanged?: (e: { api: { getSelectedRows: () => Run[] } }) => void;
    onRowClick?: (run: Run) => void;
  }) => {
    gridProps.push(props as unknown as Record<string, unknown>);
    const tick = (ids: string[]) =>
      props.onSelectionChanged?.({
        api: { getSelectedRows: () => props.rowData.filter((r) => ids.includes(r.id)) },
      });
    return (
      <div>
        <div data-testid="toolbar">{props.toolbarActions}</div>
        <button type="button" onClick={() => tick(["r1", "r2", "r3"])}>
          tick three
        </button>
        <button type="button" onClick={() => tick(["r2"])}>
          tick r2
        </button>
        <button type="button" onClick={() => props.onRowClick?.(props.rowData[0])}>
          open first row
        </button>
      </div>
    );
  },
}));

import { RunsTab } from "./runs-tab";

const protocol = (has_measured_curves: boolean | null) =>
  ({ id: "p1", condition_definitions: [], has_measured_curves }) as unknown as Protocol;

describe("RunsTab Compare curves", () => {
  beforeEach(() => {
    localStorage.clear();
    push.mockClear();
    positionCalls.length = 0;
    gridProps.length = 0;
  });

  it("shows the count beside Compare curves, not inside it", () => {
    const onCompare = vi.fn();
    render(<RunsTab protocol={protocol(true)} protocolId="p1" onCompareCurves={onCompare} />);
    expect(gridProps.at(-1)).toMatchObject({ enableMultiSelect: true });

    const button = screen.getByRole("button", { name: "Compare traces" });
    expect(button).toBeDisabled();
    expect(screen.getByText("0 selected")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "tick three" }));
    expect(screen.getByText("3 selected")).toBeInTheDocument();
    expect(button).toHaveTextContent(/^Compare traces$/);
    expect(button).not.toBeDisabled();
    expect(screen.getByText(/2 of the 3/)).toBeInTheDocument();

    fireEvent.click(button);
    expect(onCompare).toHaveBeenCalledWith(["r1", "r3"]);

    fireEvent.click(screen.getByRole("button", { name: "tick r2" }));
    expect(screen.getByRole("button", { name: "Compare traces" })).toBeDisabled();
  });

  it("keeps a row click opening the run", () => {
    render(<RunsTab protocol={protocol(true)} protocolId="p1" onCompareCurves={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "open first row" }));
    expect(push).toHaveBeenCalledWith("/assays/runs/r1");
  });

  const columns = (): ColDef<Run>[] =>
    (gridProps.at(-1)?.columnDefs as (ColDef<Run> | ColGroupDef<Run>)[]).flatMap((column) =>
      "children" in column ? (column.children as ColDef<Run>[]) : [column],
    );

  it("shows a thermal run's reference Tm and control ΔTm in place of Plates and Z′", () => {
    const thermal = {
      id: "t1",
      run_date: "2026-11-02",
      operator: "u1",
      status: "completed",
      delta_tm_summaries: [{ window: "Unfolding", reference_tm: 57.25, control_delta_tm: 5.71 }],
    } as unknown as Run;
    listed.runs = [thermal];
    try {
      render(<RunsTab protocol={protocol(true)} protocolId="p1" onCompareCurves={vi.fn()} />);
      const cols = columns();
      expect(cols.some((c) => c.field === "plate_count" || c.field === "qc_metrics")).toBe(false);
      const value = (id: string) => {
        const col = cols.find((c) => c.colId === id) as ColDef<Run>;
        const getter = col.valueGetter as (p: { data: Run }) => unknown;
        const v = getter({ data: thermal });
        return [
          col.headerName,
          (col.valueFormatter as (p: { value: unknown }) => string)({ value: v }),
        ];
      };
      expect(value("reference-tm:Unfolding")).toEqual(["Reference Tm (°C)", "57.3"]);
      expect(value("control-delta-tm:Unfolding")).toEqual(["Positive control ΔTm (°C)", "+5.7"]);
    } finally {
      listed.runs = runs;
    }
  });

  it("defaults to core run facts and full notes, with no Lab column", () => {
    render(<RunsTab protocol={protocol(false)} protocolId="p1" onCompareCurves={vi.fn()} />);
    expect(columns().some((column) => column.field === "performed_at_org_id")).toBe(false);
    expect(columns().find((column) => column.field === "notes")?.hide).toBe(false);
    expect(columns().find((column) => column.colId === "cond:Strain")?.hide).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Columns" }));
    expect(screen.getByRole("checkbox", { name: "Run Date" })).toBeDisabled();
  });

  it("remembers optional condition columns and resets to defaults", () => {
    const first = render(
      <RunsTab protocol={protocol(false)} protocolId="p1" onCompareCurves={vi.fn()} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Columns" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Conditions · Strain" }));
    expect(columns().find((column) => column.colId === "cond:Strain")?.hide).toBe(false);
    first.unmount();
    render(<RunsTab protocol={protocol(false)} protocolId="p1" onCompareCurves={vi.fn()} />);
    expect(columns().find((column) => column.colId === "cond:Strain")?.hide).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Columns" }));
    fireEvent.click(screen.getByRole("button", { name: "Reset to defaults" }));
    expect(columns().find((column) => column.colId === "cond:Strain")?.hide).toBe(true);
  });

  it("keeps visibility choices separate when switching protocols", () => {
    const view = render(
      <RunsTab protocol={protocol(false)} protocolId="p1" onCompareCurves={vi.fn()} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Columns" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Notes" }));
    expect(columns().find((column) => column.field === "notes")?.hide).toBe(true);
    view.rerender(<RunsTab protocol={protocol(false)} protocolId="p2" onCompareCurves={vi.fn()} />);
    expect(columns().find((column) => column.field === "notes")?.hide).toBe(false);
    view.rerender(<RunsTab protocol={protocol(false)} protocolId="p1" onCompareCurves={vi.fn()} />);
    expect(columns().find((column) => column.field === "notes")?.hide).toBe(true);
  });

  it.each([false, null])(
    "offers no Compare curves on a protocol without measured curves (%s)",
    (flag) => {
      render(<RunsTab protocol={protocol(flag)} protocolId="p1" onCompareCurves={vi.fn()} />);
      expect(screen.queryByRole("button", { name: "Compare traces" })).not.toBeInTheDocument();
      expect(screen.queryByText(/selected/)).not.toBeInTheDocument();
      // Nothing asked of the curves endpoint.
      expect(positionCalls.every((c) => c[2] === false)).toBe(true);
    },
  );
});

describe("RunsTab with no runs", () => {
  it("offers New run in its empty state", () => {
    const onNewRun = vi.fn();
    render(
      <RunsTab
        protocol={protocol(false)}
        protocolId="p1"
        onCompareCurves={vi.fn()}
        onNewRun={onNewRun}
      />,
    );
    const empty = gridProps.at(-1)?.emptyState as ReactElement<{
      action?: { label: string; onClick: () => void };
    }>;
    expect(empty.props.action?.label).toBe("New run");
    empty.props.action?.onClick();
    expect(onNewRun).toHaveBeenCalledTimes(1);
  });
});
