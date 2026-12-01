import { groupBy } from "@/shared/lib/group-by";
import type { DoseResponseCurve, ReadoutData, ReadoutDefinition } from "../types";

export interface PivotRow {
  key: string;
  label: string;
  registrationNumber: string;
  moleculeName: string;
  /** molecule.name + custom synonyms, deduped against the registration number. */
  aliases: string[];
  batchNumber: string;
  /** Molecule SMILES for the optional structure column; null if unavailable. */
  smiles: string | null;
  moleculeId: string;
  batchId: string;
  /** null for well-less rows: engine aggregates merged onto wells, or
   * summary-import rows that have no plate/well at all (see step 4). */
  wellId: string | null;
  /** Keyed by `${readout_def_id}::${"raw"|"computed"}` so the raw and
   * post-normalization layers stay separate (they share readout_def_id).
   * Per-molecule calculated readouts are merged into every well row of the
   * same (molecule, batch) group. */
  values: Map<string, ReadoutData>;
  /** dose_response readout def id -> curve. Same value for every row in the
   * (molecule, batch) group — DR is not per-well. */
  curves: Map<string, DoseResponseCurve>;
}

export const valueKey = (defId: string, isComputed: boolean) =>
  `${defId}::${isComputed ? "c" : "r"}`;

/** A dose-response readout's reported endpoint on this row: its well-less, non-outlier value
 *  (a summary import), read only when no fitted curve answers it. The curve wins (rule D1, as
 *  campaigns and search read it). A batch only counts when both sides name one: a value with
 *  no batch gives way to the compound's curve on any batch, and a curve with no batch answers
 *  every batch's value. `curvesOfDef` is the readout's curves keyed `molecule::batch`. */
export function reportedEndpoint(
  row: Pick<PivotRow, "values" | "curves" | "moleculeId">,
  defId: string,
  curvesOfDef?: ReadonlyMap<string, DoseResponseCurve>,
): ReadoutData | null {
  if (row.curves.has(defId)) return null;
  const value = row.values.get(valueKey(defId, false));
  if (!value || value.well_id || value.value_numeric == null || value.is_outlier) return null;
  const curves = [...(curvesOfDef?.values() ?? [])].filter((c) => c.molecule_id === row.moleculeId);
  return curves.some((c) => !c.batch_id || !value.batch_id) ? null : value;
}

/** How a reported value sorts beside fitted ones: a "<" bound before every exact value,
 *  a ">" bound after them (as `formatInterceptDisplay` sorts a censored fit). */
export function reportedSortValue(value: ReadoutData): number | null {
  const q = value.value_qualifier;
  if (q === "<" || q === "<=") return Number.NEGATIVE_INFINITY;
  if (q === ">" || q === ">=") return Number.POSITIVE_INFINITY;
  return value.value_numeric ?? null;
}

/** The engine writes is_computed rows for a readout that is calculated, normalized, or read
 *  from a temperature window. */
export function hasComputedLayer(
  rd: Pick<ReadoutDefinition, "is_calculated" | "normalizations" | "melt_config">,
): boolean {
  return (
    rd.is_calculated || !!rd.melt_config || (rd.normalizations?.some((n) => n !== "none") ?? false)
  );
}

/** Calculated and temperature-window readouts are never imported, so they have no raw layer. */
export function hasRawLayer(rd: Pick<ReadoutDefinition, "is_calculated" | "melt_config">): boolean {
  return !rd.is_calculated && !rd.melt_config;
}

/** Aliases for a row from its enriched name + synonyms, deduped against the
 * registration number so the Compound column doesn't echo Aliases. Shared with
 * the Traces results, whose positions carry the same three fields. */
export function buildAliases(
  row: Pick<ReadoutData, "molecule_name" | "registration_number" | "synonyms">,
): string[] {
  const aliases: string[] = [];
  if (
    row.molecule_name &&
    row.molecule_name !== row.registration_number &&
    !aliases.includes(row.molecule_name)
  ) {
    aliases.push(row.molecule_name);
  }
  for (const s of row.synonyms ?? []) {
    if (s && s !== row.registration_number && !aliases.includes(s)) {
      aliases.push(s);
    }
  }
  return aliases;
}

/** Pivot flat readout-data rows into compound-first table rows.
 *
 * `curveLookup` maps a dose_response readout-def id to a
 * `(molecule_id::batch_id) -> curve` map; it is read to attach the compound's
 * curve to every row of that (molecule, batch) group. */
