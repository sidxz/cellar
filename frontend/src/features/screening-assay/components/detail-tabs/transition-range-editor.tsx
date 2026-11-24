"use client";

import { Button } from "@/shared/components/ui/button";
import { Input } from "@/shared/components/ui/input";
import { Pencil } from "lucide-react";
import { useId, useState } from "react";
import { TransitionRangeConfirm, useTransitionRangeChange } from "../transition-range-confirm";

/** A transition's range, changed in place: Save asks the protocol first and waits for an
 *  explicit Change range when other runs would recalculate. */
export function TransitionRangeEditor({
  protocolId,
  window,
  low,
  high,
}: {
  protocolId: string;
  window: string;
  low: number;
  high: number;
}) {
  const id = useId();
  const change = useTransitionRangeChange(protocolId);
  const [editing, setEditing] = useState(false);
  const [lowText, setLow] = useState(String(low));
  const [highText, setHigh] = useState(String(high));
  const lowN = Number(lowText);
  const highN = Number(highText);
  const valid = lowText.trim() !== "" && highText.trim() !== "" && lowN < highN;

  if (!editing) {
    return (
      <Button
        type="button"
        variant="ghost"
        size="icon"
        className="ml-1 h-6 w-6"
        aria-label={`Change range for ${window}`}
        onClick={() => {
          setLow(String(low));
          setHigh(String(high));
          change.cancel();
          setEditing(true);
        }}
      >
        <Pencil className="h-3 w-3" />
      </Button>
    );
  }
  return (
    <div className="mt-2 grid gap-2">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <label htmlFor={`${id}-low`}>Minimum temperature (°C)</label>
        <Input
          id={`${id}-low`}
          type="number"
          className="h-8 w-20"
          value={lowText}
          onChange={(e) => setLow(e.target.value)}
        />
        <label htmlFor={`${id}-high`}>Maximum temperature (°C)</label>
        <Input
          id={`${id}-high`}
          type="number"
          className="h-8 w-20"
          value={highText}
          onChange={(e) => setHigh(e.target.value)}
        />
        <Button
          size="sm"
          onClick={() => change.propose({ window, low: lowN, high: highN })}
          disabled={!valid || change.working}
        >
          Save range
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
          Cancel
        </Button>
        {!valid && (
          <span className="text-destructive">Enter a minimum temperature below the maximum.</span>
        )}
      </div>
      <TransitionRangeConfirm change={change} />
    </div>
  );
}
