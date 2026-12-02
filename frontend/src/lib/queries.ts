import { keepPreviousData, QueryClient, useQuery } from "@tanstack/react-query";
import { api, ApiError, type Query } from "./api";
import type { Application, DashboardSummary, Email, GmailStatus, Job, JobCounts, JobDetail, Material, Run, Schedule, Session, Source, Task } from "./types";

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
  jobs: (q: Query) => ["jobs", q] as const,
  jobsAll: ["jobs"] as const,
  job: (id: string) => ["job", id] as const,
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
  emails: (review: string) => ["emails", review] as const,
  task: (id: string) => ["task", id] as const,
  assist: (jobId: string) => ["assist", jobId] as const,
};

export const useSession = () =>
  useQuery({
    queryKey: keys.session,
    queryFn: () => api.get<{ session: Session }>("/auth/me").then((r) => r.session),
    retry: false,
    staleTime: 60_000,
  });

export const useJobs = (q: Query) =>
  useQuery({
    queryKey: keys.jobs(q),
    queryFn: () => api.get<{ items: Job[] }>("/jobs", q).then((r) => r.items),
    placeholderData: keepPreviousData,
  });

export const useJob = (id: string | undefined) =>
  useQuery({
    queryKey: keys.job(id ?? ""),
    queryFn: () => api.get<JobDetail>(`/jobs/${encodeURIComponent(id ?? "")}`),
    enabled: !!id,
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

export const usePendingEmails = () =>
  useQuery({
    queryKey: keys.emails("pending"),
    queryFn: () => api.get<{ emails: Email[] }>("/emails", { review: "pending", limit: 100 }).then((r) => r.emails),
  });

export const useGmail = () =>
  useQuery({ queryKey: keys.gmail, queryFn: () => api.get<{ gmail: GmailStatus }>("/integrations/gmail").then((r) => r.gmail) });
