import type { ReadoutUsageResponse } from "@/shared/lib/api/model";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import type { Protocol } from "../../types";
import { DesignTab } from "./design-tab";

const remove = vi.hoisted(() => ({ mutate: vi.fn() }));
const update = vi.hoisted(() => ({ mutate: vi.fn() }));
const add = vi.hoisted(() => ({ mutate: vi.fn() }));
const usage = vi.hoisted(() => ({
  hook: vi.fn<(protocolId: string, enabled: boolean) => { data?: ReadoutUsageResponse[] }>(),
}));

const range = vi.hoisted(() => ({ preview: vi.fn(), change: vi.fn() }));
vi.mock("../../hooks/use-instrument-import", () => ({
  useInstrumentSignals: () => [{ key: "ratio", label: "Ratio 350/330" }],
}));
vi.mock("../../hooks/use-protocols", () => {
  const idle = () => ({ mutate: vi.fn(), isPending: false });
  return {
    fetchTransitionRangePreview: range.preview,
    useChangeTransitionRange: () => ({ mutate: range.change, isPending: false }),
    useAddReadoutDefinition: () => ({ mutate: add.mutate, isPending: false }),
    useRemoveReadoutDefinition: () => ({ mutate: remove.mutate, isPending: false }),
    useUpdateReadoutDefinition: () => ({ mutate: update.mutate, isPending: false }),
    useReadoutUsage: usage.hook,
    useProtocols: () => ({ data: [] }),
    useAddConditionDefinition: idle,
    useRemoveConditionDefinition: idle,
    useUpdateConditionDefinition: idle,
    useSetControlLayout: idle,
    useRemoveControlLayout: idle,
  };
});
vi.mock("../../hooks/use-plate-templates", () => ({ usePlateTemplates: () => ({ data: [] }) }));
vi.mock("@/shared/hooks/use-units", () => ({ useUnits: () => ({ data: [] }) }));
vi.mock("./protocol-control-convention-card", () => ({
  ProtocolControlConventionCard: () => null,
}));
vi.mock("../condition-group-table", () => ({ ConditionGroupTable: () => null }));
vi.mock("../temperature-window-dialog", () => ({ TemperatureWindowDialog: () => null }));
vi.mock("../../hooks/use-curve-positions", () => ({
  useCurvePositions: () => ({ data: undefined }),
}));
vi.mock("../plate-map-view", () => ({ PlateMapView: () => null }));
vi.mock("../readout-definition-viewer-dialog", () => ({
  ReadoutDefinitionViewerDialog: () => null,
}));

const readout = (id: string, name: string) => ({
  id,
  name,
  description: null,
  data_type: "numeric",
  unit: "AU",
  aggregation: "mean",
  precision: null,
  normalizations: [],
  is_calculated: false,
  calculation_formula: null,
  display_order: 0,
  pick_list_values: null,
  dose_response_config: null,
  melt_config: null,
});

const protocol = (over: object = {}) =>
  ({
    id: "p1",
    status: "active",
    is_locked: false,
    readout_definitions: [readout("used", "Signal"), readout("unused", "Sginal")],
    control_layouts: {},
    condition_definitions: [],
    ...over,
  }) as unknown as Protocol;

const USAGE: ReadoutUsageResponse[] = [
  {
    readout_definition_id: "used",
    in_use: true,
    reasons: ["has values in 3 runs", "used by a column of 2 campaigns"],
  },
  { readout_definition_id: "unused", in_use: false, reasons: [] },
];

const row = (name: string) => screen.getByText(name).closest("tr") as HTMLElement;
const editButton = (name: string) => within(row(name)).getByRole("button", { name: /^Edit/ });
const deleteButton = (name: string) => within(row(name)).queryByRole("button", { name: "Delete" });

beforeAll(() => {
  if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = vi.fn();
  if (!Element.prototype.hasPointerCapture)
    Element.prototype.hasPointerCapture = vi.fn(() => false);
  if (!Element.prototype.releasePointerCapture) Element.prototype.releasePointerCapture = vi.fn();
});

beforeEach(() => {
  remove.mutate.mockClear();
  usage.hook.mockReset();
  usage.hook.mockReturnValue({ data: USAGE });
});

