import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { keys, useTask } from "@/lib/queries";
import type { MaterialKind, Task } from "@/lib/types";
import { KIND_LABEL } from "@/lib/vocab";

/** Start generating a resume or cover letter on the server and follow the task to the end. */
export function useGenerateMaterial(jobId: string) {
  const qc = useQueryClient();
  const [task, setTask] = useState<{ id: string; kind: MaterialKind } | null>(null);
  const poll = useTask(task?.id ?? null);

  const start = useMutation({
    mutationFn: ({ kind, force }: { kind: MaterialKind; force?: boolean }) =>
      api.post<{ task: Task }>(`/jobs/${encodeURIComponent(jobId)}/materials`, { kind, force: !!force }).then((r) => ({ task: r.task, kind })),
    onSuccess: ({ task: t, kind }) => {
      setTask({ id: t.id, kind });
      toast(`Generating ${KIND_LABEL[kind].toLowerCase()}…`, { description: "This runs on your Mac with the local model. You can keep working." });
    },
    onError: (err) => toast.error("Could not start", { description: errorMessage(err) }),
  });

  const status = poll.data?.status;
  const finished = status === "succeeded" || status === "failed";
  const announced = useRef<string | null>(null);
  useEffect(() => {
    if (!task || !finished || announced.current === task.id) return;
    announced.current = task.id;
    if (status === "succeeded") {
      toast.success(`${KIND_LABEL[task.kind]} ready`);
      void qc.invalidateQueries({ queryKey: keys.job(jobId) });
      void qc.invalidateQueries({ queryKey: keys.materials });
    } else {
      toast.error(`${KIND_LABEL[task.kind]} failed`, { description: poll.data?.error ?? undefined });
    }
  }, [status, finished, task, jobId, qc, poll.data?.error]);

  return {
    generate: (kind: MaterialKind, force = false) => start.mutate({ kind, force }),
    busyKind: start.isPending ? (start.variables?.kind ?? null) : task && !finished ? task.kind : null,
  };
}
