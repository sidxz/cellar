"use client";

import { Button } from "@/shared/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/shared/components/ui/select";
import { showWarning } from "@/shared/lib/toast";
import { Lightbulb } from "lucide-react";
import { useId, useState } from "react";
import { useAssignMeltingStep, useReviewMeltingStep } from "../hooks/use-melting-analysis";
import { useRelabelPositions } from "../hooks/use-relabel-positions";
import type { DeltaTmNeed, PeakAnswer } from "../lib/delta-tm-needs";
import { suggestReference, withReference } from "../lib/instrument-labelling";
import { buildPositionEdits, rowsFromPositions } from "../lib/position-edits";
import type { MeltingAnalysis, MeltingStep, RunCurves } from "../types";
import { TransitionRangeConfirm, useTransitionRangeChange } from "./transition-range-confirm";

type Position = RunCurves["positions"][number];

const fmt = (v: number) => `${Number(v.toFixed(1))}`;

/** Where the card is not asking for anything missing, its heading says so. */
const HEADINGS: Partial<Record<DeltaTmNeed["kind"], string>> = {
  "name-leftover": "One more transition",
  "other-signal": "ΔTm is on another signal",
};

export interface DeltaTmNeedsCardProps {
  need: DeltaTmNeed;
  analysis: MeltingAnalysis;
  run: { id: string; protocol_id: string; status: string; is_locked: boolean };
  positions: readonly Position[];
  canEdit: boolean;
  onNamePeaks: () => void;
  onShowSignal: (key: string) => void;
  /** Selects a position, so its trace and peaks are on screen. */
  onShowPosition: (wellId: string) => void;
}

/** What this run's ΔTm still needs, with the answers in reach. Never shown for a clean run. */
export function DeltaTmNeedsCard(props: DeltaTmNeedsCardProps) {
  return (
    <section
      aria-label="What ΔTm still needs"
      className="flex gap-3 rounded-md border border-primary/30 bg-primary/5 px-4 py-3 text-sm"
    >
      <Lightbulb className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden />
      <div className="grid flex-1 gap-2">
        <p className="font-medium">{HEADINGS[props.need.kind] ?? "ΔTm needs one more answer"}</p>
        <NeedBody {...props} />
      </div>
    </section>
  );
}

function NeedBody({
  need,
  analysis,
  run,
  positions,
  canEdit,
  onNamePeaks,
  onShowSignal,
  onShowPosition,
}: DeltaTmNeedsCardProps) {
  switch (need.kind) {
    case "name-transition":
      return (
        <Line text="Name the transition ΔTm is about.">
          {canEdit && <Answer onClick={onNamePeaks}>Name transitions</Answer>}
        </Line>
      );
    case "other-signal":
      return need.present ? (
        <Line text={`ΔTm is on ${need.label}.`}>
          <Answer onClick={() => onShowSignal(need.signalKey)}>Show it</Answer>
        </Line>
      ) : (
        <Line text={`This run has no ${need.label} signal.`} />
      );
    case "mark-reference":
      return need.canRelabel ? (
        <MarkReference run={run} positions={positions} canEdit={canEdit} />
      ) : (
        <Line text="Labels change only while a run is in draft or in progress. To mark a reference, reject the run and rework it." />
      );
    case "pick-peak":
      return (
        <PickPeak
          need={need}
          analysis={analysis}
          run={run}
          canEdit={canEdit}
          onReview={() => {
            const ref = positions.find((p) => p.well_type === "reference");
            if (ref) onShowPosition(ref.well_id);
          }}
        />
      );
    case "name-leftover":
      return (
        <Leftover need={need} analysis={analysis} runId={run.id} canEdit={canEdit}>
          <Answer onClick={onNamePeaks}>Name it</Answer>
        </Leftover>
      );
    case "no-reference-transition": {
      const ref = positions.find((p) => p.well_type === "reference");
      return (
        <Line text={`The instrument reported no transition for ${need.reference}.`}>
          {ref && (
            <Answer variant="link" onClick={() => onShowPosition(ref.well_id)}>
              Review its peaks
            </Answer>
          )}
        </Line>
      );
    }
  }
}

function Line({ text, children }: { text: string; children?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span>{text}</span>
      {children}
    </div>
  );
}

function Answer({
  children,
  onClick,
  disabled,
  variant = "outline",
}: {
  children: React.ReactNode;
  onClick: () => void;
  disabled?: boolean;
  variant?: "outline" | "link" | "ghost";
}) {
  return (
    <Button
      type="button"
      size="sm"
      variant={variant}
      className={variant === "link" ? "h-auto p-0" : undefined}
      onClick={onClick}
      disabled={disabled}
    >
      {children}
    </Button>
  );
}

