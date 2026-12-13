import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { keys } from "@/lib/queries";
import type { Tone } from "@/lib/vocab";

export interface CompanyItem {
  id: string;
  name: string;
  status: string;
  domain: string | null;
  website_verified: string | null;
  company_type: string | null;
  is_staffing: boolean;
  ats_status: string;
  active_vacancies: number | null;
  matching_vacancies: number | null;
  india_evidence: string;
  relevance: number | null;
  coverage: number | null;
  confidence: string | null;
  discovered_via: string | null;
  first_discovered_at: string | null;
  highlighted: boolean;
  tier: number | null;
  tier_evidence: TierEvidence;
  registry_qid: string | null;
}

export interface TierEvidence {
  rule?: string;
  employees?: number;
  listed_on?: string[];
  source?: string;
  qid?: string;
}

export interface CompanyPage {
  items: CompanyItem[];
  total: number;
  offset: number;
  limit: number;
}

export interface DirectoryItem {
  qid: string;
  name: string;
  website: string | null;
  domain: string | null;
  country: string | null;
  industry: string | null;
  employees: number | null;
  listed: boolean;
  tier: number;
  tier_evidence: TierEvidence;
  company_id: string | null;
  company_status: string | null;
}

export interface RegistryStats {
  entries: number;
  by_tier: Record<string, number>;
  linked_companies: number;
  companies: number;
  companies_with_website: number;
  last_fetched_at: string | null;
}

export interface DirectoryPage {
  items: DirectoryItem[];
  total: number;
  offset: number;
  limit: number;
  stats: RegistryStats;
}

export interface BulkItemResult {
  id: string;
  ok: boolean;
  applied: boolean;
  name: string | null;
  status: string | null;
  error: string | null;
}

export interface BulkResult {
  status: string;
  results: BulkItemResult[];
  applied: number;
  unchanged: number;
  failed: number;
}

export interface Board {
  ats: string;
  board_token: string;
  verification_status: string;
  verified_at: string | null;
  last_job_count: number | null;
  last_error: string | null;
}

export interface Fact {
  field: string;
  value: Record<string, unknown>;
  source_key: string;
  source_url: string | null;
  quote: string | null;
  confidence: string;
  observed_at: string;
}

export interface CompanyDetail {
  company: CompanyItem;
  hq_country: string | null;
  domains: [string, string, string, string | null][];
  aliases: string[];
  boards: Board[];
  facts: Fact[];
  snapshots: [string, number, number, number, number, number, number, string][];
  trend: { latest: number; change_4w: number; change_12w: number } | null;
  score_parts: ({ name: string } & Record<string, unknown>)[];
  decisions: [string, string | null, string, string, string | null][];
  parent: [string, string] | null;
  subsidiaries: [string, string][];
}

export const WATCH = ["priority", "approved", "watch"] as const;
export const REVIEW = ["suggested"] as const;
export const CLOSED = ["rejected", "blocked"] as const;

export const COMPANY_STATUS_LABEL: Record<string, string> = {
  priority: "Priority",
  approved: "Approved",
  watch: "Watching",
  suggested: "Suggested",
  discovered_low: "Low relevance",
  dormant: "Dormant",
  rejected: "Rejected",
  blocked: "Blocked",
};

export const STATUS_TONE: Record<string, Tone> = { priority: "accent", approved: "success", watch: "info", suggested: "warning", rejected: "neutral", blocked: "danger" };
export const INDIA: Record<string, string> = { confirmed: "Hires in India", likely: "Likely hires in India", none: "No India evidence", unknown: "India hiring unknown" };

export const REJECT_REASONS = [
  { value: "not_relevant", label: "Not relevant to me" },
  { value: "no_india", label: "Doesn't hire in India" },
  { value: "services", label: "Services / staffing firm" },
  { value: "other", label: "Other" },
] as const;

export const TIER_LABEL: Record<number, string> = { 1: "Tier 1", 2: "Tier 2", 3: "Tier 3" };
export const TIER_HINT: Record<number, string> = { 1: "Large", 2: "Mid-size", 3: "Smaller or size unknown" };
export const PAGE_SIZE = 50;

