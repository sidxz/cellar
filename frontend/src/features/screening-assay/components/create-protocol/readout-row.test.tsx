import { fireEvent, render, screen } from "@testing-library/react";
import { useForm } from "react-hook-form";
import { describe, expect, it, vi } from "vitest";
import { type ProtocolFormValues, defaultReadout } from "./form-values";
import { ReadoutRow } from "./readout-row";

vi.mock("../../hooks/use-protocol-vocabulary", () => ({
  useProtocolVocabulary: () => ({ data: [] }),
}));
vi.mock("@/shared/hooks/use-units", () => ({ useUnits: () => ({ data: [] }) }));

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
