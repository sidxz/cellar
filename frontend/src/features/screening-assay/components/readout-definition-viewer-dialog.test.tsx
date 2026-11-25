import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ReadoutDefinition } from "../types";
import { ReadoutDefinitionViewerDialog } from "./readout-definition-viewer-dialog";

const dtm = {
  id: "dtm",
  name: "ΔTm",
  description: null,
  data_type: "numeric",
  unit: "°C",
  aggregation: "mean",
  precision: null,
  normalizations: [],
  is_calculated: true,
  calculation_formula: "[Tm] - neg_mean([Tm])",
  calculation_scope: "well",
  display_order: 1,
  pick_list_values: null,
  dose_response_config: null,
} as unknown as ReadoutDefinition;

describe("ReadoutDefinitionViewerDialog", () => {
  it("says a formula is worked out for each well", () => {
    render(<ReadoutDefinitionViewerDialog readoutDef={dtm} open onOpenChange={() => {}} />);
    expect(screen.getByDisplayValue("[Tm] - neg_mean([Tm])")).toBeInTheDocument();
    expect(
      screen.getByText("For each well, with its plate's control averages"),
    ).toBeInTheDocument();
  });

  it("names the best value chosen for the readout", () => {
    render(
      <ReadoutDefinitionViewerDialog
        readoutDef={{ ...dtm, best_direction: "magnitude" }}
        open
        onOpenChange={() => {}}
      />,
    );
    expect(screen.getByDisplayValue("Largest absolute value")).toBeInTheDocument();
  });

  it("says nothing of wells for a per-compound formula", () => {
    render(
      <ReadoutDefinitionViewerDialog
        readoutDef={{ ...dtm, calculation_scope: "compound", calculation_formula: "[Tm] * 2" }}
        open
        onOpenChange={() => {}}
      />,
    );
    expect(screen.queryByText(/For each well/)).not.toBeInTheDocument();
  });
});
