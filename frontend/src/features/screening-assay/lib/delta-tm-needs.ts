/** What a thermal shift run still needs before it shows ΔTm, and the answers to offer. Pure.
 *
 *  The range is a protocol fact (where the protein unfolds in its buffer), so a reference that
 *  does not fit it is the protocol's to settle on the first run with ΔTm, and that run's own
 *  difference on every later run. A clean run (a reference with one transition in range) needs
 *  nothing. */

import type { MeltingAnalysis } from "../types";
import { proposeWindows } from "./window-proposal";

export interface DeltaTmNeedInput {
  analysis: MeltingAnalysis;
  /** The signal on screen. */
  signalKey: string | null;
  /** The run's signals. */
  runSignals: readonly { key: string; label: string }[];
  /** The run's positions in holder order. */
  positions: readonly {
    well_id: string;
    well_type: string;
    label: string | null;
    position_label: string;
  }[];
  /** A position's trace span on the signal on screen; null without a trace. */
  traceSpan: (wellId: string) => [number, number] | null;
  run: { status: string; is_locked: boolean };
}

export interface PeakAnswer {
  stepId: string;
  value: number;
  /** The range picking this peak sets: midway to its neighbours, the trace's ends outside. */
  range: { low: number; high: number };
}

export type DeltaTmNeed =
  | { kind: "name-transition" }
  | { kind: "other-signal"; signalKey: string; label: string; present: boolean }
  | { kind: "mark-reference"; canRelabel: boolean }
  | {
      kind: "pick-peak";
      /** "protocol": the first run with ΔTm settles the range; "run": this run only. */
      scope: "protocol" | "run";
      reason: "several" | "none";
      window: string;
      low: number;
      high: number;
      reference: string;
      /** Every counted transition of the reference on the signal, by temperature. */
      transitions: number[];
      /** The answers: empty when another range already reads every transition there is. */
      peaks: PeakAnswer[];
    }
  | { kind: "name-leftover"; reference: string; stepId: string; value: number }
  | { kind: "no-reference-transition"; reference: string };

const SEVERAL = "several_steps_in_window";
const NONE = "no_step_in_window";

export function deltaTmNeed(input: DeltaTmNeedInput): DeltaTmNeed | null {
  const { analysis, signalKey, runSignals, positions, run } = input;
  if (analysis.windows.length === 0) return { kind: "name-transition" };
  // Only a transition that reports ΔTm (or a ΔTm series) needs the reference.
  const withDelta = analysis.windows.filter(
    (w) => w.delta_tm_readout_id || (w.series ?? []).length > 0,
  );
  if (withDelta.length === 0) return null;

  const onSignal = withDelta
    .filter((w) => w.channel_key === signalKey)
    .sort((a, b) => a.low - b.low);
  if (onSignal.length === 0) {
    const key = withDelta[0].channel_key;
    const found = runSignals.find((s) => s.key === key);
    return { kind: "other-signal", signalKey: key, label: found?.label ?? key, present: !!found };
  }

  const ref = positions.find((p) => p.well_type === "reference");
  if (!ref) {
    const canRelabel = !run.is_locked && (run.status === "draft" || run.status === "in_progress");
    return { kind: "mark-reference", canRelabel };
  }
  const reference = ref.label?.trim() || ref.position_label;
  const steps = analysis.steps
    .filter(
      (s) => s.well_id === ref.well_id && s.channel_key === signalKey && s.status !== "rejected",
    )
    .sort((a, b) => a.value - b.value);
  const firstRun = (analysis.other_runs_with_delta_tm ?? 0) === 0;

  for (const w of onSignal) {
    const flags = w.positions.find((p) => p.well_id === ref.well_id)?.flags ?? [];
    const reason = flags.includes(SEVERAL) ? "several" : flags.includes(NONE) ? "none" : null;
    if (!reason) continue;
    if (steps.length === 0) return { kind: "no-reference-transition", reference };
    // Every other range on the signal, Tm-only ones too: a proposed range must not overlap them.
    const others = analysis.windows.filter(
      (o) => o.channel_key === signalKey && o.window !== w.window,
    );
    const ranges = new Map(
      proposeWindows(
        steps.map((s) => s.value),
        input.traceSpan(ref.well_id) ?? [w.low, w.high],
        others,
      ).map((p) => [p.peak, { low: p.low, high: p.high }]),
    );
    const candidates =
      reason === "several" ? steps.filter((s) => s.value >= w.low && s.value <= w.high) : steps;
    const peaks = candidates.flatMap((s) => {
      const range = ranges.get(s.value);
      return range ? [{ stepId: s.id, value: s.value, range }] : [];
    });
    return {
      kind: "pick-peak",
      scope: firstRun ? "protocol" : "run",
      reason,
      window: w.window,
      low: w.low,
      high: w.high,
      reference,
      transitions: steps.map((s) => s.value),
      peaks,
    };
  }

  // A transition of the protein no range reads: worth naming once, on the first run, until
  // someone has checked it (named or ignored).
  if (firstRun) {
    const outside = new Set(analysis.outside_every_window);
    const left = steps.find((s) => outside.has(s.id) && s.status === "unreviewed");
    if (left) return { kind: "name-leftover", reference, stepId: left.id, value: left.value };
  }
  return null;
}

/** The temperatures a trace covers, or null for no trace. */
export function traceSpan(x: readonly number[]): [number, number] | null {
  if (x.length === 0) return null;
  let low = Number.POSITIVE_INFINITY;
  let high = Number.NEGATIVE_INFINITY;
  for (const v of x) {
    if (v < low) low = v;
    if (v > high) high = v;
  }
  return [low, high];
}
