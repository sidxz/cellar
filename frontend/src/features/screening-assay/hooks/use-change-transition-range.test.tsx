import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

const calls = vi.hoisted(() => ({
  customInstance: vi.fn(),
  showSuccess: vi.fn(),
  showWarning: vi.fn(),
  showError: vi.fn(),
}));
vi.mock("@/shared/lib/api/custom-instance", () => ({
  API_V1: "/api/v1",
  customInstance: calls.customInstance,
}));
vi.mock("@/shared/lib/toast", () => ({
  showSuccess: calls.showSuccess,
  showWarning: calls.showWarning,
  showError: calls.showError,
}));

import { useChangeTransitionRange } from "./use-protocols";

function wrapper({ children }: { children: ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
}

describe("useChangeTransitionRange", () => {
  it("says which runs kept their old values when some could not be recalculated", async () => {
    calls.customInstance.mockResolvedValue({ runs_recalculated: 1, runs_not_recalculated: 2 });
    const { result } = renderHook(() => useChangeTransitionRange("p1"), { wrapper });
    act(() => result.current.mutate({ window: "Unfolding", low: 54, high: 95 }));
    await waitFor(() => expect(calls.showWarning).toHaveBeenCalled());
    expect(calls.showWarning.mock.calls[0][0]).toBe(
      "The range for Unfolding is now 54–95 °C. 2 runs kept the old values because recalculation failed. Select Recompute for each affected run.",
    );
    expect(calls.customInstance).toHaveBeenCalledWith(
      expect.objectContaining({
        url: "/api/v1/protocols/p1/temperature-windows/Unfolding",
        method: "PATCH",
        data: { low: 54, high: 95 },
      }),
    );
  });
});
