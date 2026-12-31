import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, CheckCheck, Inbox as InboxIcon, Mail, Settings, Undo2, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { NativeSelect } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage } from "@/lib/api";
import { relativeTime } from "@/lib/format";
import { keys, useEmails, useGmail } from "@/lib/queries";
import type { Email } from "@/lib/types";
import { EMAIL_KIND_LABEL, STATUS_LABEL } from "@/lib/vocab";

export type InboxView = "action" | "review" | "processed";

/** Categories you can move an email to (JR-P1-02). Promotional and other are not shown. */
export const CORRECTABLE = Object.keys(EMAIL_KIND_LABEL).filter((k) => k !== "other" && k !== "promotional");

/** One line on what already happened to an email, or null. */
export function outcome(email: Email): string | null {
  if (email.review_state === "auto" && email.auto_status) {
    const was = email.previous_status ? ` (was ${STATUS_LABEL[email.previous_status]})` : "";
    return `Set to ${STATUS_LABEL[email.auto_status]} automatically${was}`;
  }
  if (email.review_state === "accepted") return "You applied this update";
  if (email.review_state === "dismissed") return "You dismissed this";
  if (email.action_done_at) return "Marked done";
  return null;
}

function useEmailCall(id: string, path: string, ok: string, refresh: () => void) {
  return useMutation({
    mutationFn: () => api.post(`/emails/${id}/${path}`, {}),
    onSuccess: () => {
      toast(ok);
      refresh();
    },
    onError: (e) => toast.error("That didn't work", { description: errorMessage(e) }),
  });
}

function EmailRow({ email }: { email: Email }) {
  const qc = useQueryClient();
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["emails"] });
    void qc.invalidateQueries({ queryKey: keys.applications });
    void qc.invalidateQueries({ queryKey: keys.jobsAll });
  };
  const accept = useEmailCall(email.id, "accept", email.suggested_status ? `Moved to ${STATUS_LABEL[email.suggested_status]}` : "Accepted", refresh);
  const dismiss = useEmailCall(email.id, "dismiss", "Dismissed", refresh);
  const undo = useEmailCall(email.id, "undo", "Undone. It now waits for your decision.", refresh);
  const done = useEmailCall(email.id, "done", "Marked done", refresh);
  const kind = useMutation({
    mutationFn: (k: string) => api.post(`/emails/${email.id}/kind`, { kind: k }),
    onSuccess: () => {
      toast("Category changed");
      refresh();
    },
    onError: (e) => toast.error("Could not change the category", { description: errorMessage(e) }),
  });
  const note = outcome(email);

  return (
    <li className="flex flex-col gap-3 px-4 py-4 sm:flex-row sm:items-start">
      <Mail className="mt-0.5 hidden size-4 shrink-0 text-muted sm:block" aria-hidden />
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={email.view === "action" ? "warning" : "accent"}>{EMAIL_KIND_LABEL[email.kind] ?? email.kind}</Badge>
          {email.kind_source === "you" && <span className="text-xs text-faint">(you set this)</span>}
          <span className="text-xs text-faint">
            {email.sender_domain} · {relativeTime(email.received_at)} · {email.confidence} confidence
          </span>
        </div>
        <p className="truncate text-sm font-medium text-fg">{email.subject}</p>
        <p className="text-sm text-muted">
          {email.job_title ? (
            <>
              About <Link to={`/jobs/${email.job_id}`} className="text-fg hover:underline">{email.job_title}</Link>
              {email.company_name ? ` at ${email.company_name}` : ""}
            </>
          ) : (
            <>No job matched{email.company_name ? ` at ${email.company_name}` : email.company_hint ? ` (mentions ${email.company_hint})` : ""}.</>
          )}
          {email.view === "review" && email.suggested_status && (
            <>
              {" "}
              · suggests <span className="text-fg">{STATUS_LABEL[email.suggested_status]}</span>
            </>
          )}
        </p>
        {note && <p className="text-xs text-muted">{note}</p>}
        {email.evidence.length > 0 && <p className="text-xs text-faint italic">“{email.evidence[0]}”</p>}
      </div>
      <div className="flex shrink-0 flex-wrap items-center gap-2">
        {email.review_state !== "auto" && (
          <NativeSelect
            aria-label="Change category"
            value=""
            onChange={(e) => e.target.value && kind.mutate(e.target.value)}
            className="h-7 w-36 text-xs"
          >
            <option value="">Change category…</option>
            {CORRECTABLE.filter((k) => k !== email.kind).map((k) => (
              <option key={k} value={k}>
                {EMAIL_KIND_LABEL[k]}
              </option>
            ))}
          </NativeSelect>
        )}
        {email.view === "review" && (
          <>
            <Button variant="ghost" size="sm" icon={<X />} loading={dismiss.isPending} onClick={() => dismiss.mutate()}>
              Dismiss
            </Button>
            <Button
              variant="primary"
              size="sm"
              icon={<Check />}
              loading={accept.isPending}
              disabled={!email.job_id || !email.suggested_status}
              title={!email.job_id ? "No job matched yet: pick one from the job's page" : undefined}
              onClick={() => accept.mutate()}
            >
              {email.suggested_status ? `Move to ${STATUS_LABEL[email.suggested_status]}` : "Accept"}
            </Button>
          </>
        )}
        {email.view === "action" && (
          <Button variant="primary" size="sm" icon={<CheckCheck />} loading={done.isPending} onClick={() => done.mutate()}>
            Mark done
          </Button>
        )}
        {email.review_state === "auto" && (
          <Button variant="ghost" size="sm" icon={<Undo2 />} loading={undo.isPending} onClick={() => undo.mutate()}>
            Undo
          </Button>
        )}
      </div>
    </li>
  );
}

