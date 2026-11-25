import { fireEvent, render, screen } from "@testing-library/react";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { FormulaScopePresets } from "./formula-scope-presets";

beforeAll(() => {
  if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = vi.fn();
  if (!Element.prototype.hasPointerCapture)
    Element.prototype.hasPointerCapture = vi.fn(() => false);
  if (!Element.prototype.releasePointerCapture) Element.prototype.releasePointerCapture = vi.fn();
});

function renderIt(scope: "compound" | "well" = "compound") {
  const props = {
    scope,
    onScope: vi.fn(),
    onPreset: vi.fn(),
    sources: [
      { name: "Tm", unit: "°C" },
      { name: "Signal", unit: null },
    ],
  };
  render(<FormulaScopePresets {...props} />);
  return props;
}

describe("FormulaScopePresets", () => {
  it("says what the formula is worked out for", () => {
    const props = renderIt("well");
    expect(screen.getByRole("radio", { name: "For each well" })).toBeChecked();
    fireEvent.click(screen.getByRole("radio", { name: "For each compound" }));
    expect(props.onScope).toHaveBeenCalledWith("compound");
  });

  it("fills a common formula for the chosen readout and works it out for each well", async () => {
    const props = renderIt();
    fireEvent.click(screen.getByRole("combobox", { name: "Common formula" }));
    fireEvent.click(
      await screen.findByRole("option", {
        name: "Difference from negative control (e.g. ΔTm against DMSO)",
      }),
    );
    fireEvent.click(screen.getByRole("combobox", { name: "Readout for the formula" }));
    fireEvent.click(await screen.findByRole("option", { name: "Tm" }));
    fireEvent.click(screen.getByRole("button", { name: "Use formula" }));
    expect(props.onPreset).toHaveBeenCalledWith({
      formula: "[Tm] - neg_mean([Tm])",
      name: "ΔTm",
      unit: "°C",
      best: "magnitude",
    });
    expect(props.onScope).toHaveBeenCalledWith("well");
  });
});
