import { useMutation, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { StatusDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CommandLine } from "@/components/ui/command-line";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { FieldError, Input, Label, Textarea } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage } from "@/lib/api";
import { relativeTime } from "@/lib/format";
import { keys, useGmail, useTask } from "@/lib/queries";
import type { GmailStatus, Task } from "@/lib/types";
import type { Tone } from "@/lib/vocab";

const STATUS: Record<string, [string, Tone]> = {
  not_configured: ["Not connected", "neutral"],
  connected: ["Connected", "success"],
  invalid_grant: ["Sign in again", "warning"],
  unreachable: ["Can't reach Gmail, trying again", "warning"],
  disconnected: ["Disconnected", "neutral"],
};

const accountQuery = (g: GmailStatus) => (g.id ? `?account_id=${g.id}` : "");

function FiltersForm({ gmail }: { gmail: GmailStatus }) {
  const qc = useQueryClient();
  const [senders, setSenders] = useState((gmail.filters.senders ?? []).join("\n"));
  const [label, setLabel] = useState(gmail.filters.label ?? "");
  const [days, setDays] = useState(String(gmail.filters.lookback_days ?? 30));
  const list = senders
    .split(/[\n,]/)
    .map((s) => s.trim())
    .filter(Boolean);
  const n = Number(days);
  const daysBad = !Number.isInteger(n) || n < 1 || n > 365;
  const tooMany = list.length > 50;
  const save = useMutation({
    mutationFn: () =>
      api.put<{ gmail: GmailStatus }>(`/integrations/gmail/filters${accountQuery(gmail)}`, {
        senders: list,
        label: label.trim() || null,
        clear_label: !label.trim(),
        lookback_days: n,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.gmail });
      toast.success("Mail filters saved");
    },
    onError: (e) => toast.error("Could not save the filters", { description: errorMessage(e) }),
  });
  return (
    <form className="space-y-3 border-t border-border p-4" onSubmit={(e) => (e.preventDefault(), !daysBad && !tooMany && save.mutate())}>
      <div>
        <Label htmlFor={`gm-senders-${gmail.id}`} hint="One address or domain per line, added to the built-in list of job sites and ATS senders.">
          Extra senders to read
        </Label>
        <Textarea id={`gm-senders-${gmail.id}`} rows={3} value={senders} maxLength={6000} onChange={(e) => setSenders(e.target.value)} placeholder={"careers@acme.com\ngreenhouse.io"} />
        <FieldError>{tooMany ? "At most 50 senders." : null}</FieldError>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <Label htmlFor={`gm-label-${gmail.id}`} hint="Optional. When set, only mail with this Gmail label is read.">
            Label
          </Label>
          <Input id={`gm-label-${gmail.id}`} value={label} maxLength={100} onChange={(e) => setLabel(e.target.value)} placeholder="Job search" />
        </div>
        <div>
          <Label htmlFor={`gm-days-${gmail.id}`} hint="How far back the first sync reads.">
            Look back (days)
          </Label>
          <Input id={`gm-days-${gmail.id}`} type="number" min={1} max={365} value={days} onChange={(e) => setDays(e.target.value)} aria-invalid={daysBad} />
          <FieldError>{daysBad ? "1–365 days." : null}</FieldError>
        </div>
      </div>
      <div className="flex justify-end">
        <Button type="submit" loading={save.isPending} disabled={daysBad || tooMany}>
          Save filters
        </Button>
      </div>
    </form>
  );
}

