import { fireEvent, render, screen } from "@testing-library/react";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { UnitPicker, unitMatches } from "./unit-picker";

beforeAll(() => {
  if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = vi.fn();
});

vi.mock("@/shared/hooks/use-units", () => ({
  useUnits: () => ({
    data: [
      { unit: "µM", group: "Concentration" },
      { unit: "nM", group: "Concentration" },
      { unit: "mM", group: "Concentration" },
      { unit: "pM", group: "Concentration" },
      { unit: "M", group: "Concentration" },
      { unit: "µg/mL", group: "Mass concentration" },
      { unit: "mg/kg", group: "Dose" },
      { unit: "%", group: "Percent and ratio" },
      { unit: "h", group: "Time" },
      { unit: "°C", group: "Temperature" },
    ],
  }),
}));

describe("unitMatches", () => {
  it("treats u and μ as µ and ignores case", () => {
    expect(unitMatches("µM", "uM")).toBe(true);
    expect(unitMatches("µM", "μm")).toBe(true);
    expect(unitMatches("µg/mL", "ug/ml")).toBe(true);
    expect(unitMatches("mg/kg", "uM")).toBe(false);
  });

  it.each([
    ["RLU", "rlu"],
    ["AU", "au"],
    ["CFU/mL", "cfu"],
    ["log10 CFU", "cfu"],
    ["µM", "UM"],
  ])("finds %s for a query in another case (%s)", (unit, query) => {
    expect(unitMatches(unit, query)).toBe(true);
  });
});

describe("unitMatches, degrees Celsius without a degree key", () => {
  it.each(["deg", "degC", "deg C", "\u00baC", "\u2103", "c"])("finds °C for %s", (query) => {
    expect(unitMatches("°C", query)).toBe(true);
  });
});

describe("UnitPicker", () => {
  it("finds a unit by its group's name", () => {
    render(<UnitPicker value="temp" onChange={vi.fn()} />);
    fireEvent.focus(screen.getByRole("combobox"));
    expect(screen.getByText("°C")).toBeInTheDocument();
  });

  it("suggests the canonical unit for a variant spelling and keeps free text", () => {
    const onChange = vi.fn();
    const { rerender } = render(<UnitPicker value="" onChange={onChange} />);
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "uM" } });
    expect(onChange).toHaveBeenLastCalledWith("uM");
    rerender(<UnitPicker value="uM" onChange={onChange} />);
    fireEvent.focus(screen.getByRole("combobox"));
    fireEvent.click(screen.getByText("µM"));
    expect(onChange).toHaveBeenLastCalledWith("µM");
  });
});

const options = () => screen.getAllByRole("option").map((o) => o.textContent ?? "");

describe("UnitPicker, finding a unit without knowing its spelling", () => {
  it("lists every unit under its group's heading as soon as the box is clicked", () => {
    render(<UnitPicker value="" onChange={vi.fn()} />);
    fireEvent.focus(screen.getByRole("combobox"));
    expect(options()).toHaveLength(10);
    expect(screen.getByText("Temperature")).toBeInTheDocument();
    expect(screen.getByText("°C")).toBeInTheDocument();
  });

  it.each([
    ["celsius", "°C"],
    ["Centigrade", "°C"],
    ["degree", "°C"],
    ["micromolar", "µM"],
    ["percent", "%"],
    ["hours", "h"],
  ])("finds the unit for the word %s", (word, unit) => {
    render(<UnitPicker value={word} onChange={vi.fn()} />);
    fireEvent.focus(screen.getByRole("combobox"));
    expect(options()[0]).toMatch(new RegExp(`^${unit}`));
  });
});

describe("UnitPicker, the units a readout most likely takes come first", () => {
  it.each(["ΔTm", "Tm (Unfolding)", "Delta Tm"])("puts °C first for %s", (name) => {
    render(<UnitPicker value="" onChange={vi.fn()} readoutName={name} />);
    fireEvent.focus(screen.getByRole("combobox"));
    expect(options()[0]).toMatch(/^°C/);
    expect(screen.getByText("Suggested")).toBeInTheDocument();
  });

  it.each(["IC50", "EC90", "MIC", "Kd"])("puts concentrations first for %s", (name) => {
    render(<UnitPicker value="" onChange={vi.fn()} readoutName={name} />);
    fireEvent.focus(screen.getByRole("combobox"));
    expect(screen.getByText("Suggested")).toBeInTheDocument();
    expect(options().slice(0, 6)).toEqual(
      ["µM", "nM", "mM", "pM", "M", "µg/mL"].map((u) => expect.stringMatching(new RegExp(`^${u}`))),
    );
  });

  it("leaves a pIC50 (no unit) and an unknown name in the usual order", () => {
    render(<UnitPicker value="" onChange={vi.fn()} readoutName="pIC50" />);
    fireEvent.focus(screen.getByRole("combobox"));
    expect(options()[0]).toMatch(/^µM/);
    expect(screen.queryByText("Suggested")).not.toBeInTheDocument();
  });

  it("puts the units the protocol already uses next", () => {
    render(<UnitPicker value="" onChange={vi.fn()} readoutName="IC50" usedUnits={["%", ""]} />);
    fireEvent.focus(screen.getByRole("combobox"));
    expect(options()[6]).toMatch(/^%/);
  });
});