describe("DesignTab, a readout worked out for each well", () => {
  it("opens showing For each well and keeps it on save", () => {
    update.mutate.mockClear();
    const dtm = {
      ...readout("dtm", "ΔTm"),
      unit: "°C",
      is_calculated: true,
      calculation_formula: "[Signal] - neg_mean([Signal])",
      calculation_scope: "well",
      aggregation: "median",
    };
    render(
      <DesignTab
        protocol={protocol({ readout_definitions: [readout("unused", "Signal"), dtm] })}
        protocolId="p1"
      />,
    );
    fireEvent.click(editButton("ΔTm"));
    expect(screen.getByRole("radio", { name: "For each well" })).toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: /^Save/ }));
    expect(update.mutate.mock.calls[0][0].data).toMatchObject({
      calculation_scope: "well",
      calculation_formula: "[Signal] - neg_mean([Signal])",
      aggregation: "median",
    });
  });

  it("shows the wells combined by their mean once a formula is worked out for each well", () => {
    update.mutate.mockClear();
    usage.hook.mockReturnValue({
      data: [...USAGE, { readout_definition_id: "avg", in_use: false, reasons: [] }],
    });
    const avg = {
      ...readout("avg", "Doubled"),
      aggregation: "none",
      is_calculated: true,
      calculation_formula: "[Signal] * 2",
    };
    render(
      <DesignTab
        protocol={protocol({ readout_definitions: [readout("unused", "Signal"), avg] })}
        protocolId="p1"
      />,
    );
    fireEvent.click(editButton("Doubled"));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).queryByText("Aggregation")).not.toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("radio", { name: "For each well" }));
    expect(within(dialog).getByText("Aggregation")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Save/ }));
    expect(update.mutate.mock.calls[0][0].data).toMatchObject({
      calculation_scope: "well",
      aggregation: "mean",
    });
  });
});

