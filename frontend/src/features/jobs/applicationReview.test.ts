import { describe, expect, it } from "vitest";
import type { ReviewItem } from "@/lib/types";
import { blankRequired, dateInput, draftsUrl, emailAsText, emailProblem, submittedAt } from "./applicationReview";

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

describe("application email", () => {
  it("copies as a complete email and opens the right mailbox", () => {
    expect(emailAsText({ to: "hr@acme.example", subject: "Java", body: "Hello" })).toBe("To: hr@acme.example\nSubject: Java\n\nHello");
    expect(draftsUrl("a+b@example.com")).toBe("https://mail.google.com/mail/?authuser=a%2Bb%40example.com#drafts");
  });

  it("needs a subject and a message", () => {
    expect(emailProblem(" ", "x")).toMatch(/subject/);
    expect(emailProblem("x", "\n")).toMatch(/message/);
    expect(emailProblem("x", "y")).toBeNull();
  });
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
