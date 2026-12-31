import { keepPreviousData, QueryClient, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { api, ApiError, type Query, v2 } from "./api";
import { DEFAULT_BRAND, offered } from "./capabilities";
import type { AiChoice, Account, AiNotice, ConsentState, Application, DataExport, DeliverySetting, RoundUpSetting, DeviceSession, InboxItem, PublicAuth, Brand, DashboardSummary, Email, GmailStatus, Job, JobCounts, JobDetail, JobDetailV2, JobPostings, Material, Me, Run, SavedSearch, Schedule, Source, Task } from "./types";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 20_000,
      refetchOnWindowFocus: true,
      retry: (count, err) => !(err instanceof ApiError && err.status >= 400 && err.status < 500) && count < 2,
    },
  },
});

export const keys = {
  session: ["session"] as const,
  publicAuth: ["csrf"] as const,
  account: ["account"] as const,
  deviceSessions: ["deviceSessions"] as const,
  exports: ["exports"] as const,
  inbox: ["inbox"] as const,
  delivery: ["delivery"] as const,
  roundUp: ["roundUp"] as const,
  answers: ["answers"] as const,
  applicationReviews: ["applicationReview"] as const,
  applicationReview: (jobId: string) => ["applicationReview", jobId] as const,
  consents: ["consents"] as const,
  brand: ["brand"] as const,
  jobs: (q: Query) => ["jobs", q] as const,
  jobList: (q: Query) => ["jobs", "list", q] as const,
  jobsAll: ["jobs"] as const,
  job: (id: string) => ["job", id] as const,
  jobV2: (id: string) => ["jobV2", id] as const,
  jobEligibility: (id: string) => ["jobEligibility", id] as const,
  postings: (id: string) => ["postings", id] as const,
  counts: (since?: string) => ["jobCounts", since ?? ""] as const,
  summary: ["summary"] as const,
  applications: ["applications"] as const,
  runs: ["runs"] as const,
  run: (id: string) => ["run", id] as const,
  sources: ["sources"] as const,
  materials: ["materials"] as const,
  profile: ["profile"] as const,
  schedules: ["schedules"] as const,
  companies: (status: string) => ["companies", status] as const,
  company: (id: string) => ["company", id] as const,
  prefs: ["prefs"] as const,
  telegram: ["telegram"] as const,
  gmail: ["gmail"] as const,
  ai: ["ai"] as const,
  aiModels: (provider: string) => ["aiModels", provider] as const,
  emails: (review: string) => ["emails", review] as const,
  task: (id: string) => ["task", id] as const,
  assist: (jobId: string) => ["assist", jobId] as const,
};

const meQuery = {
  queryKey: keys.session,
  queryFn: () => api.get<Me>("/auth/me"),
  retry: false,
  staleTime: 60_000,
} as const;

export const useSession = () => useQuery({ ...meQuery, select: (me: Me) => me.session });

/** Is a capability offered in this edition? False until the session has loaded. */
export const useCapabilities = () => {
  const me = useQuery(meQuery);
  return offered(me.data?.capabilities);
};

/** Which engine scores jobs: the per-user matching ("new") or the old evaluator. */
export const useMatchSource = () => useQuery({ ...meQuery, select: (me: Me) => me.match_source ?? "v1" }).data;

/** The brand: public, so the sign-in page has it too. Falls back to the default name. */
export const useBrand = (): Brand => {
  const q = useQuery({
    queryKey: keys.brand,
    queryFn: () => api.get<{ brand: Brand }>("/brand").then((r) => r.brand),
    staleTime: Infinity,
    retry: false,
  });
  return q.data ?? DEFAULT_BRAND;
};

export const useJobs = (q: Query) =>
  useQuery({
    queryKey: keys.jobs(q),
    queryFn: () => api.get<{ items: Job[] }>("/jobs", q).then((r) => r.items),
    placeholderData: keepPreviousData,
  });

export interface JobPage {
  items: Job[];
  total: number;
  next_cursor: string | null;
}

/** The Jobs screen's list: filtered on the server, a page at a time. */
export const useJobList = (q: Query) =>
  useInfiniteQuery({
    queryKey: keys.jobList(q),
    queryFn: ({ pageParam }) => v2.get<JobPage>("/jobs/list", { ...q, limit: 100, cursor: pageParam || undefined }),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    placeholderData: keepPreviousData,
  });

export interface FilterOption {
  value: string;
  label: string;
  count: number;
}

/** What the filter menus offer, from the jobs you have. */
export const useJobOptions = () =>
  useQuery({
    queryKey: ["jobOptions"],
    queryFn: () => v2.get<{ options: Record<"country" | "city" | "skill" | "industry" | "employment_type", FilterOption[]> }>("/jobs/options").then((r) => r.options),
    staleTime: 5 * 60_000,
  });

export const useSavedSearches = () =>
  useQuery({ queryKey: ["savedSearches"], queryFn: () => v2.get<{ saved_searches: SavedSearch[] }>("/saved-searches").then((r) => r.saved_searches) });

export const useJob = (id: string | undefined) =>
  useQuery({
    queryKey: keys.job(id ?? ""),
    queryFn: () => api.get<JobDetail>(`/jobs/${encodeURIComponent(id ?? "")}`),
    enabled: !!id,
  });

export const useJobV2 = (id: string | undefined) =>
  useQuery({
    queryKey: keys.jobV2(id ?? ""),
    queryFn: () => v2.get<JobDetailV2>(`/jobs/${encodeURIComponent(id ?? "")}`),
    enabled: !!id,
  });

