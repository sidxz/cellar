import { describe, expect, it } from "vitest";
import type { MeltingAnalysis } from "../types";
import { type DeltaTmNeedInput, deltaTmNeed } from "./delta-tm-needs";

const REF = "w-ref";
const SAMPLE = "w-s1";

const step = (id: string, well: string, value: number, over: Record<string, unknown> = {}) => ({
  id,
  well_id: well,
  channel_key: "ratio",
  source: "instrument",
  value,
  instrument_value: value,
  instrument_label: null,
  status: "unreviewed",
  reason: null,
  changed_by: null,
  changed_at: null,
  assigned_window: null,
  assignment_reason: null,
  assigned_by: null,
  assigned_at: null,
  version: 1,
  ...over,
});

const window = (over: Record<string, unknown> = {}, refFlags: string[] = []) => ({
  window: "Unfolding",
  channel_key: "ratio",
  low: 20,
  high: 95,
  tm_readout_id: "rd-tm",
  delta_tm_readout_id: "rd-dtm",
  reference_tm: refFlags.length ? null : 71.3,
  reference_count: refFlags.length ? 0 : 1,
  flags: refFlags.length ? ["no_reference_value"] : [],
  positions: [
    { well_id: REF, tm: null, delta_tm: null, flags: refFlags, named_by: null, step_id: null },
    { well_id: SAMPLE, tm: 64, delta_tm: null, flags: [], named_by: "range", step_id: "s3" },
  ],
  series: [],
  ...over,
});

function analysis(over: Record<string, unknown> = {}): MeltingAnalysis {
  return {
    run_id: "r1",
    edit_refusal: null,
    steps: [step("s1", REF, 36.6), step("s2", REF, 71.3), step("s3", SAMPLE, 64)],
    windows: [window({}, ["several_steps_in_window"])],
    step_checks: [],
    outside_every_window: [],
    other_runs_with_delta_tm: 0,
    ...over,
  } as unknown as MeltingAnalysis;
}

const position = (well_id: string, well_type: string, label: string, n: number) => ({
  well_id,
  well_type,
  label,
  position_label: `Capillary ${n}`,
});

function input(over: Partial<DeltaTmNeedInput> = {}): DeltaTmNeedInput {
  return {
    analysis: analysis(),
    signalKey: "ratio",
    runSignals: [
      { key: "ratio", label: "Ratio 350/330" },
      { key: "f330", label: "330 nm" },
    ],
    positions: [position(REF, "reference", "MadR", 1), position(SAMPLE, "sample", "16:0-CoA", 2)],
    traceSpan: () => [25, 95],
    run: { status: "in_progress", is_locked: false },
    ...over,
  };
}

