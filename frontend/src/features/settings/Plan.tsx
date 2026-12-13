import { useQuery } from "@tanstack/react-query";
import { Check } from "lucide-react";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { dateTime } from "@/lib/format";

export interface UsageRow {
  metric: string;
  label: string;
  used: number;
  limit: number | null;
  period: "total" | "day";
  resets_at: string | null;
}
interface Usage {
  plan: string;
  plan_name: string;
  items: UsageRow[];
  included: string[];
}

/** "3 of 5", "20 of 20 in the last 24 hours", "4 (no limit)". */
export function usageText(r: Pick<UsageRow, "used" | "limit" | "period">): string {
  if (r.limit === null) return `${r.used} (no limit)`;
  return `${r.used} of ${r.limit}${r.period === "day" ? " in the last 24 hours" : ""}`;
}

/** Share of the limit used, 0–100, for the bar. */
export function share(r: Pick<UsageRow, "used" | "limit">): number {
  if (!r.limit) return 0;
  return Math.min(100, Math.round((r.used / r.limit) * 100));
}

/** SCR-23: what the plan includes and how much is used (API-AUTH-22). */
export function PlanSettings() {
  const usage = useQuery({ queryKey: ["me", "usage"], queryFn: () => api.get<{ usage: Usage }>("/me/usage").then((r) => r.usage) });
  if (usage.isPending) return <Skeleton className="h-48" />;
  if (!usage.data) return <p className="text-sm text-danger">Couldn't load your plan.</p>;
  const u = usage.data;
  const unlimited = u.items.every((i) => i.limit === null);
  return (
    <div className="space-y-5">
      <Panel title={u.plan_name} bodyClassName="space-y-4 p-4 text-sm">
        <p className="text-muted">
          {unlimited
            ? "The personal edition has no plan limits. It runs on your own computer."
            : "JobRadar is free during the beta. These limits only stop abuse and are the same for everyone. Export and deletion are never limited."}
        </p>
        <ul className="space-y-3">
          {u.items.map((r) => (
            <li key={r.metric}>
              <div className="flex items-baseline justify-between gap-3">
                <span className="text-fg">{r.label}</span>
                <span className={r.limit !== null && r.used >= r.limit ? "font-medium text-warning" : "text-muted"}>{usageText(r)}</span>
              </div>
              {r.limit !== null && (
                <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-surface-2" role="progressbar" aria-label={r.label} aria-valuenow={r.used} aria-valuemin={0} aria-valuemax={r.limit}>
                  <div className={`h-full rounded-full ${share(r) >= 100 ? "bg-warning" : "bg-accent"}`} style={{ width: `${share(r)}%` }} />
                </div>
              )}
              {r.limit !== null && r.used >= r.limit && r.resets_at && <p className="mt-1 text-xs text-faint">Frees up after {dateTime(r.resets_at)}</p>}
            </li>
          ))}
        </ul>
      </Panel>
      <Panel title="Always included" bodyClassName="p-4 text-sm">
        <ul className="grid gap-2 sm:grid-cols-2">
          {u.included.map((i) => (
            <li key={i} className="flex items-center gap-2 text-muted">
              <Check className="size-4 text-success" aria-hidden /> {i}
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}