function PickPeak({
  need,
  analysis,
  run,
  canEdit,
  onReview,
}: {
  need: Extract<DeltaTmNeed, { kind: "pick-peak" }>;
  analysis: MeltingAnalysis;
  run: DeltaTmNeedsCardProps["run"];
  canEdit: boolean;
  onReview: () => void;
}) {
  const change = useTransitionRangeChange(run.protocol_id, run.id);
  const assign = useAssignMeltingStep(run.id);
  const check = useCheckPeak(run.id);
  const [protocolMode, setProtocolMode] = useState(need.scope === "protocol");
  const span = `${fmt(need.low)}–${fmt(need.high)} °C`;
  const n = need.peaks.length;
  const busy = change.working || assign.isPending;
  // This run's own answer changes its peaks, which an approved or locked run refuses.
  const runRefusal = need.scope === "run" ? analysis.edit_refusal : null;

  // Picking the peak is the scientist's review of it: it is marked checked too.
  const setRange = (p: PeakAnswer) => {
    const step = analysis.steps.find((s) => s.id === p.stepId);
    change.propose({ window: need.window, low: p.range.low, high: p.range.high }, () => {
      if (step) check(step);
    });
  };
  const useForRun = (p: PeakAnswer) => {
    const step = analysis.steps.find((s) => s.id === p.stepId);
    if (!step) return;
    assign.mutate(
      { stepId: p.stepId, body: { expected_version: step.version, window: need.window } },
      {
        onSuccess: (r) => {
          if (r.compute_warning) showWarning(r.compute_warning);
          check(r.step);
        },
      },
    );
  };

  const listed = `Its transitions: ${need.transitions.map(fmt).join(", ")} °C.`;
  const question =
    need.peaks.length === 0
      ? `${need.reference}${need.scope === "protocol" ? " (reference)" : " in this run"} has no transition between ${span}. ${listed}`
      : need.scope === "protocol"
        ? need.reason === "several"
          ? `${need.reference} (reference) has ${n} transitions between ${span}. Which one is ΔTm about?`
          : `${need.reference} (reference) has no transition between ${span}. ${listed}`
        : need.reason === "several"
          ? `${need.reference} in this run has ${n} transitions between ${span}, unlike earlier runs.`
          : `${need.reference} in this run has no transition between ${span}, unlike earlier runs.`;

  // Every transition is already another range's: nothing to pick here, only to look at.
  if (need.peaks.length === 0) {
    return (
      <Line text={question}>
        <Answer variant="link" onClick={onReview}>
          Review its peaks
        </Answer>
      </Line>
    );
  }

  return (
    <>
      <Line text={question}>
        {canEdit &&
          !(runRefusal && !protocolMode) &&
          need.peaks.map((p) =>
            protocolMode ? (
              <Answer key={p.stepId} onClick={() => setRange(p)} disabled={busy}>
                {need.reason === "several" && need.scope === "protocol"
                  ? `${fmt(p.value)} °C`
                  : `Use ${fmt(p.value)} °C`}
              </Answer>
            ) : (
              <Answer key={p.stepId} onClick={() => useForRun(p)} disabled={busy}>
                Use {fmt(p.value)} °C
              </Answer>
            ),
          )}
        {canEdit && !protocolMode && !runRefusal && <span>for this run.</span>}
        {canEdit && !protocolMode && runRefusal && (
          <span className="text-muted-foreground">{runRefusal}</span>
        )}
      </Line>
      {canEdit && need.scope === "run" && !protocolMode && (
        <Answer variant="link" onClick={() => setProtocolMode(true)}>
          or change the protocol's range
        </Answer>
      )}
      {canEdit && need.scope === "run" && protocolMode && (
        <p className="text-xs text-muted-foreground">
          Pick the transition the protocol's range should read for every run.
        </p>
      )}
      <TransitionRangeConfirm change={change} />
    </>
  );
}

function MarkReference({
  run,
  positions,
  canEdit,
}: {
  run: DeltaTmNeedsCardProps["run"];
  positions: readonly Position[];
  canEdit: boolean;
}) {
  const id = useId();
  const relabel = useRelabelPositions(run.id);
  // A position labelled like a reference starts chosen; it is marked only on the click below.
  const [chosen, setChosen] = useState<string>(
    () => suggestReference(positions.map((p) => ({ key: p.well_id, label: p.label }))) ?? "",
  );
  const mark = () => {
    const rows = withReference(rowsFromPositions(positions), chosen);
    relabel.mutate(
      { positions: buildPositionEdits(positions, rows) },
      { onSuccess: (r) => r.compute_warning && showWarning(r.compute_warning) },
    );
  };
  return (
    <div className="flex flex-wrap items-center gap-2">
      <label htmlFor={id}>
        Which position is the protein with no compound (e.g. DMSO or vehicle only)?
      </label>
      {canEdit && (
        <>
          <Select value={chosen} onValueChange={setChosen}>
            <SelectTrigger id={id} className="h-8 w-64" aria-label="Reference position">
              <SelectValue placeholder="Choose the position…" />
            </SelectTrigger>
            <SelectContent>
              {positions.map((p) => (
                <SelectItem key={p.well_id} value={p.well_id}>
                  {p.label ? `${p.position_label} · ${p.label}` : p.position_label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Answer onClick={mark} disabled={!chosen || relabel.isPending}>
            Mark as reference
          </Answer>
        </>
      )}
    </div>
  );
}

/** Marks a peak checked: a person looked at it and it stands as it is. Recorded, changes no
 *  number; a peak already checked or excluded is left alone. */
function useCheckPeak(runId: string) {
  const review = useReviewMeltingStep(runId);
  return (step: Pick<MeltingStep, "id" | "version" | "value"> & { status?: string }) => {
    if (step.status && step.status !== "unreviewed") return;
    review.mutate({
      stepId: step.id,
      body: { expected_version: step.version, status: "accepted", value: step.value, reason: null },
    });
  };
}

/** A reference transition no range reads: name it, or ignore it (checked, left out). */
function Leftover({
  need,
  analysis,
  runId,
  canEdit,
  children,
}: {
  need: Extract<DeltaTmNeed, { kind: "name-leftover" }>;
  analysis: MeltingAnalysis;
  runId: string;
  canEdit: boolean;
  children: React.ReactNode;
}) {
  const check = useCheckPeak(runId);
  const step = analysis.steps.find((s) => s.id === need.stepId);
  return (
    <Line text={`${need.reference} also has a transition at ${fmt(need.value)} °C.`}>
      {canEdit && children}
      {canEdit && step && (
        <Answer variant="ghost" onClick={() => check(step)}>
          Ignore
        </Answer>
      )}
    </Line>
  );
}
