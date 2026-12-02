import { Bell, ChevronRight, Loader2, Play, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useMatches } from "react-router";
import { useRunNow } from "@/features/automation/useRunNow";
import { Button } from "@/components/ui/button";
import { Kbd } from "@/components/ui/kbd";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { StatusDot } from "@/components/ui/badge";
import { relativeTime } from "@/lib/format";
import { readLocal, writeLocal } from "@/lib/local";
import { useRuns } from "@/lib/queries";
import type { Tone } from "@/lib/vocab";
import { useShellCounts } from "./useShellCounts";

export interface Crumb {
  title: string;
  to?: string;
}
export interface RouteHandle {
  crumbs: (params: Record<string, string | undefined>) => Crumb[];
}

function useCrumbs(): Crumb[] {
  const matches = useMatches();
  const last = [...matches].reverse().find((m) => (m.handle as RouteHandle | undefined)?.crumbs);
  if (!last) return [];
  return (last.handle as RouteHandle).crumbs(last.params);
}

function RunButton() {
  const runs = useRuns(5);
  const runNow = useRunNow();
  const active = runs.data?.find((r) => r.kind === "pipeline" && (r.status === "running" || r.status === "queued"));
  if (active) {
    return (
      <Button asChild variant="secondary" size="md">
        <Link to={`/automation/runs/${active.id}`}>
          <Loader2 className="animate-spin text-info" aria-hidden />
          <span className="hidden sm:inline">Searching…</span>
        </Link>
      </Button>
    );
  }
  return (
    <Button variant="secondary" icon={<Play className="text-accent" />} loading={runNow.isPending} onClick={() => runNow.mutate()}>
      <span className="hidden sm:inline">Run search</span>
    </Button>
  );
}

interface Notice {
  id: string;
  tone: Tone;
  text: string;
  to: string;
  at?: string;
}

function Notifications() {
  const counts = useShellCounts();
  const runs = useRuns(5);
  const [seen, setSeen] = useState(() => readLocal("notices.seen") ?? "");
  const notices = useMemo<Notice[]>(() => {
    const out: Notice[] = [];
    const latest = runs.data?.find((r) => r.kind === "pipeline");
    if (latest && (latest.status === "failed" || latest.status === "partial")) {
      out.push({
        id: `run:${latest.id}`,
        tone: latest.status === "failed" ? "danger" : "warning",
        text: latest.status === "failed" ? "The last search failed" : "Some sources failed in the last search",
        to: `/automation/runs/${latest.id}`,
        at: latest.finished_at ?? latest.created_at,
      });
    }
    if (counts.followUps > 0)
      out.push({ id: `fu:${counts.followUps}`, tone: "warning", text: `${counts.followUps} follow-up${counts.followUps === 1 ? "" : "s"} due`, to: "/applications?followup=due" });
    if (counts.newJobs > 0)
      out.push({ id: `new:${counts.newJobs}`, tone: "accent", text: `${counts.newJobs} new job${counts.newJobs === 1 ? "" : "s"} since your last visit`, to: "/jobs?view=new" });
    if (counts.suggestions > 0)
      out.push({ id: `sug:${counts.suggestions}`, tone: "neutral", text: `${counts.suggestions} compan${counts.suggestions === 1 ? "y" : "ies"} suggested for review`, to: "/companies?tab=suggestions" });
    return out;
  }, [runs.data, counts]);
  const signature = notices.map((n) => n.id).join("|");
  const unseen = signature !== "" && signature !== seen;

  return (
    <Popover
      onOpenChange={(open) => {
        if (open) {
          writeLocal("notices.seen", signature);
          setSeen(signature);
        }
      }}
    >
      <PopoverTrigger asChild>
        <Button variant="ghost" size="icon" aria-label={unseen ? "Notifications, new items" : "Notifications"} className="relative">
          <Bell />
          {unseen && <span className="absolute top-1.5 right-1.5 size-2 rounded-full border-2 border-bg bg-accent" />}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-[340px] p-0">
        <div className="border-b border-border px-3 py-2.5 text-sm font-semibold">Needs your attention</div>
        {notices.length === 0 ? (
          <p className="px-3 py-6 text-center text-sm text-muted">You're all caught up.</p>
        ) : (
          <ul className="p-1">
            {notices.map((n) => (
              <li key={n.id}>
                <Link to={n.to} className="flex items-center gap-2.5 rounded-sm px-2 py-2 text-sm text-fg hover:bg-surface-2">
                  <StatusDot tone={n.tone} />
                  <span className="flex-1">{n.text}</span>
                  {n.at && <span className="text-xs text-faint">{relativeTime(n.at)}</span>}
                  <ChevronRight className="size-4 text-faint" aria-hidden />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </PopoverContent>
    </Popover>
  );
}

export function Header({ onSearch, mobileBrand }: { onSearch: () => void; mobileBrand: React.ReactNode }) {
  const crumbs = useCrumbs();
  const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);
  return (
    <header className="flex h-14 shrink-0 items-center gap-3 border-b border-border bg-bg px-4 md:px-5">
      <div className="md:hidden">{mobileBrand}</div>
      <nav aria-label="Breadcrumb" className="hidden min-w-0 items-center gap-1.5 text-base md:flex">
        {crumbs.map((c, i) => (
          <span key={`${c.title}-${i}`} className="flex min-w-0 items-center gap-1.5">
            {i > 0 && <ChevronRight className="size-4 shrink-0 text-faint" aria-hidden />}
            {c.to && i < crumbs.length - 1 ? (
              <Link to={c.to} className="truncate text-muted hover:text-fg">
                {c.title}
              </Link>
            ) : (
              <span className="truncate font-semibold text-fg" aria-current={i === crumbs.length - 1 ? "page" : undefined}>
                {c.title}
              </span>
            )}
          </span>
        ))}
      </nav>

      <button
        type="button"
        onClick={onSearch}
        className="ml-auto flex h-8 w-9 items-center gap-2 rounded-md border border-border bg-surface-1 px-2.5 text-sm text-faint transition-colors hover:border-border-strong hover:text-muted sm:w-72 lg:ml-6 lg:w-[360px] xl:w-[440px]"
        aria-label="Search jobs, companies and pages"
        aria-keyshortcuts="Meta+K Control+K"
      >
        <Search className="size-4 shrink-0" aria-hidden />
        <span className="hidden flex-1 text-left sm:block">Search jobs, companies…</span>
        <Kbd className="hidden sm:inline-flex">{isMac ? "⌘K" : "Ctrl K"}</Kbd>
      </button>

      <div className="flex items-center gap-1.5 lg:ml-auto">
        <RunButton />
        <Notifications />
      </div>
    </header>
  );
}
