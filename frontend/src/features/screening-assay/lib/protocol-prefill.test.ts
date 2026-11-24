import { describe, expect, it } from "vitest";
import type { Protocol } from "../types";
import { prefillFromProtocol } from "./protocol-prefill";

const source = {
  id: "p1",
  protocol_type: "cell_based",
  category: "Growth inhibition",
  description: "d",
  dose_unit: "uM",
  discriminator: "resazurin",
  targets: [{ id: "t1" }],
  aliases: [{ label: "MABA", kind: "nickname" }],
  ontology_annotations: { organism: [{ term_id: "x", label: "Mtb" }] },
  references: [
    { kind: "doi", value: "10.1021/jm901137j" },
    { kind: "chembl_assay", value: "CHEMBL1054500" },
    { kind: "pmid", value: "19919034" },
  ],
  readout_definitions: [
    {
      name: "MIC",
      data_type: "numeric",
      unit: "uM",
      is_calculated: false,
      display_order: 1,
    },
  ],
  condition_definitions: [
    {
      name: "Stage",
      data_type: "pick_list",
      unit: null,
      pick_list_values: ["a", "b"],
      fixed_value: "a",
    },
  ],
} as unknown as Protocol;

describe("prefillFromProtocol", () => {
  const out = prefillFromProtocol(source);

  it("copies the facts, the form and the conditions with pick lists and fixed values", () => {
    expect(out.values.category).toBe("Growth inhibition");
    expect(out.values.target_ids).toEqual(["t1"]);
    expect(out.values.readouts.map((r) => r.name)).toEqual(["MIC"]);
    expect(out.values.conditions).toEqual([
      {
        name: "Stage",
        data_type: "pick_list",
        unit: "",
        pick_list_values: ["a", "b"],
        fixed_value: "a",
      },
    ]);
    expect(out.ontologyAnnotations).toEqual(source.ontology_annotations);
  });

  it("does not copy the discriminator or nicknames", () => {
    expect(out.values.discriminator).toBe("");
    expect(out).not.toHaveProperty("nicknames");
  });

  it("copies paper-level references only", () => {
    expect(out.references.map((r) => r.kind)).toEqual(["doi", "pmid"]);
  });
});

describe("prefillFromProtocol with a curve", () => {
  it("keeps the layer the source protocol's curve fits", () => {
    const withCurve = {
      ...source,
      readout_definitions: [
        {
          name: "Signal",
          data_type: "numeric",
          normalizations: ["percent_inhibition", "z_score"],
          is_calculated: false,
          display_order: 1,
        },
        {
          name: "IC50",
          data_type: "dose_response",
          unit: "uM",
          is_calculated: false,
          display_order: 2,
          dose_response_config: {
            curve_type: "ic50",
            x_readout_name: null,
            y_readout_name: "Signal",
            y_normalization: "z_score",
            hill_slope_constraint: "unconstrained",
            normalization_scope: "per_plate",
          },
        },
      ],
    } as unknown as Protocol;
    const ic50 = prefillFromProtocol(withCurve).values.readouts[1];
    expect(ic50.dr_y_readout).toBe("Signal");
    expect(ic50.dr_y_normalization).toBe("z_score");
  });
});

describe("prefillFromProtocol, thermal shift", () => {
  const melt = (name: string, measure: string) => ({
    name,
    data_type: "numeric",
    unit: "°C",
    is_calculated: false,
    display_order: 1,
    melt_config: { window: "Unfolding", measure, channel_key: "ratio", low: 54, high: 95 },
  });
  const out = prefillFromProtocol({
    ...source,
    readout_definitions: [melt("Tm (Unfolding)", "tm"), melt("ΔTm (Unfolding)", "delta_tm")],
  } as unknown as Protocol);

  it("starts the new protocol with the transition, not copies of its readouts", () => {
    expect(out.values.readouts).toEqual([]);
    expect(out.values.transitions).toEqual([
      { name: "Unfolding", channel_key: "ratio", low: "54", high: "95", tm: true, delta_tm: true },
    ]);
  });
});

describe("prefillFromProtocol, a per-well formula", () => {
  it("keeps what the formula is worked out for", () => {
    const perWell = {
      ...source,
      readout_definitions: [
        { name: "Tm", data_type: "numeric", unit: "°C", is_calculated: false, display_order: 1 },
        {
          name: "ΔTm",
          data_type: "numeric",
          unit: "°C",
          is_calculated: true,
          calculation_formula: "[Tm] - neg_mean([Tm])",
          calculation_scope: "well",
          best_direction: "magnitude",
          display_order: 2,
        },
      ],
    } as unknown as Protocol;
    const readouts = prefillFromProtocol(perWell).values.readouts;
    expect(readouts.map((r) => r.calculation_scope)).toEqual(["compound", "well"]);
    expect(readouts.map((r) => r.best_direction)).toEqual(["", "magnitude"]);
  });
});
