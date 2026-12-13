import { describe, expect, it } from "vitest";
import { canAcceptAlone, REPORT_KINDS, reportProblem } from "./api";

describe("job reports", () => {
  it("need a kind, and a note for 'something else'", () => {
    expect(reportProblem("", "")).toBe("Pick what is wrong.");
    expect(reportProblem("other", "  ")).toBe("Tell us what is wrong.");
    expect(reportProblem("other", "Posted twice")).toBeNull();
    expect(reportProblem("closed", "")).toBeNull();
    expect(reportProblem("spam", "x".repeat(1001))).toMatch(/1,000/);
  });
  it("offer the same kinds as the API", () => {
    expect(REPORT_KINDS.map((k) => k.value)).toEqual(["closed", "wrong_location", "wrong_salary", "wrong_employer", "duplicate", "spam", "other"]);
  });
});

describe("employer suggestions", () => {
  it("can be accepted alone only with a link", () => {
    expect(canAcceptAlone({ url: "https://jobs.lever.co/acme" })).toBe(true);
    expect(canAcceptAlone({ url: null })).toBe(false);
  });
});

describe("duplicate review", () => {
  it("keeps the job seen first by default", async () => {
    const { defaultSurvivor } = await import("@/features/automation/ReviewTab");
    const a = { id: "a", first_seen_at: "2026-12-10T00:00:00Z" };
    const b = { id: "b", first_seen_at: "2026-12-12T00:00:00Z" };
    expect(defaultSurvivor({ a, b } as never)).toBe("a");
    expect(defaultSurvivor({ a: b, b: a } as never)).toBe("a");
    expect(defaultSurvivor({ a: { ...a, id: "z" }, b: { ...a, id: "y" } } as never)).toBe("y");
  });
});
