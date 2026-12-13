import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage } from "@/lib/api";
import { relativeTime } from "@/lib/format";
import { useCapabilities } from "@/lib/queries";

interface Overview {
  users: Record<string, number>;
  tasks: { open: Record<string, number>; last_24h: Record<string, number>; needs_attention: number; queue_lag_seconds: number };
  maintenance: { kind: string; status: string | null; finished_at: string | null }[];
}
interface TaskRow {
  id: string;
  queue: string;
  kind: string;
  status: string;
  attempts: number;
  max_attempts: number;
  last_error: string | null;
  created_at: string;
  finished_at: string | null;
}
interface UserRow {
  id: string;
  email: string;
  status: string;
  role: string;
  created_at: string;
  last_seen_at: string | null;
}
interface AuditRow {
  id: number;
  at: string;
  actor_kind: string;
  action: string;
  target_type: string | null;
  target_id: string | null;
}

const MAINT: Record<string, string> = {
  "maintenance.digests": "Saved-search alerts",
  "maintenance.account_upkeep": "Exports and account deletion",
  "maintenance.fx_fetch": "Exchange rates",
  "maintenance.shadow_compare": "Lifecycle comparison",
};

/** "12 s", "4 min", "2 h" for the queue lag. */
export function lag(seconds: number): string {
  if (seconds < 60) return `${seconds} s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} min`;
  return `${Math.round(seconds / 3600)} h`;
}

function Stat({ label, value, tone }: { label: string; value: string | number; tone?: "danger" | "warning" }) {
  return (
    <div className="rounded-md border border-border bg-surface-1 px-3 py-2.5">
      <p className="text-xs text-faint">{label}</p>
      <p className={`text-lg font-semibold ${tone === "danger" ? "text-danger" : tone === "warning" ? "text-warning" : "text-fg"}`}>{value}</p>
    </div>
  );
}

