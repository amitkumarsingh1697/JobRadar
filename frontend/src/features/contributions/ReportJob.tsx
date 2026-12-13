import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { FieldError, Label, NativeSelect, Textarea } from "@/components/ui/input";
import { errorMessage, v2 } from "@/lib/api";
import { REPORT_KINDS, reportProblem, type ReportKind } from "./api";

/** API-JOB-12: tell the team a job's details are wrong (SaaS). */
export function ReportJobDialog({ jobId, open, onOpenChange }: { jobId: string; open: boolean; onOpenChange: (v: boolean) => void }) {
  const [kind, setKind] = useState<ReportKind | "">("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const problem = reportProblem(kind, note);
  const send = useMutation({
    mutationFn: () => v2.post(`/jobs/${encodeURIComponent(jobId)}/reports`, { kind, note: note.trim() || null }),
    onSuccess: () => {
      toast.success("Thanks for the report. We'll check it and tell you in your inbox.");
      setKind("");
      setNote("");
      onOpenChange(false);
    },
    onError: (e) => setError(errorMessage(e)),
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        title="Report a problem with this job"
        description="Reports go to the JobRadar team, not to the employer."
        footer={
          <>
            <Button variant="ghost" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={!!problem} loading={send.isPending} onClick={() => (setError(null), send.mutate())}>
              Send report
            </Button>
          </>
        }
      >
        <form className="space-y-3" onSubmit={(e) => (e.preventDefault(), !problem && send.mutate())}>
          <div>
            <Label htmlFor="rp-kind">What is wrong</Label>
            <NativeSelect id="rp-kind" value={kind} onChange={(e) => setKind(e.target.value as ReportKind | "")}>
              <option value="">Choose…</option>
              {REPORT_KINDS.map((k) => (
                <option key={k.value} value={k.value}>
                  {k.label}
                </option>
              ))}
            </NativeSelect>
          </div>
          <div>
            <Label htmlFor="rp-note" hint={kind === "other" ? "required" : "optional"}>
              Details
            </Label>
            <Textarea id="rp-note" value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} className="min-h-20" placeholder="What should it say instead?" />
          </div>
          <FieldError>{error}</FieldError>
        </form>
      </DialogContent>
    </Dialog>
  );
}
