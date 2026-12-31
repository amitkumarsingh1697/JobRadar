import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, Loader2, X } from "lucide-react";
import { Link } from "react-router";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { api, errorMessage } from "@/lib/api";
import { relativeTime } from "@/lib/format";
import { keys } from "@/lib/queries";
import type { Application, Assist, AssistReadiness } from "@/lib/types";
import { ApplicationReviewPanel } from "./ApplicationReview";
import { Submission } from "./Submission";

const ATS_LABEL: Record<Assist["ats"], string> = { greenhouse: "Greenhouse", lever: "Lever", ashby: "Ashby" };
const LIVE = new Set(["queued", "running", "ready", "needs_you"]);

function useReadiness(jobId: string) {
  return useQuery({
    queryKey: keys.assist(jobId),
    queryFn: () => api.get<{ readiness: AssistReadiness }>(`/jobs/${encodeURIComponent(jobId)}/apply-assist`).then((r) => r.readiness),
    // Poll while a window is open so the result shows up without a reload.
    refetchInterval: (q) => (q.state.data?.active && LIVE.has(q.state.data.active.status) && !q.state.data.active.finished_at ? 2000 : false),
  });
}

function Fields({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return (
    <p className="text-sm">
      <span className="text-muted">{title}: </span>
      <span className="text-fg">{items.join(", ")}</span>
    </p>
  );
}

function Result({ assist, onStop, stopping, app }: { assist: Assist; onStop: () => void; stopping: boolean; app: Application | null }) {
  const open = !assist.finished_at && (assist.status === "ready" || assist.status === "needs_you");
  const working = assist.status === "queued" || assist.status === "running";
  return (
    <div className="space-y-3 rounded-md border border-border p-3" aria-live="polite">
      {working && (
        <p className="flex items-center gap-2 text-sm text-fg">
          <Loader2 className="size-4 animate-spin text-muted" aria-hidden />
          Opening the {ATS_LABEL[assist.ats]} form in a browser window on your Mac…
        </p>
      )}
      {assist.status === "ready" && (
        <p className="flex items-start gap-2 text-sm text-fg">
          <CircleCheck className="mt-0.5 size-4 shrink-0 text-success" aria-hidden />
          <span>
            {open ? "The form is filled and waiting in the browser window on your Mac. " : "The form was filled. "}
            {assist.note}
          </span>
        </p>
      )}
      {(assist.status === "needs_you" || assist.status === "failed") && (
        <p className="flex items-start gap-2 text-sm text-fg">
          <CircleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
          <span>
            {assist.status === "failed" ? "Apply assist couldn't finish. " : "Apply assist needs you. "}
            {assist.note}
          </span>
        </p>
      )}
      {assist.status === "closed" && <p className="text-sm text-muted">{assist.note ?? "The window was closed."} Finished {relativeTime(assist.finished_at)}.</p>}
      <Fields title="Filled" items={assist.filled} />
      <Fields title="Left for you" items={assist.left_for_you} />
      {assist.has_screenshot && (
        <a href={`/api/v1/apply-assist/${assist.id}/screenshot`} target="_blank" rel="noreferrer" className="block">
          <img
            src={`/api/v1/apply-assist/${assist.id}/screenshot`}
            alt={`The ${ATS_LABEL[assist.ats]} form as apply assist left it`}
            className="max-h-72 w-full rounded-sm border border-border object-cover object-top"
          />
        </a>
      )}
      <div className="flex flex-wrap gap-2">
        {(open || working) && (
          <Button variant="secondary" size="sm" icon={<X />} loading={stopping} onClick={onStop}>
            Close the window
          </Button>
        )}
      </div>
      {!working && assist.status !== "failed" && !app?.applied_at && (
        <div className="space-y-2">
          <p className="text-sm text-fg">Did you submit it? It is not marked as applied until you say so.</p>
          <Submission jobId={assist.job_id} app={app} />
        </div>
      )}
    </div>
  );
}

/**
 * Phase 8 apply assist: open this job's application form on the owner's Mac, fill the
 * values the owner approved on the review page, and stop. The owner submits.
 */
export function ApplyAssist({ jobId, app }: { jobId: string; app: Application | null }) {
  const qc = useQueryClient();
  const readiness = useReadiness(jobId);
  const refresh = () => void qc.invalidateQueries({ queryKey: keys.assist(jobId) });
  const start = useMutation({
    mutationFn: () => api.post<{ assist: Assist }>(`/jobs/${encodeURIComponent(jobId)}/apply-assist`, {}),
    onSuccess: refresh,
    onError: (e) => toast.error("Could not start apply assist", { description: errorMessage(e) }),
  });
  const stop = useMutation({
    mutationFn: (id: string) => api.post(`/apply-assist/${encodeURIComponent(id)}/stop`),
    onSuccess: refresh,
    onError: (e) => toast.error("Could not close the window", { description: errorMessage(e) }),
  });

  if (readiness.isPending) return <p className="text-sm text-muted">Checking…</p>;
  if (readiness.isError) return <p className="text-sm text-danger">Couldn't check apply assist: {errorMessage(readiness.error)}</p>;
  const r = readiness.data;
  const active = r.active;
  const busy = !!active && !active.finished_at && LIVE.has(active.status);

  // A job without a form needs no browser window, so its review doesn't wait for the switch.
  if (!r.enabled && r.allowed)
    return (
      <p className="text-sm text-muted">
        Apply assist is off. When it's on, it opens this job's application form in a browser window on your Mac, fills in the values you approved, and stops. You always check the form
        and press Submit yourself.{" "}
        <Link to="/settings/apply" className="text-accent hover:underline">
          Turn it on in Settings
        </Link>
        .
      </p>
    );

  return (
    <div className="space-y-3">
      {!busy && <ApplicationReviewPanel jobId={jobId} busy={busy} opening={start.isPending} onOpen={() => start.mutate()} />}
      {active && <Result assist={active} onStop={() => stop.mutate(active.id)} stopping={stop.isPending} app={app} />}
    </div>
  );
}
