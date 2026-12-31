import { describe, expect, it } from "vitest";
import type { ReviewItem } from "@/lib/types";
import { blankRequired, dateInput, submittedAt } from "./applicationReview";

const q = (required: boolean, value: string | null): ReviewItem => ({
  key: "k",
  question: "Q",
  value,
  source: null,
  required,
  options: [],
  note: null,
  yours: false,
  editable: true,
});

describe("application review", () => {
  it("counts only required questions without a value", () => {
    expect(blankRequired({ questions: [q(true, null), q(true, "x"), q(false, null)] })).toBe(1);
  });

  it("stores today as now and another day as noon", () => {
    const now = new Date(2026, 11, 31, 9, 30);
    expect(dateInput(now)).toBe("2026-12-31");
    expect(submittedAt("2026-12-31", now)).toBe(now.toISOString());
    expect(submittedAt("2026-12-29", now)).toBe(new Date(2026, 11, 29, 12).toISOString());
  });

  it("refuses a future or broken date", () => {
    const now = new Date(2026, 11, 31, 9, 30);
    expect(submittedAt("2027-01-02", now)).toBeNull();
    expect(submittedAt("", now)).toBeNull();
  });
});