export const useJobPostings = (id: string | undefined, enabled = true) =>
  useQuery({
    queryKey: keys.postings(id ?? ""),
    queryFn: () => v2.get<JobPostings>(`/jobs/${encodeURIComponent(id ?? "")}/postings`),
    enabled: !!id && enabled,
  });

export const useJobCounts = (since?: string) =>
  useQuery({
    queryKey: keys.counts(since),
    queryFn: () => api.get<{ counts: JobCounts }>("/jobs/counts", { since }).then((r) => r.counts),
    placeholderData: keepPreviousData,
  });

export const useSummary = () =>
  useQuery({ queryKey: keys.summary, queryFn: () => api.get<DashboardSummary>("/dashboard/summary") });

export const useApplications = () =>
  useQuery({
    queryKey: keys.applications,
    queryFn: () => api.get<{ items: Application[] }>("/applications").then((r) => r.items),
  });

/** Runs, polled while one is active so the header and lists stay live. */
export const useRuns = (limit = 20) =>
  useQuery({
    queryKey: [...keys.runs, limit],
    queryFn: () => api.get<{ items: Run[] }>("/runs", { limit }).then((r) => r.items),
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "running" || r.status === "queued") ? 3000 : 60_000),
  });

export const useSources = () =>
  useQuery({
    queryKey: keys.sources,
    queryFn: () => api.get<{ items: Source[] }>("/sources").then((r) => r.items),
    staleTime: 5 * 60_000,
  });

export const useMaterials = () =>
  useQuery({
    enabled: useCapabilities().has("materials"),
    queryKey: keys.materials,
    queryFn: () => api.get<{ items: Material[] }>("/materials").then((r) => r.items),
  });

export interface ProfileRevision {
  id: string;
  revision: number;
  status: string;
  created_at: string | null;
  approved_at: string | null;
  counts: Record<string, number>;
  sections: string[];
  name: string;
}

export const useProfile = () =>
  useQuery({
    enabled: useCapabilities().has("materials"),
    queryKey: keys.profile,
    queryFn: () => api.get<{ revisions: ProfileRevision[] }>("/profile").then((r) => r.revisions),
    staleTime: 5 * 60_000,
  });

/** Poll a background task until it finishes. */
export const useTask = (id: string | null) =>
  useQuery({
    queryKey: keys.task(id ?? ""),
    queryFn: () => api.get<{ task: Task }>(`/tasks/${id}`).then((r) => r.task),
    enabled: !!id,
    refetchInterval: (q) => (q.state.data && (q.state.data.status === "succeeded" || q.state.data.status === "failed") ? false : 1500),
  });

export const useSchedules = () =>
  useQuery({
    queryKey: keys.schedules,
    queryFn: () =>
      api.get<{ items: Schedule[]; presets: Record<string, string>; scheduler_active: boolean }>("/schedules"),
  });

/** JR-P1-02: one inbox view (action, review or processed). */
export const useEmails = (view: "action" | "review" | "processed") =>
  useQuery({
    enabled: useCapabilities().has("gmail_sync"),
    queryKey: keys.emails(view),
    queryFn: () => api.get<{ emails: Email[] }>("/emails", { view, limit: 100 }).then((r) => r.emails),
  });

export const useGmail = () =>
  useQuery({ enabled: useCapabilities().has("gmail_sync"), queryKey: keys.gmail, queryFn: () => api.get<{ accounts: GmailStatus[] }>("/integrations/gmail").then((r) => r.accounts) });

export const useAi = () =>
  useQuery({ enabled: useCapabilities().has("ai_provider"), queryKey: keys.ai, queryFn: () => v2.get<{ ai: AiChoice }>("/ai").then((r) => r.ai) });

/** The provider's own model list for the saved key. Asked only when wanted. */
export const useAiModels = (provider: string, enabled: boolean) =>
  useQuery({
    enabled,
    queryKey: keys.aiModels(provider),
    queryFn: () => v2.get<{ models: string[] }>(`/ai/providers/${provider}/models`).then((r) => r.models),
    retry: false,
    staleTime: Infinity,
  });

/** The public sign-in facts (edition, legal versions). Also sets the CSRF cookie. */
export const usePublicAuth = () =>
  useQuery({ queryKey: keys.publicAuth, queryFn: () => api.get<PublicAuth>("/auth/csrf"), staleTime: Infinity });

export const useAccount = () => useQuery({ queryKey: keys.account, queryFn: () => api.get<{ user: Account }>("/me").then((r) => r.user) });

export const useConsents = () =>
  useQuery({ queryKey: keys.consents, queryFn: () => api.get<{ consents: ConsentState[]; ai: AiNotice }>("/me/consents") });

export const useInbox = () =>
  useQuery({
    enabled: useCapabilities().has("notifications"),
    queryKey: keys.inbox,
    queryFn: () => api.get<{ items: InboxItem[]; unread: number }>("/notifications", { limit: 20 }),
    refetchInterval: 60_000,
  });

export const useDeliverySettings = () =>
  useQuery({ queryKey: keys.delivery, queryFn: () => api.get<{ items: DeliverySetting[]; channels: string[] }>("/preferences/notifications") });

export const useRoundUp = () =>
  useQuery({ queryKey: keys.roundUp, queryFn: () => v2.get<{ round_up: RoundUpSetting }>("/round-up").then((r) => r.round_up) });

export const useExports = () =>
  useQuery({ queryKey: keys.exports, queryFn: () => api.get<{ items: DataExport[] }>("/me/exports").then((r) => r.items) });

export const useDeviceSessions = () =>
  useQuery({ queryKey: keys.deviceSessions, queryFn: () => api.get<{ sessions: DeviceSession[] }>("/me/sessions").then((r) => r.sessions) });
