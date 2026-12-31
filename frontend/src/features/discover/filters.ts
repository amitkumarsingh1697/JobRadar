// Discover state lives in the URL (?view=new&mode=remote&min=80…). These pure functions
// turn it into the API query (JobFilter names, GET /api/v2/jobs/list), so Back works,
// Telegram can deep-link, and a saved view is the same filters stored by name.
import type { Query } from "@/lib/api";
import type { RemoteType } from "@/lib/types";

export type QuickView = "top" | "new" | "worth" | "review" | "saved" | "all";
export type Sort = "priority" | "recent";
export type PayCurrency = "INR" | "USD";

export interface DiscoverState {
  view: QuickView;
  sort: Sort;
  q: string;
  /** The saved search that is open: its role focus and weights score the list. */
  search: string | null;
  /** Designations. Similar titles count too, unless `exact`. */
  titles: string[];
  exact: boolean;
  /** Years of experience the job should fit; `expStated` hides jobs that don't say. */
  expMin: number | null;
  expMax: number | null;
  expStated: boolean;
  modes: RemoteType[];
  locations: string[];
  posted: number | null;
  min: number | null;
  /** Yearly pay from, in lakh rupees or thousand dollars. */
  pay: number | null;
  payCurrency: PayCurrency;
  sources: string[];
  countries: string[];
  cities: string[];
  skills: string[];
  industries: string[];
  types: string[];
  levels: string[];
  tiers: string[];
  statuses: string[];
  eligibility: string[];
}

