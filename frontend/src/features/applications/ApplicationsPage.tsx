import { AlertCircle, KanbanSquare, Rows3, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, Navigate, useLocation, useSearchParams } from "react-router";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage } from "@/lib/api";
import { cn } from "@/lib/cn";
import { readLocal, writeLocal } from "@/lib/local";
import { useApplications, useCapabilities, useEmails } from "@/lib/queries";
import type { AppStatus } from "@/lib/types";
import { useNow } from "@/lib/useNow";
import { ACTIVE_STATUSES, STATUS_LABEL, stageOf } from "@/lib/vocab";
import { ApplicationSheet } from "./ApplicationSheet";
import { Board } from "./Board";
import { Inbox } from "./Inbox";
import { ApplicationsTable } from "./Table";

type View = "board" | "table";

function TabLink({ to, active, children }: { to: string; active: boolean; children: React.ReactNode }) {
  return (
    <Link
      to={to}
      aria-current={active ? "page" : undefined}
      className={cn(
        "relative -mb-px inline-flex h-10 items-center gap-1.5 border-b-2 text-sm font-medium transition-colors",
        active ? "border-accent text-fg" : "border-transparent text-muted hover:text-fg",
      )}
    >
      {children}
    </Link>
  );
}

export function ApplicationsPage() {
  const location = useLocation();
  const inbox = location.pathname.endsWith("/inbox");
  const [params, setParams] = useSearchParams();
  const apps = useApplications();
  const review = useEmails("review");
  const action = useEmails("action");
  const waiting = (review.data?.length ?? 0) + (action.data?.length ?? 0);
  const caps = useCapabilities();
  const now = useNow();
  const [view, setViewState] = useState<View>(() => (params.get("view") as View) || (readLocal("apps.view") as View) || "board");
  const [q, setQ] = useState("");
  const stage = params.get("stage") as AppStatus | null;
  const dueOnly = params.get("followup") === "due";
  const open = params.get("open");

  const setView = (v: View) => {
    setViewState(v);
    writeLocal("apps.view", v);
  };
  const update = (key: string, value: string | null) => {
    const next = new URLSearchParams(params);
    if (value === null) next.delete(key);
    else next.set(key, value);
    setParams(next, { replace: true });
  };

  const tracked = useMemo(() => (apps.data ?? []).filter((a) => a.status !== "new" && a.status !== "skipped"), [apps.data]);
  const isDue = (a: (typeof tracked)[number]) =>
    ACTIVE_STATUSES.includes(a.status) && (a.status === "follow_up_due" || (!!a.follow_up_at && Date.parse(a.follow_up_at) <= now));
  const filtered = tracked.filter((a) => {
    if (q && !`${a.title} ${a.company}`.toLowerCase().includes(q.toLowerCase())) return false;
    if (stage && stageOf(a.status) !== stage) return false;
    if (dueOnly && !isDue(a)) return false;
    return true;
  });
  const dueCount = tracked.filter(isDue).length;

  if (inbox && caps.ready && !caps.has("gmail_sync")) return <Navigate to="/applications" replace />;

  let body: React.ReactNode;
  if (inbox) body = <Inbox />;
  else if (apps.isPending)
    body = (
      <div className="flex gap-3 p-4">
        {Array.from({ length: 5 }, (_, i) => (
          <Skeleton key={i} className="h-64 w-[272px] shrink-0" />
        ))}
      </div>
    );
  else if (apps.isError)
    body = (
      <EmptyState icon={AlertCircle} title="Couldn't load applications" action={<Button onClick={() => void apps.refetch()}>Try again</Button>}>
        {errorMessage(apps.error)}
      </EmptyState>
    );
  else if (tracked.length === 0)
    body = (
      <EmptyState
        icon={KanbanSquare}
        title="No applications yet"
        action={
          <Button asChild variant="primary">
            <Link to="/jobs">Find jobs in Discover</Link>
          </Button>
        }
      >
        Save a job in Discover and it appears here. Move it through the stages as you apply and interview.
      </EmptyState>
    );
  else if (view === "board") body = <Board apps={filtered} onOpen={(id) => update("open", id)} />;
  else body = <ApplicationsTable apps={filtered} onOpen={(id) => update("open", id)} />;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="shrink-0 border-b border-border bg-surface-1 px-4">
        <div className="flex items-center gap-5">
          <TabLink to="/applications" active={!inbox}>
            Pipeline <span className="tabular text-xs text-faint">{tracked.length}</span>
          </TabLink>
          {caps.has("gmail_sync") && (
            <TabLink to="/applications/inbox" active={inbox}>
              Email updates
              {waiting > 0 && <span className="tabular rounded-full bg-warning/15 px-1.5 text-xs font-semibold text-warning">{waiting}</span>}
            </TabLink>
          )}
        </div>
      </div>
      {!inbox && tracked.length > 0 && (
        <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-border px-4 py-2.5">
          <div className="relative w-full sm:w-60">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-faint" aria-hidden />
            <input
              type="search"
              value={q}
              maxLength={100}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Filter by role or company"
              aria-label="Filter applications"
              className="h-7 w-full rounded-sm border border-border bg-surface-1 pr-2 pl-8 text-sm placeholder:text-faint focus:border-accent focus:outline-none"
            />
          </div>
          <button
            type="button"
            aria-pressed={dueOnly}
            onClick={() => update("followup", dueOnly ? null : "due")}
            className={cn(
              "inline-flex h-7 items-center gap-1.5 rounded-sm border px-2.5 text-sm font-medium",
              dueOnly ? "border-warning/40 bg-warning/10 text-fg" : "border-border text-muted hover:text-fg",
            )}
          >
            Follow-up due <span className="tabular text-xs text-faint">{dueCount}</span>
          </button>
          {stage && (
            <button type="button" onClick={() => update("stage", null)} className="inline-flex h-7 items-center gap-1.5 rounded-sm border border-accent/40 bg-accent-soft px-2.5 text-sm">
              Stage: {STATUS_LABEL[stage]} ×
            </button>
          )}
          <Segmented<View>
            className="ml-auto"
            label="Layout"
            value={view}
            onChange={setView}
            options={[
              { value: "board", label: "Board", icon: <KanbanSquare /> },
              { value: "table", label: "Table", icon: <Rows3 /> },
            ]}
          />
        </div>
      )}
      <div className="min-h-0 flex-1 overflow-auto">{body}</div>
      <ApplicationSheet jobId={open} onClose={() => update("open", null)} />
    </div>
  );
}
