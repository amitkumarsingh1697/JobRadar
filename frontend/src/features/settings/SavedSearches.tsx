import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage, v2 } from "@/lib/api";
import type { SavedSearch } from "@/lib/types";

const KEY = ["savedSearches"] as const;

export const ALERT_LABEL: Record<SavedSearch["alert_mode"], string> = {
  none: "No alerts",
  instant: "Within the hour",
  daily: "Daily digest",
  weekly: "Weekly digest",
};

/** Plain words for a saved search's filters, e.g. "“java” · good matches or better". */
export function describe(s: Pick<SavedSearch, "filters" | "min_band">): string {
  const parts: string[] = [];
  const q = s.filters.q;
  if (typeof q === "string" && q) parts.push(`“${q}”`);
  for (const [k, v] of Object.entries(s.filters)) if (k !== "q") parts.push(`${k.replace(/_/g, " ")}: ${Array.isArray(v) ? v.join(", ") : String(v)}`);
  if (s.min_band) parts.push(s.min_band === "strong" ? "strong matches only" : `${s.min_band} matches or better`);
  return parts.join(" · ") || "All jobs";
}

const select = "h-8 rounded-md border border-border bg-surface-1 px-2 text-sm text-fg";

/** Saved searches and when to hear about new jobs in them (M5.3). */
export function SavedSearches({ telegram }: { telegram: boolean }) {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: KEY, queryFn: () => v2.get<{ saved_searches: SavedSearch[] }>("/saved-searches").then((r) => r.saved_searches) });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: KEY });

  const change = async (s: SavedSearch, patch: Partial<SavedSearch>) => {
    setBusy(s.id);
    try {
      await v2.patch(`/saved-searches/${encodeURIComponent(s.id)}`, patch);
      await refresh();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };
  const remove = async (s: SavedSearch) => {
    setBusy(s.id);
    try {
      await v2.del(`/saved-searches/${encodeURIComponent(s.id)}`);
      await refresh();
      toast.success(`Deleted “${s.name}”.`);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };
  const create = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const formEl = e.currentTarget;
    const form = new FormData(formEl);
    const name = String(form.get("ss_name") ?? "").trim();
    const q = String(form.get("ss_q") ?? "").trim();
    const band = String(form.get("ss_band") ?? "");
    const mode = String(form.get("ss_mode") ?? "daily");
    if (!name) return setError("Give the search a name.");
    if (name.length > 80) return setError("Keep the name to 80 characters.");
    setBusy("new");
    setError(null);
    try {
      await v2.post("/saved-searches", {
        name,
        filters: q ? { q } : {},
        min_band: band || null,
        alert_mode: mode,
        channels: telegram ? ["web", "telegram"] : ["web"],
      });
      formEl.reset();
      await refresh();
      toast.success(`Saved “${name}”.`);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  return (
    <Panel title="Saved searches and alerts" bodyClassName="space-y-4 p-4 text-sm">
      <p className="text-muted">
        Get new jobs from a search as they arrive, or once a day or week. Each job is sent only once, even when it fits more than one search. Digests
        go out after 8 in the morning in your time zone.
      </p>
      {list.isPending ? (
        <Skeleton className="h-16" />
      ) : list.isError ? (
        <p className="text-danger">Couldn't load your saved searches.</p>
      ) : list.data.length === 0 ? (
        <p className="text-faint">No saved searches yet.</p>
      ) : (
        <ul className="divide-y divide-border rounded-md border border-border">
          {list.data.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center justify-between gap-3 px-3 py-2.5">
              <div className="min-w-0">
                <p className="text-fg">{s.name}</p>
                <p className="truncate text-xs text-faint">{describe(s)}</p>
              </div>
              <div className="flex items-center gap-2">
                <select
                  aria-label={`Alerts for ${s.name}`}
                  className={select}
                  value={s.alert_mode}
                  disabled={busy === s.id}
                  onChange={(e) => void change(s, { alert_mode: e.target.value as SavedSearch["alert_mode"] })}
                >
                  {Object.entries(ALERT_LABEL).map(([v, label]) => (
                    <option key={v} value={v}>
                      {label}
                    </option>
                  ))}
                </select>
                {telegram && (
                  <label className="flex items-center gap-1.5 text-xs text-muted">
                    <input
                      type="checkbox"
                      checked={s.channels.includes("telegram")}
                      disabled={busy === s.id}
                      onChange={(e) =>
                        void change(s, { channels: e.target.checked ? ["web", "telegram"] : ["web"] })
                      }
                    />
                    Telegram
                  </label>
                )}
                <Button size="sm" variant="danger-ghost" aria-label={`Delete ${s.name}`} loading={busy === s.id} onClick={() => void remove(s)}>
                  <Trash2 className="size-4" />
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={create} noValidate className="grid gap-3 border-t border-border pt-4 sm:grid-cols-4">
        <div>
          <Label htmlFor="ss_name">Name</Label>
          <Input id="ss_name" name="ss_name" maxLength={80} placeholder="Java in Bengaluru" />
        </div>
        <div>
          <Label htmlFor="ss_q">Keywords</Label>
          <Input id="ss_q" name="ss_q" maxLength={200} placeholder="java spring" />
        </div>
        <div>
          <Label htmlFor="ss_band">Matches</Label>
          <select id="ss_band" name="ss_band" className={`${select} h-9 w-full`} defaultValue="good">
            <option value="">Any match</option>
            <option value="strong">Strong only</option>
            <option value="good">Good or better</option>
            <option value="partial">Partial or better</option>
          </select>
        </div>
        <div>
          <Label htmlFor="ss_mode">Alerts</Label>
          <select id="ss_mode" name="ss_mode" className={`${select} h-9 w-full`} defaultValue="daily">
            {Object.entries(ALERT_LABEL).map(([v, label]) => (
              <option key={v} value={v}>
                {label}
              </option>
            ))}
          </select>
        </div>
        {error && (
          <p className="text-danger sm:col-span-4" role="alert">
            {error}
          </p>
        )}
        <div className="sm:col-span-4">
          <Button type="submit" loading={busy === "new"}>
            Save search
          </Button>
        </div>
      </form>
    </Panel>
  );
}
