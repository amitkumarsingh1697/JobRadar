import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, MoreHorizontal, Pencil, Play, Plus, Trash2, Workflow } from "lucide-react";
import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { toast } from "sonner";
import { StatusDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from "@/components/ui/menu";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { api, errorMessage } from "@/lib/api";
import { cn } from "@/lib/cn";
import { dateTime, duration, relativeTime } from "@/lib/format";
import { keys, useCapabilities, useRuns, useSchedules } from "@/lib/queries";
import type { Run, Schedule } from "@/lib/types";
import { cronWords, RUN_STATUS_TONE, SCHEDULE_KIND_LABEL, sourceLabel, TRIGGER_LABEL } from "@/lib/vocab";
import { ScheduleSheet } from "./ScheduleSheet";
import { HealthTab } from "./HealthTab";
import { ReviewTab } from "./ReviewTab";
import { SourcesTab } from "./SourcesTab";

type Tab = "searches" | "runs" | "sources" | "health" | "review";

function Tabs({ current }: { current: Tab }) {
  const caps = useCapabilities();
  const tab = (to: string, label: string, active: boolean) => (
    <Link
      to={to}
      aria-current={active ? "page" : undefined}
      className={cn("-mb-px inline-flex h-10 items-center border-b-2 text-sm font-medium", active ? "border-accent text-fg" : "border-transparent text-muted hover:text-fg")}
    >
      {label}
    </Link>
  );
  return (
    <div className="flex gap-5 border-b border-border bg-surface-1 px-4 md:px-6">
      {tab("/automation", "Searches", current === "searches")}
      {tab("/automation/runs", "Run history", current === "runs")}
      {caps.has("source_admin") && tab("/automation/sources", "Sources", current === "sources")}
      {caps.has("admin_ops") && tab("/automation/health", "Health", current === "health")}
      {(caps.has("admin_review") || caps.has("admin_dedupe")) && tab("/automation/review", "Review", current === "review")}
    </div>
  );
}

function useScheduleAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ s, action }: { s: Schedule; action: "pause" | "resume" | "delete" | "run" }) => {
      if (action === "delete") return api.del(`/schedules/${s.id}`);
      if (action === "run")
        return s.kind === "company_discovery" ? api.post("/discovery/runs") : api.post("/runs", { sources: s.params.sources ?? null });
      return api.post(`/schedules/${s.id}/${action}`);
    },
    onSuccess: (_d, { s, action }) => {
      const msg = { pause: `Paused “${s.name}”`, resume: `Resumed “${s.name}”`, delete: `Deleted “${s.name}”`, run: `Started “${s.name}” now` }[action];
      toast.success(msg);
      void qc.invalidateQueries({ queryKey: keys.schedules });
      if (action === "run") void qc.invalidateQueries({ queryKey: keys.runs });
    },
    onError: (err) => toast.error("That didn't work", { description: errorMessage(err) }),
  });
}

