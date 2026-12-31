import { type InfiniteData, useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { keys, type JobPage } from "@/lib/queries";
import type { AppStatus, Application, Job, JobDetail } from "@/lib/types";
import { STATUS_LABEL } from "@/lib/vocab";

export interface StatusInput {
  jobId: string;
  status: AppStatus;
  previous: AppStatus | null;
  note?: string;
  followUpAt?: string | null;
  title?: string;
  /** Show an Undo toast (status moves). Notes and follow-ups don't need one. */
  undoable?: boolean;
  silent?: boolean;
}

function message(input: StatusInput): string {
  const what = input.title ? `“${input.title}”` : "Job";
  switch (input.status) {
    case "shortlisted":
      return `${what} saved`;
    case "skipped":
      return `${what} dismissed`;
    case "new":
      return `${what} restored`;
    default:
      return input.previous === input.status ? "Updated" : `Moved to ${STATUS_LABEL[input.status]}`;
  }
}

/** Change a job's tracker status: optimistic in every list, with Undo and rollback on error. */
export function useSetStatus() {
  const qc = useQueryClient();

  const patchCaches = (jobId: string, status: AppStatus) => {
    const patch = (rows: Job[]) => rows.map((j) => (j.id === jobId ? { ...j, application_status: status } : j));
    // Short lists hold plain rows; the Jobs screen holds pages.
    qc.setQueriesData<Job[] | InfiniteData<JobPage>>({ queryKey: keys.jobsAll }, (data) =>
      !data ? data : Array.isArray(data) ? patch(data) : { ...data, pages: data.pages.map((p) => ({ ...p, items: patch(p.items) })) },
    );
    qc.setQueryData<JobDetail>(keys.job(jobId), (d) =>
      d
        ? {
            ...d,
            job: { ...d.job, application_status: status },
            application: d.application ? { ...d.application, status } : d.application,
          }
        : d,
    );
    qc.setQueryData<Application[]>(keys.applications, (rows) =>
      rows?.map((a) => (a.job_id === jobId ? { ...a, status } : a)),
    );
  };

  const mutation = useMutation({
    mutationFn: (input: StatusInput) =>
      api.post<{ application: Application; changed: boolean }>(`/jobs/${encodeURIComponent(input.jobId)}/status`, {
        status: input.status,
        note: input.note || undefined,
        follow_up_at: input.followUpAt || undefined,
      }),
    onMutate: async (input) => {
      await qc.cancelQueries({ queryKey: keys.jobsAll });
      patchCaches(input.jobId, input.status);
    },
    onError: (err, input) => {
      patchCaches(input.jobId, input.previous ?? "new");
      toast.error("Could not update the job", { description: errorMessage(err) });
    },
    onSuccess: (_data, input) => {
      if (input.silent) return;
      if (input.undoable && input.previous !== input.status) {
        toast.success(message(input), {
          action: {
            label: "Undo",
            onClick: () =>
              mutation.mutate({ jobId: input.jobId, status: input.previous ?? "new", previous: input.status, silent: true }),
          },
        });
      } else {
        toast.success(message(input));
      }
    },
    onSettled: (_d, _e, input) => {
      void qc.invalidateQueries({ queryKey: keys.jobsAll });
      void qc.invalidateQueries({ queryKey: keys.job(input.jobId) });
      void qc.invalidateQueries({ queryKey: ["jobCounts"] });
      void qc.invalidateQueries({ queryKey: keys.applications });
      void qc.invalidateQueries({ queryKey: keys.summary });
    },
  });
  return mutation;
}
