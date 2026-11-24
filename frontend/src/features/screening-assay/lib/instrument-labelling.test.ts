import { describe, expect, it } from "vitest";

import type { InstrumentPreview } from "../types";
import {
  buildLabelling,
  canImportInstrumentFile,
  draftFromPreview,
  fileDateOffer,
  instrumentFileRefusal,
  isMeltPreview,
  labellingProblem,
  labellingSummary,
  positionKey,
  selectableReadouts,
  seriesKey,
  setRoleForPositions,
  suggestReference,
  unlabelledUsed,
  withReference,
} from "./instrument-labelling";

const preview: InstrumentPreview = {
  reader: "reader-1",
  reader_label: "Reader one",
  holder: { kind: "cassette", rows: 1, columns: 3, label: "Holder of 3" },
  dose_unit: "uM",
  positions: [
    {
      row: 1,
      column: 1,
      position_label: "Position 1",
      label: "ABC-0000001",
      suggestion: {
        molecule_id: "m1",
        molecule_name: "ABC-0000001",
        registration_number: "REG-0001",
        batches: [{ batch_id: "b1", batch_number: "B-1" }],
        batch_id: "b1",
      },
    },
    {
      row: 1,
      column: 2,
      position_label: "Position 2",
      label: "ABC-0000002",
      suggestion: {
        molecule_id: "m2",
        molecule_name: "ABC-0000002",
        registration_number: "REG-0002",
        batches: [
          { batch_id: "b2", batch_number: "B-2" },
          { batch_id: "b3", batch_number: "B-3" },
          { batch_id: "b4", batch_number: "B-4" },
        ],
        batch_id: null,
      },
    },
    { row: 1, column: 3, position_label: "Position 3", label: "", suggestion: null },
  ],
  channels: [
    { key: "ratio", label: "Channel A", x_unit: "°C", y_unit: null, x_label: null },
    { key: "f330", label: "Channel B", x_unit: "°C", y_unit: null, x_label: null },
    { key: "f350", label: "Channel C", x_unit: "°C", y_unit: null, x_label: null },
    { key: "scattering", label: "Channel D", x_unit: "°C", y_unit: null, x_label: null },
  ],
  series: [
    {
      channel: "ratio",
      kind: "transition",
      ordinal: 1,
      label: "Transition 1",
      unit: "°C",
      count: 3,
      suggested_readout_definition_id: "r1",
    },
    {
      channel: "ratio",
      kind: "onset",
      ordinal: 1,
      label: "Onset 1",
      unit: "°C",
      count: 2,
      suggested_readout_definition_id: null,
    },
  ],
  readouts: [
    { id: "r1", name: "Transition 1", unit: "°C" },
    { id: "r2", name: "Percent", unit: "%" },
    { id: "r3", name: "Onset", unit: "°C" },
  ],
  settings: {},
  warnings: [],
};

const draft = draftFromPreview(preview);

function withPosition(i: number, patch: Partial<(typeof draft.positions)[number]>) {
  return { ...draft, positions: draft.positions.map((p, j) => (j === i ? { ...p, ...patch } : p)) };
}