export function pivotReadoutData(
  data: ReadoutData[] | undefined,
  curveLookup: Map<string, Map<string, DoseResponseCurve>>,
): PivotRow[] {
  if (!data) return [];

  // 1. Bucket per-molecule rows (no well_id) — these are calculated
  // readouts that the engine produced once per (mol, batch). They get
  // merged into every well row of the same group below.
  const perMolRows = data.filter((row) => row.molecule_id && !row.well_id);
  const perMol = groupBy(perMolRows, (row) => `${row.molecule_id}::${row.batch_id ?? ""}`);

  // 2. Group per-well rows by (molecule, batch, well). Track which
  // (molecule, batch) keys have at least one well so step 4 can tell which
  // well-less groups still need a row of their own.
  const groups = new Map<string, PivotRow>();
  const wellMolKeys = new Set<string>();
  for (const row of data) {
    if (!row.molecule_id) continue;
    if (!row.well_id) continue; // per-mol rows handled in steps 3-4
    const key = `${row.molecule_id}::${row.batch_id}::${row.well_id}`;
    let group = groups.get(key);
    if (!group) {
      const curveKey = `${row.molecule_id}::${row.batch_id ?? ""}`;
      const rowCurves = new Map<string, DoseResponseCurve>();
      for (const [defId, byKey] of curveLookup) {
        const c = byKey.get(curveKey);
        if (c) rowCurves.set(defId, c);
      }
      group = {
        key,
        label: row.registration_number ?? "Unknown",
        registrationNumber: row.registration_number ?? "",
        moleculeName: row.molecule_name ?? "",
        aliases: buildAliases(row),
        batchNumber: row.batch_number ?? "",
        smiles: row.smiles ?? null,
        moleculeId: row.molecule_id,
        batchId: row.batch_id ?? "",
        wellId: row.well_id,
        values: new Map(),
        curves: rowCurves,
      };
      groups.set(key, group);
      // Remember this (molecule, batch) has a well, so step 4 doesn't also
      // emit a standalone well-less row for it.
      wellMolKeys.add(`${row.molecule_id}::${row.batch_id ?? ""}`);
    }
    // Raw and computed layers share readout_definition_id but differ on
    // is_computed — key them separately so neither overwrites the other.
    group.values.set(valueKey(row.readout_definition_id, row.is_computed ?? false), row);
  }

  // 3. Merge per-(mol, batch) calculated readouts into every well of
  // that group so they show on every row that compound appears on.
  for (const group of groups.values()) {
    const molRows = perMol.get(`${group.moleculeId}::${group.batchId}`);
    if (!molRows) continue;
    for (const row of molRows) {
      group.values.set(valueKey(row.readout_definition_id, row.is_computed ?? false), row);
    }
  }

  // 4. Emit standalone rows for (molecule, batch) groups that have well-less
  // data but no well in this run — e.g. Summary Results Import into a run with
  // no plate data. Steps 2-3 only ever produce or augment well rows, so
  // without this these rows would never render.
  for (const [molKey, molRows] of perMol) {
    if (wellMolKeys.has(molKey)) continue;
    const first = molRows[0];
    if (!first.molecule_id) continue; // perMolRows are molecule-keyed; narrows type
    const curveKey = `${first.molecule_id}::${first.batch_id ?? ""}`;
    const rowCurves = new Map<string, DoseResponseCurve>();
    for (const [defId, byKey] of curveLookup) {
      const c = byKey.get(curveKey);
      if (c) rowCurves.set(defId, c);
    }
    const group: PivotRow = {
      key: `${molKey}::wellless`,
      label: first.registration_number ?? "Unknown",
      registrationNumber: first.registration_number ?? "",
      moleculeName: first.molecule_name ?? "",
      aliases: buildAliases(first),
      batchNumber: first.batch_number ?? "",
      smiles: first.smiles ?? null,
      moleculeId: first.molecule_id,
      batchId: first.batch_id ?? "",
      wellId: null,
      values: new Map(),
      curves: rowCurves,
    };
    for (const row of molRows) {
      group.values.set(valueKey(row.readout_definition_id, row.is_computed ?? false), row);
    }
    groups.set(group.key, group);
  }

  return Array.from(groups.values());
}