export const QUICK_VIEWS: { value: QuickView; label: string; hint: string }[] = [
  { value: "top", label: "Top matches", hint: "Eligible jobs you haven't acted on, best first" },
  { value: "new", label: "New", hint: "First seen since your last visit" },
  { value: "worth", label: "Worth a look", hint: "Strong matches that pay a little under your minimum" },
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

export const LEVEL_OPTIONS = [
  { value: "junior", label: "Junior" },
  { value: "mid", label: "No level in the title" },
  { value: "senior", label: "Senior" },
  { value: "lead", label: "Lead" },
  { value: "staff", label: "Staff, principal or architect" },
  { value: "manager", label: "Manager or director" },
  { value: "unknown", label: "Unclear" },
];

export const TIER_OPTIONS = [
  { value: "1", label: "Tier 1 (large)" },
  { value: "2", label: "Tier 2 (mid-size)" },
  { value: "3", label: "Tier 3 (smaller)" },
  { value: "unknown", label: "Size unknown" },
];

export const ELIGIBILITY_OPTIONS = [
  { value: "eligible", label: "You can apply" },
  { value: "uncertain", label: "Needs review" },
  { value: "rejected", label: "Not eligible" },
];

export const APPLICATION_OPTIONS = [
  { value: "untracked", label: "Not tracked yet" },
  { value: "shortlisted", label: "Saved" },
  { value: "applied", label: "Applied" },
  { value: "assessment", label: "Assessment" },
  { value: "interview", label: "Interview" },
  { value: "offer", label: "Offer" },
  { value: "rejected", label: "Rejected" },
  { value: "skipped", label: "Dismissed" },
  { value: "withdrawn", label: "Withdrawn" },
];

const PAY_UNIT: Record<PayCurrency, number> = { INR: 100_000, USD: 1_000 };

const VIEWS = new Set<QuickView>(["top", "new", "worth", "review", "saved", "all"]);
const FIT = ["remote_india", "noida", "ncr", "india", "abroad", "unknown"];
const values = (options: { value: string }[]) => options.map((o) => o.value);
const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;
const KEY = /^[a-z0-9_]{1,80}$/;
const text = (v: string) => v.trim().length > 0 && v.length <= 100 && !v.includes(",");

type ListKey = "titles" | "modes" | "locations" | "sources" | "countries" | "cities" | "skills" | "industries" | "types" | "levels" | "tiers" | "statuses" | "eligibility";

/** Every list filter: its URL name, its API name, what is accepted and how many. */
const LISTS: { key: ListKey; url: string; api: string; ok: (v: string) => boolean; max: number }[] = [
  { key: "titles", url: "title", api: "title", ok: text, max: 5 },
  { key: "modes", url: "mode", api: "arrangement", ok: (v) => ["remote", "hybrid", "onsite", "unknown"].includes(v), max: 4 },
  { key: "locations", url: "loc", api: "location_fit", ok: (v) => FIT.includes(v), max: 6 },
  { key: "sources", url: "src", api: "source", ok: (v) => KEY.test(v), max: 50 },
  { key: "countries", url: "country", api: "country", ok: (v) => /^[A-Z]{2}$/.test(v), max: 30 },
  { key: "cities", url: "city", api: "city", ok: text, max: 20 },
  { key: "skills", url: "skill", api: "skill", ok: (v) => KEY.test(v), max: 10 },
  { key: "industries", url: "industry", api: "industry", ok: text, max: 20 },
  { key: "types", url: "type", api: "employment_type", ok: text, max: 6 },
  { key: "levels", url: "level", api: "seniority", ok: (v) => values(LEVEL_OPTIONS).includes(v), max: 7 },
  { key: "tiers", url: "tier", api: "company_tier", ok: (v) => values(TIER_OPTIONS).includes(v), max: 4 },
  { key: "statuses", url: "status", api: "application_status", ok: (v) => values(APPLICATION_OPTIONS).includes(v), max: 9 },
  { key: "eligibility", url: "elig", api: "eligibility", ok: (v) => values(ELIGIBILITY_OPTIONS).includes(v), max: 3 },
];

function intIn(value: unknown, allowed: readonly number[]): number | null {
  const n = value === null || value === undefined ? NaN : Number(value);
  return allowed.includes(n) ? n : null;
}

function whole(value: unknown, low: number, high: number): number | null {
  if (value === null || value === undefined || value === "") return null;
  const n = Number(value);
  return Number.isInteger(n) && n >= low && n <= high ? n : null;
}

function lists(read: (l: (typeof LISTS)[number]) => string[]): Pick<DiscoverState, ListKey> {
  return Object.fromEntries(LISTS.map((l) => [l.key, [...new Set(read(l).filter(l.ok))].slice(0, l.max)])) as unknown as Pick<DiscoverState, ListKey>;
}

/** A range typed the wrong way round is still a range. */
function ordered(a: number | null, b: number | null): [number | null, number | null] {
  return a !== null && b !== null && a > b ? [b, a] : [a, b];
}

export function parseDiscover(params: URLSearchParams): DiscoverState {
  const view = params.get("view") as QuickView | null;
  const [expMin, expMax] = ordered(whole(params.get("exp"), 0, 50), whole(params.get("expmax"), 0, 50));
  return {
    view: view && VIEWS.has(view) ? view : "top",
    sort: params.get("sort") === "recent" ? "recent" : "priority",
    q: (params.get("q") ?? "").slice(0, 100),
    search: UUID.test(params.get("search") ?? "") ? params.get("search") : null,
    ...lists((l) => params.getAll(l.url)),
    exact: params.get("exact") === "1",
    expMin,
    expMax,
    expStated: params.get("expstated") === "1",
    posted: intIn(params.get("posted"), POSTED_OPTIONS.map((o) => o.value)),
    min: intIn(params.get("min"), MIN_OPTIONS.map((o) => o.value)),
    pay: whole(params.get("pay"), 1, 10_000),
    payCurrency: params.get("cur") === "USD" ? "USD" : "INR",
  };
}

export function serializeDiscover(state: DiscoverState): URLSearchParams {
  const p = new URLSearchParams();
  if (state.view !== "top") p.set("view", state.view);
  if (state.sort !== "priority") p.set("sort", state.sort);
  if (state.search) p.set("search", state.search);
  if (state.q) p.set("q", state.q);
  LISTS.forEach((l) => state[l.key].forEach((v) => p.append(l.url, v)));
  if (state.exact && state.titles.length) p.set("exact", "1");
  if (state.expMin !== null) p.set("exp", String(state.expMin));
  if (state.expMax !== null) p.set("expmax", String(state.expMax));
  if (state.expStated) p.set("expstated", "1");
  if (state.posted) p.set("posted", String(state.posted));
  if (state.min) p.set("min", String(state.min));
  if (state.pay) p.set("pay", String(state.pay));
  if (state.pay && state.payCurrency !== "INR") p.set("cur", state.payCurrency);
  return p;
}

const EMPTY: Omit<DiscoverState, "view" | "sort"> = {
  q: "",
  search: null,
  ...lists(() => []),
  exact: false,
  expMin: null,
  expMax: null,
  expStated: false,
  posted: null,
  min: null,
  pay: null,
  payCurrency: "INR",
};

/** Number of filters set beyond the quick view (for "Reset" and the badge). */
export function activeFilterCount(s: DiscoverState): number {
  return [
    s.q !== "",
    s.search !== null,
    ...LISTS.map((l) => s[l.key].length > 0),
    s.expMin !== null || s.expMax !== null || s.expStated,
    s.posted !== null,
    s.min !== null,
    s.pay !== null,
  ].filter(Boolean).length;
}

export function clearFilters(s: DiscoverState): DiscoverState {
  return { ...s, ...EMPTY };
}

export function experienceLabel(s: Pick<DiscoverState, "expMin" | "expMax" | "expStated">): string | null {
  const { expMin: a, expMax: b } = s;
  if (a === null && b === null) return s.expStated ? "Stated only" : null;
  const range = a !== null && b !== null ? (a === b ? `${a} years` : `${a}–${b} years`) : a !== null ? `${a}+ years` : `Up to ${b} years`;
  return s.expStated ? `${range}, stated` : range;
}

export function payLabel(s: Pick<DiscoverState, "pay" | "payCurrency">): string | null {
  if (s.pay === null) return null;
  return s.payCurrency === "INR" ? `₹${s.pay} lakh+` : `$${s.pay}k+`;
}

/** The filters alone, as JobFilter fields: what a saved view stores. */
export function toFilters(s: DiscoverState): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  if (s.q) out.q = s.q;
  LISTS.forEach((l) => {
    if (s[l.key].length) out[l.api] = s[l.key];
  });
  if (s.exact && s.titles.length) out.title_exact = true;
  if (s.expMin !== null) out.experience_min = s.expMin;
  if (s.expMax !== null) out.experience_max = s.expMax;
  if (s.expStated) out.experience_stated = true;
  if (s.posted) out.posted_within_days = s.posted;
  if (s.min) out.score_min = s.min;
  if (s.pay) {
    out.salary_min = s.pay * PAY_UNIT[s.payCurrency];
    out.salary_currency = s.payCurrency;
  }
  return out;
}