describe("DesignTab, a common formula in the readout dialog", () => {
  it("names the new readout and gives it the source's unit", async () => {
    render(<DesignTab protocol={protocol({ status: "draft" })} protocolId="p1" />);
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.click(within(dialog).getByRole("switch"));
    fireEvent.click(within(dialog).getByRole("combobox", { name: "Common formula" }));
    fireEvent.click(
      await screen.findByRole("option", {
        name: "Difference from negative control (e.g. ΔTm against DMSO)",
      }),
    );
    fireEvent.click(within(dialog).getByRole("combobox", { name: "Readout for the formula" }));
    fireEvent.click(await screen.findByRole("option", { name: "Signal" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Use formula" }));
    expect(within(dialog).getByDisplayValue("ΔSignal")).toBeInTheDocument();
    expect(within(dialog).getByDisplayValue("AU")).toBeInTheDocument();
    expect(within(dialog).getByDisplayValue("[Signal] - neg_mean([Signal])")).toBeInTheDocument();
    add.mutate.mockClear();
    fireEvent.click(within(dialog).getByRole("button", { name: /^(Add|Save)/ }));
    expect(add.mutate.mock.calls[0][0]).toMatchObject({ best_direction: "magnitude" });
  });

  it("keeps the best value chosen for a readout on save", () => {
    update.mutate.mockClear();
    const low = { ...readout("unused", "Signal"), best_direction: "low" };
    render(<DesignTab protocol={protocol({ readout_definitions: [low] })} protocolId="p1" />);
    fireEvent.click(editButton("Signal"));
    const dialog = screen.getByRole("dialog");
    expect(
      within(dialog).getByRole("combobox", { name: "Replicate value to use" }),
    ).toHaveTextContent("Lowest value");
    fireEvent.click(within(dialog).getByRole("button", { name: /^Save/ }));
    expect(update.mutate.mock.calls[0][0].data).toMatchObject({ best_direction: "low" });
  });
});

describe("DesignTab readouts of a published protocol", () => {
  it("lets an unused readout be removed and fully edited", () => {
    render(<DesignTab protocol={protocol()} protocolId="p1" />);
    expect(usage.hook).toHaveBeenCalledWith("p1", true);

    fireEvent.click(deleteButton("Sginal") as HTMLElement);
    expect(remove.mutate).toHaveBeenCalledWith("unused");

    expect(editButton("Sginal")).toHaveAttribute("title", "Edit");
    fireEvent.click(editButton("Sginal"));
    expect(screen.getByDisplayValue("Sginal")).toBeEnabled();
  });

  it("keeps a used readout to cosmetic edits and says what uses it", () => {
    render(<DesignTab protocol={protocol()} protocolId="p1" />);
    expect(deleteButton("Signal")).not.toBeInTheDocument();

    const title = editButton("Signal").getAttribute("title") ?? "";
    expect(title).toContain("has values in 3 runs; used by a column of 2 campaigns");
    expect(title).toContain("new version");

    fireEvent.click(editButton("Signal"));
    expect(screen.getByDisplayValue("Signal")).toBeDisabled();
    expect(screen.getByDisplayValue("AU")).toBeEnabled();
    expect(
      screen.getByText(/In use: has values in 3 runs; used by a column of 2 campaigns\./),
    ).toBeInTheDocument();
  });

  it("offers only the cosmetic edit until the usage has loaded", () => {
    usage.hook.mockReturnValue({ data: undefined });
    render(<DesignTab protocol={protocol()} protocolId="p1" />);
    expect(deleteButton("Sginal")).not.toBeInTheDocument();
    fireEvent.click(editButton("Sginal"));
    expect(screen.getByDisplayValue("Sginal")).toBeDisabled();
  });

  it("never removes the last readout", () => {
    usage.hook.mockReturnValue({ data: [USAGE[1]] });
    render(
      <DesignTab
        protocol={protocol({ readout_definitions: [readout("unused", "Sginal")] })}
        protocolId="p1"
      />,
    );
    expect(deleteButton("Sginal")).toBeDisabled();
  });
});

describe("DesignTab readouts elsewhere", () => {
  it("leaves a draft as it was: every readout edits fully and removes, usage unread", () => {
    render(<DesignTab protocol={protocol({ status: "draft" })} protocolId="p1" />);
    expect(usage.hook).toHaveBeenCalledWith("p1", false);
    for (const name of ["Signal", "Sginal"]) {
      expect(deleteButton(name)).toBeInTheDocument();
      expect(editButton(name)).toHaveAttribute("title", "Edit");
    }
    fireEvent.click(editButton("Signal"));
    expect(screen.getByDisplayValue("Signal")).toBeEnabled();
  });

  it("leaves a locked protocol as it was: nothing edits or removes, usage unread", () => {
    render(<DesignTab protocol={protocol({ is_locked: true })} protocolId="p1" />);
    expect(usage.hook).toHaveBeenCalledWith("p1", false);
    for (const name of ["Signal", "Sginal"]) {
      expect(deleteButton(name)).not.toBeInTheDocument();
      expect(within(row(name)).queryByRole("button", { name: /^Edit/ })).not.toBeInTheDocument();
    }
  });

  it("leaves a retired protocol as it was", () => {
    render(<DesignTab protocol={protocol({ status: "retired" })} protocolId="p1" />);
    expect(usage.hook).toHaveBeenCalledWith("p1", false);
    expect(deleteButton("Sginal")).not.toBeInTheDocument();
  });
});

describe("DesignTab transitions", () => {
  const melt = (id: string, name: string, measure: string) => ({
    ...readout(id, name),
    unit: "°C",
    melt_config: { window: "Unfolding", measure, channel_key: "ratio", low: 20, high: 95 },
  });
  const thermal = (over: object = {}) =>
    protocol({
      has_measured_curves: false,
      readout_definitions: [
        melt("tm", "Tm (Unfolding)", "tm"),
        melt("dtm", "ΔTm (Unfolding)", "delta_tm"),
      ],
      ...over,
    });

  beforeEach(() => {
    usage.hook.mockReturnValue({ data: [] });
    range.preview.mockReset();
    range.change.mockReset();
  });

  it("offers a new transition before any run has traces", () => {
    render(<DesignTab protocol={thermal()} protocolId="p1" />);
    expect(screen.getByRole("button", { name: "Add transition" })).toBeInTheDocument();
    expect(screen.getAllByText("Transition Unfolding: 20–95 °C, Ratio 350/330")).toHaveLength(2);
  });

  it("changes a transition's range in place when no other run is affected", async () => {
    range.preview.mockResolvedValue({
      allowed: true,
      refusal: null,
      runs_recalculated: 0,
      runs_losing_delta_tm: 0,
    });
    render(<DesignTab protocol={thermal()} protocolId="p1" />);
    expect(screen.getAllByRole("button", { name: "Change range for Unfolding" })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Change range for Unfolding" }));
    fireEvent.change(screen.getByRole("spinbutton", { name: "Minimum temperature (°C)" }), {
      target: { value: "54" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save range" }));
    await waitFor(() => expect(range.change).toHaveBeenCalledTimes(1));
    expect(range.change.mock.calls[0][0]).toEqual({ window: "Unfolding", low: 54, high: 95 });
  });

  it("says why when signed-off runs hold the range", async () => {
    range.preview.mockResolvedValue({
      allowed: false,
      refusal: "Transition 'Unfolding' is used by approved or locked runs (Run 2026-11-01).",
      runs_recalculated: 0,
      runs_losing_delta_tm: 0,
    });
    render(<DesignTab protocol={thermal()} protocolId="p1" />);
    fireEvent.click(screen.getByRole("button", { name: "Change range for Unfolding" }));
    fireEvent.click(screen.getByRole("button", { name: "Save range" }));
    expect(await screen.findByText(/used by approved or locked runs/)).toBeInTheDocument();
    expect(range.change).not.toHaveBeenCalled();
  });

  it("offers no range change on a locked protocol", () => {
    render(<DesignTab protocol={thermal({ is_locked: true })} protocolId="p1" />);
    expect(
      screen.queryByRole("button", { name: "Change range for Unfolding" }),
    ).not.toBeInTheDocument();
  });
});
