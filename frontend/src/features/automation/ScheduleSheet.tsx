import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Sheet } from "@/components/ui/dialog";
import { FieldError, Input, Label } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { api, ApiError, errorMessage } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useDebounced } from "@/lib/useDebounced";
import { dateTime } from "@/lib/format";
import { keys, useSources } from "@/lib/queries";
import type { Schedule } from "@/lib/types";
import { cronWords } from "@/lib/vocab";

const PRESET_ORDER = ["hourly", "every_3_hours", "every_6_hours", "every_12_hours", "daily_9am", "twice_daily", "weekdays_9am", "weekly_sunday_7am"];


/** Create or edit a job search / company discovery schedule. */
export function ScheduleSheet({
  open,
  onOpenChange,
  schedule,
  presets,
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  schedule: Schedule | null;
  presets: Record<string, string>;
}) {
  const qc = useQueryClient();
  const sources = useSources();
  const editing = !!schedule;
  const presetFor = (cron: string) => Object.entries(presets).find(([, c]) => c === cron)?.[0] ?? "custom";
  const [name, setName] = useState(schedule?.name ?? "");
  const [kind, setKind] = useState<"pipeline" | "company_discovery">(schedule?.kind === "company_discovery" ? "company_discovery" : "pipeline");
  const [preset, setPreset] = useState(schedule ? presetFor(schedule.cron) : "every_6_hours");
  const [custom, setCustom] = useState(schedule?.cron ?? "");
  const [allSources, setAllSources] = useState(!schedule?.params?.sources?.length);
  const [picked, setPicked] = useState<string[]>(schedule?.params?.sources ?? []);
  const [enabled, setEnabled] = useState(schedule?.enabled ?? true);
  const [error, setError] = useState<string | null>(null);

  const cron = preset === "custom" ? custom.trim() : (presets[preset] ?? "");
  const debouncedCron = useDebounced(cron, 300);
  const preview = useQuery({
    queryKey: ["cron-preview", debouncedCron, schedule?.timezone ?? "Asia/Kolkata"],
    queryFn: () => api.post<{ next: string[] }>("/schedules/preview", { cron: debouncedCron, timezone: schedule?.timezone ?? "Asia/Kolkata" }).then((r) => r.next),
    enabled: open && debouncedCron.length >= 9,
    retry: false,
  });

  const save = useMutation({
    mutationFn: async () => {
      const params = kind === "pipeline" ? { sources: allSources ? null : picked } : {};
      if (editing && schedule) {
        await api.patch(`/schedules/${schedule.id}`, { name: name.trim(), cron, params });
        if (enabled !== schedule.enabled) await api.post(`/schedules/${schedule.id}/${enabled ? "resume" : "pause"}`);
      } else {
        await api.post("/schedules", { name: name.trim(), kind, cron, enabled, params });
      }
    },
    onSuccess: () => {
      toast.success(editing ? "Schedule saved" : "Schedule created");
      void qc.invalidateQueries({ queryKey: keys.schedules });
      onOpenChange(false);
    },
    onError: (err) => setError(err instanceof ApiError ? errorMessage(err) : "Could not save."),
  });

  const pipelineSources = (sources.data ?? []).filter((s) => s.enabled);
  const valid = name.trim().length > 0 && cron.length > 0 && (kind !== "pipeline" || allSources || picked.length > 0);

  return (
    <Sheet
      open={open}
      onOpenChange={onOpenChange}
      title={editing ? `Edit “${schedule?.name}”` : "New automated search"}
      description="Runs on your Mac while the server is running. Missed runs catch up when it wakes."
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="primary" disabled={!valid} loading={save.isPending} onClick={() => (setError(null), save.mutate())}>
            {editing ? "Save" : "Create"}
          </Button>
        </>
      }
    >
      <form className="space-y-6 p-5" onSubmit={(e) => (e.preventDefault(), valid && save.mutate())}>
        <div>
          <Label htmlFor="s-name">Name</Label>
          <Input id="s-name" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} placeholder="Evening search" autoFocus />
        </div>

        {!editing && (
          <fieldset>
            <legend className="mb-1.5 text-xs font-medium text-muted">What to run</legend>
            <div className="grid gap-2 sm:grid-cols-2">
              {(
                [
                  ["pipeline", "Job search", "Fetch new jobs from your sources and score them"],
                  ["company_discovery", "Company discovery", "Find new companies that hire for your profile"],
                ] as const
              ).map(([v, label, hint]) => (
                <label
                  key={v}
                  className={cn(
                    "cursor-pointer rounded-md border p-3 transition-colors",
                    kind === v ? "border-accent bg-accent-soft" : "border-border hover:border-border-strong",
                  )}
                >
                  <input type="radio" name="kind" value={v} checked={kind === v} onChange={() => setKind(v)} className="sr-only" />
                  <span className="block text-sm font-medium text-fg">{label}</span>
                  <span className="mt-0.5 block text-xs text-muted">{hint}</span>
                </label>
              ))}
            </div>
          </fieldset>
        )}

        <fieldset>
          <legend className="mb-1.5 text-xs font-medium text-muted">How often</legend>
          <div className="grid grid-cols-2 gap-1.5">
            {[...PRESET_ORDER.filter((p) => presets[p]), "custom"].map((p) => (
              <label
                key={p}
                className={cn(
                  "flex h-8 cursor-pointer items-center rounded-sm border px-2.5 text-sm transition-colors",
                  preset === p ? "border-accent bg-accent-soft text-fg" : "border-border text-muted hover:text-fg",
                )}
              >
                <input type="radio" name="preset" value={p} checked={preset === p} onChange={() => setPreset(p)} className="sr-only" />
                {p === "custom" ? "Custom (cron)" : cronWords(presets[p] ?? "")}
              </label>
            ))}
          </div>
          {preset === "custom" && (
            <div className="mt-3">
              <Label htmlFor="s-cron" hint="minute hour day month weekday">
                Cron
              </Label>
              <Input id="s-cron" value={custom} maxLength={100} onChange={(e) => setCustom(e.target.value)} placeholder="0 19 * * *" className="font-mono" />
              <p className="mt-1 text-xs text-faint">At most every 30 minutes. Times are India time.</p>
            </div>
          )}
          <div className="mt-3 rounded-md bg-surface-2 px-3 py-2 text-xs">
            {preview.isError ? (
              <span className="text-danger">{errorMessage(preview.error)}</span>
            ) : preview.data ? (
              <span className="text-muted">Next: {preview.data.slice(0, 3).map(dateTime).join(" · ")}</span>
            ) : (
              <span className="text-faint">Next run times appear here.</span>
            )}
          </div>
        </fieldset>

        {kind === "pipeline" && (
          <fieldset>
            <legend className="mb-1.5 text-xs font-medium text-muted">Sources</legend>
            <label className="flex items-center gap-2.5 text-sm">
              <Checkbox checked={allSources} onCheckedChange={setAllSources} /> All enabled sources
            </label>
            {!allSources && (
              <ul className="mt-2 grid grid-cols-2 gap-1.5">
                {pipelineSources.map((s) => (
                  <li key={s.key}>
                    <label className="flex items-center gap-2.5 text-sm">
                      <Checkbox
                        checked={picked.includes(s.key)}
                        onCheckedChange={(v) => setPicked(v ? [...picked, s.key] : picked.filter((k) => k !== s.key))}
                      />
                      {s.display_name}
                    </label>
                  </li>
                ))}
              </ul>
            )}
            <p className="mt-2 text-xs text-faint">
              Roles, locations, salary and experience come from your{" "}
              <a href="/settings/preferences" className="text-accent hover:underline">
                job preferences
              </a>
              , the same for every search.
            </p>
          </fieldset>
        )}

        <label className="flex items-center justify-between gap-3 rounded-md border border-border px-3 py-2.5">
          <span className="text-sm text-fg">Active</span>
          <Switch checked={enabled} onCheckedChange={setEnabled} label="Active" />
        </label>
        <FieldError>{error}</FieldError>
      </form>
    </Sheet>
  );
}
