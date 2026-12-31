import { Copy, ExternalLink, FileDown, MailCheck, Pencil } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { FieldError, Input, Label, NativeSelect, Textarea } from "@/components/ui/input";
import { downloadUrl } from "@/lib/api";
import { relativeTime } from "@/lib/format";
import type { ApplicationReview, EmailDraft } from "@/lib/types";
import { draftsUrl, emailAsText, emailProblem } from "./applicationReview";

export interface EmailChanges {
  to?: string;
  subject?: string | null;
  body?: string | null;
}

interface Props {
  review: ApplicationReview;
  email: EmailDraft;
  saving: boolean;
  approving: boolean;
  onChange: (changes: EmailChanges, done?: () => void) => void;
  onApprove: () => void;
}

/** JR-P3-01 part 2: the email this posting asks for. It becomes a Gmail draft or text to copy; the user sends it. */
export function ApplicationEmail({ review, email, saving, approving, onChange, onApprove }: Props) {
  const [editing, setEditing] = useState(false);
  const chosen = email.addresses.find((a) => a.email === email.to);
  const canDraft = email.accounts.length > 0;
  const saved = email.draft_in && email.draft_current;
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(emailAsText(email));
      toast.success("Email copied", { description: "Attach your resume before you send it." });
    } catch {
      toast.error("Could not copy. Select the text instead.");
    }
  };

  return (
    <div className="space-y-4">
      <section className="rounded-md border border-border">
        <dl className="divide-y divide-border">
          <Line label="To">
            {email.addresses.length > 1 ? (
              <NativeSelect aria-label="Send to" value={email.to} disabled={saving} onChange={(e) => onChange({ to: e.target.value })}>
                {email.addresses.map((a) => (
                  <option key={a.email}>{a.email}</option>
                ))}
              </NativeSelect>
            ) : (
              <span className="text-fg">{email.to}</span>
            )}
            {chosen && <p className="mt-1 text-xs text-faint">{chosen.why}</p>}
            {chosen?.context && <p className="mt-1 text-xs text-muted">“{chosen.context}”</p>}
            {chosen?.warning && <p className="mt-1 text-xs text-warning">{chosen.warning}</p>}
          </Line>
          {!editing && (
            <>
              <Line label="Subject">{email.subject}</Line>
              <Line label="Attached">
                {email.attachment && review.resume_id ? (
                  <a href={downloadUrl(review.resume_id)} className="inline-flex items-center gap-1.5 text-accent hover:underline">
                    <FileDown className="size-3.5" aria-hidden /> {email.attachment}
                  </a>
                ) : (
                  <span className="text-muted">No reviewed resume yet</span>
                )}
              </Line>
              <Line label="Message">
                <p className="whitespace-pre-line">{email.body}</p>
              </Line>
            </>
          )}
        </dl>
        {editing ? (
          <Editor email={email} saving={saving} onCancel={() => setEditing(false)} onSave={(c) => onChange(c, () => setEditing(false))} />
        ) : (
          <div className="flex flex-wrap gap-2 border-t border-border p-2">
            <Button size="sm" variant="ghost" icon={<Pencil />} onClick={() => setEditing(true)}>
              Change the wording
            </Button>
            <Button size="sm" variant="ghost" icon={<Copy />} onClick={() => void copy()}>
              Copy the email
            </Button>
          </div>
        )}
      </section>

      {review.blockers.map((b) => (
        <p key={b} className="text-warning">
          {b}
        </p>
      ))}

      {email.draft_in && (
        <p className="flex items-start gap-1.5 text-fg">
          <MailCheck className="mt-0.5 size-4 shrink-0 text-success" aria-hidden />
          <span>
            {saved ? "This email is" : "An earlier version is"} in the Drafts folder of {email.draft_in}, saved {relativeTime(email.draft_saved_at)}. It has not been sent.{" "}
            <a href={draftsUrl(email.draft_in)} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 text-accent hover:underline">
              Open Gmail drafts <ExternalLink className="size-3.5" aria-hidden />
            </a>
          </span>
        </p>
      )}

      {canDraft ? (
        <div className="space-y-2">
          {!saved && (
            <Button variant="primary" icon={<MailCheck />} disabled={review.blockers.length > 0 || editing || saving} loading={approving} onClick={onApprove}>
              {email.draft_in ? "Approve and replace the draft" : "Approve and save as a Gmail draft"}
            </Button>
          )}
          <p className="text-xs text-faint">JobRadar puts it in your Drafts with the resume attached. It never sends email: you check it in Gmail and press Send yourself.</p>
        </div>
      ) : (
        <p className="text-muted">
          Copy this email into your mail app and attach your resume. To get it as a ready Gmail draft instead, run{" "}
          <code className="rounded-sm bg-surface-2 px-1 font-mono text-xs text-fg">uv run jobradar gmail connect --drafts</code> on your Mac once.
        </p>
      )}
    </div>
  );
}

function Editor({ email, saving, onSave, onCancel }: { email: EmailDraft; saving: boolean; onSave: (c: EmailChanges) => void; onCancel: () => void }) {
  const [subject, setSubject] = useState(email.subject);
  const [body, setBody] = useState(email.body);
  const problem = emailProblem(subject, body);
  return (
    <form
      className="space-y-3 border-t border-border p-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (!problem) onSave({ subject: subject.trim(), body: body.trim() });
      }}
    >
      <div>
        <Label htmlFor="ae-subject">Subject</Label>
        <Input id="ae-subject" value={subject} maxLength={200} onChange={(e) => setSubject(e.target.value)} />
      </div>
      <div>
        <Label htmlFor="ae-body">Message</Label>
        <Textarea id="ae-body" rows={14} value={body} maxLength={10000} onChange={(e) => setBody(e.target.value)} />
        <FieldError>{problem}</FieldError>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" loading={saving} disabled={!!problem}>
          Save wording
        </Button>
        {email.edited && (
          <Button size="sm" variant="ghost" onClick={() => onSave({ subject: null, body: null })}>
            Go back to the prepared text
          </Button>
        )}
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function Line({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-1 px-3 py-2 sm:grid-cols-[90px_minmax(0,1fr)] sm:gap-4">
      <dt className="text-muted">{label}</dt>
      <dd className="min-w-0 break-words text-fg">{children}</dd>
    </div>
  );
}
