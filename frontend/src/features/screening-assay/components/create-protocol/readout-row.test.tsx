import { fireEvent, render, screen } from "@testing-library/react";
import { useForm } from "react-hook-form";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { type ProtocolFormValues, defaultReadout } from "./form-values";
import { ReadoutRow } from "./readout-row";

vi.mock("../../hooks/use-protocol-vocabulary", () => ({
  useProtocolVocabulary: () => ({ data: [] }),
}));
vi.mock("@/shared/hooks/use-units", () => ({
  useUnits: () => ({
    data: [
      { unit: "µM", group: "Concentration" },
      { unit: "°C", group: "Temperature" },
    ],
  }),
}));

beforeAll(() => {
  if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = vi.fn();
  if (!Element.prototype.hasPointerCapture)
    Element.prototype.hasPointerCapture = vi.fn(() => false);
  if (!Element.prototype.releasePointerCapture) Element.prototype.releasePointerCapture = vi.fn();
});

type Readout = ProtocolFormValues["readouts"][number];

function Harness({ initial }: { initial: Readout[] }) {
  const form = useForm<ProtocolFormValues>({
    defaultValues: { readouts: initial, conditions: [] } as unknown as ProtocolFormValues,
  });
  const readouts = form.watch("readouts");
  return (
    <>
      {readouts.map((rd, i) => (
        <ReadoutRow
          key={rd.display_order}
          form={form}
          index={i}
          readouts={readouts}
          crossProtocols={[]}
          canRemove={false}
          onRemove={() => {}}
        />
      ))}
      <output data-testid="values">{JSON.stringify(readouts)}</output>
    </>
  );
}

const values = (): Readout[] => JSON.parse(screen.getByTestId("values").textContent ?? "[]");

const tm: Readout = { ...defaultReadout(0), name: "Tm", unit: "°C" };
const calculated = (over: Partial<Readout> = {}): Readout => ({
  ...defaultReadout(1),
  is_calculated: true,
  calculation_formula: "[Tm] * 2",
  ...over,
});

function openSecondRow() {
  fireEvent.click(screen.getAllByRole("button", { name: /More options/ })[1]);
}

describe("ReadoutRow, a formula worked out for each well", () => {
  it("combines the wells by their mean once For each well is chosen", () => {
    render(<Harness initial={[tm, calculated({ name: "Doubled" })]} />);
    openSecondRow();
    fireEvent.click(screen.getByRole("radio", { name: "For each well" }));
    expect(values()[1]).toMatchObject({ calculation_scope: "well", aggregation: "mean" });
  });
});

async function useDifferenceFromNegativeControlOnTm() {
  fireEvent.click(screen.getByRole("combobox", { name: "Common formula" }));
  fireEvent.click(
    await screen.findByRole("option", {
      name: "Difference from negative control (e.g. ΔTm against DMSO)",
    }),
  );
  fireEvent.click(screen.getByRole("combobox", { name: "Readout for the formula" }));
  fireEvent.click(await screen.findByRole("option", { name: "Tm" }));
  fireEvent.click(screen.getByRole("button", { name: "Use formula" }));
}

describe("ReadoutRow, a common formula", () => {
  it("names a readout left unnamed and gives it the source's unit", async () => {
    render(<Harness initial={[tm, calculated({ calculation_formula: "" })]} />);
    openSecondRow();
    await useDifferenceFromNegativeControlOnTm();
    expect(values()[1]).toMatchObject({
      name: "ΔTm",
      unit: "°C",
      calculation_formula: "[Tm] - neg_mean([Tm])",
      best_direction: "magnitude",
    });
  });

  it("keeps a name and unit already typed", async () => {
    render(
      <Harness
        initial={[tm, calculated({ name: "Delta Tm", unit: "K", best_direction: "high" })]}
      />,
    );
    openSecondRow();
    await useDifferenceFromNegativeControlOnTm();
    expect(values()[1]).toMatchObject({ name: "Delta Tm", unit: "K", best_direction: "high" });
  });
});

describe("ReadoutRow, the best value", () => {
  it("reads a number highest until another way is chosen", async () => {
    render(<Harness initial={[tm]} />);
    fireEvent.click(screen.getByRole("button", { name: /More options/ }));
    const best = screen.getByRole("combobox", { name: "Replicate value to use" });
    expect(best).toHaveTextContent("Highest value");
    fireEvent.click(best);
    fireEvent.click(await screen.findByRole("option", { name: "Lowest value" }));
    expect(values()[0].best_direction).toBe("low");
  });
});

describe("ReadoutRow, the unit", () => {
  it("offers °C first for a melting temperature", () => {
    render(<Harness initial={[{ ...defaultReadout(0), name: "Tm" }]} />);
    fireEvent.focus(screen.getAllByRole("combobox")[1]);
    expect(screen.getAllByRole("option")[0]).toHaveTextContent(/^°C/);
  });
});
