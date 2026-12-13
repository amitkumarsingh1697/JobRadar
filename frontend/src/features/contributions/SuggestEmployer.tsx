import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { FieldError, Input, Label, Textarea } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { errorMessage, v2 } from "@/lib/api";
import { relativeTime } from "@/lib/format";
import { SUGGESTION_STATUS_LABEL, SUGGESTIONS_KEY, useMySuggestions, type Suggestion } from "./api";

/** API-EMP-05: ask the team to add an employer (SaaS). */
export function SuggestEmployerDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const send = useMutation({
    mutationFn: () => v2.post("/employer-suggestions", { name: name.trim(), url: url.trim() || null, note: note.trim() || null }),
    onSuccess: () => {
      toast.success("Thanks. We'll review it and let you know in your inbox.");
      void qc.invalidateQueries({ queryKey: SUGGESTIONS_KEY });
      setName("");
      setUrl("");
      setNote("");
      onOpenChange(false);
    },
    onError: (e) => setError(errorMessage(e)),
  });
  const urlOk = !url.trim() || /^https?:\/\/\S+\.\S+/.test(url.trim());
  const valid = name.trim().length > 0 && urlOk;
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        title="Suggest an employer"
        description="Tell us about a company we don't search yet. We review every suggestion before adding it."
        footer={
          <>
            <Button variant="ghost" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={!valid} loading={send.isPending} onClick={() => (setError(null), send.mutate())}>
              Send suggestion
            </Button>
          </>
        }
      >
        <form className="space-y-3" onSubmit={(e) => (e.preventDefault(), valid && send.mutate())}>
          <div>
            <Label htmlFor="sg-name">Company name</Label>
            <Input id="sg-name" value={name} maxLength={200} autoFocus onChange={(e) => setName(e.target.value)} placeholder="Acme Technologies" />
          </div>
          <div>
            <Label htmlFor="sg-url" hint="optional, helps us add it faster">
              Careers page link
            </Label>
            <Input id="sg-url" type="url" value={url} maxLength={2000} onChange={(e) => setUrl(e.target.value)} placeholder="https://jobs.lever.co/acme" aria-invalid={!urlOk} />
            {!urlOk && <FieldError>Use a full link that starts with https://</FieldError>}
          </div>
          <div>
            <Label htmlFor="sg-note" hint="optional">
              Why this company
            </Label>
            <Textarea id="sg-note" value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} className="min-h-16" />
          </div>
          <FieldError>{error}</FieldError>
        </form>
      </DialogContent>
    </Dialog>
  );
}

const TONE: Record<Suggestion["status"], "neutral" | "success" | "danger" | "accent"> = {
  pending: "neutral",
  accepted: "success",
  duplicate: "accent",
  rejected: "danger",
};

/** API-EMP-06: what happened to my suggestions. Hidden until there is one. */
export function MySuggestions() {
  const list = useMySuggestions(true);
  if (!list.data?.length) return null;
  return (
    <Panel title="Your suggestions" bodyClassName="p-0 text-sm">
      <ul className="divide-y divide-border">
        {list.data.map((s) => (
          <li key={s.id} className="flex flex-wrap items-start justify-between gap-3 px-4 py-2.5">
            <div className="min-w-0">
              <p className="text-fg">{s.employer_name_linked ?? s.employer_name}</p>
              <p className="text-xs text-faint">
                Sent {relativeTime(s.created_at)}
                {s.review_note ? ` · ${s.review_note}` : ""}
              </p>
            </div>
            <Badge tone={TONE[s.status]}>{SUGGESTION_STATUS_LABEL[s.status]}</Badge>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
