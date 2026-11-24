import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Protocol } from "../../types";
import { ProtocolNextSteps } from "./protocol-next-steps";

vi.mock("../../hooks/use-instrument-import", () => ({
  useInstrumentSignals: () => [{ key: "ratio", label: "Ratio 350/330" }],
}));

const melt = (measure: string) => ({
  name: measure === "tm" ? "Tm (Unfolding)" : "ΔTm (Unfolding)",
  melt_config: { window: "Unfolding", measure, channel_key: "ratio", low: 20, high: 95 },
});

const protocol = (over: Partial<Protocol> = {}) =>
  ({
    id: "p1",
    status: "draft",
    is_locked: false,
    readout_definitions: [melt("tm"), melt("delta_tm")],
    ...over,
  }) as unknown as Protocol;

describe("ProtocolNextSteps", () => {
  it("walks a new thermal draft through its transition, Publish and the first run", () => {
    const onPublish = vi.fn();
    render(
      <ProtocolNextSteps
        protocol={protocol()}
        runCount={0}
        onPublish={onPublish}
        onNewRun={vi.fn()}
      />,
    );
    expect(screen.getByText("Next steps")).toBeInTheDocument();
    expect(
      screen.getByText("ΔTm uses Unfolding over 20–95 °C on Ratio 350/330"),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Publish" }));
    expect(onPublish).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "New run" })).toBeDisabled();
    expect(screen.getByText(/instrument file/)).toBeInTheDocument();
  });

  it("says Tm, not ΔTm, for a transition that reports Tm only", () => {
    const early = {
      name: "Tm (Early)",
      melt_config: { window: "Early", measure: "tm", channel_key: "ratio", low: 20, high: 40 },
    };
    render(
      <ProtocolNextSteps
        protocol={protocol({
          readout_definitions: [early, melt("tm"), melt("delta_tm")],
        } as Partial<Protocol>)}
        runCount={0}
        onPublish={vi.fn()}
        onNewRun={vi.fn()}
      />,
    );
    expect(screen.getByText("Tm uses Early over 20–40 °C on Ratio 350/330")).toBeInTheDocument();
    expect(
      screen.getByText("ΔTm uses Unfolding over 20–95 °C on Ratio 350/330"),
    ).toBeInTheDocument();
  });

  it("offers the first run once published", () => {
    const onNewRun = vi.fn();
    render(
      <ProtocolNextSteps
        protocol={protocol({ status: "active" })}
        runCount={0}
        onPublish={vi.fn()}
        onNewRun={onNewRun}
      />,
    );
    expect(screen.queryByRole("button", { name: "Publish" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "New run" }));
    expect(onNewRun).toHaveBeenCalledTimes(1);
  });

  it("says nothing about ΔTm for a protocol without a transition", () => {
    render(
      <ProtocolNextSteps
        protocol={protocol({ readout_definitions: [{ name: "MIC" }] } as Partial<Protocol>)}
        runCount={0}
        onPublish={vi.fn()}
        onNewRun={vi.fn()}
      />,
    );
    expect(screen.queryByText(/ΔTm uses/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Publish" })).toBeInTheDocument();
    // A plate or results file brings this protocol's data, not an instrument file.
    expect(screen.queryByText(/instrument file/)).not.toBeInTheDocument();
    expect(screen.getByText(/Start the first run/)).toBeInTheDocument();
  });

  it("is gone once the protocol has a run", () => {
    const { container } = render(
      <ProtocolNextSteps
        protocol={protocol({ status: "active" })}
        runCount={1}
        onPublish={vi.fn()}
        onNewRun={vi.fn()}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});
