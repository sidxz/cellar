import { describe, expect, it } from "vitest";
import { FORMULA_PRESETS, aggregationForScope, perWellSources } from "./formula-presets";

describe("FORMULA_PRESETS", () => {
  it("offers the common per-well formulas, each for a chosen readout", () => {
    expect(FORMULA_PRESETS.map((p) => [p.label, p.formula("Tm")])).toEqual([
      ["Difference from negative control (e.g. ΔTm against DMSO)", "[Tm] - neg_mean([Tm])"],
      ["Difference from reference", "[Tm] - ref_mean([Tm])"],
      ["Fold change vs negative control", "[Tm] / neg_mean([Tm])"],
      ["% of negative control", "100 * [Tm] / neg_mean([Tm])"],
      ["Blank-subtracted", "[Tm] - blank_mean([Tm])"],
    ]);
  });

  it("names each result and gives its unit, from the readout it is worked out on", () => {
    expect(FORMULA_PRESETS.map((p) => [p.name("Tm"), p.unit("°C")])).toEqual([
      ["ΔTm", "°C"],
      ["ΔTm", "°C"],
      ["Tm (fold change vs. negative control)", "fold"],
      ["Tm (% of negative control)", "%"],
      ["Tm, blank-subtracted", "°C"],
    ]);
  });

  it("reads a difference from a control by the size of the change either way", () => {
    expect(FORMULA_PRESETS.map((p) => p.best ?? null)).toEqual([
      "magnitude",
      "magnitude",
      null,
      null,
      null,
    ]);
  });
});

describe("perWellSources", () => {
  it("offers numbers measured per well and other per-well formulas only", () => {
    const rd = (name: string, over: object = {}) => ({
      name,
      data_type: "numeric",
      is_calculated: false,
      calculation_scope: "compound",
      melt_config: null,
      ...over,
    });
    expect(
      perWellSources([
        rd("Tm"),
        rd("Note", { data_type: "text" }),
        rd("Class", { data_type: "pick_list" }),
        rd("IC50", { data_type: "dose_response" }),
        rd("Tm (Unfolding)", { melt_config: { window: "Unfolding" } }),
        rd("Avg", { is_calculated: true }),
        rd("ΔTm", { is_calculated: true, calculation_scope: "well" }),
        rd("  "),
      ]),
    ).toEqual([
      { name: "Tm", unit: null },
      { name: "ΔTm", unit: null },
    ]);
  });

  it("carries each source's unit", () => {
    expect(
      perWellSources([{ name: "Tm", unit: "°C", data_type: "numeric", is_calculated: false }]),
    ).toEqual([{ name: "Tm", unit: "°C" }]);
  });
});

describe("aggregationForScope", () => {
  it("combines a per-well readout's wells by their mean unless another way is chosen", () => {
    expect(aggregationForScope("well", "none")).toBe("mean");
    expect(aggregationForScope("well", "median")).toBe("median");
    expect(aggregationForScope("compound", "none")).toBe("none");
  });
});
