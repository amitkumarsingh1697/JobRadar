import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Clock, ListChecks, ShieldAlert, Wrench } from "lucide-react";
import { Link } from "react-router";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { v2 } from "@/lib/api";
import { cn } from "@/lib/cn";

interface Item {
  kind: string;
  count: number;
  text: string;
  to: string;
}

export interface Queue {
  categories: { key: "needs_decision" | "needs_verification" | "system_issue" | "awaiting_external"; count: number; items: Item[] }[];
  total: number;
}

/** PRD-UX-014: four separate categories; routine notifications never appear here. */
const CATEGORY = {
  needs_decision: { label: "Needs my decision", icon: ListChecks, tone: "text-accent" },
  needs_verification: { label: "Needs verification", icon: ShieldAlert, tone: "text-warning" },
  system_issue: { label: "System issue", icon: Wrench, tone: "text-danger" },
  awaiting_external: { label: "Awaiting a reply", icon: Clock, tone: "text-muted" },
} as const;

export const useReviewQueue = () => useQuery({ queryKey: ["reviewQueue"], queryFn: () => v2.get<Queue>("/review"), refetchInterval: 120_000 });

export function ReviewQueue() {
  const q = useReviewQueue();
  if (q.isPending) return <Skeleton className="h-24" />;
  if (q.isError || !q.data) return null;
  if (q.data.total === 0)
    return (
      <p className="flex items-center gap-2 text-sm text-muted">
        <CheckCircle2 className="size-4 text-success" aria-hidden /> Your review queue is clear.
      </p>
    );
  const open = q.data.categories.filter((c) => c.count > 0);
  return (
    <Panel title="Review queue" icon={<ListChecks />} bodyClassName={cn("grid gap-px bg-border", open.length > 1 && "sm:grid-cols-2", open.length > 2 && "xl:grid-cols-4")}>
      {open.map((c) => {
        const meta = CATEGORY[c.key];
        return (
          <section key={c.key} aria-label={meta.label} className="bg-surface-1 p-4">
            <p className="mb-2 flex items-center gap-2 text-sm font-medium text-fg">
              <meta.icon className={cn("size-4", meta.tone)} aria-hidden />
              {meta.label}
              <span className="tabular text-faint">{c.count}</span>
            </p>
            <ul className="space-y-1.5">
              {c.items.map((i) => (
                <li key={i.kind}>
                  <Link to={i.to} className="text-sm text-muted hover:text-fg hover:underline">
                    {i.text}
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </Panel>
  );
}
