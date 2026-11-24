"use client";

import { Button } from "@/shared/components/ui/button";
import { Card, CardContent } from "@/shared/components/ui/card";
import { Checkbox } from "@/shared/components/ui/checkbox";
import { Input } from "@/shared/components/ui/input";
import { Label } from "@/shared/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/shared/components/ui/select";
import { Trash2 } from "lucide-react";
import { useId } from "react";
import { Controller, type UseFormReturn } from "react-hook-form";
import type { ProtocolFormValues } from "./form-values";

/** One transition set up with the protocol: name, signal, range and what it reports. Reporting
 *  neither Tm nor ΔTm removes it. */
export function TransitionBlock({
  form,
  index,
  signals,
  onRemove,
}: {
  form: UseFormReturn<ProtocolFormValues>;
  index: number;
  signals: readonly { key: string; label: string }[];
  onRemove: () => void;
}) {
  const id = useId();
  const path = `transitions.${index}` as const;
  const t = form.watch(path);
  const low = Number(t?.low);
  const high = Number(t?.high);
  const inverted = t?.low.trim() && t?.high.trim() && !(low < high);
  // The saved signal stays choosable even when no format lists it.
  const options =
    t && !signals.some((s) => s.key === t.channel_key)
      ? [...signals, { key: t.channel_key, label: t.channel_key }]
      : signals;

  const tick = (measure: "tm" | "delta_tm", label: string) => (
    <div className="flex items-center gap-2">
      <Checkbox
        id={`${id}-${measure}`}
        checked={t?.[measure] ?? false}
        onCheckedChange={(v) => {
          const next = { ...t, [measure]: v === true };
          if (!next.tm && !next.delta_tm) onRemove();
          else form.setValue(`${path}.${measure}`, v === true, { shouldDirty: true });
        }}
      />
      <Label htmlFor={`${id}-${measure}`}>{label}</Label>
    </div>
  );

  return (
    <Card>
      <CardContent className="grid gap-3 pt-4">
        <div className="flex items-start gap-3">
          <div className="grid flex-1 gap-1">
            <Label htmlFor={`${id}-name`} className="text-xs">
              Transition name
            </Label>
            <Input
              id={`${id}-name`}
              aria-label="Transition name"
              maxLength={60}
              placeholder="e.g. Unfolding"
              {...form.register(`${path}.name`)}
            />
          </div>
          <div className="grid w-44 gap-1">
            <Label htmlFor={`${id}-signal`} className="text-xs">
              Signal
            </Label>
            <Controller
              control={form.control}
              name={`${path}.channel_key`}
              render={({ field }) => (
                <Select value={field.value} onValueChange={field.onChange}>
                  <SelectTrigger id={`${id}-signal`} aria-label="Signal">
                    <SelectValue placeholder="Choose a signal" />
                  </SelectTrigger>
                  <SelectContent>
                    {options.map((s) => (
                      <SelectItem key={s.key} value={s.key}>
                        {s.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              )}
            />
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="mt-5"
            aria-label="Remove transition"
            onClick={onRemove}
          >
            <Trash2 className="h-4 w-4" />
          </Button>
        </div>
        <div className="flex flex-wrap items-end gap-6">
          <div className="grid gap-1">
            <Label className="text-xs">Range</Label>
            <div className="flex items-center gap-2">
              <Input
                type="number"
                className="w-20"
                aria-label="Minimum temperature (°C)"
                {...form.register(`${path}.low`)}
              />
              <span className="text-muted-foreground">–</span>
              <Input
                type="number"
                className="w-20"
                aria-label="Maximum temperature (°C)"
                {...form.register(`${path}.high`)}
              />
              <span className="text-sm text-muted-foreground">°C</span>
            </div>
          </div>
          <div className="flex items-center gap-4 pb-2">
            <span className="text-xs text-muted-foreground">Values to report</span>
            {tick("tm", "Tm")}
            {tick("delta_tm", "ΔTm")}
          </div>
        </div>
        {inverted ? (
          <p className="text-xs text-destructive">Enter a minimum temperature below the maximum.</p>
        ) : (
          <p className="text-xs text-muted-foreground">
            If you're unsure of the range, keep the full ramp. The first run shows where your
            protein unfolds so you can narrow the range.
          </p>
        )}
      </CardContent>
    </Card>
  );
}
