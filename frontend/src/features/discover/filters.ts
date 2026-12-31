// Discover state lives in the URL (?view=new&mode=remote&min=80…). These pure functions
// turn it into the API query, so Back works and Telegram can deep-link.
import type { Query } from "@/lib/api";
import type { RemoteType } from "@/lib/types";

export type QuickView = "top" | "new" | "review" | "saved" | "all";
export type Sort = "priority" | "recent";

export interface DiscoverState {
  view: QuickView;
  sort: Sort;
  q: string;
  modes: RemoteType[];
  locations: string[];
  posted: number | null;
  min: number | null;
  sources: string[];
}

export const QUICK_VIEWS: { value: QuickView; label: string; hint: string }[] = [
  { value: "top", label: "Top matches", hint: "Eligible jobs you haven't acted on, best first" },
  { value: "new", label: "New", hint: "First seen since your last visit" },
  { value: "review", label: "Needs review", hint: "Couldn't confirm you can work there from India" },
  { value: "saved", label: "Saved", hint: "Jobs you saved" },
  { value: "all", label: "All", hint: "Every eligible or uncertain job, including dismissed" },
];

export const POSTED_OPTIONS = [
  { value: 1, label: "Last 24 hours" },
  { value: 3, label: "Last 3 days" },
  { value: 7, label: "Last 7 days" },
  { value: 30, label: "Last 30 days" },
] as const;

export const MIN_OPTIONS = [
  { value: 80, label: "80+" },
  { value: 70, label: "70+" },
  { value: 60, label: "60+" },
  { value: 50, label: "50+" },
] as const;

const VIEWS = new Set<QuickView>(["top", "new", "review", "saved", "all"]);
const MODES = new Set<RemoteType>(["remote", "hybrid", "onsite", "unknown"]);
const LOCS = new Set(["remote_india", "noida", "ncr", "india", "abroad", "unknown"]);
const SOURCE_KEY = /^[a-z0-9_]{1,40}$/;

function intIn(value: string | null, allowed: readonly number[]): number | null {
  const n = value === null ? NaN : Number(value);
  return allowed.includes(n) ? n : null;
}

export function parseDiscover(params: URLSearchParams): DiscoverState {
  const view = params.get("view") as QuickView | null;
  return {
    view: view && VIEWS.has(view) ? view : "top",
    sort: params.get("sort") === "recent" ? "recent" : "priority",
    q: (params.get("q") ?? "").slice(0, 100),
    modes: params.getAll("mode").filter((m): m is RemoteType => MODES.has(m as RemoteType)),
    locations: params.getAll("loc").filter((l) => LOCS.has(l)),
    posted: intIn(params.get("posted"), POSTED_OPTIONS.map((o) => o.value)),
    min: intIn(params.get("min"), MIN_OPTIONS.map((o) => o.value)),
    sources: params.getAll("src").filter((s) => SOURCE_KEY.test(s)).slice(0, 50),
  };
}

export function serializeDiscover(state: DiscoverState): URLSearchParams {
  const p = new URLSearchParams();
  if (state.view !== "top") p.set("view", state.view);
  if (state.sort !== "priority") p.set("sort", state.sort);
  if (state.q) p.set("q", state.q);
  state.modes.forEach((m) => p.append("mode", m));
  state.locations.forEach((l) => p.append("loc", l));
  if (state.posted) p.set("posted", String(state.posted));
  if (state.min) p.set("min", String(state.min));
  state.sources.forEach((s) => p.append("src", s));
  return p;
}

/** Number of filters set beyond the quick view (for "Clear" and the mobile badge). */
export function activeFilterCount(s: DiscoverState): number {
  return [s.q !== "", s.modes.length > 0, s.locations.length > 0, s.posted !== null, s.min !== null, s.sources.length > 0].filter(Boolean)
    .length;
}

export function clearFilters(s: DiscoverState): DiscoverState {
  return { ...s, q: "", modes: [], locations: [], posted: null, min: null, sources: [] };
}

/** The GET /jobs query for a state. `since` is when "New" starts. */
export function toApiQuery(s: DiscoverState, since: string): Query {
  const base: Query = {
    sort: s.sort,
    limit: 200,
    q: s.q || undefined,
    remote_type: s.modes,
    location: s.locations,
    posted_within_days: s.posted ?? undefined,
    min_priority: s.min ?? undefined,
    source: s.sources,
  };
  switch (s.view) {
    case "top":
      return { ...base, eligibility: ["eligible"], status: ["untracked"] };
    case "new":
      return { ...base, eligibility: ["eligible", "uncertain"], first_seen_after: since, exclude_status: ["skipped"] };
    case "review":
      return { ...base, eligibility: ["uncertain"], status: ["untracked"] };
    case "saved":
      return { ...base, eligibility: ["eligible", "uncertain"], status: ["shortlisted"] };
    case "all":
      return { ...base, eligibility: ["eligible", "uncertain"] };
  }
}