const EMPTY: Record<InboxView, { title: string; body: string }> = {
  action: { title: "Nothing needs your action", body: "Interview invites, tests and requests for details appear here." },
  review: { title: "Nothing to review", body: "Status changes JobRadar couldn't make safely by itself wait here for you." },
  processed: { title: "Nothing processed yet", body: "Updates made automatically, and emails kept for the record, appear here." },
};

export function Inbox() {
  const action = useEmails("action");
  const review = useEmails("review");
  const processed = useEmails("processed");
  const gmail = useGmail();
  const [chosen, setView] = useState<InboxView | null>(null);
  const view: InboxView = chosen ?? ((action.data?.length ?? 0) > 0 ? "action" : (review.data?.length ?? 0) > 0 ? "review" : "processed");
  const lists = { action, review, processed };
  const current = lists[view];

  if (action.isPending || review.isPending) return <div className="space-y-3 p-4">{Array.from({ length: 3 }, (_, i) => <Skeleton key={i} className="h-20" />)}</div>;
  const total = (action.data?.length ?? 0) + (review.data?.length ?? 0) + (processed.data?.length ?? 0);
  if (gmail.data && !gmail.data.some((a) => a.status === "connected" || a.status === "unreachable") && total === 0)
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
        Connect Gmail (read-only) to sort employer replies and update your applications.
      </EmptyState>
    );
  return (
    <div className="space-y-3 p-4">
      <Segmented<InboxView>
        label="Email view"
        value={view}
        onChange={setView}
        options={[
          { value: "action", label: "Needs your action", count: action.data?.length },
          { value: "review", label: "Needs review", count: review.data?.length },
          { value: "processed", label: "Processed", count: processed.data?.length },
        ]}
      />
      {(current.data ?? []).length === 0 ? (
        <EmptyState icon={InboxIcon} title={EMPTY[view].title}>
          {EMPTY[view].body}
        </EmptyState>
      ) : (
        <ul className="divide-y divide-border rounded-md border border-border bg-surface-1">
          {current.data?.map((e) => <EmailRow key={e.id} email={e} />)}
        </ul>
      )}
    </div>
  );
}
