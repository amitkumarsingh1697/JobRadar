import { describe, expect, it } from "vitest";
import { inboxLink } from "@/components/shell/Header";
import { hhmm, quietProblem } from "./Delivery";

describe("delivery settings helpers", () => {
  it("shows saved times as hours and minutes", () => {
    expect(hhmm("22:00:00")).toBe("22:00");
    expect(hhmm(null)).toBe("");
  });
  it("needs both ends of quiet hours", () => {
    expect(quietProblem("", "")).toBeNull();
    expect(quietProblem("22:00", "07:00")).toBeNull();
    expect(quietProblem("22:00", "")).toMatch(/both/);
    expect(quietProblem("07:00", "07:00")).toMatch(/same/);
  });
});

describe("inboxLink", () => {
  it("opens the job, runs or applications", () => {
    expect(inboxLink({ category: "instant_alert", job_id: "j1" })).toBe("/jobs/j1");
    expect(inboxLink({ category: "source_issue", job_id: null })).toBe("/automation");
    expect(inboxLink({ category: "application_reminder", job_id: null })).toBe("/applications");
    expect(inboxLink({ category: "account", job_id: null })).toBeNull();
  });
});
