import { describe, expect, it } from "vitest";
import { FORMULA_PRESETS } from "./formula-presets";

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
});