function AccountCard({ account: g, several }: { account: GmailStatus; several: boolean }) {
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const [filters, setFilters] = useState(false);
  const disconnect = useMutation({
    mutationFn: () => api.del(`/integrations/gmail${accountQuery(g)}`),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.gmail });
      setConfirm(false);
      toast.success("Gmail disconnected", { description: "This mailbox is no longer read. Past suggestions stay." });
    },
    onError: (e) => toast.error("Could not disconnect", { description: errorMessage(e) }),
  });
  const [label, tone] = STATUS[g.status] ?? [g.status.replace(/_/g, " "), "neutral" as Tone];
  const signIn = g.status === "invalid_grant" || g.status === "disconnected";
  return (
    <section aria-label={g.email ?? "Gmail account"} className="border-t border-border">
      <div className="space-y-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h4 className="min-w-0 truncate font-medium text-fg">{g.email ?? "Gmail account"}</h4>
          <span className="inline-flex items-center gap-1.5 text-xs text-muted">
            <StatusDot tone={tone} />
            {label}
          </span>
        </div>
        {g.fingerprint && (
          <dl className="grid grid-cols-[120px_1fr] gap-y-1.5">
            <dt className="text-faint">Last sync</dt>
            <dd className="text-fg">{g.last_sync_at ? `${relativeTime(g.last_sync_at)} · ${g.last_sync_count ?? 0} new` : "Not yet"}</dd>
            <dt className="text-faint">Drafts</dt>
            <dd className="text-fg">{g.can_draft ? "JobRadar can save application emails here" : "Off, this mailbox is read-only"}</dd>
          </dl>
        )}
        {g.last_error && <p className="rounded-sm bg-danger/10 px-3 py-2 text-xs text-danger">{g.last_error}</p>}
        {signIn && <p className="text-muted">{several ? "The other mailboxes keep syncing. " : ""}To use this one again, run the connect command below and pick this account.</p>}
        {g.fingerprint && (
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" aria-expanded={filters} onClick={() => setFilters(!filters)}>
              {filters ? "Hide mail filters" : "Mail filters"}
            </Button>
            <Button size="sm" variant="danger-ghost" onClick={() => setConfirm(true)}>
              Disconnect
            </Button>
          </div>
        )}
      </div>
      {filters && <FiltersForm key={JSON.stringify(g.filters)} gmail={g} />}
      <Dialog open={confirm} onOpenChange={setConfirm}>
        <DialogContent
          title={`Disconnect ${g.email ?? "Gmail"}?`}
          description="The stored Google sign-in is deleted and this mailbox is no longer read. To connect it again you'll need to run the connect command on the Mac."
          footer={
            <>
              <Button variant="ghost" onClick={() => setConfirm(false)}>
                Cancel
              </Button>
              <Button variant="danger" loading={disconnect.isPending} onClick={() => disconnect.mutate()}>
                Disconnect
              </Button>
            </>
          }
        />
      </Dialog>
    </section>
  );
}

export function GmailPanel() {
  const qc = useQueryClient();
  const gmail = useGmail();
  const [taskId, setTaskId] = useState<string | null>(null);
  const task = useTask(taskId);
  const sync = useMutation({
    mutationFn: () => api.post<{ task: Task }>("/integrations/gmail/sync"),
    onSuccess: (r) => setTaskId(r.task.id),
    onError: (e) => toast.error("Could not start a sync", { description: errorMessage(e) }),
  });

  const status = task.data?.status;
  const done = status === "succeeded" || status === "failed";
  const announced = useRef<string | null>(null);
  useEffect(() => {
    if (!taskId || !done || announced.current === taskId) return;
    announced.current = taskId;
    if (status === "succeeded") toast.success("Mail synced");
    else toast.error("Mail sync failed", { description: task.data?.error ?? undefined });
    void qc.invalidateQueries({ queryKey: keys.gmail });
    void qc.invalidateQueries({ queryKey: ["emails"] });
  }, [taskId, done, status, qc, task.data?.error]);

  if (gmail.isPending) return <Skeleton className="h-40" />;
  if (gmail.isError) return <Panel title="Gmail"><p className="p-4 text-sm text-danger">{errorMessage(gmail.error)}</p></Panel>;
  const accounts = gmail.data.filter((a) => a.email);
  const live = accounts.some((a) => a.status === "connected" || a.status === "unreachable");
  const syncing = sync.isPending || (taskId !== null && !done);
  const waiting = accounts[0]?.pending_review ?? 0;

  return (
    <Panel
      title="Gmail"
      action={
        live && (
          <Button size="sm" icon={<RefreshCw />} loading={syncing} onClick={() => sync.mutate()}>
            {syncing ? "Syncing…" : "Sync now"}
          </Button>
        )
      }
    >
      <div className="text-sm">
        <p className="p-4 text-muted">
          Replies from employers and job sites are read to suggest status updates in Applications. JobRadar never sends, deletes or labels mail.
          {waiting > 0 && ` ${waiting} ${waiting === 1 ? "suggestion is" : "suggestions are"} waiting for you.`}
        </p>
        {accounts.map((a) => (
          <AccountCard key={a.id} account={a} several={accounts.length > 1} />
        ))}
        <div className="space-y-2 border-t border-border p-4">
          <p className="text-fg">{accounts.length ? "Add another account, or sign in again, from the Mac's terminal:" : "Connect from the Mac's terminal. It opens Google's sign-in page:"}</p>
          <CommandLine cmd="uv run jobradar gmail connect" />
          <p className="text-fg">To also let JobRadar save application emails as drafts:</p>
          <CommandLine cmd="uv run jobradar gmail connect --drafts" />
          <p className="text-xs text-faint">
            Google words that permission “manage drafts and send emails”. JobRadar has no way to send. Google sign-in has to happen on the computer running the server.
          </p>
        </div>
      </div>
    </Panel>
  );
}
