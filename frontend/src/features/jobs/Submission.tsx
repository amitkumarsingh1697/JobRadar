import { useMutation, useQueryClient } from "@tanstack/react-query";
import { MailCheck, Pencil, Send } from "lucide-react";
import { useId, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input, Label, NativeSelect } from "@/components/ui/input";
import { errorMessage, v2 } from "@/lib/api";
import { shortDate } from "@/lib/format";
import { keys } from "@/lib/queries";
import type { Application, AppliedVia } from "@/lib/types";
import { dateInput, submittedAt, VIA_LABEL } from "./applicationReview";

/** What the user says they sent: when, how and the confirmation number. */
export function Submission({ jobId, app, defaultVia = "form", startOpen = false }: { jobId: string; app: Application | null; defaultVia?: AppliedVia; startOpen?: boolean }) {
  const qc = useQueryClient();
  const id = useId();
  const [open, setOpen] = useState(startOpen);
  const [day, setDay] = useState(() => dateInput(app?.applied_at ? new Date(app.applied_at) : new Date()));
  const [via, setVia] = useState<AppliedVia>(app?.applied_via ?? defaultVia);
  const [reference, setReference] = useState(app?.applied_reference ?? "");
  const save = useMutation({
    mutationFn: () => {
      const unchanged = app?.applied_at && day === dateInput(new Date(app.applied_at));
      const at = unchanged ? app.applied_at : submittedAt(day, new Date());
      if (!at) throw new Error("Pick the day you applied, today or earlier.");
      return v2.post(`/jobs/${encodeURIComponent(jobId)}/submission`, { applied_at: at, via, reference });
    },
    onSuccess: async () => {
      setOpen(false);
      toast.success("Application recorded.");
      await qc.invalidateQueries({ queryKey: keys.job(jobId) }); // before the list, which may drop this job
      await Promise.all([keys.applications, keys.jobsAll].map((queryKey) => qc.invalidateQueries({ queryKey })));
    },
    onError: (e) => toast.error("Could not record it", { description: errorMessage(e) }),
  });

  if (!open)
    return app?.applied_at ? (
      <div className="flex flex-wrap items-start justify-between gap-2 rounded-md border border-border p-3 text-sm">
        <div className="space-y-1">
          <p className="text-fg">
            You applied on {shortDate(app.applied_at)}
            {app.applied_via && ` · ${VIA_LABEL[app.applied_via]}`}
            {app.applied_reference && ` · ${app.applied_reference}`}
          </p>
          {app.acknowledgement && (
            <p className="flex items-center gap-1.5 text-muted">
              <MailCheck className="size-4 shrink-0 text-success" aria-hidden />
              {app.acknowledgement.sender} confirmed it by email on {shortDate(app.acknowledgement.received_at)}
            </p>
          )}
        </div>
        <Button variant="ghost" size="sm" icon={<Pencil />} onClick={() => setOpen(true)}>
          Edit
        </Button>
      </div>
    ) : (
      <Button icon={<Send />} onClick={() => setOpen(true)}>
        I applied for this job
      </Button>
    );

  return (
    <form
      className="space-y-3 rounded-md border border-border p-3"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <div className="grid gap-3 sm:grid-cols-3">
        <div>
          <Label htmlFor={`${id}-day`}>Applied on</Label>
          <Input id={`${id}-day`} type="date" value={day} max={dateInput(new Date())} onChange={(e) => setDay(e.target.value)} />
        </div>
        <div>
          <Label htmlFor={`${id}-via`}>How</Label>
          <NativeSelect id={`${id}-via`} value={via} onChange={(e) => setVia(e.target.value as AppliedVia)}>
            {Object.entries(VIA_LABEL).map(([k, label]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </NativeSelect>
        </div>
        <div>
          <Label htmlFor={`${id}-ref`}>Confirmation number</Label>
          <Input id={`${id}-ref`} value={reference} maxLength={200} placeholder="Optional" onChange={(e) => setReference(e.target.value)} />
        </div>
      </div>
      <div className="flex gap-2">
        <Button type="submit" size="sm" loading={save.isPending}>
          Save
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
