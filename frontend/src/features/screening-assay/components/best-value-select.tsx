"use client";

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/shared/components/ui/select";
import { selectionLabels } from "../lib/activity-columns";
import type { BestDirection } from "../lib/formula-presets";

const DIRECTIONS: readonly BestDirection[] = ["high", "low", "magnitude"];

/** Which of a compound's values stands for it on a number readout. Nothing chosen reads it
 *  highest, as the server does. */
export function BestValueSelect({
  value,
  onChange,
  disabled,
}: {
  value: BestDirection | "" | null | undefined;
  onChange: (direction: BestDirection) => void;
  disabled?: boolean;
}) {
  return (
    <Select
      value={value || "high"}
      onValueChange={(v) => onChange(v as BestDirection)}
      disabled={disabled}
    >
      <SelectTrigger aria-label="Replicate value to use">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {DIRECTIONS.map((d) => (
          <SelectItem key={d} value={d}>
            {selectionLabels[d]}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
