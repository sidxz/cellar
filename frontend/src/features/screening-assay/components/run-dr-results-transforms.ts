import { groupBy } from "@/shared/lib/group-by";
import { shortId } from "@/shared/lib/utils";
import { admittedClasses } from "../lib/hit-criteria-defaults";
import {
  type InterceptDisplay,
  boundText,
  curvePotency,
  doseRange,
  findInterceptValue,
  formatInterceptDisplay,
} from "../lib/intercept-label";
import { meetsRule } from "../lib/melt-hits";
import {
  type CurveClass,
  type DoseResponseCurve,
  type HitCriterion,
  type InterceptValue,
  type ReadoutData,
  type ReadoutDefinition,
  narrowInterceptValues,
} from "../types";
import { REPORTED_ENDPOINT_TITLE } from "./reported-endpoint-badge";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

interface CompoundRowBase {
  molecule_id: string;
  molecule_name: string;
  registration_number: string;
  synonyms: string[];
  smiles: string | null;
  batch_number: string | null;
  curve_type: string;
  /** The primary intercept: the fit's headline value, or a reported endpoint's value. */
  fitted_value: number;
  fitted_unit: string;
  curve_class: CurveClass | null;
  data_points: Array<{ x: number; y: number }> | null;
  /** Per-spec intercepts (EC50, EC90, IC10, ...) from this curve's fit.
   *  Columns matching protocol intercepts read values out of this list. */
  intercept_values: InterceptValue[] | null;
  /** The layer the curve fits (null: raw values), as the API names it. */
  fitted_layer?: string | null;
  /** All curves for this molecule in this run (for detail panel) */
  all_curves: DoseResponseCurve[];
}

/** One row in the grid = one compound (best curve per molecule) */
export interface FittedCurveRow extends CompoundRowBase {
  reported: null;
  hill_slope: number;
  top: number;
  bottom: number;
  r_squared: number;
  num_points: number;
}

/** A compound with no fitted curve in this run but a reported endpoint (a summary import)
 *  on the tab's dose-response readout. It stands for the primary intercept only. */
export interface ReportedEndpointRow extends CompoundRowBase {
  reported: { qualifier: "=" | "<" | ">"; replicate_count: number | null };
  hill_slope: null;
  top: null;
  bottom: null;
  r_squared: null;
  num_points: null;
}

export type CompoundCurveRow = FittedCurveRow | ReportedEndpointRow;

// ---------------------------------------------------------------------------
// Transforms
// ---------------------------------------------------------------------------

/** Group curves by molecule, pick best (lowest fitted_value for IC50-type).
 *
 * The enrichment reader pre-populates `registration_number`, `synonyms`,
 * and `smiles` on each curve, so this no longer depends on a separate
 * paginated `useMolecules()` lookup (which hid structure for any compound
 * past the first page).
 */
