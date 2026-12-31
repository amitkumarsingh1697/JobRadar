import { describe, expect, it } from "vitest";
import { completeness, formatAmount, parseAmount, salaryBody, salaryForm, type Details } from "./details";

describe("parseAmount", () => {
  it("reads typed amounts", () => {
    expect(parseAmount("60,00,000")).toBe(6_000_000);
    expect(parseAmount(" 125000.50 ")).toBe(125000.5);
    expect(parseAmount("")).toBeNull();
  });
  it("rejects what is not an amount", () => {
    expect(parseAmount("abc")).toBe("invalid");
    expect(parseAmount("0")).toBe("invalid");
    expect(parseAmount("-5")).toBe("invalid");
  });
});

describe("formatAmount", () => {
  it("groups INR the Indian way", () => {
    expect(formatAmount(6_000_000, "INR")).toBe("60,00,000");
    expect(formatAmount(120000, "USD")).toBe("120,000");
    expect(formatAmount(null, "INR")).toBe("");
  });
});

describe("salaryBody", () => {
  const base = salaryForm({ remote_mode: "any", employment_types: [], salary_floor_amount: "6000000.00", salary_floor_currency: "INR", salary_floor_period: "year", salary_floor_component: "base", salary_target_amount: null, salary_flex_pct: null, salary_negotiable: null, include_undisclosed_salary: true });
  it("loads the saved floor", () => {
    expect(base).toMatchObject({ min: "6000000", currency: "INR", period: "year", flex: "0", target: "" });
  });
  it("sends minimum, preferred and flexibility", () => {
    expect(salaryBody({ ...base, target: "8000000", flex: "10", negotiable: true })).toEqual({
      body: { salary_floor_amount: 6_000_000, salary_floor_currency: "INR", salary_floor_period: "year", salary_floor_component: "base", worth_look_pct: 30, worth_look_min_score: 80, salary_target_amount: 8_000_000, salary_flex_pct: 10, salary_negotiable: true },
    });
  });
  it("refuses a preferred salary below the minimum", () => {
    expect(salaryBody({ ...base, target: "5000000" })).toHaveProperty("error");
  });
  it("refuses flexibility out of range and a preferred salary without a minimum", () => {
    expect(salaryBody({ ...base, flex: "60" })).toHaveProperty("error");
    expect(salaryBody({ ...base, min: "", target: "7000000" })).toHaveProperty("error");
  });
  it("clears everything when the minimum is emptied", () => {
    expect(salaryBody({ ...base, min: "" })).toEqual({ body: expect.objectContaining({ salary_floor_amount: null, salary_target_amount: null }) });
  });
});

describe("completeness", () => {
  it("counts required and optional fields apart", () => {
    const d = { completeness: { required: { full_name: true, email: true, phone: false, city: true, country_code: false, current_designation: true }, optional: { current_ctc: false, notice_period_days: true, cover_letter_text: false } } } as unknown as Details;
    expect(completeness(d)).toEqual({ done: 4, total: 6, missing: ["Phone", "Country"], optionalDone: 1, optionalTotal: 3 });
  });
});
