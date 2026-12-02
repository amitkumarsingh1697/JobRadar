import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, CircleSlash } from "lucide-react";
import { useParams } from "react-router";
import { toast } from "sonner";
import { StatusDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage } from "@/lib/api";
import { cn } from "@/lib/cn";
import { dateTime, duration } from "@/lib/format";
import { keys } from "@/lib/queries";
import type { Run } from "@/lib/types";
import { RUN_STATUS_TONE, sourceLabel, TRIGGER_LABEL } from "@/lib/vocab";

const STAGE_LABEL: Record<string, string> = {
  create_run: "Start",
  fetch: "Fetch",
  raw_store: "Store",
  normalize: "Read",
  dedupe: "Deduplicate",
  persist: "Save",
  verify: "Verify links",
  eligibility: "Eligibility",
  score: "Score",
  export: "Export",
  enrich: "Enrich",
  notify: "Notify",
  materials: "Materials",
  complete: "Done",
};

export function RunDetailPage() {
  const { runId = "" } = useParams();
  const qc = useQueryClient();
  const run = useQuery({
    queryKey: keys.run(runId),
    queryFn: () => api.get<{ run: Run }>(`/runs/${runId}`).then((r) => r.run),
    refetchInterval: (q) => (q.state.data && ["running", "queued"].includes(q.state.data.status) ? 2000 : false),
  });
  const cancel = useMutation({
    mutationFn: () => api.post(`/runs/${runId}/cancel`),
    onSuccess: () => {
      toast("Cancelling…");
      void qc.invalidateQueries({ queryKey: keys.run(runId) });
    },
    onError: (e) => toast.error("Could not cancel", { description: errorMessage(e) }),
  });

  if (run.isPending) return <div className="mx-auto max-w-[1200px] space-y-4 p-6"><Skeleton className="h-24" /><Skeleton className="h-64" /></div>;
  if (run.isError) return <EmptyState icon={AlertCircle} title="Couldn't load this run">{errorMessage(run.error)}</EmptyState>;
  const r = run.data;
  const active = r.status === "running" || r.status === "queued";
  const totals: [string, number | undefined][] = [
    ["Sources tried", r.totals.sources_attempted],
    ["Jobs read", r.totals.normalized],
    ["Filtered out", r.totals.rejected],
    ["Kept", r.totals.retained],
    ["Sources failed", r.totals.sources_failed],
  ];

  return (
    <div className="mx-auto max-w-[1200px] space-y-6 p-4 md:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2.5 text-xl font-semibold">
            {r.kind === "pipeline" ? "Job search" : "Company discovery"}
            <span className="inline-flex items-center gap-1.5 text-sm font-medium text-muted capitalize">
              <StatusDot tone={RUN_STATUS_TONE[r.status] ?? "neutral"} pulse={active} />
              {r.status}
            </span>
          </h1>
          <p className="mt-0.5 text-sm text-muted">
            {dateTime(r.started_at ?? r.created_at)} · {TRIGGER_LABEL[r.trigger] ?? r.trigger} · {active ? "running" : `took ${duration(r.started_at, r.finished_at)}`}
          </p>
        </div>
        {active && (
          <Button variant="secondary" icon={<CircleSlash />} loading={cancel.isPending} onClick={() => cancel.mutate()}>
            Cancel run
          </Button>
        )}
      </div>

      {r.error_summary && (
        <p className="flex items-start gap-2 rounded-md border border-danger/40 bg-danger/10 px-3 py-2 text-sm">
          <AlertCircle className="mt-0.5 size-4 shrink-0 text-danger" aria-hidden />
          {r.error_summary}
        </p>
      )}

      {r.kind === "pipeline" && (
        <dl className="grid grid-cols-2 divide-border rounded-md border border-border bg-surface-1 sm:grid-cols-5 sm:divide-x">
          {totals.map(([k, v]) => (
            <div key={k} className="px-4 py-3">
              <dt className="text-xs text-faint">{k}</dt>
              <dd className="tabular mt-1 text-2xl font-semibold text-fg">{v ?? "—"}</dd>
            </div>
          ))}
        </dl>
      )}

      {r.stages.length > 0 && (
        <section>
          <p className="mb-2 eyebrow">Stages</p>
          <ol className="flex flex-wrap gap-2">
            {r.stages.map(([stage, status]) => (
              <li key={stage} className="inline-flex h-7 items-center gap-1.5 rounded-sm border border-border bg-surface-1 px-2.5 text-sm">
                <StatusDot tone={RUN_STATUS_TONE[status] ?? (status === "skipped" ? "neutral" : "info")} />
                {STAGE_LABEL[stage] ?? stage}
                <span className="text-xs text-faint">{status}</span>
              </li>
            ))}
          </ol>
        </section>
      )}

      {r.sources.length > 0 && (
        <section>
          <p className="mb-2 eyebrow">Sources</p>
          <div className="overflow-x-auto rounded-md border border-border bg-surface-1">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left">
                  {["Source", "Status", "Fetched", "Rejected", "Duplicates", "Kept", "Requests", "Time", "Problem"].map((h) => (
                    <th key={h} className="h-9 px-4 eyebrow font-medium whitespace-nowrap">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {r.sources.map((s) => (
                  <tr key={s.source_key} className="h-10">
                    <td className="px-4 font-medium text-fg">{sourceLabel(s.source_key)}</td>
                    <td className="px-4">
                      <span className="inline-flex items-center gap-1.5 capitalize">
                        <StatusDot tone={RUN_STATUS_TONE[s.status] ?? "neutral"} />
                        {s.status}
                      </span>
                    </td>
                    <td className="tabular px-4 text-muted">{s.fetched}</td>
                    <td className="tabular px-4 text-muted">{s.rejected}</td>
                    <td className="tabular px-4 text-muted">{s.deduplicated}</td>
                    <td className="tabular px-4 text-fg">{s.retained}</td>
                    <td className="tabular px-4 text-muted">{s.requests}</td>
                    <td className="tabular px-4 text-muted">{(s.duration_ms / 1000).toFixed(1)}s</td>
                    <td className={cn("max-w-80 truncate px-4", s.error_kind ? "text-danger" : "text-faint")} title={s.error_detail ?? s.skip_reason ?? undefined}>
                      {s.error_kind ? `${s.error_kind}${s.error_detail ? `: ${s.error_detail}` : ""}` : s.skip_reason ?? "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
