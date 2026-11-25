"use client";

import { errorText } from "@/features/visualization/lib/api-errors";
import { Button } from "@/shared/components/ui/button";
import type { TransitionRangePreviewResponse } from "@/shared/lib/api/model";
import Link from "next/link";
import { useState } from "react";
import {
  type TransitionRange,
  fetchTransitionRangePreview,
  useChangeTransitionRange,
} from "../hooks/use-protocols";

const fmt = (v: number) => `${Number(v.toFixed(1))}`;

/** Moving a transition's range: asks the protocol what it would do first. With no other run
 *  affected it applies at once; otherwise it waits for an explicit Change range. */
export function useTransitionRangeChange(protocolId: string, runId?: string) {
  const change = useChangeTransitionRange(protocolId);
  const [asking, setAsking] = useState<{
    range: TransitionRange;
    preview: TransitionRangePreviewResponse;
  } | null>(null);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);

  /** ``onApplied`` runs once the range has changed (at once, or after Change range). */
  const [after, setAfter] = useState<(() => void) | undefined>(undefined);
  const propose = async (range: TransitionRange, onApplied?: () => void) => {
    setAfter(() => onApplied);
    setAsking(null);
    setRefusal(null);
    setChecking(true);
    try {
      const preview = await fetchTransitionRangePreview(protocolId, range, runId);
      if (!preview.allowed) setRefusal(preview.refusal ?? "You can't change this range.");
      else if (preview.runs_recalculated === 0) change.mutate(range, { onSuccess: onApplied });
      else setAsking({ range, preview });
    } catch (e) {
      setRefusal(errorText(e));
    } finally {
      setChecking(false);
    }
  };

  return {
    protocolId,
    propose,
    asking,
    refusal,
    working: checking || change.isPending,
    confirm: () => {
      if (asking) {
        change.mutate(asking.range, {
          onSuccess: () => {
            setAsking(null);
            after?.();
          },
        });
      }
    },
    cancel: () => {
      setAsking(null);
      setRefusal(null);
    },
  };
}

export type TransitionRangeChange = ReturnType<typeof useTransitionRangeChange>;

/** The question before a range change that recalculates other runs, or why it cannot change. */
export function TransitionRangeConfirm({ change }: { change: TransitionRangeChange }) {
  if (change.refusal) {
    return (
      <p role="alert" className="text-sm text-destructive">
        {change.refusal}{" "}
        <Link
          href={`/assays/protocols/${change.protocolId}`}
          className="font-medium underline underline-offset-4"
        >
          Use a new protocol version to change the range
        </Link>
      </p>
    );
  }
  if (!change.asking) return null;
  const { range, preview } = change.asking;
  const n = preview.runs_recalculated;
  const lost = preview.runs_losing_delta_tm;
  return (
    <div className="flex flex-wrap items-center gap-3 text-sm">
      <span>
        The protocol will use {fmt(range.low)}–{fmt(range.high)} °C as the range for {range.window}.{" "}
        {n} other {n === 1 ? "run recalculates" : "runs recalculate"}
        {lost > 0 ? `, and ${lost} ${lost === 1 ? "loses" : "lose"} ΔTm` : ""}.
      </span>
      <Button size="sm" onClick={change.confirm} disabled={change.working}>
        Change range
      </Button>
      <Button size="sm" variant="ghost" onClick={change.cancel} disabled={change.working}>
        Cancel
      </Button>
    </div>
  );
}