/** What each quick view adds. A filter you set yourself wins over the view's. */
function viewFilters(view: QuickView, since: string): Record<string, unknown> {
  switch (view) {
    case "top":
      return { eligibility: ["eligible"], application_status: ["untracked"] };
    case "new":
      return { eligibility: ["eligible", "uncertain"], first_seen_after: since };
    case "worth":
      return { worth_a_look: true, application_status: ["untracked"] };
    case "review":
      return { eligibility: ["uncertain"], application_status: ["untracked"] };
    case "saved":
      return { eligibility: ["eligible", "uncertain"], application_status: ["shortlisted"] };
    case "all":
      return { eligibility: ["eligible", "uncertain"], include_dismissed: true };
  }
}

/** The GET /api/v2/jobs/list query for a state. `since` is when "New" starts. */
export function toApiQuery(s: DiscoverState, since: string): Query {
  const own = toFilters(s);
  const query: Record<string, unknown> = { ...viewFilters(s.view, since), ...own, sort: s.sort === "recent" ? "recent" : "score" };
  if (s.search) query.search_id = s.search;
  if (s.statuses.includes("skipped")) query.include_dismissed = true;
  return query as Query;
}

/** What "Save this view" stores: the quick view's own rules written out, minus "since". */
export function toSavedFilters(s: DiscoverState): Record<string, unknown> {
  const view = viewFilters(s.view, "");
  delete view.first_seen_after;
  return { ...view, ...toFilters(s) };
}

/** Open a saved view: its filters on top of "All". Fields this screen can't show are named. */
export function fromSavedFilters(filters: Record<string, unknown>): { state: DiscoverState; hidden: string[] } {
  const many = (v: unknown): string[] => (Array.isArray(v) ? v.map(String) : v === undefined || v === null ? [] : [String(v)]);
  const [expMin, expMax] = ordered(whole(filters.experience_min, 0, 50), whole(filters.experience_max, 0, 50));
  const payCurrency: PayCurrency = filters.salary_currency === "USD" ? "USD" : "INR";
  const state: DiscoverState = {
    view: filters.worth_a_look === true ? "worth" : "all",
    sort: "priority",
    ...EMPTY,
    q: typeof filters.q === "string" ? filters.q.slice(0, 100) : "",
    ...lists((l) => many(filters[l.api])),
    exact: filters.title_exact === true,
    expMin,
    expMax,
    expStated: filters.experience_stated === true,
    posted: intIn(filters.posted_within_days, POSTED_OPTIONS.map((o) => o.value)),
    min: intIn(filters.score_min, MIN_OPTIONS.map((o) => o.value)),
    pay: whole(Number(filters.salary_min ?? NaN) / PAY_UNIT[payCurrency], 1, 10_000),
    payCurrency,
  };
  const shown = { ...toFilters(state), include_dismissed: true, salary_currency: true, worth_a_look: true };
  return { state, hidden: Object.keys(filters).filter((k) => !(k in shown)) };
}
