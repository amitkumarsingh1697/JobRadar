import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, Loader2, MonitorUp, Send, X } from "lucide-react";
import { useId, useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { api, errorMessage } from "@/lib/api";
import { relativeTime } from "@/lib/format";
import { keys } from "@/lib/queries";
import type { AppStatus, Assist, AssistReadiness, Material } from "@/lib/types";
import { KIND_LABEL } from "@/lib/vocab";
import { useSetStatus } from "./useSetStatus";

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

function Result({ assist, onStop, stopping, jobTitle, appStatus }: { assist: Assist; onStop: () => void; stopping: boolean; jobTitle: string; appStatus: AppStatus | null }) {
  const setStatus = useSetStatus();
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
        {!working && appStatus !== "applied" && assist.status !== "failed" && (
          <Button
            variant="ghost"
            size="sm"
            icon={<Send />}
            onClick={() => setStatus.mutate({ jobId: assist.job_id, status: "applied", previous: appStatus, title: jobTitle, undoable: true })}
          >
            I submitted it: mark as applied
          </Button>
        )}
      </div>
    </div>
  );
}

/**
 * Phase 8 apply assist: open this job's application form on the owner's Mac, fill the
 * identity fields, links and reviewed documents, and stop. The owner submits.
 */
export function ApplyAssist({ jobId, jobTitle, materials, appStatus }: { jobId: string; jobTitle: string; materials: Material[]; appStatus: AppStatus | null }) {
  const qc = useQueryClient();
  const readiness = useReadiness(jobId);
  const [letter, setLetter] = useState(true);
  const [resume, setResume] = useState<string | null>(null);
  const letterId = useId();
  const refresh = () => void qc.invalidateQueries({ queryKey: keys.assist(jobId) });
  const start = useMutation({
    mutationFn: (body: { resume_id: string; cover_letter_id: string | null }) => api.post<{ assist: Assist }>(`/jobs/${encodeURIComponent(jobId)}/apply-assist`, body),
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
  const label = (id: string) => {
    const m = materials.find((x) => x.id === id);
    return m ? KIND_LABEL[m.kind] : "Resume";
  };
  const active = r.active;
  const busy = !!active && !active.finished_at && LIVE.has(active.status);
  const chosenResume = resume && r.resumes.includes(resume) ? resume : r.resumes[0];
  const chosenLetter = letter ? (r.cover_letters[0] ?? null) : null;

  if (!r.enabled)
    return (
      <p className="text-sm text-muted">
        Apply assist is off. When it's on, JobRadar opens this job's application form in a browser window on your Mac, fills in your name, contact details, links, resume and cover letter, and stops. You always check the form
        and press Submit yourself.{" "}
        <Link to="/settings/apply" className="text-accent hover:underline">
          Turn it on in Settings
        </Link>
        .
      </p>
    );

  return (
    <div className="space-y-3">
      {!r.allowed ? (
        <p className="text-sm text-muted">Not available for this job: {r.reason}.</p>
      ) : r.resumes.length === 0 ? (
        <p className="text-sm text-muted">Mark a resume above as reviewed first. Apply assist uploads only documents you've read.</p>
      ) : (
        !busy && (
          <div className="space-y-3 rounded-md border border-border p-3">
            <p className="text-sm text-fg">
              Opens the {r.ats ? ATS_LABEL[r.ats] : ""} application form on your Mac and fills it in. It never presses Submit, and it stops at any CAPTCHA or sign-in.
            </p>
            {r.resumes.length > 1 && (
              <fieldset className="flex flex-wrap items-center gap-3 text-sm">
                <legend className="sr-only">Resume to upload</legend>
                {r.resumes.map((id) => (
                  <label key={id} className="flex items-center gap-1.5">
                    <input type="radio" name={`resume-${jobId}`} checked={chosenResume === id} onChange={() => setResume(id)} className="accent-accent" />
                    {label(id)}
                  </label>
                ))}
              </fieldset>
            )}
            {r.cover_letters.length > 0 && (
              <div className="flex items-center gap-2 text-sm">
                <Checkbox id={letterId} checked={letter} onCheckedChange={setLetter} />
                <label htmlFor={letterId}>Attach the reviewed cover letter</label>
              </div>
            )}
            <Button
              variant="primary"
              icon={<MonitorUp />}
              loading={start.isPending}
              onClick={() => chosenResume && start.mutate({ resume_id: chosenResume, cover_letter_id: chosenLetter })}
            >
              Open and fill on my Mac
            </Button>
          </div>
        )
      )}
      {active && <Result assist={active} onStop={() => stop.mutate(active.id)} stopping={stop.isPending} jobTitle={jobTitle} appStatus={appStatus} />}
    </div>
  );
}
