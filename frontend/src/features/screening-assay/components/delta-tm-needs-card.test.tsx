import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import type { DeltaTmNeed } from "../lib/delta-tm-needs";
import type { MeltingAnalysis } from "../types";

const calls = vi.hoisted(() => ({
  preview: vi.fn(),
  change: vi.fn(),
  assign: vi.fn(),
  review: vi.fn(),
  relabel: vi.fn(),
}));
vi.mock("../hooks/use-protocols", () => ({
  fetchTransitionRangePreview: calls.preview,
  useChangeTransitionRange: () => ({ mutate: calls.change, isPending: false }),
}));
vi.mock("../hooks/use-melting-analysis", () => ({
  useAssignMeltingStep: () => ({ mutate: calls.assign, isPending: false }),
  useReviewMeltingStep: () => ({ mutate: calls.review, isPending: false }),
}));
vi.mock("../hooks/use-relabel-positions", () => ({
  useRelabelPositions: () => ({ mutate: calls.relabel, isPending: false }),
}));
vi.mock("next/link", () => ({
  default: ({ children, href }: { children: React.ReactNode; href: string }) => (
    <a href={href}>{children}</a>
  ),
}));

import { DeltaTmNeedsCard } from "./delta-tm-needs-card";

const analysis = {
  steps: [
    { id: "s1", well_id: "w-ref", value: 36.6, version: 3 },
    { id: "s2", well_id: "w-ref", value: 71.3, version: 5 },
  ],
} as unknown as MeltingAnalysis;

const position = (well_id: string, label: string, column: number) => ({
  well_id,
  position: `A${column}`,
  row: "A",
  column,
  well_type: "sample",
  batch_id: null,
  dose: null,
  label,
  note: null,
  registration_number: null,
  position_label: `Capillary ${column}`,
});
const positions = [position("w-ref", "MadR", 1), position("w-2", "16:0-CoA", 2)] as never[];

