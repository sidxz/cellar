"use client";

import { Button } from "@/shared/components/ui/button";
import { Label } from "@/shared/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/shared/components/ui/radio-group";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/shared/components/ui/select";
import { useId, useState } from "react";
import { FORMULA_PRESETS } from "../lib/formula-presets";

export type CalculationScope = "compound" | "well";

export interface FormulaScopePresetsProps {
  scope: CalculationScope;
  onScope: (scope: CalculationScope) => void;
  /** Fills the formula field. */
  onPreset: (formula: string) => void;
  /** Readouts a common formula can be worked out on. */
  readoutNames: readonly string[];
  disabled?: boolean;
}

/** What a calculated readout is worked out for, and common per-well formulas to start from. */
export function FormulaScopePresets({
  scope,
  onScope,
  onPreset,
  readoutNames,
  disabled,
}: FormulaScopePresetsProps) {
  const id = useId();
  const [preset, setPreset] = useState("");
  const [readout, setReadout] = useState("");
  const chosen = FORMULA_PRESETS.find((p) => p.id === preset);
  return (
    <div className="space-y-2">
      <RadioGroup
        value={scope}
        onValueChange={(v) => onScope(v as CalculationScope)}
        className="flex flex-wrap gap-4"
        disabled={disabled}
        aria-label="Worked out"
      >
        <div className="flex items-center gap-2">
          <RadioGroupItem value="compound" id={`${id}-compound`} />
          <Label htmlFor={`${id}-compound`} className="text-sm font-normal">
            For each compound
          </Label>
        </div>
        <div className="flex items-center gap-2">
          <RadioGroupItem value="well" id={`${id}-well`} />
          <Label htmlFor={`${id}-well`} className="text-sm font-normal">
            For each well
          </Label>
        </div>
      </RadioGroup>
      {scope === "well" && (
        <p className="text-xs text-muted-foreground">
          Uses each well's values and its plate's control averages: neg_mean, pos_mean, ref_mean,
          blank_mean, neg_sd, pos_sd.
        </p>
      )}
      {!disabled && (
        <div className="flex flex-wrap items-center gap-2">
          <Select value={preset} onValueChange={setPreset}>
            <SelectTrigger className="h-8 w-80" aria-label="Common formula">
              <SelectValue placeholder="Start from a common formula…" />
            </SelectTrigger>
            <SelectContent>
              {FORMULA_PRESETS.map((p) => (
                <SelectItem key={p.id} value={p.id}>
                  {p.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {chosen && (
            <>
              <Select value={readout} onValueChange={setReadout}>
                <SelectTrigger className="h-8 w-44" aria-label="Readout for the formula">
                  <SelectValue placeholder="Readout…" />
                </SelectTrigger>
                <SelectContent>
                  {readoutNames.map((n) => (
                    <SelectItem key={n} value={n}>
                      {n}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={!readout}
                onClick={() => {
                  onPreset(chosen.formula(readout));
                  onScope("well");
                }}
              >
                Use formula
              </Button>
            </>
          )}
        </div>
      )}
    </div>
  );
}
