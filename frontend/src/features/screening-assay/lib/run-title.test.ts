import { describe, expect, it } from "vitest";
import { runTitle } from "./run-title";

describe("runTitle", () => {
  it("names the run by date and scientist", () => {
    expect(runTitle({ run_date: "2026-11-06", notes: null }, "Ada Lovelace")).toBe(
      "Run 2026-11-06 · Ada Lovelace",
    );
  });

  it("adds the note's first line, so two runs of one day read apart", () => {
    expect(
      runTitle({ run_date: "2026-11-06", notes: "Second cassette\nDMSO at 2%" }, "Ada Lovelace"),
    ).toBe("Run 2026-11-06 · Ada Lovelace · Second cassette");
  });

  it("shortens a long note", () => {
    const title = runTitle({ run_date: "2026-11-06", notes: "x".repeat(100) }, "Ada");
    expect(title).toBe(`Run 2026-11-06 · Ada · ${"x".repeat(59)}…`);
  });

  it("says when the scientist is unknown", () => {
    expect(runTitle({ run_date: "2026-11-06", notes: "  " }, null)).toBe(
      "Run 2026-11-06 · Scientist unavailable",
    );
  });
});
