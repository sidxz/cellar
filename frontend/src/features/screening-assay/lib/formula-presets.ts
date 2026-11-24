/** Common per-well formulas, each for one chosen readout. Picking one fills the formula; the
 *  scientist can edit it after. */

const ref = (x: string) => `[${x}]`;

export interface FormulaPreset {
  id: string;
  label: string;
  formula: (readout: string) => string;
}

export const FORMULA_PRESETS: readonly FormulaPreset[] = [
  {
    id: "minus-neg",
    label: "Difference from negative control (e.g. ΔTm against DMSO)",
    formula: (x) => `${ref(x)} - neg_mean(${ref(x)})`,
  },
  {
    id: "minus-ref",
    label: "Difference from reference",
    formula: (x) => `${ref(x)} - ref_mean(${ref(x)})`,
  },
  {
    id: "fold-neg",
    label: "Fold change vs negative control",
    formula: (x) => `${ref(x)} / neg_mean(${ref(x)})`,
  },
  {
    id: "percent-neg",
    label: "% of negative control",
    formula: (x) => `100 * ${ref(x)} / neg_mean(${ref(x)})`,
  },
  {
    id: "minus-blank",
    label: "Blank-subtracted",
    formula: (x) => `${ref(x)} - blank_mean(${ref(x)})`,
  },
];

/** The readouts a per-well formula can read: numbers measured per well (not a temperature
 *  window's) and other per-well formulas. Mirrors the protocol's own check. */
export function perWellSources(
  readouts: readonly {
    name: string;
    data_type: string;
    is_calculated: boolean;
    calculation_scope?: string | null;
    melt_config?: unknown;
  }[],
): string[] {
  return readouts
    .filter(
      (rd) =>
        rd.name.trim() &&
        rd.data_type === "numeric" &&
        !rd.melt_config &&
        (!rd.is_calculated || rd.calculation_scope === "well"),
    )
    .map((rd) => rd.name.trim());
}

/** A per-well readout's values are combined per compound like measured ones, so choosing
 *  "For each well" turns "None" into the mean; any other choice stays. */
export function aggregationForScope(scope: "compound" | "well", aggregation: string): string {
  return scope === "well" && aggregation === "none" ? "mean" : aggregation;
}
