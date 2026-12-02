import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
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

export function useCompanyLists(statuses: readonly string[]) {
  return useQueries({
    queries: statuses.map((status) => ({
      queryKey: keys.companies(status),
      queryFn: () => api.get<{ items: CompanyItem[] }>("/companies", { status, limit: 500 }).then((r) => r.items),
    })),
    combine: (results) => ({
      data: results.flatMap((r) => r.data ?? []),
      isPending: results.some((r) => r.isPending),
      isError: results.some((r) => r.isError),
    }),
  });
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
