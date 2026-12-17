import { fireEvent, render, screen } from "@testing-library/react";
import { beforeAll, describe, expect, it, vi } from "vitest";

import { CollectionPickerDialog } from "./collection-picker-dialog";

vi.mock("@/features/research-organization/hooks/use-collections", () => ({
  useCollections: () => ({
    data: [
      { id: "mine", name: "My hits", molecule_count: 3, managed_by: null, managed_label: null },
      {
        id: "line",
        name: "HA1 · evolution",
        molecule_count: 4,
        managed_by: "daikon",
        managed_label: "DAIKON",
      },
    ],
  }),
  useCreateCollection: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));
vi.mock("@/features/research-organization/hooks/use-collection-molecules", () => ({
  useAddMolecules: () => ({ mutate: vi.fn(), mutateAsync: vi.fn(), isPending: false }),
}));

beforeAll(() => {
  // Radix Select scrolls the picked option into view; jsdom has no scrollIntoView.
  Element.prototype.scrollIntoView ??= vi.fn();
});

describe("CollectionPickerDialog", () => {
  it("lists a collection another app manages but does not let it be picked", () => {
    render(<CollectionPickerDialog open onOpenChange={vi.fn()} moleculeIds={["m1"]} />);
    fireEvent.keyDown(screen.getByRole("combobox"), { key: "Enter" });

    const line = screen.getByRole("option", { name: /HA1 · evolution/ });
    expect(line).toHaveAttribute("aria-disabled", "true");
    expect(line).toHaveTextContent("Locked by DAIKON");
    expect(screen.getByRole("option", { name: /My hits/ })).not.toHaveAttribute(
      "aria-disabled",
      "true",
    );
  });
});
