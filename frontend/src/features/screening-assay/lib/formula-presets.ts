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