describe("deltaTmNeed", () => {
  it("asks nothing of a clean run", () => {
    const clean = analysis({
      steps: [step("s2", REF, 71.3), step("s3", SAMPLE, 64)],
      windows: [window({ low: 54 })],
    });
    expect(deltaTmNeed(input({ analysis: clean }))).toBeNull();
  });

  it("asks nothing about a transition that reports Tm only", () => {
    // Early reads Tm only and its range holds no reference peak; Unfolding (ΔTm) is clean.
    const tmOnly = analysis({
      steps: [step("s2", REF, 71.3), step("s3", SAMPLE, 64)],
      windows: [
        window({ window: "Early", low: 20, high: 40, delta_tm_readout_id: null }, [
          "no_step_in_window",
        ]),
        window({ low: 54 }),
      ],
    });
    expect(deltaTmNeed(input({ analysis: tmOnly }))).toBeNull();
  });

  it("asks nothing of a protocol whose transitions report Tm only", () => {
    const only = analysis({
      windows: [window({ delta_tm_readout_id: null }, ["several_steps_in_window"])],
    });
    expect(deltaTmNeed(input({ analysis: only, positions: [] }))).toBeNull();
  });

  it("asks for a transition when the protocol has none", () => {
    expect(deltaTmNeed(input({ analysis: analysis({ windows: [] }) }))).toEqual({
      kind: "name-transition",
    });
  });

  it("points to the signal the transition is on", () => {
    const need = deltaTmNeed(
      input({ analysis: analysis({ windows: [window({ channel_key: "f330" })] }) }),
    );
    expect(need).toEqual({
      kind: "other-signal",
      signalKey: "f330",
      label: "330 nm",
      present: true,
    });
  });

  it("says when the run lacks the transition's signal", () => {
    const need = deltaTmNeed(
      input({ analysis: analysis({ windows: [window({ channel_key: "scattering" })] }) }),
    );
    expect(need).toEqual({
      kind: "other-signal",
      signalKey: "scattering",
      label: "scattering",
      present: false,
    });
  });

  it("asks for the reference when no position is one", () => {
    const positions = [position(REF, "sample", "MadR", 1), position(SAMPLE, "sample", "x", 2)];
    expect(deltaTmNeed(input({ positions }))).toEqual({ kind: "mark-reference", canRelabel: true });
    expect(
      deltaTmNeed(input({ positions, run: { status: "completed", is_locked: false } })),
    ).toEqual({ kind: "mark-reference", canRelabel: false });
  });

  it("on the first run, asks which of the reference's transitions the range is about", () => {
    expect(deltaTmNeed(input())).toEqual({
      kind: "pick-peak",
      scope: "protocol",
      reason: "several",
      window: "Unfolding",
      low: 20,
      high: 95,
      reference: "MadR",
      transitions: [36.6, 71.3],
      peaks: [
        { stepId: "s1", value: 36.6, range: { low: 25, high: 54 } },
        { stepId: "s2", value: 71.3, range: { low: 54, high: 95 } },
      ],
    });
  });

  it("on a later run, answers for this run only", () => {
    const need = deltaTmNeed(input({ analysis: analysis({ other_runs_with_delta_tm: 2 }) }));
    expect(need).toMatchObject({ kind: "pick-peak", scope: "run", reason: "several" });
  });

  it("offers the reference's transitions outside a range that holds none", () => {
    const none = analysis({ windows: [window({ low: 75, high: 95 }, ["no_step_in_window"])] });
    expect(deltaTmNeed(input({ analysis: none }))).toMatchObject({
      kind: "pick-peak",
      reason: "none",
      low: 75,
      peaks: [
        { stepId: "s1", value: 36.6, range: { low: 25, high: 54 } },
        { stepId: "s2", value: 71.3, range: { low: 54, high: 95 } },
      ],
    });
  });

  it("lists every reference transition and offers none another range already reads", () => {
    const split = analysis({
      steps: [step("s1", REF, 40), step("s3", SAMPLE, 64)],
      windows: [
        window({ window: "Lower", low: 20, high: 50 }),
        window({ window: "Upper", low: 60, high: 95 }, ["no_step_in_window"]),
      ],
    });
    expect(deltaTmNeed(input({ analysis: split }))).toMatchObject({
      kind: "pick-peak",
      reason: "none",
      window: "Upper",
      transitions: [40],
      peaks: [],
    });
  });

  it("says when the instrument reported no transition for the reference", () => {
    const bare = analysis({
      steps: [step("s3", SAMPLE, 64)],
      windows: [window({}, ["no_step_in_window"])],
    });
    expect(deltaTmNeed(input({ analysis: bare }))).toEqual({
      kind: "no-reference-transition",
      reference: "MadR",
    });
  });

  it("ignores the reference's rejected transitions", () => {
    const rejected = analysis({
      steps: [
        step("s1", REF, 36.6, { status: "rejected" }),
        step("s2", REF, 71.3),
        step("s3", SAMPLE, 64),
      ],
    });
    const need = deltaTmNeed(input({ analysis: rejected }));
    expect(need).toMatchObject({ peaks: [{ stepId: "s2", value: 71.3 }] });
  });

  it("on the first run, offers to name a reference transition left outside every range", () => {
    const leftover = analysis({
      steps: [step("s1", REF, 36.6), step("s2", REF, 71.3), step("s3", SAMPLE, 64)],
      windows: [window({ low: 54 })],
      outside_every_window: ["s1"],
    });
    expect(deltaTmNeed(input({ analysis: leftover }))).toEqual({
      kind: "name-leftover",
      reference: "MadR",
      stepId: "s1",
      value: 36.6,
    });
    expect(
      deltaTmNeed(input({ analysis: { ...leftover, other_runs_with_delta_tm: 1 } })),
    ).toBeNull();
  });

  it("does not offer a leftover transition someone has already checked", () => {
    const checked = analysis({
      steps: [
        step("s1", REF, 36.6, { status: "accepted" }),
        step("s2", REF, 71.3),
        step("s3", SAMPLE, 64),
      ],
      windows: [window({ low: 54 })],
      outside_every_window: ["s1"],
    });
    expect(deltaTmNeed(input({ analysis: checked }))).toBeNull();
  });

  it("uses the first reference position when there are several", () => {
    const positions = [
      position(REF, "reference", "MadR", 1),
      position("w-ref2", "reference", "MadR b", 3),
      position(SAMPLE, "sample", "x", 2),
    ];
    expect(deltaTmNeed(input({ positions }))).toMatchObject({ reference: "MadR" });
  });

  it("never proposes a range past the trace", () => {
    const need = deltaTmNeed(input({ traceSpan: () => [30, 90] }));
    expect(need).toMatchObject({
      peaks: [
        { value: 36.6, range: { low: 30, high: 54 } },
        { value: 71.3, range: { low: 54, high: 90 } },
      ],
    });
  });
});