function Searches() {
  const schedules = useSchedules();
  const runs = useRuns(50);
  const act = useScheduleAction();
  const [editing, setEditing] = useState<Schedule | null>(null);
  const [creating, setCreating] = useState(false);
  const [confirm, setConfirm] = useState<Schedule | null>(null);
  const runById = new Map((runs.data ?? []).map((r) => [r.id, r]));
  const items = schedules.data?.items ?? [];
  const user = items.filter((s) => s.kind === "pipeline" || s.kind === "company_discovery");
  const system = items.filter((s) => s.kind === "gmail_sync" || s.kind === "backup");

  const row = (s: Schedule, readOnly = false) => {
    const last = s.last_run_id ? runById.get(s.last_run_id) : undefined;
    return (
      <tr key={s.id} className={cn("h-12 hover:bg-surface-2", readOnly && "text-muted")}>
        <td className="px-4">
          <p className={cn("font-medium", readOnly ? "text-muted" : "text-fg")}>{s.name}</p>
          {(() => {
            const sub =
              s.kind === "pipeline"
                ? s.params.sources?.length
                  ? s.params.sources.map(sourceLabel).join(", ")
                  : "All sources"
                : SCHEDULE_KIND_LABEL[s.kind];
            return sub && sub.toLowerCase() !== s.name.toLowerCase() ? <p className="text-xs text-faint">{sub}</p> : null;
          })()}
        </td>
        <td className="hidden px-4 text-muted md:table-cell">{cronWords(s.cron)}</td>
        <td className="px-4 text-muted" title={dateTime(s.next_run_at)}>
          {s.enabled ? (s.next_run_at ? relativeTime(s.next_run_at) : "—") : <span className="text-faint">Paused</span>}
        </td>
        <td className="hidden px-4 lg:table-cell">
          {last ? (
            <Link to={`/automation/runs/${last.id}`} className="inline-flex items-center gap-1.5 text-muted hover:text-fg">
              <StatusDot tone={RUN_STATUS_TONE[last.status] ?? "neutral"} />
              <span className="capitalize">{last.status}</span>
              <span className="text-faint">· {relativeTime(last.finished_at ?? last.created_at)}</span>
            </Link>
          ) : (
            <span className="text-faint">—</span>
          )}
        </td>
        <td className="px-4">
          <Switch
            checked={s.enabled}
            label={`${s.enabled ? "Pause" : "Resume"} ${s.name}`}
            onCheckedChange={(v) => act.mutate({ s, action: v ? "resume" : "pause" })}
          />
        </td>
        <td className="w-12 pr-3 text-right">
          {!readOnly && (
            <Menu>
              <MenuTrigger asChild>
                <Button variant="ghost" size="icon-sm" aria-label={`Actions for ${s.name}`}>
                  <MoreHorizontal />
                </Button>
              </MenuTrigger>
              <MenuContent>
                <MenuItem icon={<Play />} onSelect={() => act.mutate({ s, action: "run" })}>
                  Run now
                </MenuItem>
                <MenuItem icon={<Pencil />} onSelect={() => setEditing(s)}>
                  Edit
                </MenuItem>
                <MenuSeparator />
                <MenuItem icon={<Trash2 />} danger onSelect={() => setConfirm(s)}>
                  Delete
                </MenuItem>
              </MenuContent>
            </Menu>
          )}
        </td>
      </tr>
    );
  };

  const head = (
    <thead>
      <tr className="border-b border-border text-left">
        <th className="h-9 px-4 eyebrow font-medium">Search</th>
        <th className="hidden px-4 eyebrow font-medium md:table-cell">How often</th>
        <th className="px-4 eyebrow font-medium">Next run</th>
        <th className="hidden px-4 eyebrow font-medium lg:table-cell">Last run</th>
        <th className="px-4 eyebrow font-medium">Active</th>
        <th />
      </tr>
    </thead>
  );

  return (
    <div className="mx-auto max-w-[1200px] space-y-6 p-4 md:p-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Search & automation</h1>
          <p className="mt-0.5 text-sm text-muted">Searches run on their own and alert you on Telegram about strong matches.</p>
        </div>
        <Button variant="primary" icon={<Plus />} onClick={() => setCreating(true)}>
          New search
        </Button>
      </div>
      {schedules.data && !schedules.data.scheduler_active && (
        <p className="flex items-center gap-2 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
          <AlertTriangle className="size-4 text-warning" aria-hidden /> The scheduler isn't running in this server process, so nothing runs on time. Restart the server on the Mac.
        </p>
      )}
      {schedules.isPending ? (
        <Skeleton className="h-48" />
      ) : (
        <>
          {user.length === 0 && (
            <div className="rounded-md border border-border bg-surface-1">
              <EmptyState icon={Workflow} title="No automated searches" action={<Button variant="primary" onClick={() => setCreating(true)}>Create one</Button>}>
                Add a search to check your sources on a schedule.
              </EmptyState>
            </div>
          )}
          {(user.length > 0 || system.length > 0) && (
            <div className="overflow-x-auto rounded-md border border-border bg-surface-1">
              <table className="w-full text-sm">
                {head}
                {user.length > 0 && <tbody className="divide-y divide-border">{user.map((s) => row(s))}</tbody>}
                {system.length > 0 && (
                  <tbody className="divide-y divide-border border-t border-border">
                    <tr>
                      <td colSpan={6} className="h-8 bg-bg px-4 eyebrow">
                        System tasks
                      </td>
                    </tr>
                    {system.map((s) => row(s, true))}
                  </tbody>
                )}
              </table>
            </div>
          )}
        </>
      )}
      {(creating || editing) && schedules.data && (
        <ScheduleSheet
          key={editing?.id ?? "new"}
          open
          onOpenChange={(v) => !v && (setCreating(false), setEditing(null))}
          schedule={editing}
          presets={schedules.data.presets}
        />
      )}
      <Dialog open={!!confirm} onOpenChange={(v) => !v && setConfirm(null)}>
        <DialogContent
          title={`Delete “${confirm?.name}”?`}
          description="Its run history stays. You can create the search again at any time."
          footer={
            <>
              <Button variant="ghost" onClick={() => setConfirm(null)}>
                Cancel
              </Button>
              <Button
                variant="danger"
                loading={act.isPending}
                onClick={() => confirm && act.mutate({ s: confirm, action: "delete" }, { onSuccess: () => setConfirm(null) })}
              >
                Delete
              </Button>
            </>
          }
        />
      </Dialog>
    </div>
  );
}

