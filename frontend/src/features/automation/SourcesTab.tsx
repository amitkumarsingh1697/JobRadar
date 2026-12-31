// Operations → Sources: every employer source with its health and freshness
// (GET /admin/source-health, /admin/employer-sources). Refresh now, pause and resume
// are the operator's controls; permissions stay on the CLI (SOURCE_GOVERNANCE §2).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MoreHorizontal, Pause, Play, RefreshCw, Radar } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage } from "@/lib/api";
import { cn } from "@/lib/cn";
import { dateTime, relativeTime } from "@/lib/format";
import type { EmployerSource, Freshness, SourceHealth, SourceHealthSummary } from "@/lib/types";
import { useCapabilities } from "@/lib/queries";
import { sourceLabel, type Tone } from "@/lib/vocab";
import { OwnSources } from "./OwnSources";

export const HEALTH_TONE: Record<SourceHealth, Tone> = {
  unknown: "neutral",
  ok: "success",
  recovered: "success",
  degraded: "warning",
  failing: "danger",
};
export const HEALTH_LABEL: Record<SourceHealth, string> = {
  unknown: "Not checked yet",
  ok: "Healthy",
  recovered: "Recovered",
  degraded: "Degraded",
  failing: "Failing",
};
export const FRESH_TONE: Record<Freshness, Tone> = { fresh: "success", stale: "warning", never: "neutral" };
export const FRESH_LABEL: Record<Freshness, string> = { fresh: "Fresh", stale: "Stale", never: "Never fetched in full" };

const sourceKeys = {
  health: ["admin", "source-health"] as const,
  list: (health: string) => ["admin", "employer-sources", health] as const,
};

/** "every 6 h", "every 30 min", "every 2 days". */
export function every(minutes: number): string {
  if (minutes % 1440 === 0) return minutes === 1440 ? "daily" : `every ${minutes / 1440} days`;
  if (minutes % 60 === 0) return `every ${minutes / 60} h`;
  return `every ${minutes} min`;
}

function Summary({ data }: { data: SourceHealthSummary }) {
  if (data.providers.length === 0) return null;
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {data.providers.map((p) => {
        const failing = p.health.failing ?? 0;
        const degraded = p.health.degraded ?? 0;
        return (
          <div key={p.provider} className="rounded-md border border-border bg-surface-1 p-3">
            <p className="text-sm font-medium text-fg">{sourceLabel(p.provider)}</p>
            <p className="tabular mt-1 text-2xl font-semibold">{p.sources}</p>
            <p className="text-xs text-muted">
              {p.fresh} fresh · {p.stale} stale{p.never ? ` · ${p.never} not yet` : ""}
            </p>
            {(failing > 0 || degraded > 0) && (
              <p className="mt-1 text-xs">
                {failing > 0 && <span className="text-danger">{failing} failing</span>}
                {failing > 0 && degraded > 0 && <span className="text-faint"> · </span>}
                {degraded > 0 && <span className="text-warning">{degraded} degraded</span>}
              </p>
            )}
            <p className="mt-1 text-xs text-faint" title={dateTime(p.last_complete_success_at)}>
              Last full fetch {p.last_complete_success_at ? relativeTime(p.last_complete_success_at) : "never"}
            </p>
          </div>
        );
      })}
    </div>
  );
}

const FILTERS: { key: string; label: string }[] = [
  { key: "", label: "All" },
  { key: "failing", label: "Failing" },
  { key: "degraded", label: "Degraded" },
  { key: "ok", label: "Healthy" },
];