function Tasks() {
  const qc = useQueryClient();
  const tasks = useQuery({ queryKey: ["admin", "tasks"], queryFn: () => api.get<{ items: TaskRow[] }>("/admin/tasks").then((r) => r.items) });
  const [busy, setBusy] = useState<string | null>(null);
  const retry = async (t: TaskRow) => {
    setBusy(t.id);
    try {
      await api.post(`/admin/tasks/${encodeURIComponent(t.id)}/retry`);
      await qc.invalidateQueries({ queryKey: ["admin"] });
      toast.success("Queued again. It runs on the worker's next tick.");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };
  return (
    <Panel title="Failed background tasks" bodyClassName="p-0 text-sm">
      {tasks.isPending ? (
        <Skeleton className="m-4 h-16" />
      ) : !tasks.data?.length ? (
        <p className="p-4 text-muted">Nothing failed. Every background task finished or is still queued.</p>
      ) : (
        <ul className="divide-y divide-border">
          {tasks.data.map((t) => (
            <li key={t.id} className="flex flex-wrap items-start justify-between gap-3 px-4 py-3">
              <div className="min-w-0">
                <p className="flex items-center gap-2 text-fg">
                  {MAINT[t.kind] ?? t.kind}
                  <Badge tone="danger">{t.status}</Badge>
                </p>
                <p className="text-xs text-faint">
                  {t.attempts} of {t.max_attempts} attempts · {relativeTime(t.finished_at ?? t.created_at)}
                </p>
                {t.last_error && <p className="mt-1 max-w-[60ch] truncate font-mono text-xs text-muted">{t.last_error}</p>}
              </div>
              <Button size="sm" loading={busy === t.id} onClick={() => void retry(t)}>
                Retry
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function Users() {
  const qc = useQueryClient();
  const [email, setEmail] = useState("");
  const users = useQuery({
    queryKey: ["admin", "users", email],
    queryFn: () => api.get<{ items: UserRow[] }>("/admin/users", { email: email || undefined, limit: 50 }).then((r) => r.items),
  });
  const [busy, setBusy] = useState<string | null>(null);
  const act = async (u: UserRow, action: "suspend" | "reinstate") => {
    setBusy(u.id);
    try {
      await api.post(`/admin/users/${encodeURIComponent(u.id)}/${action}`);
      await qc.invalidateQueries({ queryKey: ["admin"] });
      toast.success(action === "suspend" ? `Suspended ${u.email}. Their sessions ended.` : `Reinstated ${u.email}.`);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };
  return (
    <Panel title="Accounts" bodyClassName="space-y-3 p-4 text-sm">
      <Input aria-label="Find by email" placeholder="Find by email" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={120} className="max-w-xs" />
      {users.isPending ? (
        <Skeleton className="h-16" />
      ) : (
        <ul className="divide-y divide-border rounded-md border border-border">
          {(users.data ?? []).map((u) => (
            <li key={u.id} className="flex flex-wrap items-center justify-between gap-3 px-3 py-2">
              <div>
                <p className="flex items-center gap-2 text-fg">
                  {u.email}
                  {u.role === "admin" && <Badge tone="accent">admin</Badge>}
                  {u.status !== "active" && <Badge tone={u.status === "suspended" ? "danger" : "neutral"}>{u.status.replace(/_/g, " ")}</Badge>}
                </p>
                <p className="text-xs text-faint">
                  Joined {relativeTime(u.created_at)} · last seen {u.last_seen_at ? relativeTime(u.last_seen_at) : "never"}
                </p>
              </div>
              {u.role !== "admin" &&
                (u.status === "suspended" ? (
                  <Button size="sm" loading={busy === u.id} onClick={() => void act(u, "reinstate")}>
                    Reinstate
                  </Button>
                ) : u.status !== "deleted" && u.status !== "deletion_requested" ? (
                  <Button size="sm" variant="danger-ghost" loading={busy === u.id} onClick={() => void act(u, "suspend")}>
                    Suspend
                  </Button>
                ) : null)}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function Audit() {
  const events = useQuery({ queryKey: ["admin", "audit"], queryFn: () => api.get<{ items: AuditRow[] }>("/admin/audit-events", { limit: 25 }).then((r) => r.items) });
  return (
    <Panel title="Recent activity (audit log)" bodyClassName="p-0 text-sm">
      {events.isPending ? (
        <Skeleton className="m-4 h-16" />
      ) : (
        <ul className="max-h-96 divide-y divide-border overflow-y-auto">
          {(events.data ?? []).map((e) => (
            <li key={e.id} className="flex items-center justify-between gap-3 px-4 py-2">
              <span className="font-mono text-xs text-fg">{e.action}</span>
              <span className="text-xs text-faint">
                {e.actor_kind} · {relativeTime(e.at)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

/** SCR-25 and SCR-28: is the platform healthy, and what needs fixing? */
export function HealthTab() {
  const caps = useCapabilities();
  const overview = useQuery({ queryKey: ["admin", "overview"], queryFn: () => api.get<Overview>("/admin/overview"), refetchInterval: 60_000 });
  const o = overview.data;
  return (
    <div className="mx-auto max-w-[1100px] space-y-5 p-4 md:p-6">
      {overview.isPending ? (
        <Skeleton className="h-24" />
      ) : o ? (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Need attention" value={o.tasks.needs_attention} tone={o.tasks.needs_attention ? "danger" : undefined} />
            <Stat label="Queued now" value={(o.tasks.open.queued ?? 0) + (o.tasks.open.retrying ?? 0)} />
            <Stat label="Oldest waiting" value={lag(o.tasks.queue_lag_seconds)} tone={o.tasks.queue_lag_seconds > 900 ? "warning" : undefined} />
            <Stat label="Finished in 24 h" value={o.tasks.last_24h.succeeded ?? 0} />
          </div>
          <Panel title="Daily upkeep" bodyClassName="p-0 text-sm">
            <ul className="divide-y divide-border">
              {o.maintenance.map((m) => (
                <li key={m.kind} className="flex items-center justify-between px-4 py-2">
                  <span className="text-fg">{MAINT[m.kind] ?? m.kind}</span>
                  <span className="text-xs text-faint">{m.finished_at ? `${m.status} · ${relativeTime(m.finished_at)}` : "not run yet"}</span>
                </li>
              ))}
            </ul>
          </Panel>
        </>
      ) : (
        <p className="text-sm text-danger">Couldn't load platform health.</p>
      )}
      <Tasks />
      {caps.has("admin_users") && <Users />}
      <Audit />
    </div>
  );
}
