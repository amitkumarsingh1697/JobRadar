import { useQuery } from "@tanstack/react-query";
import { v2 } from "@/lib/api";
import { relativeTime } from "@/lib/format";
import { useCapabilities } from "@/lib/queries";
import type { Tone } from "@/lib/vocab";

export type Level = "fully" | "partly" | "already" | "manual" | "unsupported";

export interface SourceCheck {
  level: Level;
  kind: "board" | "feed" | "job" | "site";
  message: string;
  url: string;
  name: string;
  jobs: number;
  unreadable: number;
  needs_company: boolean;
  note: string;
  sample: { title: string; company: string; location: string | null }[];
}

export interface OwnFeed {
  id: string;
  name: string;
  url: string;
  company: string | null;
  paused: boolean;
  last_checked_at: string | null;
  last_job_count: number | null;
  last_error: string | null;
}

export const FEEDS_KEY = ["own-feeds"] as const;

export const useOwnFeeds = () =>
  useQuery({ enabled: useCapabilities().has("own_sources"), queryKey: FEEDS_KEY, queryFn: () => v2.get<{ feeds: OwnFeed[] }>("/sources/feeds").then((r) => r.feeds) });

export const LEVEL: Record<Level, { label: string; tone: Tone }> = {
  fully: { label: "Works fully", tone: "success" },
  partly: { label: "Works partly", tone: "warning" },
  already: { label: "Already covered", tone: "success" },
  manual: { label: "By hand only", tone: "neutral" },
  unsupported: { label: "Can't be read", tone: "danger" },
};

export const canAdd = (c: SourceCheck) => c.level === "fully" || c.level === "partly";

/** "12 jobs now, 2 could not be read". */
export function countLine(c: SourceCheck): string | null {
  if (!c.jobs) return null;
  const found = `${c.jobs} ${c.jobs === 1 ? "job" : "jobs"} now`;
  return c.unreadable ? `${found}, ${c.unreadable} could not be read` : found;
}

export function feedState(f: OwnFeed): { text: string; tone: Tone } {
  if (f.paused) return { text: "Paused", tone: "neutral" };
  if (f.last_error) return { text: f.last_error, tone: "danger" };
  if (!f.last_checked_at) return { text: "Waiting for the next job search", tone: "neutral" };
  return { text: `${f.last_job_count ?? 0} jobs, read ${relativeTime(f.last_checked_at)}`, tone: "success" };
}
