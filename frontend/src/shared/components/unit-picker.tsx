"use client";

import { SearchCombobox } from "@/shared/components/search-combobox";
import { type UnitSuggestion, useUnits } from "@/shared/hooks/use-units";
import { useState } from "react";

// Lowercase first, so a capital U (RLU, AU, CFU) folds to µ like the query's u does. "deg",
// the ordinal indicator a Mac's Option+0 types (º) and ℃ all read as the degree sign.
const fold = (s: string) =>
  s
    .toLowerCase()
    .replace(/[uμ]/g, "µ")
    .replace(/deg|º/g, "°")
    .replace(/℃/g, "°c")
    .replace(/\s+/g, "");

/** Spelling-tolerant match: "uM" finds µM, "ug/ml" finds µg/mL, "degC" finds °C. The backend
 *  stores the canonical spelling. */
export function unitMatches(unit: string, query: string): boolean {
  return fold(unit).includes(fold(query.trim()));
}

/** The words a scientist types for a unit whose symbol is not on the keyboard. */
const UNIT_WORDS: Record<string, string> = {
  "°C": "celsius centigrade degrees",
  µM: "micromolar",
  nM: "nanomolar",
  mM: "millimolar",
  pM: "picomolar",
  M: "molar",
  "µg/mL": "micrograms per millilitre milliliter",
  "ng/mL": "nanograms per millilitre milliliter",
  "mg/mL": "milligrams per millilitre milliliter",
  "%": "percent",
  h: "hours",
  min: "minutes",
  s: "seconds",
  d: "days",
  Da: "daltons",
};

/** A unit found by its spelling, a word for it ("celsius") or its group's name ("temp"). */
const suggests = (u: UnitSuggestion, query: string) => {
  const q = query.trim().toLowerCase();
  return (
    unitMatches(u.unit, query) ||
    u.group.toLowerCase().includes(q) ||
    (UNIT_WORDS[u.unit] ?? "").includes(q)
  );
};

/** Readouts whose unit their name gives away: a melting temperature or its shift is in °C, a
 *  potency or a binding constant is a concentration, an inhibition is a percentage. */
const NAME_HINTS: readonly (readonly [RegExp, readonly string[]])[] = [
  [/\b(?:d|delta\s*)?tm\b|melting/i, ["Temperature"]],
  [
    /\b(?:(?:ic|ec|ac|cc|gi|lc|ld)\d{2}|mic\d{0,2}|mbc\d{0,2}|k[di])\b/i,
    ["Concentration", "Mass concentration"],
  ],
  [/%|percent|inhibition|viability/i, ["Percent and ratio"]],
];

type UnitRow = UnitSuggestion & { heading: string };

/** Every unit under its group, after a "Suggested" run: the units the readout's name gives
 *  away, then those the protocol already uses. */
export function arrangeUnits(
  units: readonly UnitSuggestion[],
  readoutName = "",
  usedUnits: readonly string[] = [],
): UnitRow[] {
  const hinted = NAME_HINTS.filter(([re]) => re.test(readoutName)).flatMap(([, g]) => g);
  const used = new Set(usedUnits.filter((u) => u.trim()).map(fold));
  const top = [
    ...units.filter((u) => hinted.includes(u.group)),
    ...units.filter((u) => !hinted.includes(u.group) && used.has(fold(u.unit))),
  ];
  return [
    ...top.map((u) => ({ ...u, heading: "Suggested" })),
    ...units.filter((u) => !top.includes(u)).map((u) => ({ ...u, heading: u.group })),
  ];
}

interface Props {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  /** The readout the unit is for: its name decides which units come first. */
  readoutName?: string;
  /** Units already used elsewhere in the protocol; offered next. */
  usedUnits?: readonly string[];
}

export function UnitPicker({
  value,
  onChange,
  placeholder = "Unit",
  readoutName,
  usedUnits,
}: Props) {
  const [open, setOpen] = useState(false);
  const { data } = useUnits();
  const items = arrangeUnits(data ?? [], readoutName, usedUnits).filter(
    (u) => !value || (suggests(u, value) && u.unit !== value),
  );
  return (
    <SearchCombobox<UnitRow>
      searchValue={value}
      onSearchChange={onChange}
      items={items}
      getItemKey={(u) => u.unit}
      getGroup={(u) => u.heading}
      renderItem={(u) => (
        // The popover is as wide as its rows, so the gap is what keeps "µM" and its group apart.
        <span className="flex w-full justify-between gap-4">
          <span>{u.unit}</span>
          {u.heading !== u.group && (
            <span className="text-xs text-muted-foreground">{u.group}</span>
          )}
        </span>
      )}
      onSelect={(u) => {
        onChange(u.unit);
        setOpen(false);
      }}
      open={open && items.length > 0}
      onOpenChange={setOpen}
      onInputFocus={() => setOpen(true)}
      placeholder={placeholder}
      inputClassName="h-9"
    />
  );
}