export function buildCompoundRows(curves: DoseResponseCurve[]): FittedCurveRow[] {
  const byMolecule = groupBy(curves, (c) => c.molecule_id);

  const rows: FittedCurveRow[] = [];
  for (const [, molCurves] of byMolecule) {
    // Best curve = most potent, excluding inactive, ranked as the backend's protocol summary
    // ranks it: below the doses (active at every dose, or a primary stored "<") first, then
    // exact fits, then "> top dose" and n.d. ones (whose fitted value is a midpoint, not a
    // potency); by fitted value within a rank.
    const active = molCurves.filter((c) => c.curve_class !== "inactive");
    const sorted = (active.length > 0 ? active : molCurves).sort(
      (a, b) => potencyRank(a) - potencyRank(b) || a.fitted_value - b.fitted_value,
    );
    const best = sorted[0];

    // Condense raw_data to [{x, y}]
    let dataPoints: Array<{ x: number; y: number }> | null = null;
    if (best.raw_data && Array.isArray(best.raw_data)) {
      dataPoints = [];
      for (const pt of best.raw_data) {
        const x =
          (pt as Record<string, unknown>).concentration ?? (pt as Record<string, unknown>).x;
        const y = (pt as Record<string, unknown>).response ?? (pt as Record<string, unknown>).y;
        if (typeof x === "number" && typeof y === "number") {
          dataPoints.push({ x, y });
        }
      }
    }

    rows.push({
      reported: null,
      molecule_id: best.molecule_id,
      molecule_name: best.molecule_name ?? "",
      registration_number: best.registration_number ?? shortId(best.molecule_id),
      synonyms: best.synonyms ?? [],
      smiles: best.smiles ?? null,
      batch_number: best.batch_number ?? null,
      curve_type: best.curve_type,
      fitted_value: best.fitted_value,
      fitted_unit: best.fitted_unit,
      hill_slope: best.hill_slope,
      top: best.top,
      bottom: best.bottom,
      r_squared: best.r_squared,
      num_points: best.num_points,
      curve_class: (best.curve_class as CurveClass | null) ?? null,
      data_points: dataPoints,
      intercept_values: narrowInterceptValues(best.intercept_values),
      fitted_layer: best.fitted_layer,
      all_curves: molCurves,
    });
  }
  return rows;
}

/** Rows for compounds that have a reported endpoint on `readout` and no curve in this run.
 *
 *  The curve wins whenever the compound has one (rule D1, as campaigns and search read
 *  it). A reported endpoint is a well-less, non-outlier value on the dose-response readout
 *  itself. One row per compound, like the curves: when several batches report, the most
 *  potent stands for it, ranked as curves are ("<" bounds, then exact values, then ">"
 *  bounds; the lowest within each). Its unit is the readout's, else `doseUnit`. */
export function buildReportedRows(
  readouts: ReadoutData[] | undefined,
  curves: DoseResponseCurve[],
  readout: Pick<ReadoutDefinition, "id" | "unit" | "dose_response_config"> | undefined,
  doseUnit = "",
): ReportedEndpointRow[] {
  if (!readouts || !readout) return [];
  const fitted = new Set(curves.map((c) => c.molecule_id));
  const endpoints = readouts.filter(
    (r) =>
      r.readout_definition_id === readout.id &&
      r.molecule_id != null &&
      !fitted.has(r.molecule_id) &&
      !r.well_id &&
      !r.is_computed &&
      !r.is_outlier &&
      r.value_numeric != null,
  );
  const rows: ReportedEndpointRow[] = [];
  for (const [moleculeId, group] of groupBy(endpoints, (r) => r.molecule_id as string)) {
    const rank = (r: ReadoutData) =>
      ({ "<": 0, "=": 1, ">": 2 })[endpointQualifier(r.value_qualifier)];
    const best = group.reduce((a, b) =>
      (rank(b) - rank(a) || (b.value_numeric ?? 0) - (a.value_numeric ?? 0)) < 0 ? b : a,
    );
    rows.push({
      reported: {
        qualifier: endpointQualifier(best.value_qualifier),
        replicate_count: best.replicate_count ?? null,
      },
      molecule_id: moleculeId,
      molecule_name: best.molecule_name ?? "",
      registration_number: best.registration_number ?? shortId(moleculeId),
      synonyms: best.synonyms ?? [],
      smiles: best.smiles ?? null,
      batch_number: best.batch_number ?? null,
      curve_type: readout.dose_response_config?.curve_type ?? "",
      fitted_value: best.value_numeric as number,
      fitted_unit: readout.unit || doseUnit,
      curve_class: null,
      data_points: null,
      intercept_values: null,
      all_curves: [],
      hill_slope: null,
      top: null,
      bottom: null,
      r_squared: null,
      num_points: null,
    });
  }
  return rows;
}

/** A summary import accepts ">=" / "<="; read them as the bound they state, as campaigns do. */
function endpointQualifier(q: string | null | undefined): "=" | "<" | ">" {
  if (q === ">" || q === ">=") return ">";
  if (q === "<" || q === "<=") return "<";
  return "=";
}

