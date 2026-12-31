import { useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Inbox, Play, SearchX } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { useRunNow } from "@/features/automation/useRunNow";
import { useSetStatus } from "@/features/jobs/useSetStatus";
import { errorMessage } from "@/lib/api";
import { discoverSince } from "@/lib/local";
import { keys, useJobCounts, useJobList } from "@/lib/queries";
import type { Job, JobDetail } from "@/lib/types";
import { useMedia } from "@/lib/useMedia";
import { FilterBar } from "./FilterBar";
import { activeFilterCount, clearFilters, parseDiscover, serializeDiscover, toApiQuery, type DiscoverState } from "./filters";
import { EmptyDetail, JobDetailPanel } from "./JobDetail";
import { JobList, JobListSkeleton } from "./JobList";
import { safeUrl } from "./JobActions";

// "New" means first seen after the previous visit, fixed for this page load.
let sessionSince: string | null = null;

function isTyping(t: EventTarget | null): boolean {
  const el = t as HTMLElement | null;
  return !!el && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName));
}

export function DiscoverPage() {
  const { jobId } = useParams();
  const qc = useQueryClient();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const wide = useMedia("(min-width: 1024px)");
  const runNow = useRunNow();
  const setStatus = useSetStatus();

  const [since] = useState(() => {
    sessionSince ??= discoverSince();
    return sessionSince;
  });

  const state = useMemo(() => parseDiscover(params), [params]);
  const query = useMemo(() => toApiQuery(state, since), [state, since]);
  const jobs = useJobList(query);
  const counts = useJobCounts(since);
  const list = useMemo(() => jobs.data?.pages.flatMap((p) => p.items) ?? [], [jobs.data]);

  const search = params.toString();
  const select = useCallback(
    (id: string | undefined, replace = false) => navigate({ pathname: id ? `/jobs/${id}` : "/jobs", search }, { replace }),
    [navigate, search],
  );
  const setState = (next: DiscoverState) => navigate({ pathname: "/jobs", search: serializeDiscover(next).toString() });

  // Keep a selection on wide screens: the first job, or the neighbour of one that just
  // left the list (saved or dismissed from an inbox-style view). A deep link to a job that
  // isn't in the current view stays open.
  const lastIndex = useRef(0);
  const prevIds = useRef<Set<string>>(new Set());
  useEffect(() => {
    if (!jobs.isSuccess || jobs.isPlaceholderData) return;
    const ids = new Set(list.map((j) => j.id));
    const wasListed = !!jobId && prevIds.current.has(jobId);
    prevIds.current = ids;
    const idx = jobId ? list.findIndex((j) => j.id === jobId) : -1;
    if (idx >= 0) {
      lastIndex.current = idx;
      return;
    }
    if (!wide || list.length === 0) return;
    if (!jobId) select(list[0]!.id, true);
    // Keep a job you just applied for open, so you see what was recorded.
    else if (wasListed && qc.getQueryData<JobDetail>(keys.job(jobId))?.application?.status !== "applied") select(list[Math.min(lastIndex.current, list.length - 1)]!.id, true);
  }, [jobs.isSuccess, jobs.isPlaceholderData, list, jobId, wide, select, qc]);

  const toggleSave = useCallback(
    (job: Job) =>
      setStatus.mutate({
        jobId: job.id,
        status: job.application_status === "shortlisted" ? "new" : "shortlisted",
        previous: job.application_status,
        title: job.title,
        undoable: true,
      }),
    [setStatus],
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || isTyping(e.target) || document.querySelector("[role=dialog],[role=menu]")) return;
      const idx = list.findIndex((j) => j.id === jobId);
      const current = idx >= 0 ? list[idx] : undefined;
      const key = e.key.toLowerCase();
      if (key === "j" || e.key === "ArrowDown") {
        e.preventDefault();
        const next = list[Math.min(idx + 1, list.length - 1)];
        if (next) select(next.id, true);
      } else if (key === "k" || e.key === "ArrowUp") {
        e.preventDefault();
        const prev = list[Math.max(idx - 1, 0)];
        if (prev) select(prev.id, true);
      } else if (current && key === "s") {
        e.preventDefault();
        toggleSave(current);
      } else if (current && key === "x" && current.application_status !== "skipped") {
        e.preventDefault();
        setStatus.mutate({ jobId: current.id, status: "skipped", previous: current.application_status, title: current.title, undoable: true });
      } else if (current && key === "o") {
        const url = safeUrl(current.apply_url || current.url);
        if (url) window.open(url, "_blank", "noopener,noreferrer");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [list, jobId, select, toggleSave, setStatus]);

  const filtered = activeFilterCount(state) > 0;
  let body: React.ReactNode;
  if (jobs.isPending) body = <JobListSkeleton />;
  else if (jobs.isError)
    body = (
      <EmptyState icon={AlertCircle} title="Couldn't load jobs" action={<Button onClick={() => void jobs.refetch()}>Try again</Button>}>
        {errorMessage(jobs.error)}
      </EmptyState>
    );
  else if (list.length === 0)
    body = filtered ? (
      <EmptyState icon={SearchX} title="No jobs match these filters" action={<Button onClick={() => setState(clearFilters(state))}>Reset filters</Button>} />
    ) : counts.data?.all === 0 ? (
      <EmptyState
        icon={Inbox}
        title="No jobs yet"
        action={
          <Button variant="primary" icon={<Play />} loading={runNow.isPending} onClick={() => runNow.mutate()}>
            Run your first search
          </Button>
        }
      >
        This list fills from your approved companies and job sources.
      </EmptyState>
    ) : (
      <EmptyState icon={Inbox} title={state.view === "top" ? "You're through your top matches" : "Nothing here"}>
        {state.view === "top"
          ? "New jobs show up after the next search."
          : state.view === "worth"
            ? "Strong matches that pay a little under your minimum land here. Set your minimum and how far below it to look under Profile → Expected salary."
            : "Try another view."}
      </EmptyState>
    );
  else
    body = (
      <>
        <JobList jobs={list} selectedId={jobId} since={since} onSelect={(id) => select(id)} onToggleSave={toggleSave} />
        {jobs.hasNextPage && (
          <div className="p-4 text-center">
            <Button variant="secondary" loading={jobs.isFetchingNextPage} onClick={() => void jobs.fetchNextPage()}>
              Show more jobs
            </Button>
          </div>
        )}
      </>
    );

  return (
    <div className="flex h-full min-h-0 flex-col">
      <FilterBar state={state} onChange={setState} counts={counts.data} resultCount={jobs.data?.pages[0]?.total} loading={jobs.isFetching} onOpenView={setState} />
      <div className="flex min-h-0 flex-1">
        <div className="min-h-0 w-full overflow-y-auto border-border lg:w-[380px] lg:shrink-0 lg:border-r xl:w-[440px]">{body}</div>
        {wide && <div className="min-h-0 min-w-0 flex-1 bg-bg">{jobId ? <JobDetailPanel key={jobId} jobId={jobId} className="h-full" /> : <EmptyDetail />}</div>}
      </div>
      {!wide && (
        <Sheet open={!!jobId} onOpenChange={(open) => !open && select(undefined)} title="Job details" width={720}>
          {jobId && <JobDetailPanel key={jobId} jobId={jobId} />}
        </Sheet>
      )}
    </div>
  );
}
