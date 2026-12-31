// Personal and application details (JR-P1-05) and expected salary (JR-P1-06): types and
// the pure helpers the forms use, kept apart so they can be tested without a browser.

export interface Details {
  full_name: string | null;
  email: string;
  phone: string | null;
  city: string | null;
  country_code: string | null;
  current_designation: string | null;
  current_company: string | null;
  current_role_is_current: boolean;
  current_ctc: { amount: string; currency: string; period: "year" | "month" } | null;
  notice_period_days: number | null;
  notice_negotiable: boolean | null;
  cover_letter_text: string | null;
  cover_letter_updated_at: string | null;
  completeness: { required: Record<string, boolean>; optional: Record<string, boolean> };
}

export interface SearchPrefs {
  remote_mode: string;
  employment_types: string[];
  salary_floor_amount: number | string | null;
  salary_floor_currency: string | null;
  salary_floor_period: string | null;
  salary_floor_component: string;
  salary_target_amount: number | string | null;
  salary_flex_pct: number | null;
  salary_negotiable: boolean | null;
  include_undisclosed_salary: boolean;
  worth_look_pct?: number;
  worth_look_min_score?: number;
}

export interface LocationPref {
  id?: string;
  country_code: string;
  city: string | null;
  priority: number;
  enabled?: boolean;
  arrangements?: string[];
  willing_to_relocate?: boolean;
  needs_sponsorship?: string;
  work_authorized?: string;
}

export const COMPLETENESS_LABEL: Record<string, string> = {
  full_name: "Full name",
  email: "Email",
  phone: "Phone",
  city: "City",
  country_code: "Country",
  current_designation: "Current designation",
  current_ctc: "Current CTC",
  notice_period_days: "Notice period",
  cover_letter_text: "Cover letter",
};

export function completeness(d: Details): { done: number; total: number; missing: string[]; optionalDone: number; optionalTotal: number } {
  const req = Object.entries(d.completeness.required);
  const opt = Object.entries(d.completeness.optional);
  return {
    done: req.filter(([, v]) => v).length,
    total: req.length,
    missing: req.filter(([, v]) => !v).map(([k]) => COMPLETENESS_LABEL[k] ?? k),
    optionalDone: opt.filter(([, v]) => v).length,
    optionalTotal: opt.length,
  };
}

/** A whole or decimal amount, as typed (commas and spaces allowed). Null when empty. */
export function parseAmount(raw: string): number | null | "invalid" {
  const s = raw.replace(/[,\s_]/g, "");
  if (s === "") return null;
  if (!/^\d{1,12}(\.\d{1,2})?$/.test(s)) return "invalid";
  const n = Number(s);
  return n > 0 ? n : "invalid";
}

/** Indian-style grouping for INR (12,34,567), western grouping otherwise. */
export function formatAmount(value: number | string | null | undefined, currency: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "";
  const n = Number(value);
  if (!Number.isFinite(n)) return "";
  return new Intl.NumberFormat(currency === "INR" ? "en-IN" : "en-US", { maximumFractionDigits: 2 }).format(n);
}

export const PHONE = /^\+?[0-9][0-9 ()\-.]{5,38}$/;

export interface SalaryForm {
  min: string;
  target: string;
  currency: string;
  period: string;
  component: string;
  flex: string;
  negotiable: boolean;
  /** "Worth a look": how far below the minimum (0 turns it off), and from which match score. */
  worthPct: string;
  worthScore: string;
}

export function salaryForm(s: SearchPrefs | null | undefined): SalaryForm {
  return {
    min: s?.salary_floor_amount != null ? String(Number(s.salary_floor_amount)) : "",
    target: s?.salary_target_amount != null ? String(Number(s.salary_target_amount)) : "",
    currency: s?.salary_floor_currency ?? "INR",
    period: s?.salary_floor_period ?? "year",
    component: s?.salary_floor_component ?? "base",
    flex: s?.salary_flex_pct != null ? String(s.salary_flex_pct) : "0",
    negotiable: s?.salary_negotiable ?? false,
    worthPct: String(s?.worth_look_pct ?? 30),
    worthScore: String(s?.worth_look_min_score ?? 80),
  };
}

/** The PATCH body for /preferences/search, or a message saying what to fix. */
export function salaryBody(f: SalaryForm): { body: Record<string, unknown> } | { error: string } {
  const min = parseAmount(f.min);
  const target = parseAmount(f.target);
  if (min === "invalid") return { error: "Enter the minimum as a number, like 6000000." };
  if (target === "invalid") return { error: "Enter the preferred salary as a number." };
  if (target !== null && min === null) return { error: "Set a minimum before a preferred salary." };
  if (target !== null && min !== null && target < min) return { error: "The preferred salary can't be below the minimum." };
  if (!/^[A-Za-z]{3}$/.test(f.currency)) return { error: "Currency is a 3-letter code, like INR or USD." };
  const flex = Number(f.flex);
  if (!Number.isInteger(flex) || flex < 0 || flex > 50) return { error: "Flexibility is a whole percentage from 0 to 50." };
  const [worthPct, worthScore] = [Number(f.worthPct || NaN), Number(f.worthScore || NaN)];
  if (!Number.isInteger(worthPct) || worthPct < 0 || worthPct > 50) return { error: "Worth a look: use a whole percentage from 0 to 50." };
  if (!Number.isInteger(worthScore) || worthScore < 0 || worthScore > 100) return { error: "Worth a look: the match score is from 0 to 100." };
  const worth = { worth_look_pct: worthPct, worth_look_min_score: worthScore };
  if (min === null) {
    return { body: { ...worth, salary_floor_amount: null, salary_floor_currency: null, salary_floor_period: null, salary_target_amount: null, salary_flex_pct: null, salary_negotiable: f.negotiable } };
  }
  return {
    body: {
      ...worth,
      salary_floor_amount: min,
      salary_floor_currency: f.currency.toUpperCase(),
      salary_floor_period: f.period,
      salary_floor_component: f.component,
      salary_target_amount: target,
      salary_flex_pct: flex,
      salary_negotiable: f.negotiable,
    },
  };
}

/** The salary status of a job against the user's expectation, in words (JR-P1-06). */
export const SALARY_STATUS: Record<string, { label: string; tone: "success" | "info" | "warning" | "neutral" }> = {
  meets_target: { label: "Meets your preferred salary", tone: "success" },
  meets_floor: { label: "Meets your minimum", tone: "success" },
  near_floor: { label: "Just below your minimum", tone: "warning" },
  below_floor: { label: "Below your minimum", tone: "warning" },
  not_disclosed: { label: "Salary not disclosed", tone: "neutral" },
  not_comparable: { label: "Salary not comparable", tone: "neutral" },
};