export function RunsTable({ runs, onOpen }: { runs: Run[]; onOpen: (id: string) => void }) {
  return (
    <div className="overflow-x-auto rounded-md border border-border bg-surface-1">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-border text-left">
            {["Started", "Type", "Trigger", "Duration", "Sources", "Kept", "Status"].map((h, i) => (
              <th key={h} className={cn("h-9 px-4 eyebrow font-medium", i === 2 || i === 3 ? "hidden md:table-cell" : "", i === 4 ? "hidden sm:table-cell" : "")}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {runs.map((r) => (
            <tr key={r.id} tabIndex={0} onClick={() => onOpen(r.id)} onKeyDown={(e) => e.key === "Enter" && onOpen(r.id)} className="h-10 cursor-pointer hover:bg-surface-2">
              <td className="px-4 text-fg" title={dateTime(r.created_at)}>
                {dateTime(r.started_at ?? r.created_at)}
              </td>
              <td className="px-4 text-muted">{r.kind === "pipeline" ? "Job search" : "Company discovery"}</td>
              <td className="hidden px-4 text-muted md:table-cell">{TRIGGER_LABEL[r.trigger] ?? r.trigger}</td>
              <td className="tabular hidden px-4 text-muted md:table-cell">{duration(r.started_at, r.finished_at)}</td>
              <td className="tabular hidden px-4 text-muted sm:table-cell">{r.totals.sources_attempted ?? "—"}{r.totals.sources_failed ? <span className="text-danger"> ({r.totals.sources_failed} failed)</span> : null}</td>
              <td className="tabular px-4 text-fg">{r.totals.retained ?? "—"}</td>
              <td className="px-4">
                <span className="inline-flex items-center gap-1.5 capitalize">
                  <StatusDot tone={RUN_STATUS_TONE[r.status] ?? "neutral"} pulse={r.status === "running"} />
                  {r.status}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function History() {
  const runs = useRuns(100);
  const navigate = useNavigate();
  return (
    <div className="mx-auto max-w-[1200px] space-y-4 p-4 md:p-6">
      <h1 className="text-xl font-semibold">Run history</h1>
      {runs.isPending ? (
        <Skeleton className="h-64" />
      ) : (runs.data ?? []).length === 0 ? (
        <div className="rounded-md border border-border bg-surface-1">
          <EmptyState icon={Workflow} title="No runs yet">Run a search from the header, or wait for the next scheduled one.</EmptyState>
        </div>
      ) : (
        <RunsTable runs={runs.data ?? []} onOpen={(id) => navigate(`/automation/runs/${id}`)} />
      )}
    </div>
  );
}

export function AutomationPage() {
  const path = useLocation().pathname;
  const current: Tab = path.startsWith("/automation/runs")
    ? "runs"
    : path.startsWith("/automation/sources")
      ? "sources"
      : path.startsWith("/automation/health")
        ? "health"
        : path.startsWith("/automation/review")
          ? "review"
          : "searches";
  return (
    <div>
      <Tabs current={current} />
      {current === "runs" ? <History /> : current === "sources" ? <SourcesTab /> : current === "health" ? <HealthTab /> : current === "review" ? <ReviewTab /> : <Searches />}
    </div>
  );
}
