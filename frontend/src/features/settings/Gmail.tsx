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
  needs_reconnect: ["Needs reconnecting", "warning"],
  disconnected: ["Disconnected", "neutral"],
};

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
      api.put<{ gmail: GmailStatus }>("/integrations/gmail/filters", {
        senders: list,
        label: label.trim() || null,
        clear_label: !label.trim(),
        lookback_days: n,
      }),
    onSuccess: (r) => {
      qc.setQueryData(keys.gmail, r.gmail);
      toast.success("Mail filters saved");
    },
    onError: (e) => toast.error("Could not save the filters", { description: errorMessage(e) }),
  });
  return (
    <form className="space-y-3 border-t border-border p-4" onSubmit={(e) => (e.preventDefault(), !daysBad && !tooMany && save.mutate())}>
      <div>
        <Label htmlFor="gm-senders" hint="One address or domain per line, added to JobRadar's built-in list of job sites and ATS senders.">
          Extra senders to read
        </Label>
        <Textarea id="gm-senders" rows={3} value={senders} maxLength={6000} onChange={(e) => setSenders(e.target.value)} placeholder={"careers@acme.com\ngreenhouse.io"} />
        <FieldError>{tooMany ? "At most 50 senders." : null}</FieldError>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <Label htmlFor="gm-label" hint="Optional. When set, only mail with this Gmail label is read.">
            Label
          </Label>
          <Input id="gm-label" value={label} maxLength={100} onChange={(e) => setLabel(e.target.value)} placeholder="Job search" />
        </div>
        <div>
          <Label htmlFor="gm-days" hint="How far back the first sync reads.">
            Look back (days)
          </Label>
          <Input id="gm-days" type="number" min={1} max={365} value={days} onChange={(e) => setDays(e.target.value)} aria-invalid={daysBad} />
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

export function GmailPanel() {
  const qc = useQueryClient();
  const gmail = useGmail();
  const [taskId, setTaskId] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  const task = useTask(taskId);
  const sync = useMutation({
    mutationFn: () => api.post<{ task: Task }>("/integrations/gmail/sync"),
    onSuccess: (r) => setTaskId(r.task.id),
    onError: (e) => toast.error("Could not start a sync", { description: errorMessage(e) }),
  });
  const disconnect = useMutation({
    mutationFn: () => api.del<{ gmail: GmailStatus }>("/integrations/gmail"),
    onSuccess: (r) => {
      qc.setQueryData(keys.gmail, r.gmail);
      setConfirm(false);
      toast.success("Gmail disconnected", { description: "JobRadar no longer reads your mail. Past suggestions stay." });
    },
    onError: (e) => toast.error("Could not disconnect", { description: errorMessage(e) }),
  });

  const status = task.data?.status;
  const done = status === "succeeded" || status === "failed";
  const announced = useRef<string | null>(null);
  useEffect(() => {
    if (!taskId || !done || announced.current === taskId) return;
    announced.current = taskId;
    if (status === "succeeded") {
      toast.success("Mail synced");
      void qc.invalidateQueries({ queryKey: keys.gmail });
      void qc.invalidateQueries({ queryKey: ["emails"] });
    } else toast.error("Mail sync failed", { description: task.data?.error ?? undefined });
  }, [taskId, done, status, qc, task.data?.error]);

  if (gmail.isPending) return <Skeleton className="h-40" />;
  if (gmail.isError) return <Panel title="Gmail"><p className="p-4 text-sm text-danger">{errorMessage(gmail.error)}</p></Panel>;
  const g = gmail.data;
  const [label, tone] = STATUS[g.status] ?? [g.status.replace(/_/g, " "), "neutral" as Tone];
  const connected = g.status === "connected";
  const syncing = sync.isPending || (taskId !== null && !done);

  return (
    <Panel
      title="Gmail"
      action={
        <span className="inline-flex items-center gap-1.5 text-xs text-muted">
          <StatusDot tone={tone} />
          {label}
        </span>
      }
    >
      <div className="space-y-4 p-4 text-sm">
        <p className="text-muted">
          Read-only. JobRadar reads replies from employers and job sites and suggests status updates in Applications. It never sends, deletes or labels
          mail.
        </p>
        {g.fingerprint && (
          <dl className="grid grid-cols-[120px_1fr] gap-y-1.5">
            <dt className="text-faint">Mailbox</dt>
            <dd className="truncate text-fg">{g.email ?? "—"}</dd>
            <dt className="text-faint">Last sync</dt>
            <dd className="text-fg">
              {g.last_sync_at ? `${relativeTime(g.last_sync_at)} · ${g.last_sync_count ?? 0} new` : "Not yet"}
            </dd>
            <dt className="text-faint">Waiting for you</dt>
            <dd className="text-fg">{g.pending_review} suggestions</dd>
          </dl>
        )}
        {g.last_error && <p className="rounded-sm bg-danger/10 px-3 py-2 text-xs text-danger">{g.last_error}</p>}
        {!connected && (
          <div>
            <p className="text-fg">{g.fingerprint ? "Sign in to Google again from the Mac's terminal:" : "Connect from the Mac's terminal. It opens Google's sign-in page:"}</p>
            <CommandLine cmd="uv run jobradar gmail connect" />
            <p className="mt-1.5 text-xs text-faint">Google sign-in has to happen on the computer running JobRadar, so it isn't available from this page.</p>
          </div>
        )}
        {connected && (
          <div className="flex flex-wrap gap-2">
            <Button icon={<RefreshCw />} loading={syncing} onClick={() => sync.mutate()}>
              {syncing ? "Syncing…" : "Sync now"}
            </Button>
            <Button variant="danger-ghost" onClick={() => setConfirm(true)}>
              Disconnect Gmail
            </Button>
          </div>
        )}
      </div>
      {g.fingerprint && <FiltersForm key={JSON.stringify(g.filters)} gmail={g} />}
      <Dialog open={confirm} onOpenChange={setConfirm}>
        <DialogContent
          title="Disconnect Gmail?"
          description="JobRadar deletes its stored Google sign-in and stops reading mail. To connect again you'll need to run the connect command on the Mac."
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
    </Panel>
  );
}