const pick = (scope: "protocol" | "run"): DeltaTmNeed => ({
  kind: "pick-peak",
  scope,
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

function renderCard(need: DeltaTmNeed, over: Record<string, unknown> = {}) {
  const props = {
    need,
    analysis,
    run: { id: "r1", protocol_id: "p1", status: "in_progress", is_locked: false },
    positions,
    canEdit: true,
    onNamePeaks: vi.fn(),
    onShowSignal: vi.fn(),
    onShowPosition: vi.fn(),
    ...over,
  };
  render(<DeltaTmNeedsCard {...props} />);
  return props;
}

// Radix Select calls these on its items; jsdom ships neither.
beforeAll(() => {
  if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = vi.fn();
  if (!Element.prototype.hasPointerCapture)
    Element.prototype.hasPointerCapture = vi.fn(() => false);
  if (!Element.prototype.releasePointerCapture) Element.prototype.releasePointerCapture = vi.fn();
});

beforeEach(() => {
  for (const f of Object.values(calls)) f.mockReset();
});

describe("DeltaTmNeedsCard", () => {
  it("on the first run, a picked peak sets the protocol's range at once", async () => {
    calls.preview.mockResolvedValue({
      allowed: true,
      refusal: null,
      runs_recalculated: 0,
      runs_losing_delta_tm: 0,
    });
    renderCard(pick("protocol"));
    expect(
      screen.getByText(
        "MadR (reference) has 2 transitions in the 20–95 °C range. Which transition should ΔTm use?",
      ),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Use 71.3 °C" }));
    await waitFor(() => expect(calls.change).toHaveBeenCalledTimes(1));
    expect(calls.preview).toHaveBeenCalledWith(
      "p1",
      { window: "Unfolding", low: 54, high: 95 },
      "r1",
    );
    expect(calls.change.mock.calls[0][0]).toEqual({ window: "Unfolding", low: 54, high: 95 });
  });

  it("asks first when other runs would recalculate", async () => {
    calls.preview.mockResolvedValue({
      allowed: true,
      refusal: null,
      runs_recalculated: 3,
      runs_losing_delta_tm: 1,
    });
    renderCard(pick("protocol"));
    fireEvent.click(screen.getByRole("button", { name: "Use 71.3 °C" }));
    expect(
      await screen.findByText(
        "The protocol will use 54–95 °C as the range for Unfolding. 3 other runs recalculate, and 1 loses ΔTm.",
      ),
    ).toBeInTheDocument();
    expect(calls.change).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Change range" }));
    expect(calls.change).toHaveBeenCalledTimes(1);
  });

  it("says why the range cannot change once signed-off runs use it", async () => {
    calls.preview.mockResolvedValue({
      allowed: false,
      refusal: "Transition 'Unfolding' is used by approved or locked runs (Run 2026-11-01).",
      runs_recalculated: 0,
      runs_losing_delta_tm: 0,
    });
    renderCard(pick("protocol"));
    fireEvent.click(screen.getByRole("button", { name: "Use 71.3 °C" }));
    expect(
      await screen.findByRole("link", { name: "Use a new protocol version to change the range" }),
    ).toBeInTheDocument();
    expect(calls.change).not.toHaveBeenCalled();
  });

  it("on a later run, uses the peak for this run only", () => {
    renderCard(pick("run"));
    expect(
      screen.getByText(
        /In this run, MadR has 2 transitions in the 20–95 °C range, unlike earlier runs/,
      ),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Use 71.3 °C" }));
    expect(calls.assign).toHaveBeenCalledWith(
      { stepId: "s2", body: { expected_version: 5, window: "Unfolding" } },
      expect.anything(),
    );
    expect(calls.preview).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Change protocol range" })).toBeInTheDocument();
  });

  it("with no transition to offer, names them and points to the peaks instead of dangling", () => {
    const props = renderCard(
      {
        kind: "pick-peak",
        scope: "run",
        reason: "none",
        window: "Upper",
        low: 60,
        high: 95,
        reference: "MadR",
        transitions: [40],
        peaks: [],
      },
      {
        positions: [
          { ...position("w-ref", "MadR", 1), well_type: "reference" },
          position("w-2", "16:0-CoA", 2),
        ] as never[],
      },
    );
    expect(
      screen.getByText(
        "MadR in this run has no transition in the 60–95 °C range. The reference has transitions at 40 °C.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText("for this run.")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /change the protocol's range/ }),
    ).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Review reference peaks" }));
    expect(props.onShowPosition).toHaveBeenCalledWith("w-ref");
  });

  it("on a run whose peaks cannot change, says why instead of offering this run's answer", () => {
    renderCard(pick("run"), {
      analysis: { ...analysis, edit_refusal: "The run is approved." } as MeltingAnalysis,
    });
    expect(screen.getByText("The run is approved.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Use 71.3 °C" })).not.toBeInTheDocument();
  });

  it("marks the protein-alone capillary as the reference", async () => {
    renderCard({ kind: "mark-reference", canRelabel: true });
    expect(
      screen.getByText(
        "Which position contains protein without compound (for example, with DMSO or vehicle only)?",
      ),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("combobox", { name: "Reference position" }));
    fireEvent.click(await screen.findByRole("option", { name: /Capillary 1 · MadR/ }));
    fireEvent.click(screen.getByRole("button", { name: "Mark as reference" }));
    const body = calls.relabel.mock.calls[0][0];
    expect(body.positions).toHaveLength(1);
    expect(body.positions[0]).toMatchObject({ well_id: "w-ref", new: { well_type: "reference" } });
  });

  it("puts a position labelled like a reference in the picker; marking it is still a click", () => {
    const dmso = [position("w-1", "ABC-1", 1), position("w-d", "DMSO", 2)] as never[];
    renderCard({ kind: "mark-reference", canRelabel: true }, { positions: dmso });
    expect(screen.getByRole("combobox", { name: "Reference position" })).toHaveTextContent(
      "Capillary 2 · DMSO",
    );
    expect(calls.relabel).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Mark as reference" }));
    expect(calls.relabel.mock.calls[0][0].positions[0]).toMatchObject({ well_id: "w-d" });
  });

  it("explains the reject-and-rework path on a completed run", () => {
    renderCard({ kind: "mark-reference", canRelabel: false });
    expect(
      screen.getByText(
        "You can change labels only while the run is in draft or in progress. Reject and rework this run to mark a reference.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Mark as reference" })).not.toBeInTheDocument();
  });

  it("opens the naming dialog for a transition to name", () => {
    const props = renderCard({
      kind: "name-leftover",
      reference: "MadR",
      stepId: "s1",
      value: 36.6,
    });
    expect(screen.getByText("MadR also has a transition at 36.6 °C.")).toBeInTheDocument();
    // ΔTm is there already: this row is an offer, not something missing.
    expect(screen.queryByText("One more step for ΔTm")).not.toBeInTheDocument();
    expect(screen.getByText("Another reference transition")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Name transition" }));
    expect(props.onNamePeaks).toHaveBeenCalledTimes(1);
  });

  it("switches to the transition's signal, or says the run lacks it", () => {
    const props = renderCard({
      kind: "other-signal",
      signalKey: "f330",
      label: "330 nm",
      present: true,
    });
    fireEvent.click(screen.getByRole("button", { name: "Show signal" }));
    expect(props.onShowSignal).toHaveBeenCalledWith("f330");
    // Nothing is missing: the heading says where ΔTm is, not that an answer is needed.
    expect(screen.getByText("ΔTm uses another signal")).toBeInTheDocument();
    expect(screen.queryByText("One more step for ΔTm")).not.toBeInTheDocument();
  });

  it("shows the question without answers to a viewer", () => {
    renderCard(pick("protocol"), { canEdit: false });
    expect(screen.getByText(/Which transition should ΔTm use\?/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Use 71.3 °C" })).not.toBeInTheDocument();
  });

  describe("the pick is the review", () => {
    const checked = (stepId: string, version: number, value: number) => ({
      stepId,
      body: { expected_version: version, status: "accepted", value, reason: null },
    });

    it("marks the picked reference peak checked once the protocol's range is set", async () => {
      calls.preview.mockResolvedValue({
        allowed: true,
        refusal: null,
        runs_recalculated: 0,
        runs_losing_delta_tm: 0,
      });
      calls.change.mockImplementation((_range, opts) => opts?.onSuccess?.());
      renderCard(pick("protocol"));
      fireEvent.click(screen.getByRole("button", { name: "Use 71.3 °C" }));
      await waitFor(() => expect(calls.review).toHaveBeenCalledTimes(1));
      expect(calls.review.mock.calls[0][0]).toEqual(checked("s2", 5, 71.3));
    });

    it("marks this run's answer checked after it is assigned", () => {
      calls.assign.mockImplementation((_vars, opts) =>
        opts?.onSuccess?.({ step: { id: "s2", version: 6, value: 71.3 }, compute_warning: null }),
      );
      renderCard(pick("run"));
      fireEvent.click(screen.getByRole("button", { name: "Use 71.3 °C" }));
      expect(calls.review.mock.calls[0][0]).toEqual(checked("s2", 6, 71.3));
    });

    it("Ignore marks a leftover transition checked, leaving it out of every range", () => {
      renderCard({ kind: "name-leftover", reference: "MadR", stepId: "s1", value: 36.6 });
      fireEvent.click(screen.getByRole("button", { name: "Ignore transition" }));
      expect(calls.review.mock.calls[0][0]).toEqual(checked("s1", 3, 36.6));
    });
  });
});
