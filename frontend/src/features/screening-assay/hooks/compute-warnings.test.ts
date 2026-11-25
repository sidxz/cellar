import { beforeEach, describe, expect, it, vi } from "vitest";

const toast = vi.hoisted(() => ({ showWarning: vi.fn() }));
vi.mock("@/shared/lib/toast", () => ({ showWarning: toast.showWarning, showSuccess: vi.fn() }));

import { showComputeWarnings } from "./use-run-import";

beforeEach(() => toast.showWarning.mockReset());

describe("showComputeWarnings", () => {
  it("heads the calculations' warnings neutrally and lists them", () => {
    showComputeWarnings(["ΔTm: plate 2 has no negative-control wells with Tm; no ΔTm there."]);
    expect(toast.showWarning).toHaveBeenCalledWith("1 warning from the calculations", {
      description: "ΔTm: plate 2 has no negative-control wells with Tm; no ΔTm there.",
    });
  });

  it("keeps the prefix and counts in the plural", () => {
    showComputeWarnings(["a", "b"], "Run imported. ");
    expect(toast.showWarning.mock.calls[0][0]).toBe(
      "Run imported. 2 warnings from the calculations",
    );
  });

  it("says nothing without warnings", () => {
    showComputeWarnings([]);
    expect(toast.showWarning).not.toHaveBeenCalled();
  });
});