/** A reported endpoint's value as an intercept cell reads it: the number as imported, its
 *  qualifier kept, sorting like a fitted bound ("<" first, ">" after every exact value). */
export function reportedDisplay(row: ReportedEndpointRow): InterceptDisplay {
  const { qualifier } = row.reported;
  const value = row.fitted_value;
  const text = `${qualifier === "=" ? "" : `${qualifier} `}${boundText(value)}`;
  return {
    kind: qualifier === "=" ? "scalar" : "qualifier",
    text,
    primary: text,
    tooltip: REPORTED_ENDPOINT_TITLE,
    warning: false,
    sortValue:
      qualifier === "<"
        ? Number.NEGATIVE_INFINITY
        : qualifier === ">"
          ? Number.POSITIVE_INFINITY
          : value,
    reported: { value, qualifier },
    decoration: null,
  };
}

/** Apply hit criteria filter to compound rows.
 *
 *  A run's criteria may name readouts this tab does not show (a thermal
 *  shift ΔTm, a plain readout); only `Curve Class` and rules on the
 *  protocol's dose-response readouts (`drReadoutNames`) are evaluated here,
 *  the rest are skipped (the caller lists them).
 *
 *  Numeric rules read a scalar from the row before comparing against the
 *  threshold. A criterion with `intercept_key` set (e.g. `EC90`) looks up
 *  the matching `(kind, level)` pair in `row.intercept_values`; the
 *  legacy unkeyed path stays on `row.fitted_value` (= the primary intercept).
 *  A missing intercept (legacy curve fit before the protocol's intercept
 *  was added) makes the row fail the criterion. */
export function applyHitFilter(
  rows: CompoundCurveRow[],
  criteria: HitCriterion[],
  drReadoutNames: ReadonlySet<string>,
): CompoundCurveRow[] {
  const rules = criteria.filter(
    (r) => r.readout_name === "Curve Class" || drReadoutNames.has(r.readout_name),
  );
  if (rules.length === 0) return rows;
  return rows.filter((row) =>
    rules.every((rule) => {
      if (rule.readout_name === "Curve Class") {
        if (rule.operator === "in" && Array.isArray(rule.value)) {
          return (
            row.curve_class != null &&
            admittedClasses(rule.value as string[]).includes(row.curve_class)
          );
        }
        return true;
      }
      const reported = rowValueForRule(row, rule)?.reported;
      if (!reported || reported.value == null || reported.qualifier === "nd") return false;
      return meetsRule(reported.value, rule, reported.qualifier);
    }),
  );
}

/** The value the rule tests, as the row's cell reports it (class, stored qualifier, doses). */
function rowValueForRule(row: CompoundCurveRow, rule: HitCriterion): InterceptDisplay | null {
  // A reported endpoint stands for the primary intercept only.
  if (row.reported) return rule.intercept_key ? null : reportedDisplay(row);
  const raw_data = row.data_points;
  if (!rule.intercept_key) return curvePotency({ ...row, raw_data });
  const match = findInterceptValue(row.intercept_values, {
    kind: rule.intercept_key.kind,
    level: rule.intercept_key.level,
    basis: "relative_percent",
    label: null,
  });
  if (!match) return null;
  return formatInterceptDisplay({
    value: match.value,
    at_bound: match.at_bound,
    qualifier: match.qualifier,
    primary: match === row.intercept_values?.[0],
    curve_class: row.curve_class,
    ...doseRange(raw_data),
  });
}

function potencyRank(c: DoseResponseCurve): number {
  const stored = (c.intercept_values?.[0] as { qualifier?: string | null } | undefined)?.qualifier;
  if (c.curve_class === "active_all_doses" || stored === "<") return 0;
  return stored === ">" || stored === "nd" ? 2 : 1;
}