/** Why a company has its tier, in words, from the registry's own facts. */
export function tierWhy(e: TierEvidence | undefined): string {
  if (!e?.rule) return "";
  const parts = [e.rule];
  if (e.employees) parts.push(`${e.employees.toLocaleString("en-IN")} employees`);
  if (e.listed_on?.length) parts.push(`listed on ${e.listed_on.join(", ")}`);
  return `${parts.join(" · ")} (source: ${e.source === "wikidata" ? "Wikidata" : (e.source ?? "registry")})`;
}

export function useCompanyPage(statuses: readonly string[], opts: { q: string; tier: number | null; offset: number }) {
  return useQuery({
    queryKey: [...keys.companies(statuses.join(",")), opts] as const,
    queryFn: () =>
      api.get<CompanyPage>("/companies", {
        status: statuses.join(","),
        limit: PAGE_SIZE,
        offset: opts.offset,
        ...(opts.q ? { q: opts.q } : {}),
        ...(opts.tier ? { tier: opts.tier } : {}),
      }),
    placeholderData: (prev) => prev,
  });
}

export function useDirectory(opts: { q: string; tier: number | null; tracked: boolean | null; offset: number }) {
  return useQuery({
    queryKey: ["companies", "directory", opts] as const,
    queryFn: () =>
      api.get<DirectoryPage>("/companies/directory", {
        limit: PAGE_SIZE,
        offset: opts.offset,
        ...(opts.q ? { q: opts.q } : {}),
        ...(opts.tier ? { tier: opts.tier } : {}),
        ...(opts.tracked === null ? {} : { tracked: String(opts.tracked) }),
      }),
    placeholderData: (prev) => prev,
  });
}

function invalidateCompanies(qc: ReturnType<typeof useQueryClient>) {
  void qc.invalidateQueries({ queryKey: ["companies"] });
  void qc.invalidateQueries({ queryKey: ["company"] });
  void qc.invalidateQueries({ queryKey: keys.summary });
}

/** One decision for many companies. The same key makes a retry safe: nothing is applied twice. */
export function useBulkDecide() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ ids, status, reason, key }: { ids: string[]; status: string; reason?: string; key: string }) =>
      api.post<{ result: BulkResult }>("/companies/decisions", { ids, status, reason }, { idempotency_key: key }).then((r) => r.result),
    onSettled: () => invalidateCompanies(qc),
  });
}

export function useTrack() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ qid, status }: { qid: string; status: string; name: string }) =>
      api.post<{ item: DirectoryItem }>(`/companies/directory/${qid}/track`, { status }).then((r) => r.item),
    onSuccess: (item) => toast.success(`${item.name}: ${COMPANY_STATUS_LABEL[item.company_status ?? ""] ?? item.company_status}`),
    onError: (e) => toast.error("Could not add the company", { description: errorMessage(e) }),
    onSettled: () => invalidateCompanies(qc),
  });
}

/** Summary line for a finished bulk decision. */
export function bulkSummary(r: BulkResult): string {
  const label = (COMPANY_STATUS_LABEL[r.status] ?? r.status).toLowerCase();
  const parts = [`${r.applied} ${label}`];
  if (r.unchanged) parts.push(`${r.unchanged} already ${label}`);
  if (r.failed) parts.push(`${r.failed} failed`);
  return parts.join(", ");
}

export function useCompany(id: string) {
  return useQuery({
    queryKey: keys.company(id),
    queryFn: () => api.get<{ company: CompanyDetail }>(`/companies/${id}`).then((r) => r.company),
  });
}

export function useDecide() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, status, reason }: { id: string; status: string; reason?: string; name: string }) =>
      api.post(`/companies/${id}/decision`, { status, reason }),
    onSuccess: (_d, v) => {
      toast.success(`${v.name}: ${COMPANY_STATUS_LABEL[v.status] ?? v.status}`);
      void qc.invalidateQueries({ queryKey: ["companies"] });
      void qc.invalidateQueries({ queryKey: ["company"] });
      void qc.invalidateQueries({ queryKey: keys.summary });
    },
    onError: (e) => toast.error("Could not update the company", { description: errorMessage(e) }),
  });
}
