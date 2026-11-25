import { z } from "zod";
import { WELL_CONC_X } from "../../lib/readout-constants";
import type { DoseUnit, InterceptSpec, PickListValue, ReadoutNormalization } from "../../types";

// ---------------------------------------------------------------------------
// Zod schemas
// ---------------------------------------------------------------------------

export const readoutSchema = z.object({
  name: z.string(),
  data_type: z.string(),
  unit: z.string(),
  aggregation: z.string(),
  normalizations: z.array(z.string()) as z.ZodArray<
    z.ZodType<ReadoutNormalization, ReadoutNormalization>
  >,
  is_calculated: z.boolean(),
  calculation_formula: z.string(),
  /** What the formula is worked out for: each compound, or each well with its plate's controls. */
  calculation_scope: z.enum(["compound", "well"]),
  /** Which of a compound's values stands for it; "" reads a number highest. */
  best_direction: z.enum(["", "high", "low", "magnitude"]),
  display_order: z.number(),
  pick_list_values: z.array(
    z.object({ label: z.string(), color: z.string().nullable().optional() }),
  ) as z.ZodArray<z.ZodType<PickListValue, PickListValue>>,
  dr_curve_type: z.string(),
  dr_x_readout: z.string(),
  dr_y_readout: z.string(),
  /** Which calculated layer of the Y readout the curve fits; "" = its only layer. */
  dr_y_normalization: z.string(),
  dr_hill_constraint: z.string(),
  dr_normalization_scope: z.string(),
  dr_activity_threshold: z.string(),
  // Per-spec intercepts derived from the same Hill fit. Empty defaults
  // server-side to a single 50% intercept seeded from `dr_curve_type`.
  dr_intercepts: z.array(
    z.object({
      kind: z.enum(["ic", "ec"]),
      level: z.number(),
      basis: z.enum(["relative_percent", "absolute"]),
      label: z.string().nullable().optional(),
    }),
  ) as z.ZodArray<z.ZodType<InterceptSpec, InterceptSpec>>,
});

export const conditionSchema = z.object({
  name: z.string(),
  data_type: z.string(),
  unit: z.string(),
  pick_list_values: z.array(z.string()),
  /** Set only when every run uses the same value (Hypoxia: yes); "" for the usual case, a
   *  condition each run records. */
  fixed_value: z.string(),
});

/** A transition set up with the protocol: a named temperature range on a signal and the values
 *  it reports. Limits stay text while typed; blank falls back to the full ramp. */
export const transitionSchema = z.object({
  name: z.string(),
  channel_key: z.string(),
  low: z.string(),
  high: z.string(),
  tm: z.boolean(),
  delta_tm: z.boolean(),
});

export const protocolSchema = z.object({
  protocol_type: z.string(),
  discriminator: z.string(),
  target_ids: z.array(z.string()),
  category: z.string(),
  description: z.string(),
  dose_unit: z.string() as z.ZodType<DoseUnit, DoseUnit>,
  readouts: z.array(readoutSchema),
  transitions: z.array(transitionSchema),
  conditions: z.array(conditionSchema),
});

export type ProtocolFormValues = z.infer<typeof protocolSchema>;

// ---------------------------------------------------------------------------
// Default factories
// ---------------------------------------------------------------------------

export function defaultReadout(order: number): ProtocolFormValues["readouts"][number] {
  return {
    name: "",
    data_type: "numeric",
    unit: "",
    aggregation: "none",
    normalizations: [],
    is_calculated: false,
    calculation_formula: "",
    calculation_scope: "compound",
    best_direction: "",
    display_order: order,
    pick_list_values: [],
    dr_curve_type: "ic50",
    dr_x_readout: WELL_CONC_X,
    dr_y_readout: "",
    dr_y_normalization: "",
    dr_hill_constraint: "unconstrained",
    dr_normalization_scope: "per_plate",
    dr_activity_threshold: "",
    dr_intercepts: [],
  };
}

export type TransitionValues = ProtocolFormValues["transitions"][number];

/** The full nanoDSF ramp: the suggested range until the first run shows where the protein unfolds. */
export const FULL_RAMP = { low: 20, high: 95 } as const;

/** A new transition: Unfolding over the full ramp on the first signal offered, Tm and ΔTm. */
export function defaultTransition(signals: readonly { key: string }[]): TransitionValues {
  return {
    name: "Unfolding",
    channel_key: signals[0]?.key ?? "ratio",
    low: String(FULL_RAMP.low),
    high: String(FULL_RAMP.high),
    tm: true,
    delta_tm: true,
  };
}

export function defaultCondition(): ProtocolFormValues["conditions"][number] {
  return { name: "", data_type: "text", unit: "", pick_list_values: [], fixed_value: "" };
}

export const DEFAULT_VALUES: ProtocolFormValues = {
  protocol_type: "biochemical",
  discriminator: "",
  target_ids: [],
  category: "",
  description: "",
  dose_unit: "uM",
  readouts: [defaultReadout(1)],
  transitions: [],
  conditions: [],
};
