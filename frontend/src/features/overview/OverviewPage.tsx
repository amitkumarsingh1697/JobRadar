import { AlertTriangle, ArrowRight, Bookmark, CalendarClock, CheckCircle2, Clock, Compass, Mail, Play, Sparkles, Workflow } from "lucide-react";
import { useMemo } from "react";
import { Link } from "react-router";
import { StatusDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Panel } from "@/components/ui/panel";
import { ScoreRing } from "@/components/ui/score-ring";
import { Skeleton } from "@/components/ui/skeleton";
import { useRunNow } from "@/features/automation/useRunNow";
import { useSetStatus } from "@/features/jobs/useSetStatus";
import { cn } from "@/lib/cn";
import { dateTime, duration, experience, relativeTime, salary, shortDate } from "@/lib/format";
import { lastDiscoverVisit } from "@/lib/local";
import { useApplications, useJobCounts, useJobs, usePendingEmails, useProfile, useRuns, useSchedules } from "@/lib/queries";
import type { Application, Job } from "@/lib/types";
import { useNow } from "@/lib/useNow";
import { ACTIVE_STATUSES, locationFit, PIPELINE, RUN_STATUS_TONE, STATUS_LABEL, stageOf, TRIGGER_LABEL } from "@/lib/vocab";

function greeting(hour: number): string {
  if (hour < 5) return "Working late";
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

function OpportunityRow({ job }: { job: Job }) {
  const setStatus = useSetStatus();
  const fit = locationFit(job);
  const meta = [experience(job.experience_min, job.experience_max), salary(job.salary), job.posted_at ? `posted ${relativeTime(job.posted_at)}` : `seen ${relativeTime(job.first_seen_at)}`].filter(Boolean);
  return (
    <li className="group flex items-center gap-3 px-4 py-3 transition-colors hover:bg-surface-2">
      <ScoreRing score={job.priority} size={36} />
      <Link to={`/jobs/${job.id}`} className="min-w-0 flex-1">
        <p className="truncate text-base font-medium text-fg">{job.title}</p>
        <p className="truncate text-sm text-muted">
          {job.company} <span className="text-faint">·</span> <span className={fit.tone === "warning" ? "text-warning" : undefined}>{fit.label}</span>
          <span className="hidden text-faint sm:inline"> · {meta.join(" · ")}</span>
        </p>
      </Link>
      <Button
        variant="ghost"
        size="icon-sm"
        aria-label={`Save ${job.title}`}
        onClick={() => setStatus.mutate({ jobId: job.id, status: "shortlisted", previous: job.application_status, title: job.title, undoable: true })}
      >
        <Bookmark />
      </Button>
      <Button asChild variant="secondary" size="sm" className="hidden sm:inline-flex">
        <Link to={`/jobs/${job.id}`}>
          Review <ArrowRight />
        </Link>
      </Button>
    </li>
  );
}

function TopOpportunities() {
  const jobs = useJobs({ eligibility: ["eligible"], status: ["untracked"], sort: "priority", limit: 5 });
  const counts = useJobCounts(lastDiscoverVisit());
  return (
    <Panel
      title="Top opportunities"
      icon={<Sparkles />}
      action={
        <Link to="/jobs" className="text-sm text-muted hover:text-fg">
          {counts.data ? `All ${counts.data.top} in Discover →` : "Open Discover →"}
        </Link>
      }
    >
      {jobs.isPending ? (
        <div className="space-y-3 p-4">{Array.from({ length: 5 }, (_, i) => <Skeleton key={i} className="h-10" />)}</div>
      ) : (jobs.data ?? []).length === 0 ? (
        <EmptyState icon={Compass} title="No untriaged matches" className="py-10">
          You've been through every eligible job. New ones arrive with the next search.
        </EmptyState>
      ) : (
        <ul className="divide-y divide-border">{jobs.data?.map((j) => <OpportunityRow key={j.id} job={j} />)}</ul>
      )}
    </Panel>
  );
}

function Pipeline({ apps }: { apps: Application[] }) {
  const byStage = useMemo(() => {
    const m = new Map<string, number>();
    apps.forEach((a) => m.set(stageOf(a.status), (m.get(stageOf(a.status)) ?? 0) + 1));
    return m;
  }, [apps]);
  const max = Math.max(1, ...PIPELINE.map((s) => byStage.get(s) ?? 0));
  return (
    <ul className="space-y-2 px-4 py-3">
      {PIPELINE.map((s) => {
        const n = byStage.get(s) ?? 0;
        return (
          <li key={s}>
            <Link to={`/applications?stage=${s}`} className="grid grid-cols-[88px_1fr_28px] items-center gap-3 rounded-sm text-sm hover:text-fg">
              <span className="text-muted">{STATUS_LABEL[s]}</span>
              <span className="h-1.5 overflow-hidden rounded-full bg-surface-3">
                <span className={cn("block h-full rounded-full", s === "offer" ? "bg-success" : "bg-accent")} style={{ width: `${(n / max) * 100}%` }} />
              </span>
              <span className="tabular text-right font-medium text-fg">{n}</span>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

function NextActions({ apps, now }: { apps: Application[]; now: number }) {
  const items = apps
    .filter((a) => ACTIVE_STATUSES.includes(a.status) && a.follow_up_at)
    .sort((a, b) => (a.follow_up_at ?? "").localeCompare(b.follow_up_at ?? ""))
    .slice(0, 5);
  if (items.length === 0) return <p className="px-4 pb-4 text-sm text-muted">No follow-ups scheduled. Set one when you mark a job applied.</p>;
  return (
    <ul className="divide-y divide-border border-t border-border">
      {items.map((a) => {
        const due = Date.parse(a.follow_up_at ?? "") <= now;
        return (
          <li key={a.job_id}>
            <Link to={`/applications?open=${a.job_id}`} className="flex items-center gap-3 px-4 py-2.5 hover:bg-surface-2">
              <CalendarClock className={cn("size-4 shrink-0", due ? "text-warning" : "text-muted")} aria-hidden />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm text-fg">Follow up: {a.company}</span>
                <span className="block truncate text-xs text-faint">{a.title}</span>
              </span>
              <span className={cn("shrink-0 text-xs", due ? "font-medium text-warning" : "text-faint")}>{due ? "Due" : shortDate(a.follow_up_at)}</span>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

function AutomationPanel() {
  const schedules = useSchedules();
  const runs = useRuns(6);
  const runNow = useRunNow();
  const searches = (schedules.data?.items ?? []).filter((s) => s.kind === "pipeline");
  const active = searches.filter((s) => s.enabled);
  const next = active.map((s) => s.next_run_at).filter(Boolean).sort()[0] ?? null;
  const pipelineRuns = (runs.data ?? []).filter((r) => r.kind === "pipeline");
  const last = pipelineRuns.find((r) => r.status !== "running" && r.status !== "queued");
  return (
    <Panel title="Automation" icon={<Workflow />} action={<Link to="/automation" className="text-sm text-muted hover:text-fg">Manage →</Link>}>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-3 px-4 py-4 text-sm">
        <div>
          <dt className="text-faint">Active searches</dt>
          <dd className="mt-0.5 font-medium text-fg">
            {schedules.isPending ? "…" : `${active.length} of ${searches.length}`}
            {schedules.data && !schedules.data.scheduler_active && <span className="block text-xs font-normal text-warning">Scheduler not running</span>}
          </dd>
        </div>
        <div>
          <dt className="text-faint">Next search</dt>
          <dd className="mt-0.5 font-medium text-fg">{next ? relativeTime(next) : "None scheduled"}</dd>
        </div>
        <div className="col-span-2">
          <dt className="text-faint">Last search</dt>
          <dd className="mt-0.5 flex items-center gap-2 text-fg">
            {last ? (
              <>
                <StatusDot tone={RUN_STATUS_TONE[last.status] ?? "neutral"} />
                <span className="font-medium capitalize">{last.status}</span>
                <span className="text-muted">
                  · {relativeTime(last.finished_at ?? last.created_at)} · {last.totals.retained ?? 0} kept
                </span>
              </>
            ) : (
              <span className="text-muted">No searches yet</span>
            )}
          </dd>
        </div>
      </dl>
      <div className="border-t border-border px-4 py-3">
        <Button variant="secondary" size="sm" icon={<Play className="text-accent" />} loading={runNow.isPending} onClick={() => runNow.mutate()}>
          Run a search now
        </Button>
      </div>
    </Panel>
  );
}

function RecentActivity() {
  const runs = useRuns(6);
  const items = runs.data ?? [];
  return (
    <Panel title="Recent searches" icon={<Clock />} action={<Link to="/automation/runs" className="text-sm text-muted hover:text-fg">History →</Link>}>
      {runs.isPending ? (
        <div className="space-y-3 p-4">{Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-6" />)}</div>
      ) : items.length === 0 ? (
        <p className="p-4 text-sm text-muted">No searches have run yet.</p>
      ) : (
        <table className="w-full text-sm">
          <tbody className="divide-y divide-border">
            {items.map((r) => (
              <tr key={r.id} className="hover:bg-surface-2">
                <td className="py-2.5 pr-3 pl-4">
                  <Link to={`/automation/runs/${r.id}`} className="flex items-center gap-2 text-fg">
                    <StatusDot tone={RUN_STATUS_TONE[r.status] ?? "neutral"} pulse={r.status === "running"} />
                    {r.kind === "pipeline" ? "Job search" : "Company discovery"}
                  </Link>
                </td>
                <td className="hidden py-2.5 pr-3 text-muted sm:table-cell">{TRIGGER_LABEL[r.trigger] ?? r.trigger}</td>
                <td className="tabular py-2.5 pr-3 text-muted">{r.kind === "pipeline" ? `${r.totals.retained ?? 0} kept` : ""}</td>
                <td className="hidden py-2.5 pr-3 text-faint md:table-cell">{duration(r.started_at, r.finished_at)}</td>
                <td className="py-2.5 pr-4 text-right text-faint" title={dateTime(r.created_at)}>
                  {relativeTime(r.created_at)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}

interface Alert {
  key: string;
  icon: React.ReactNode;
  text: string;
  to: string;
  cta: string;
}

export function OverviewPage() {
  const now = useNow();
  const apps = useApplications();
  const counts = useJobCounts(lastDiscoverVisit());
  const runs = useRuns(6);
  const schedules = useSchedules();
  const emails = usePendingEmails();
  const profile = useProfile();
  const tracked = (apps.data ?? []).filter((a) => a.status !== "new" && a.status !== "skipped");
  const due = tracked.filter((a) => ACTIVE_STATUSES.includes(a.status) && (a.status === "follow_up_due" || (a.follow_up_at && Date.parse(a.follow_up_at) <= now)));
  const name = (profile.data?.find((p) => p.status === "approved") ?? profile.data?.[0])?.name?.split(" ")[0];
  const next = (schedules.data?.items ?? []).filter((s) => s.kind === "pipeline" && s.enabled).map((s) => s.next_run_at).filter(Boolean).sort()[0];
  const lastRun = runs.data?.find((r) => r.kind === "pipeline" && r.status !== "running" && r.status !== "queued");

  const alerts: Alert[] = [];
  if (due.length)
    alerts.push({ key: "fu", icon: <CalendarClock className="text-warning" />, text: `${due.length} follow-up${due.length === 1 ? " is" : "s are"} due`, to: "/applications?followup=due", cta: "Review" });
  if (emails.data?.length)
    alerts.push({ key: "mail", icon: <Mail className="text-warning" />, text: `${emails.data.length} email${emails.data.length === 1 ? " suggests" : "s suggest"} an application update`, to: "/applications/inbox", cta: "Review" });
  if (lastRun && (lastRun.status === "failed" || lastRun.status === "partial"))
    alerts.push({
      key: "run",
      icon: <AlertTriangle className={lastRun.status === "failed" ? "text-danger" : "text-warning"} />,
      text: lastRun.status === "failed" ? `The last search failed${lastRun.error_summary ? `: ${lastRun.error_summary}` : ""}` : "Some sources failed in the last search",
      to: `/automation/runs/${lastRun.id}`,
      cta: "See why",
    });

  const summary = [
    counts.data ? `${counts.data.new} new since your last visit` : null,
    `${due.length} follow-up${due.length === 1 ? "" : "s"} due`,
    next ? `next search ${relativeTime(next)}` : null,
  ].filter(Boolean);

  return (
    <div className="mx-auto max-w-[1440px] space-y-5 p-4 md:p-6">
      <div>
        <h1 className="text-xl font-semibold text-fg">
          {greeting(new Date(now).getHours())}
          {name ? `, ${name}` : ""}
        </h1>
        <p className="mt-0.5 text-sm text-muted">{summary.join(" · ")}</p>
      </div>

      {alerts.length > 0 ? (
        <ul className="divide-y divide-border rounded-md border border-warning/30 bg-warning/5">
          {alerts.map((a) => (
            <li key={a.key} className="flex items-center gap-3 px-4 py-2.5 text-sm [&_svg]:size-4 [&_svg]:shrink-0">
              {a.icon}
              <span className="flex-1 text-fg">{a.text}</span>
              <Link to={a.to} className="font-medium text-accent hover:underline">
                {a.cta}
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        apps.isSuccess && (
          <p className="flex items-center gap-2 text-sm text-muted">
            <CheckCircle2 className="size-4 text-success" aria-hidden /> Nothing needs your attention right now.
          </p>
        )
      )}

      <div className="grid gap-5 lg:grid-cols-12">
        <div className="lg:col-span-8">
          <TopOpportunities />
        </div>
        <Panel
          className="lg:col-span-4"
          title="Applications"
          action={<Link to="/applications" className="text-sm text-muted hover:text-fg">Open →</Link>}
        >
          {apps.isPending ? <div className="p-4"><Skeleton className="h-32" /></div> : <Pipeline apps={tracked} />}
          <p className="px-4 pt-1 pb-2 eyebrow">Next actions</p>
          <NextActions apps={tracked} now={now} />
        </Panel>
        <div className="lg:col-span-8">
          <RecentActivity />
        </div>
        <div className="lg:col-span-4">
          <AutomationPanel />
        </div>
      </div>
    </div>
  );
}