describe("instrument labelling", () => {
  it("keeps the compound's registration number and the pre-selected batch's number for the template", () => {
    expect(draft.positions.map((p) => [p.moleculeRef, p.batchNumber])).toEqual([
      ["REG-0001", "B-1"],
      ["REG-0002", null],
      [null, null],
    ]);
  });

  it("pre-fills from the preview and never selects a batch the API did not", () => {
    // position 1: one batch pre-selected; position 2: three batches, none; position 3: blank label, no suggestion
    expect(draft.positions.map((p) => p.batchId)).toEqual(["b1", null, null]);
    expect(draft.positions[2]).toMatchObject({ used: true, label: "", moleculeId: null });
    expect(draft.positions.every((p) => p.wellType === "sample" && p.note === "")).toBe(true);
    expect(draft.readoutBySeries[seriesKey(preview.series[0])]).toBe("r1");
    expect(draft.readoutBySeries[seriesKey(preview.series[1])]).toBeNull();
  });

  it("builds the payload with every position, used or not", () => {
    const out = buildLabelling(
      { ...draft, positions: draft.positions.map((p, i) => (i === 2 ? { ...p, used: false } : p)) },
      preview,
    );
    expect(out?.positions).toHaveLength(3);
    expect(out?.positions[2].used).toBe(false);
    expect(out?.series).toEqual([
      { channel: "ratio", kind: "transition", ordinal: 1, readout_definition_id: "r1" },
    ]);
  });

  it("carries each position's note into the payload", () => {
    const out = buildLabelling(withPosition(0, { note: "precipitate seen" }), preview);
    expect(out?.positions.map((p) => p.note)).toEqual(["precipitate seen", "", ""]);
  });

  it("turns a blank dose into null and refuses a negative or non-numeric one", () => {
    expect(buildLabelling(withPosition(0, { dose: "" }), preview)?.positions[0].dose).toBeNull();
    expect(buildLabelling(withPosition(0, { dose: "12.5" }), preview)?.positions[0].dose).toBe(
      12.5,
    );
    expect(buildLabelling(withPosition(0, { dose: "-1" }), preview)).toBeNull();
    expect(buildLabelling(withPosition(0, { dose: "abc" }), preview)).toBeNull();
  });

  it("refuses a label over 200 characters", () => {
    expect(buildLabelling(withPosition(0, { label: "x".repeat(200) }), preview)).not.toBeNull();
    expect(buildLabelling(withPosition(0, { label: "x".repeat(201) }), preview)).toBeNull();
  });

  it("refuses a note over 1000 characters", () => {
    expect(buildLabelling(withPosition(0, { note: "x".repeat(1000) }), preview)).not.toBeNull();
    expect(buildLabelling(withPosition(0, { note: "x".repeat(1001) }), preview)).toBeNull();
  });

  it("names the first used position whose value blocks the import", () => {
    expect(labellingProblem(draft)).toBeNull();
    expect(labellingProblem(withPosition(1, { dose: "abc" }))).toMatch(/^Position 2: /);
    expect(labellingProblem(withPosition(1, { dose: "abc", used: false }))).toBeNull();
  });

  it("sets one role on all selected positions and leaves the rest", () => {
    const keys = new Set([positionKey(preview.positions[0]), positionKey(preview.positions[2])]);
    const out = setRoleForPositions(draft, keys, "reference");
    expect(out.positions.map((p) => p.wellType)).toEqual(["reference", "sample", "reference"]);
  });

  it("disables a readout whose unit differs or that another series uses", () => {
    const options = selectableReadouts(preview, preview.series[1], draft.readoutBySeries);
    expect(options.map((o) => [o.id, o.disabled])).toEqual([
      ["r1", true],
      ["r2", true],
      ["r3", false],
    ]);
    expect(options[0].reason).toBe("already used");
    expect(options[1].reason).toBe("different unit");
    // A series' own choice stays selectable for it.
    const own = selectableReadouts(preview, preview.series[0], draft.readoutBySeries);
    expect(own.find((o) => o.id === "r1")?.disabled).toBe(false);
  });

  it("summarises used, unused, without batch, curves and values", () => {
    expect(labellingSummary(draft, preview)).toEqual({
      used: 3,
      unused: 0,
      withoutBatch: 2,
      curves: 12,
      values: 3,
    });
  });

  it("leaves the reference and blanks out of the positions without a batch", () => {
    const roles = setRoleForPositions(
      setRoleForPositions(draft, new Set([draft.positions[1].key]), "reference"),
      new Set([draft.positions[2].key]),
      "blank",
    );
    expect(labellingSummary(roles, preview).withoutBatch).toBe(0);
    const control = setRoleForPositions(
      draft,
      new Set([draft.positions[1].key]),
      "positive_control",
    );
    expect(labellingSummary(control, preview).withoutBatch).toBe(2);
  });

  it("finds used positions the file gave no label, until they are marked unused", () => {
    expect(unlabelledUsed(draft.positions)).toEqual([draft.positions[2].key]);
    expect(unlabelledUsed(withPosition(2, { used: false }).positions)).toEqual([]);
    expect(unlabelledUsed(withPosition(2, { label: "  " }).positions)).toEqual([
      draft.positions[2].key,
    ]);
  });

  it("leaves out a blank-label position the scientist gave a compound, batch, dose or role", () => {
    for (const patch of [
      { moleculeId: "m9" },
      { batchId: "b9" },
      { dose: "10" },
      { wellType: "reference" as const },
      { wellType: "positive_control" as const },
      { note: "protein alone" },
    ]) {
      expect(unlabelledUsed(withPosition(2, patch).positions)).toEqual([]);
    }
  });

  it("allows import only on unlocked draft or in-progress runs", () => {
    expect(canImportInstrumentFile({ is_locked: false, status: "draft" })).toBe(true);
    expect(canImportInstrumentFile({ is_locked: false, status: "in_progress" })).toBe(true);
    expect(canImportInstrumentFile({ is_locked: false, status: "completed" })).toBe(false);
    expect(canImportInstrumentFile({ is_locked: true, status: "in_progress" })).toBe(false);
    expect(instrumentFileRefusal({ is_locked: false, status: "draft" })).toBeNull();
    expect(instrumentFileRefusal({ is_locked: true, status: "in_progress" })).toMatch(/locked/);
    const byStatus = instrumentFileRefusal({ is_locked: false, status: "completed" });
    expect(byStatus).not.toBeNull();
    expect(byStatus).not.toMatch(/locked/);
  });
});

