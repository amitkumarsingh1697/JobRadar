import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { api, errorMessage } from "@/lib/api";
import { keys, useDeliverySettings } from "@/lib/queries";
import type { DeliverySetting, NotifyKind } from "@/lib/types";

/** "22:00:00" → "22:00" for a time input; empty stays empty. */
export function hhmm(value: string | null): string {
  return value ? value.slice(0, 5) : "";
}

/** One quiet window for every kind; returns an error message or null. */
export function quietProblem(start: string, end: string): string | null {
  if (!start && !end) return null;
  if (!start || !end) return "Set both a start and an end, or clear both.";
  if (start === end) return "Start and end can't be the same time.";
  return null;
}

const SHOWN: NotifyKind[] = ["instant_alert", "source_issue", "application_reminder", "account"];

/** Telegram delivery per kind, a daily cap for new-job alerts, and quiet hours (API-PREF-04..05). */
export function DeliverySettings() {
  const settings = useDeliverySettings();
  if (settings.isPending) return <Skeleton className="h-40" />;
  if (settings.isError) return <p className="text-sm text-danger">Couldn't load your notification settings.</p>;
  return <DeliveryForm initial={settings.data.items.filter((i) => i.channel === "telegram")} />;
}

function DeliveryForm({ initial }: { initial: DeliverySetting[] }) {
  const qc = useQueryClient();
  const quiet = initial.find((i) => i.quiet_start);
  const alerts = initial.find((i) => i.kind === "instant_alert");
  const [items, setItems] = useState<DeliverySetting[]>(initial);
  const [start, setStart] = useState(hhmm(quiet?.quiet_start ?? null));
  const [end, setEnd] = useState(hhmm(quiet?.quiet_end ?? null));
  const [cap, setCap] = useState(alerts?.max_per_day ? String(alerts.max_per_day) : "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async () => {
    const problem = quietProblem(start, end);
    const capN = cap.trim() === "" ? null : Number(cap);
    if (problem) return setError(problem);
    if (capN !== null && (!Number.isInteger(capN) || capN < 1 || capN > 200)) return setError("A daily limit is a whole number from 1 to 200, or empty.");
    setBusy(true);
    setError(null);
    try {
      await api.patch("/preferences/notifications", {
        items: items.map((i) => ({
          channel: i.channel,
          kind: i.kind,
          enabled: i.enabled,
          max_per_day: i.kind === "instant_alert" ? capN : i.max_per_day,
          quiet_start: start || null,
          quiet_end: end || null,
        })),
      });
      await qc.invalidateQueries({ queryKey: keys.delivery });
      toast.success("Notification settings saved.");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const toggle = (kind: NotifyKind, enabled: boolean) => setItems((xs) => xs.map((i) => (i.kind === kind ? { ...i, enabled } : i)));

  return (
    <Panel title="Telegram delivery" bodyClassName="space-y-4 p-4 text-sm">
      <p className="text-muted">
        Choose what Telegram sends you. Everything still appears under the bell in this app, so turning a kind off here only stops the Telegram
        message.
      </p>
      <div className="divide-y divide-border rounded-md border border-border">
        {items
          .filter((i) => SHOWN.includes(i.kind))
          .map((i) => (
            <div key={i.kind} className="flex items-center justify-between gap-4 px-3 py-2.5">
              <span className="text-fg">{i.label}</span>
              <Switch checked={i.enabled} onCheckedChange={(v) => toggle(i.kind, v)} label={i.label} />
            </div>
          ))}
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        <div>
          <Label htmlFor="alert_cap" hint="Empty means no limit.">
            New-job alerts a day
          </Label>
          <Input id="alert_cap" inputMode="numeric" value={cap} onChange={(e) => setCap(e.target.value)} maxLength={3} />
        </div>
        <div>
          <Label htmlFor="quiet_start" hint="In your account's time zone.">
            Quiet from
          </Label>
          <Input id="quiet_start" type="time" value={start} onChange={(e) => setStart(e.target.value)} />
        </div>
        <div>
          <Label htmlFor="quiet_end">Quiet until</Label>
          <Input id="quiet_end" type="time" value={end} onChange={(e) => setEnd(e.target.value)} />
        </div>
      </div>
      <p className="text-xs text-faint">Messages that arrive in quiet hours are sent when they end.</p>
      {error && (
        <p className="text-danger" role="alert">
          {error}
        </p>
      )}
      <Button onClick={() => void save()} loading={busy}>
        Save notification settings
      </Button>
    </Panel>
  );
}
