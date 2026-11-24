import { describe, expect, it } from "vitest";
import { defaultReadout } from "../components/create-protocol/form-values";
import { readoutDefinitionsPayload, transitionsPayload } from "./protocol-create-payload";

describe("readoutDefinitionsPayload", () => {
  it("sends a per-well formula's scope and the way its wells combine", () => {
    const [, dtm] = readoutDefinitionsPayload([
      { ...defaultReadout(1), name: "Tm" },
      {
        ...defaultReadout(2),
        name: "ΔTm",
        is_calculated: true,
        calculation_formula: "[Tm] - neg_mean([Tm])",
        calculation_scope: "well",
        aggregation: "median",
      },
    ]);
    expect(dtm).toMatchObject({ calculation_scope: "well", aggregation: "median" });
  });

  it("sends the best value chosen for a number, and none left to its kind", () => {
    const [tm, dtm] = readoutDefinitionsPayload([
      { ...defaultReadout(1), name: "Tm" },
      { ...defaultReadout(2), name: "ΔTm", best_direction: "magnitude" },
    ]);
    expect(tm.best_direction).toBeNull();
    expect(dtm.best_direction).toBe("magnitude");
  });

  it("sends the layer a curve fits", () => {
    const [, ic50] = readoutDefinitionsPayload([
      { ...defaultReadout(1), name: "Signal", normalizations: ["percent_inhibition", "z_score"] },
      {
        ...defaultReadout(2),
        name: "IC50",
        data_type: "dose_response",
        dr_y_readout: "Signal",
        dr_y_normalization: "z_score",
      },
    ]);
    expect(ic50.dose_response_config?.y_normalization).toBe("z_score");
  });

  it("sends no layer the Y readout no longer calculates", () => {
    const [, ic50] = readoutDefinitionsPayload([
      { ...defaultReadout(1), name: "Signal", normalizations: [] },
      {
        ...defaultReadout(2),
        name: "IC50",
        data_type: "dose_response",
        dr_y_readout: "Signal",
        dr_y_normalization: "percent_inhibition",
      },
    ]);
    expect(ic50.dose_response_config?.y_normalization).toBeNull();
  });

  it("sends no layer when the curve leaves it to the readout's only one", () => {
    const [, ic50] = readoutDefinitionsPayload([
      { ...defaultReadout(1), name: "Signal", normalizations: ["percent_inhibition"] },
      { ...defaultReadout(2), name: "IC50", data_type: "dose_response", dr_y_readout: "Signal" },
    ]);
    expect(ic50.dose_response_config?.y_normalization).toBeNull();
  });
});

describe("transitionsPayload", () => {
  const block = {
    name: " Unfolding ",
    channel_key: "ratio",
    low: "54",
    high: "95",
    tm: true,
    delta_tm: true,
  };

  it("sends each transition with the values it reports, Tm before ΔTm", () => {
    expect(transitionsPayload([block])).toEqual([
      {
        window: "Unfolding",
        channel_key: "ratio",
        low: 54,
        high: 95,
        measures: ["tm", "delta_tm"],
      },
    ]);
    expect(transitionsPayload([{ ...block, tm: false }])[0].measures).toEqual(["delta_tm"]);
  });

  it("falls back to the full ramp for a range left blank", () => {
    const [t] = transitionsPayload([{ ...block, low: " ", high: "" }]);
    expect([t.low, t.high]).toEqual([20, 95]);
  });

  it("drops a transition that reports nothing or has no name", () => {
    expect(transitionsPayload([{ ...block, tm: false, delta_tm: false }])).toEqual([]);
    expect(transitionsPayload([{ ...block, name: "  " }])).toEqual([]);
  });
});