describe("withReference", () => {
  const rows = draftFromPreview(preview).positions;

  it("makes the picked position the reference and the old reference a sample", () => {
    const once = withReference(rows, rows[0].key);
    expect(once.map((r) => r.wellType)).toEqual(["reference", "sample", "sample"]);
    const moved = withReference(once, rows[2].key);
    expect(moved.map((r) => r.wellType)).toEqual(["sample", "sample", "reference"]);
  });

  it("leaves controls and blanks alone", () => {
    const control = rows.map((r, i) =>
      i === 1 ? { ...r, wellType: "positive_control" as const } : r,
    );
    expect(withReference(control, rows[0].key)[1].wellType).toBe("positive_control");
  });
});

describe("suggestReference", () => {
  const rows = (...labels: string[]) => labels.map((label, i) => ({ key: `k${i}`, label }));

  it("suggests the first position whose label reads like a reference", () => {
    expect(suggestReference(rows("ABC-1", "DMSO", "dmso 2"))).toBe("k1");
    expect(suggestReference(rows("Vehicle only", "ABC-1"))).toBe("k0");
    expect(suggestReference(rows("ABC-1", "MadR apo"))).toBe("k1");
    expect(suggestReference(rows("protein alone"))).toBe("k0");
    expect(suggestReference(rows("ABC-1", "DNA only"))).toBe("k1");
    expect(suggestReference(rows("Target alone"))).toBe("k0");
  });

  it("suggests nothing when no label reads like one", () => {
    expect(suggestReference(rows("ABC-1", "Buffer", "Apomorphine"))).toBeUndefined();
  });
});

describe("fileDateOffer", () => {
  it("offers the file's day when it differs from the run's", () => {
    expect(fileDateOffer({ recorded_on: "2026-11-02" }, "2026-11-24")).toBe("2026-11-02");
  });

  it("offers nothing when the days agree or the file has none", () => {
    expect(fileDateOffer({ recorded_on: "2026-11-24" }, "2026-11-24")).toBeNull();
    expect(fileDateOffer({ recorded_on: null }, "2026-11-24")).toBeNull();
    expect(fileDateOffer({}, "2026-11-24")).toBeNull();
  });
});

describe("isMeltPreview", () => {
  it("is a melt file when a signal runs over temperature", () => {
    expect(isMeltPreview(preview)).toBe(true);
    expect(
      isMeltPreview({
        ...preview,
        channels: [{ key: "od", label: "OD", x_unit: "s", y_unit: null, x_label: null }],
      }),
    ).toBe(false);
  });
});
