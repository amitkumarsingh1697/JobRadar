import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, Inbox as InboxIcon, Mail, Settings, X } from "lucide-react";
import { Link } from "react-router";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage } from "@/lib/api";
import { relativeTime } from "@/lib/format";
import { keys, useGmail, usePendingEmails } from "@/lib/queries";
import type { Email } from "@/lib/types";
import { EMAIL_KIND_LABEL, STATUS_LABEL } from "@/lib/vocab";

function EmailRow({ email }: { email: Email }) {
  const qc = useQueryClient();
  const done = () => {
    void qc.invalidateQueries({ queryKey: ["emails"] });
    void qc.invalidateQueries({ queryKey: keys.applications });
    void qc.invalidateQueries({ queryKey: keys.jobsAll });
  };
  const accept = useMutation({
    mutationFn: () => api.post(`/emails/${email.id}/accept`, {}),
    onSuccess: () => {
      toast.success(email.suggested_status ? `Moved to ${STATUS_LABEL[email.suggested_status]}` : "Accepted");
      done();
    },
    onError: (e) => toast.error("Could not apply the update", { description: errorMessage(e) }),
  });
  const dismiss = useMutation({
    mutationFn: () => api.post(`/emails/${email.id}/dismiss`),
    onSuccess: () => {
      toast("Dismissed");
      done();
    },
    onError: (e) => toast.error("Could not dismiss", { description: errorMessage(e) }),
  });
  return (
    <li className="flex flex-col gap-3 px-4 py-4 sm:flex-row sm:items-start">
      <Mail className="mt-0.5 hidden size-4 shrink-0 text-muted sm:block" aria-hidden />
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="accent">{EMAIL_KIND_LABEL[email.kind] ?? email.kind}</Badge>
          <span className="text-xs text-faint">
            {email.sender_domain} · {relativeTime(email.received_at)} · {email.confidence} confidence
          </span>
        </div>
        <p className="truncate text-sm font-medium text-fg">{email.subject}</p>
        <p className="text-sm text-muted">
          {email.job_title ? (
            <>
              Matches <Link to={`/jobs/${email.job_id}`} className="text-fg hover:underline">{email.job_title}</Link>
              {email.company_name ? ` at ${email.company_name}` : ""}
            </>
          ) : (
            <>No tracked job matched{email.company_hint ? ` (mentions ${email.company_hint})` : ""}.</>
          )}
          {email.suggested_status && <> · suggests <span className="text-fg">{STATUS_LABEL[email.suggested_status]}</span></>}
        </p>
        {email.evidence.length > 0 && <p className="text-xs text-faint italic">“{email.evidence[0]}”</p>}
      </div>
      <div className="flex shrink-0 gap-2">
        <Button variant="ghost" size="sm" icon={<X />} loading={dismiss.isPending} onClick={() => dismiss.mutate()}>
          Dismiss
        </Button>
        <Button
          variant="primary"
          size="sm"
          icon={<Check />}
          loading={accept.isPending}
          disabled={!email.job_id || !email.suggested_status}
          onClick={() => accept.mutate()}
        >
          {email.suggested_status ? `Move to ${STATUS_LABEL[email.suggested_status]}` : "Accept"}
        </Button>
      </div>
    </li>
  );
}

export function Inbox() {
  const emails = usePendingEmails();
  const gmail = useGmail();
  if (emails.isPending) return <div className="space-y-3 p-4">{Array.from({ length: 3 }, (_, i) => <Skeleton key={i} className="h-20" />)}</div>;
  if (gmail.data && gmail.data.status !== "connected" && (emails.data ?? []).length === 0)
    return (
      <EmptyState
        icon={Mail}
        title="Gmail isn't connected"
        action={
          <Button asChild variant="secondary">
            <Link to="/settings/integrations">
              <Settings /> Set up Gmail
            </Link>
          </Button>
        }
      >
        Connect Gmail (read-only) and JobRadar will suggest updates when employers reply.
      </EmptyState>
    );
  if ((emails.data ?? []).length === 0)
    return (
      <EmptyState icon={InboxIcon} title="Nothing to review">
        Emails that suggest an application update appear here. You decide every change.
      </EmptyState>
    );
  return (
    <div className="p-4">
      <ul className="divide-y divide-border rounded-md border border-border bg-surface-1">
        {emails.data?.map((e) => <EmailRow key={e.id} email={e} />)}
      </ul>
    </div>
  );
}
