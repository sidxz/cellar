/** Common per-well formulas, each for one chosen readout. Picking one fills the formula, and
 *  the name and unit when those are still empty; the scientist can edit all three after. */

const ref = (x: string) => `[${x}]`;
const same = (unit: string | null) => unit;

/** Which of a compound's values stands for it: highest, lowest, or largest change either way. */
export type BestDirection = "high" | "low" | "magnitude";

export interface FormulaPreset {
  id: string;
  label: string;
  formula: (readout: string) => string;
  /** The result's name, so nobody has to find a Δ key. */
  name: (readout: string) => string;
  /** The result's unit, from the source readout's. */
  unit: (sourceUnit: string | null) => string | null;
  /** How a compound's values are read when it differs from highest. */
  best?: BestDirection;
}

/** A readout a common formula can be worked out on. */
export interface PresetSource {
  name: string;
  unit: string | null;
}

export const FORMULA_PRESETS: readonly FormulaPreset[] = [
  {
    id: "minus-neg",
    label: "Difference from negative control (e.g. ΔTm against DMSO)",
    formula: (x) => `${ref(x)} - neg_mean(${ref(x)})`,
    name: (x) => `Δ${x}`,
    unit: same,
    best: "magnitude",
  },
  {
    id: "minus-ref",
    label: "Difference from reference",
    formula: (x) => `${ref(x)} - ref_mean(${ref(x)})`,
    name: (x) => `Δ${x}`,
    unit: same,
    best: "magnitude",
  },
  {
    id: "fold-neg",
    label: "Fold change vs negative control",
    formula: (x) => `${ref(x)} / neg_mean(${ref(x)})`,
    name: (x) => `${x} (fold change vs. negative control)`,
    unit: () => "fold",
  },
  {
    id: "percent-neg",
    label: "% of negative control",
    formula: (x) => `100 * ${ref(x)} / neg_mean(${ref(x)})`,
    name: (x) => `${x} (% of negative control)`,
    unit: () => "%",
  },
  {
    id: "minus-blank",
    label: "Blank-subtracted",
    formula: (x) => `${ref(x)} - blank_mean(${ref(x)})`,
    name: (x) => `${x}, blank-subtracted`,
    unit: same,
  },
];

/** The readouts a per-well formula can read: numbers measured per well (not a temperature
 *  window's) and other per-well formulas. Mirrors the protocol's own check. */
export function perWellSources(
  readouts: readonly {
    name: string;
    unit?: string | null;
    data_type: string;
    is_calculated: boolean;
    calculation_scope?: string | null;
    melt_config?: unknown;
  }[],
): PresetSource[] {
  return readouts
    .filter(
      (rd) =>
        rd.name.trim() &&
        rd.data_type === "numeric" &&
        !rd.melt_config &&
        (!rd.is_calculated || rd.calculation_scope === "well"),
    )
    .map((rd) => ({ name: rd.name.trim(), unit: rd.unit?.trim() || null }));
}

/** A per-well readout's values are combined per compound like measured ones, so choosing
 *  "For each well" turns "None" into the mean; any other choice stays. */
export function aggregationForScope(scope: "compound" | "well", aggregation: string): string {
  return scope === "well" && aggregation === "none" ? "mean" : aggregation;
}
