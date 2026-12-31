import { LOCATION_GROUPS, REMOTE_LABEL, sourceLabel } from "@/lib/vocab";
import { APPLICATION_OPTIONS, ELIGIBILITY_OPTIONS, LEVEL_OPTIONS, TIER_OPTIONS } from "./filters";

const from = (options: readonly { value: string; label: string }[]) => (v: string) => options.find((o) => o.value === v)?.label ?? v;
const LISTS: Record<string, (v: string) => string> = {
  title: (v) => v,
  eligibility: from(ELIGIBILITY_OPTIONS),
  application_status: from(APPLICATION_OPTIONS),
  company_tier: from(TIER_OPTIONS),
  seniority: from(LEVEL_OPTIONS),
  location_fit: from(LOCATION_GROUPS),
  arrangement: (v) => (REMOTE_LABEL as Record<string, string>)[v] ?? v,
  source: sourceLabel,
  skill: (v) => v.replace(/_/g, " "),
};

/** A saved filter set in plain words, e.g. "Senior Java Engineer · 8–12 years · 70+ match". */
export function describeFilters(f: Record<string, unknown>): string {
  const parts: string[] = [];
  if (f.worth_a_look === true) parts.push("worth a look");
  const num = (k: string) => (typeof f[k] === "number" ? (f[k] as number) : null);
  if (typeof f.q === "string" && f.q) parts.push(`“${f.q}”`);
  for (const [key, value] of Object.entries(f)) {
    if (!Array.isArray(value) || value.length === 0) continue;
    const say = LISTS[key];
    parts.push(say ? value.map((v) => say(String(v))).join(", ") : `${key.replace(/_/g, " ")}: ${value.join(", ")}`);
  }
  const [a, b] = [num("experience_min"), num("experience_max")];
  if (a !== null || b !== null) parts.push(a !== null && b !== null ? `${a}–${b} years` : a !== null ? `${a}+ years` : `up to ${b} years`);
  const score = num("score_min");
  if (score) parts.push(`${score}+ match`);
  const pay = num("salary_min");
  if (pay) parts.push(f.salary_currency === "INR" ? `₹${pay / 100_000} lakh+` : `${String(f.salary_currency ?? "")} ${pay.toLocaleString("en-IN")}+`);
  const days = num("posted_within_days");
  if (days) parts.push(days === 1 ? "last 24 hours" : `last ${days} days`);
  return parts.join(" · ") || "All jobs";
}
