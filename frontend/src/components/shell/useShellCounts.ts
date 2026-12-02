import { useMemo } from "react";
import { lastDiscoverVisit } from "@/lib/local";
import { useNow } from "@/lib/useNow";
import { useApplications, useJobCounts, useRuns, useSummary } from "@/lib/queries";
import type { Tone } from "@/lib/vocab";
import { ACTIVE_STATUSES } from "@/lib/vocab";

export interface ShellCounts {
  newJobs: number;
  followUps: number;
  suggestions: number;
  automation: { tone: Tone; label: string; pulse: boolean } | null;
}

/** Small numbers in the sidebar: only things you can act on. */
export function useShellCounts(): ShellCounts {
  const counts = useJobCounts(lastDiscoverVisit());
  const apps = useApplications();
  const summary = useSummary();
  const runs = useRuns(5);
  const now = useNow();

  return useMemo(() => {
    const followUps = (apps.data ?? []).filter(
      (a) => ACTIVE_STATUSES.includes(a.status) && (a.status === "follow_up_due" || (a.follow_up_at && Date.parse(a.follow_up_at) <= now)),
    ).length;
    const latest = runs.data?.find((r) => r.kind === "pipeline") ?? runs.data?.[0];
    let automation: ShellCounts["automation"] = null;
    if (latest) {
      if (latest.status === "running" || latest.status === "queued") automation = { tone: "info", label: "Search running", pulse: true };
      else if (latest.status === "failed") automation = { tone: "danger", label: "Last search failed", pulse: false };
      else if (latest.status === "partial") automation = { tone: "warning", label: "Last search partly failed", pulse: false };
      else automation = { tone: "success", label: "Last search succeeded", pulse: false };
    }
    return {
      newJobs: counts.data?.new ?? 0,
      followUps,
      suggestions: summary.data?.companies_by_status?.suggested ?? 0,
      automation,
    };
  }, [counts.data, apps.data, summary.data, runs.data, now]);
}
