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
      { unit: "µg/mL", group: "Mass concentration" },
      { unit: "mg/kg", group: "Dose" },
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
