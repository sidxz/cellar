/**
 * Pure state for the instrument file import wizard: the editable draft built
 * from the preview, and the `labelling` payload built from the draft.
 */

import type { InstrumentLabelling } from "../hooks/use-instrument-import";
import type { InstrumentPreview, Run, WellType } from "../types";
import { type LabellingRow, parseDose, rowsProblem, setRoleForRows } from "./labelling-rows";

/** A labelling row placed on the holder; its key is {@link positionKey} of it. */
export interface PositionDraft extends LabellingRow {
  row: number;
  column: number;
}

export interface LabellingDraft {
  positions: PositionDraft[];
  readoutBySeries: Record<string, string | null>;
}

export interface ReadoutChoice {
  id: string;
  name: string;
  disabled: boolean;
  reason: "different unit" | "already used" | null;
}

export function seriesKey(s: { channel: string; kind: string; ordinal: number }): string {
  return `${s.channel}|${s.kind}|${s.ordinal}`;
}

export function positionKey(p: { row: number; column: number }): string {
  return `${p.row}:${p.column}`;
}

export function draftFromPreview(preview: InstrumentPreview): LabellingDraft {
  return {
    positions: preview.positions.map((p) => ({
      key: positionKey(p),
      row: p.row,
      column: p.column,
      positionLabel: p.position_label,
      used: true,
      label: p.label,
      note: "",
      wellType: "sample",
      moleculeId: p.suggestion?.molecule_id ?? null,
      moleculeName: p.suggestion?.molecule_name ?? null,
      moleculeRef: p.suggestion?.registration_number ?? null,
      // Only what the API pre-selected; several batches means the user chooses.
      batchId: p.suggestion?.batch_id ?? null,
      batchNumber:
        p.suggestion?.batches.find((b) => b.batch_id === p.suggestion?.batch_id)?.batch_number ??
        null,
      dose: "",
    })),
    readoutBySeries: Object.fromEntries(
      preview.series.map((s) => [seriesKey(s), s.suggested_readout_definition_id]),
    ),
  };
}

export function setRoleForPositions(
  draft: LabellingDraft,
  keys: ReadonlySet<string>,
  wellType: WellType,
): LabellingDraft {
  return { ...draft, positions: setRoleForRows(draft.positions, keys, wellType) };
}

/** The protocol's readouts for one reported series, with why any cannot take it. */
export function selectableReadouts(
  preview: InstrumentPreview,
  series: { channel: string; kind: string; ordinal: number; unit: string },
  readoutBySeries: Record<string, string | null>,
): ReadoutChoice[] {
  const own = seriesKey(series);
  const taken = new Set(
    Object.entries(readoutBySeries)
      .filter(([key, id]) => key !== own && id)
      .map(([, id]) => id),
  );
  return preview.readouts.map((r) => {
    const reason =
      (r.unit ?? "") !== series.unit ? "different unit" : taken.has(r.id) ? "already used" : null;
    return { id: r.id, name: r.name, disabled: reason !== null, reason };
  });
}

/** Why the draft cannot be imported yet, naming the first used position that holds an
 *  invalid value, or null when it can. */
export function labellingProblem(draft: LabellingDraft): string | null {
  return rowsProblem(draft.positions);
}

/** The `labelling` payload, or null while a used position holds an invalid value. */
export function buildLabelling(
  draft: LabellingDraft,
  preview: InstrumentPreview,
): InstrumentLabelling | null {
  if (labellingProblem(draft) !== null) return null;
  const positions: InstrumentLabelling["positions"] = [];
  for (const p of draft.positions) {
    const dose = parseDose(p.dose);
    positions.push({
      row: p.row,
      column: p.column,
      used: p.used,
      label: p.label,
      note: p.note,
      well_type: p.wellType,
      batch_id: p.batchId,
      dose: dose ?? null,
    });
  }
  const series = preview.series.flatMap((s) => {
    const id = draft.readoutBySeries[seriesKey(s)];
    return id
      ? [{ channel: s.channel, kind: s.kind, ordinal: s.ordinal, readout_definition_id: id }]
      : [];
  });
  return { positions, series };
}

export function labellingSummary(
  draft: LabellingDraft,
  preview: InstrumentPreview,
): { used: number; unused: number; withoutBatch: number; curves: number; values: number } {
  const used = draft.positions.filter((p) => p.used);
  // ponytail: the preview counts values per series, not per position, so with
  // unused positions this is an upper bound; per-position presence would make it exact.
  const values = preview.series
    .filter((s) => draft.readoutBySeries[seriesKey(s)])
    .reduce((sum, s) => sum + Math.min(s.count, used.length), 0);
  return {
    used: used.length,
    unused: draft.positions.length - used.length,
    // A reference (the protein with no compound) and a blank have no batch to choose.
    withoutBatch: used.filter(
      (p) => !p.batchId && p.wellType !== "reference" && p.wellType !== "blank",
    ).length,
    curves: used.length * preview.channels.length,
    values,
  };
}

/** Used positions with nothing said about them (no label, note, compound, batch, dose or role
 *  but sample): likely empty capillaries, offered to mark unused. */
export function unlabelledUsed(rows: readonly LabellingRow[]): string[] {
  return rows
    .filter(
      (r) =>
        r.used &&
        r.wellType === "sample" &&
        !r.label.trim() &&
        !r.note.trim() &&
        !r.moleculeId &&
        !r.batchId &&
        !r.dose.trim(),
    )
    .map((r) => r.key);
}

// Words labs use for the protein with no compound. Whole words only ("apo", not "Apomorphine").
const REFERENCE_WORDS =
  /\b(dmso|vehicle|apo|(protein|target|dna|rna) (alone|only)|no (compound|ligand))\b/i;

/** The first position whose label reads like a reference: a suggestion to show, never applied
 *  on its own. */
export function suggestReference(
  rows: readonly { key: string; label: string | null }[],
): string | undefined {
  return rows.find((r) => r.label && REFERENCE_WORDS.test(r.label))?.key;
}

/** The day the file was recorded, when the run is dated otherwise; null when nothing to offer. */
export function fileDateOffer(
  preview: Pick<InstrumentPreview, "recorded_on">,
  runDate: string,
): string | null {
  const day = preview.recorded_on ?? null;
  return day && day !== runDate ? day : null;
}

/** Why the run cannot take an instrument file, or null when it can. */
export function instrumentFileRefusal(run: Pick<Run, "is_locked" | "status">): string | null {
  if (run.is_locked) return "The run is locked.";
  if (run.status !== "draft" && run.status !== "in_progress") {
    return "Only draft or in-progress runs accept an instrument file.";
  }
  return null;
}

export function canImportInstrumentFile(run: Pick<Run, "is_locked" | "status">): boolean {
  return instrumentFileRefusal(run) === null;
}

/** A melt (thermal shift) file: one of its signals runs over temperature. */
export function isMeltPreview(preview: Pick<InstrumentPreview, "channels">): boolean {
  return preview.channels.some((c) => c.x_unit === "°C" || c.x_unit === "degC");
}

/** The picked position becomes the reference (the protein alone ΔTm is measured against); one
 *  that was the reference becomes a sample. Controls and blanks keep their role. */
export function withReference<T extends LabellingRow>(rows: T[], key: string): T[] {
  return rows.map((r) =>
    r.key === key
      ? { ...r, wellType: "reference" as WellType }
      : r.wellType === "reference"
        ? { ...r, wellType: "sample" as WellType }
        : r,
  );
}
