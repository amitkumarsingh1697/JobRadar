import { describe, expect, it } from "vitest";
import type { Job } from "@/lib/types";
import { decidedBy } from "./EligibilityReview";
import { jobState } from "./JobRow";

const base = {
  application_status: null,
  eligibility: "eligible",
  first_seen_at: "2026-01-01T00:00:00Z",
} as unknown as Job;

describe("JR-P1-01 eligibility labels", () => {
  it("says who decided", () => {
    expect(decidedBy({ decided_by: "you" })).toBe("You decided");
    expect(decidedBy({ decided_by: "matching" })).toBe("Decided by matching");
  });

  it("marks your own verdicts and keeps Needs review first", () => {
    expect(jobState({ ...base, eligibility: "uncertain" }, "2027-01-01")?.label).toBe("Needs review");
    expect(jobState({ ...base, eligibility_source: "you" }, "2027-01-01")?.label).toBe("You can apply");
    expect(jobState({ ...base, eligibility_source: "matching" }, "2027-01-01")).toBeNull();
  });
});