export function SourcesTab() {
  const qc = useQueryClient();
  const caps = useCapabilities();
  const [health, setHealth] = useState("");
  const summary = useQuery({
    queryKey: sourceKeys.health,
    queryFn: () => api.get<SourceHealthSummary>("/admin/source-health"),
    refetchInterval: 60_000,
  });
  const list = useQuery({
    queryKey: sourceKeys.list(health),
    queryFn: () => api.get<{ items: EmployerSource[]; total: number }>("/admin/employer-sources", { limit: 500, ...(health ? { health } : {}) }),
  });
  const act = useMutation({
    mutationFn: ({ s, action }: { s: EmployerSource; action: "refresh" | "pause" | "resume" }) =>
      action === "refresh"
        ? api.post(`/admin/employer-sources/${s.id}/refresh`)
        : api.patch(`/admin/employer-sources/${s.id}`, { status: action === "pause" ? "paused" : "active" }),
    onSuccess: (_d, { s, action }) => {
      toast.success({ refresh: `Refreshing ${s.employer} now`, pause: `Paused ${s.employer}`, resume: `Resumed ${s.employer}` }[action]);
      void qc.invalidateQueries({ queryKey: ["admin"] });
    },
    onError: (err) => toast.error("That didn't work", { description: errorMessage(err) }),
  });
  const items = list.data?.items ?? [];

  return (
    <div className="mx-auto max-w-[1200px] space-y-6 p-4 md:p-6">
      <div>
        <h1 className="text-xl font-semibold">Sources</h1>
        <p className="mt-0.5 text-sm text-muted">Each company's job board, how healthy it is and how recently it was fetched in full.</p>
      </div>
      {caps.has("own_sources") && <OwnSources />}
      {summary.isPending ? <Skeleton className="h-28" /> : summary.data && <Summary data={summary.data} />}
      <div className="flex flex-wrap gap-2" role="group" aria-label="Filter by health">
        {FILTERS.map((f) => (
          <Button key={f.key} size="sm" variant={health === f.key ? "secondary" : "ghost"} aria-pressed={health === f.key} onClick={() => setHealth(f.key)}>
            {f.label}
          </Button>
        ))}
      </div>
      {list.isPending ? (
        <Skeleton className="h-64" />
      ) : items.length === 0 ? (
        <div className="rounded-md border border-border bg-surface-1">
          <EmptyState icon={Radar} title={health ? "No sources in this state" : "No company boards yet"}>
            {health ? "Try another filter." : "Follow companies and find their job boards to collect from them."}
          </EmptyState>
        </div>
      ) : (
        <div className="overflow-x-auto rounded-md border border-border bg-surface-1">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border text-left">
                {["Company", "Board", "Health", "Freshness", "Last full fetch", "How often", ""].map((h, i) => (
                  <th key={i} className={cn("h-9 px-4 eyebrow font-medium", i === 1 || i === 5 ? "hidden md:table-cell" : "", i === 4 ? "hidden sm:table-cell" : "")}>
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {items.map((s) => (
                <tr key={s.id} className={cn("h-11 hover:bg-surface-2", s.status === "paused" && "text-muted")}>
                  <td className="px-4">
                    <p className="font-medium text-fg">{s.employer}</p>
                    {s.status !== "active" && <p className="text-xs capitalize text-faint">{s.status}</p>}
                  </td>
                  <td className="hidden px-4 text-muted md:table-cell">
                    {sourceLabel(s.provider)} <span className="text-faint">· {s.board_token}</span>
                  </td>
                  <td className="px-4">
                    <Badge tone={HEALTH_TONE[s.health] ?? "neutral"}>{HEALTH_LABEL[s.health] ?? s.health}</Badge>
                    {s.consecutive_failures > 0 && <span className="ml-1 text-xs text-faint">{s.consecutive_failures}× failed</span>}
                  </td>
                  <td className="px-4">
                    <Badge tone={FRESH_TONE[s.fresh]}>{FRESH_LABEL[s.fresh]}</Badge>
                  </td>
                  <td className="hidden px-4 text-muted sm:table-cell" title={dateTime(s.last_complete_success_at)}>
                    {s.last_complete_success_at ? relativeTime(s.last_complete_success_at) : "—"}
                    {s.last_job_count != null && <span className="text-faint"> · {s.last_job_count} jobs</span>}
                  </td>
                  <td className="hidden px-4 text-muted md:table-cell">{every(s.refresh_minutes)}</td>
                  <td className="w-12 pr-3 text-right">
                    <Menu>
                      <MenuTrigger asChild>
                        <Button variant="ghost" size="icon-sm" aria-label={`Actions for ${s.employer}`}>
                          <MoreHorizontal />
                        </Button>
                      </MenuTrigger>
                      <MenuContent>
                        {s.status !== "paused" && (
                          <MenuItem icon={<RefreshCw />} onSelect={() => act.mutate({ s, action: "refresh" })}>
                            Refresh now
                          </MenuItem>
                        )}
                        {s.status === "paused" ? (
                          <MenuItem icon={<Play />} onSelect={() => act.mutate({ s, action: "resume" })}>
                            Resume
                          </MenuItem>
                        ) : (
                          <MenuItem icon={<Pause />} onSelect={() => act.mutate({ s, action: "pause" })}>
                            Pause
                          </MenuItem>
                        )}
                      </MenuContent>
                    </Menu>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {list.data && list.data.total > items.length && (
            <p className="border-t border-border px-4 py-2 text-xs text-faint">
              Showing {items.length} of {list.data.total}.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
