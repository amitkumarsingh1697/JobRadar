import type { SavedSearch, SearchPart, SearchWeight } from "@/lib/types";

export const ALERT_LABEL: Record<SavedSearch["alert_mode"], string> = {
  none: "No alerts",
  instant: "Within the hour",
  daily: "Daily digest",
  weekly: "Weekly digest",
};

export const PART_LABEL: { key: SearchPart; label: string; hint: string }[] = [
  { key: "skills", label: "Skills", hint: "Your skills against the posting's" },
  { key: "role", label: "Kind of role", hint: "How close it is to the roles you chose" },
  { key: "experience", label: "Level and years", hint: "Seniority and years asked for" },
  { key: "leadership", label: "Leadership", hint: "Leading people or projects" },
  { key: "preferences", label: "Pay, place and work mode", hint: "How it fits what you asked for" },
];

export const WEIGHT_LABEL: Record<SearchWeight, string> = { more: "Counts more", normal: "As usual", less: "Counts less", off: "Ignore" };

export interface SearchForm {
  name: string;
  role_focus: string[];
  weights: Record<SearchPart, SearchWeight>;
  alert_mode: SavedSearch["alert_mode"];
  /** As typed; empty means every match. */
  min_score: string;
  telegram: boolean;
}

export function searchForm(s: SavedSearch | null, telegram: boolean): SearchForm {
  const weights = Object.fromEntries(PART_LABEL.map((p) => [p.key, s?.weights[p.key] ?? "normal"])) as Record<SearchPart, SearchWeight>;
  return {
    name: s?.name ?? "",
    role_focus: s?.role_focus ?? [],
    weights,
    alert_mode: s?.alert_mode ?? "none",
    min_score: s?.min_score != null ? String(s.min_score) : "",
    telegram: s ? s.channels.includes("telegram") : telegram,
  };
}

/** The request body, or what to fix. */
export function searchBody(f: SearchForm): { body: Record<string, unknown> } | { error: string } {
  const name = f.name.trim().replace(/\s+/g, " ");
  if (!name) return { error: "Give the search a name." };
  if (name.length > 80) return { error: "Keep the name to 80 characters." };
  if (PART_LABEL.every((p) => p.key === "preferences" || f.weights[p.key] === "off")) return { error: "Let at least one part of the match count." };
  const raw = f.min_score.trim();
  const min = raw === "" ? null : Number(raw);
  if (min !== null && (!Number.isInteger(min) || min < 0 || min > 100)) return { error: "The alert score is a whole number from 0 to 100." };
  return {
    body: {
      name,
      role_focus: f.role_focus,
      weights: Object.fromEntries(Object.entries(f.weights).filter(([, v]) => v !== "normal")),
      alert_mode: f.alert_mode,
      min_score: min,
      channels: f.telegram ? ["web", "telegram"] : ["web"],
    },
  };
}

/** What a search does beyond its filters, e.g. "Leadership counts more · alerts from 75". */
export function describeProfile(s: SavedSearch, familyName: (slug: string) => string = (v) => v.replace(/_/g, " ")): string {
  const parts: string[] = [];
  if (s.role_focus.length) parts.push(`only ${s.role_focus.map(familyName).join(", ")}`);
  for (const p of PART_LABEL) {
    const w = s.weights[p.key];
    if (w === "off") parts.push(`${p.label.toLowerCase()} ignored`);
    else if (w === "more" || w === "less") parts.push(`${p.label.toLowerCase()} counts ${w}`);
  }
  if (s.paused) parts.push("paused");
  else if (s.alert_mode !== "none") parts.push(`${ALERT_LABEL[s.alert_mode].toLowerCase()}${s.min_score != null ? ` from ${s.min_score}` : ""}`);
  return parts.join(" · ");
}
