"use client";

import { Badge } from "@/shared/components/ui/badge";
import { Button } from "@/shared/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/shared/components/ui/dialog";
import { Input } from "@/shared/components/ui/input";
import { Label } from "@/shared/components/ui/label";
import { resolveCategoryColor } from "@/shared/lib/category-colors";
import { cn } from "@/shared/lib/utils";
import { selectionLabels } from "../lib/activity-columns";
import { CLASSIFICATION_THRESHOLD_DEFAULTS } from "../lib/readout-constants";
import {
  CURVE_TYPE_LABELS,
  type CurveType,
  HILL_SLOPE_CONSTRAINT_LABELS,
  type HillSlopeConstraint,
  NORMALIZATION_SCOPE_LABELS,
  type NormalizationScope,
  READOUT_AGGREGATION_LABELS,
  READOUT_DATA_TYPE_LABELS,
  type ReadoutAggregation,
  type ReadoutDataType,
  type ReadoutDefinition,
} from "../types";
import { InterceptsEditor } from "./intercepts-editor";
import { NormalizationCheckboxGroup } from "./readout-normalization-checkboxes";

interface ReadoutDefinitionViewerDialogProps {
  readoutDef: ReadoutDefinition | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

/**
 * Read-only modal showing the full configuration for a readout definition.
 * All inputs are `disabled` (greyed but visually preserved), so the viewer
 * feels like an Edit dialog the user just isn't editing — preserving the
 * spatial mental model when comparing to the writable form.
 */
export function ReadoutDefinitionViewerDialog({
  readoutDef,
  open,
  onOpenChange,
}: ReadoutDefinitionViewerDialogProps) {
  if (!readoutDef) return null;
  const cfg = readoutDef.dose_response_config;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="w-[min(95vw,1000px)] max-w-[1000px] sm:max-w-[1000px] max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>View Readout Definition: {readoutDef.name}</DialogTitle>
        </DialogHeader>

        <div className="space-y-5">
          {/* ── Basic ────────────────────────────────────────────── */}
          <Section title="Basic">
            <div className="grid grid-cols-2 gap-3">
              <Field label="Name" value={readoutDef.name} />
              <Field
                label="Data Type"
                value={
                  READOUT_DATA_TYPE_LABELS[readoutDef.data_type as ReadoutDataType] ??
                  readoutDef.data_type
                }
              />
              <Field label="Unit" value={readoutDef.unit ?? ""} />
              <Field
                label="Aggregation"
                value={
                  READOUT_AGGREGATION_LABELS[readoutDef.aggregation as ReadoutAggregation] ??
                  readoutDef.aggregation
                }
              />
            </div>
            {readoutDef.description && (
              <div className="mt-3 grid gap-1">
                <Label className="text-xs">Description</Label>
                <p className="rounded-md border bg-muted/30 px-3 py-2 text-sm whitespace-pre-wrap">
                  {readoutDef.description}
                </p>
              </div>
            )}
            <div className="mt-3 grid gap-1">
              <Label className="text-xs">Normalization</Label>
              <div className="rounded-md border bg-background p-2">
                <NormalizationCheckboxGroup value={readoutDef.normalizations ?? []} disabled />
              </div>
            </div>
            {readoutDef.best_direction && (
              <div className="mt-3">
                <Field
                  label="Replicate value to use"
                  value={selectionLabels[readoutDef.best_direction]}
                />
              </div>
            )}
            {readoutDef.is_calculated && readoutDef.calculation_formula && (
              <div className="mt-3">
                <Field
                  label="Calculation Formula"
                  value={readoutDef.calculation_formula}
                  monospace
                />
                {readoutDef.calculation_scope === "well" && (
                  <p className="mt-1 text-xs text-muted-foreground">
                    For each well, with its plate's control averages
                  </p>
                )}
              </div>
            )}
            {readoutDef.pick_list_values && readoutDef.pick_list_values.length > 0 && (
              <div className="mt-3 grid gap-1">
                <Label className="text-xs">Pick List Values</Label>
                <div className="flex flex-wrap gap-1.5">
                  {readoutDef.pick_list_values.map((v) => {
                    const c = resolveCategoryColor(v.label, v.color);
                    return (
                      <Badge
                        key={v.label}
                        variant="outline"
                        className={cn("text-xs", c.bg, c.text)}
                      >
                        {v.label}
                      </Badge>
                    );
                  })}
                </div>
              </div>
            )}
          </Section>

          {/* ── Dose-Response sections (only when configured) ─────── */}
          {cfg && (
            <>
              <Section title="Axes (dose-response)">
                <div className="grid grid-cols-2 gap-3">
                  <Field
                    label="Curve Type"
                    value={CURVE_TYPE_LABELS[cfg.curve_type as CurveType] ?? cfg.curve_type}
                  />
                  <Field label="Y readout" value={cfg.y_readout_name} />
                  <Field
                    label="Normalization Scope"
                    value={
                      NORMALIZATION_SCOPE_LABELS[cfg.normalization_scope as NormalizationScope] ??
                      cfg.normalization_scope
                    }
                  />
                  {/* X readout shown only when overridden — default is
                      well.dose, not interesting to show. */}
                  {cfg.x_readout_name && (
                    <Field label="X readout (override)" value={cfg.x_readout_name} />
                  )}
                </div>
              </Section>

              <Section title="Intercepts">
                <p className="text-xs text-muted-foreground mb-2 leading-tight">
                  One row per intercept (EC50, EC90, IC10, …) — all derived from the same Hill fit.
                  Empty list defaults to a single 50% intercept seeded from the Curve Type.
                </p>
                <InterceptsEditor
                  value={cfg.intercepts ?? []}
                  curveType={cfg.curve_type as CurveType}
                  disabled
                />
              </Section>

              <Section title="Fit Parameters">
                <div className="space-y-3">
                  <ParamRow
                    label="Top (upper plateau)"
                    lock={cfg.top_constraint}
                    min={cfg.top_constraint_min}
                    max={cfg.top_constraint_max}
                  />
                  <ParamRow
                    label="Bottom (lower plateau)"
                    lock={cfg.bottom_constraint}
                    min={cfg.bottom_constraint_min}
                    max={cfg.bottom_constraint_max}
                  />
                  <div className="grid grid-cols-2 gap-3">
                    <Field
                      label="Hill Slope"
                      value={
                        HILL_SLOPE_CONSTRAINT_LABELS[
                          cfg.hill_slope_constraint as HillSlopeConstraint
                        ] ?? cfg.hill_slope_constraint
                      }
                    />
                    {(cfg.hill_slope_min != null || cfg.hill_slope_max != null) && (
                      <RangeField
                        label="Hill custom range"
                        min={cfg.hill_slope_min}
                        max={cfg.hill_slope_max}
                      />
                    )}
                  </div>
                  {cfg.activity_threshold != null && (
                    <Field label="Activity Threshold (%)" value={String(cfg.activity_threshold)} />
                  )}
                </div>
              </Section>

              <Section title="Outlier Detection">
                <div className="grid grid-cols-2 gap-3">
                  <Field
                    label="Auto-remove outliers"
                    value={cfg.outlier_sigma != null ? "Enabled" : "Disabled"}
                  />
                  {cfg.outlier_sigma != null && (
                    <Field label="Threshold (× SD)" value={String(cfg.outlier_sigma)} />
                  )}
                </div>
              </Section>

              <Section title="Classification thresholds">
                <p className="text-xs text-muted-foreground mb-3 leading-tight">
                  Defaults are calibrated for % readouts. Raw-signal assays may have these
                  overridden per-protocol.
                </p>
                <div className="grid grid-cols-2 gap-3">
                  <ClassificationThresholdField
                    label="Inactive cutoff (max response)"
                    value={cfg.inactive_threshold}
                    defaultValue={CLASSIFICATION_THRESHOLD_DEFAULTS.inactiveCutoff}
                  />
                  <ClassificationThresholdField
                    label="Full curve · min R²"
                    value={cfg.full_r2_min}
                    defaultValue={CLASSIFICATION_THRESHOLD_DEFAULTS.fullR2Min}
                  />
                  <ClassificationThresholdField
                    label="Full curve · min Top"
                    value={cfg.full_top_min}
                    defaultValue={CLASSIFICATION_THRESHOLD_DEFAULTS.fullTopMin}
                  />
                  <ClassificationThresholdField
                    label="Full curve · max Bottom"
                    value={cfg.full_bottom_max}
                    defaultValue={CLASSIFICATION_THRESHOLD_DEFAULTS.fullBottomMax}
                  />
                  <ClassificationThresholdField
                    label="Partial curve · min R²"
                    value={cfg.partial_r2_min}
                    defaultValue={CLASSIFICATION_THRESHOLD_DEFAULTS.partialR2Min}
                  />
                </div>
              </Section>
            </>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Close
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function Section({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground mb-2">
        {title}
      </h3>
      <div className="rounded-lg border bg-muted/20 p-3">{children}</div>
    </div>
  );
}

function Field({
  label,
  value,
  monospace,
}: {
  label: string;
  value: string;
  monospace?: boolean;
}) {
  return (
    <div className="grid gap-1">
      <Label className="text-xs">{label}</Label>
      <Input
        readOnly
        aria-readonly="true"
        value={value}
        className={cn("bg-muted cursor-not-allowed", monospace && "font-mono text-xs")}
      />
    </div>
  );
}

function ParamRow({
  label,
  lock,
  min,
  max,
}: {
  label: string;
  lock: number | null;
  min: number | null;
  max: number | null;
}) {
  const mode: "free" | "range" | "lock" =
    lock != null ? "lock" : min != null || max != null ? "range" : "free";
  return (
    <div className="rounded-md border bg-background p-2 space-y-1.5">
      <div className="flex items-center justify-between">
        <Label className="text-xs font-medium">{label}</Label>
        <span className="inline-flex rounded-md border text-xs">
          {(["free", "range", "lock"] as const).map((m) => (
            <span
              key={m}
              className={`px-2.5 py-1 capitalize first:rounded-l-md last:rounded-r-md ${
                m === mode
                  ? "bg-primary text-primary-foreground"
                  : "bg-background text-muted-foreground"
              }`}
            >
              {m}
            </span>
          ))}
        </span>
      </div>
      {mode === "lock" && (
        <Input
          readOnly
          aria-readonly="true"
          value={String(lock)}
          className="max-w-xs bg-muted cursor-not-allowed"
        />
      )}
      {mode === "range" && (
        <div className="flex items-center gap-2 max-w-md">
          <span className="text-xs text-muted-foreground">from</span>
          <Input
            readOnly
            aria-readonly="true"
            value={min != null ? String(min) : "—"}
            className="bg-muted cursor-not-allowed"
          />
          <span className="text-xs text-muted-foreground">to</span>
          <Input
            readOnly
            aria-readonly="true"
            value={max != null ? String(max) : "—"}
            className="bg-muted cursor-not-allowed"
          />
        </div>
      )}
      {mode === "free" && (
        <p className="text-xs text-muted-foreground">Optimizer chooses freely from the data.</p>
      )}
    </div>
  );
}

/** Read-only numeric field that falls back to a backend default when the
 *  protocol hasn't overridden it. The label gets a "(default)" suffix so
 *  the analyst can tell at a glance whether they configured this or are
 *  inheriting the calibration. */
function ClassificationThresholdField({
  label,
  value,
  defaultValue,
}: {
  label: string;
  value: number | undefined | null;
  defaultValue: number;
}) {
  const isDefault = value == null;
  const displayed = isDefault ? defaultValue : value;
  return (
    <div className="grid gap-1">
      <Label className="text-xs">
        {label}
        {isDefault && <span className="ml-1 font-normal text-muted-foreground">(default)</span>}
      </Label>
      <Input
        readOnly
        aria-readonly="true"
        value={String(displayed)}
        className="bg-muted cursor-not-allowed"
      />
    </div>
  );
}

function RangeField({
  label,
  min,
  max,
}: {
  label: string;
  min: number | null;
  max: number | null;
}) {
  return (
    <div className="grid gap-1">
      <Label className="text-xs">{label}</Label>
      <div className="flex items-center gap-2">
        <Input
          readOnly
          aria-readonly="true"
          value={min != null ? String(min) : "—"}
          className="bg-muted cursor-not-allowed"
        />
        <span className="text-xs text-muted-foreground">to</span>
        <Input
          readOnly
          aria-readonly="true"
          value={max != null ? String(max) : "—"}
          className="bg-muted cursor-not-allowed"
        />
      </div>
    </div>
  );
}
