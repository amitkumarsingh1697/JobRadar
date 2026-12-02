import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import { toast } from "sonner";
import { Switch } from "@/components/ui/switch";
import { api, errorMessage } from "@/lib/api";
import { cn } from "@/lib/cn";
import { keys } from "@/lib/queries";

export type Prefs = Record<string, Record<string, unknown>>;

export interface PrefsResponse {
  revision: number;
  created_at: string | null;
  preferences: Prefs;
}

export const usePrefs = () => useQuery({ queryKey: keys.prefs, queryFn: () => api.get<PrefsResponse>("/preferences") });

/** Read a dotted path from the preferences body. */
export function pick(prefs: Prefs | undefined, path: string): unknown {
  let node: unknown = prefs;
  for (const k of path.split(".")) {
    if (node === null || typeof node !== "object") return undefined;
    node = (node as Record<string, unknown>)[k];
  }
  return node;
}

export function useSetPref() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ path, value }: { path: string; value: string; label: string }) =>
      api.patch<{ revision: number; preferences: Prefs }>("/preferences", { path, value }),
    onSuccess: (r, v) => {
      qc.setQueryData<PrefsResponse>(keys.prefs, (old) => (old ? { ...old, revision: r.revision, preferences: r.preferences } : old));
      const scoring = !/^(alerts|apply_assist)\./.test(v.path);
      toast.success(`${v.label} saved`, scoring ? { description: "Open jobs were re-scored with the new setting." } : undefined);
      for (const k of [keys.jobsAll, ["job"], ["jobCounts"], keys.summary, ["assist"]]) void qc.invalidateQueries({ queryKey: k });
    },
    onError: (e, v) => toast.error(`Could not save ${v.label.toLowerCase()}`, { description: errorMessage(e) }),
  });
}

/** One settings row: label and help on the left, the control on the right. */
export function Row({ label, hint, htmlFor, children, className }: { label: string; hint?: React.ReactNode; htmlFor?: string; children: React.ReactNode; className?: string }) {
  return (
    <div className={cn("flex items-center justify-between gap-4 px-4 py-3 sm:gap-6", className)}>
      <div className="min-w-0">
        <label htmlFor={htmlFor} className="text-sm font-medium text-fg">
          {label}
        </label>
        {hint && <p className="mt-0.5 text-xs text-muted">{hint}</p>}
      </div>
      <div className="shrink-0">{children}</div>
    </div>
  );
}

/**
 * A number preference that saves when the field loses focus or on Enter. The draft is
 * only local while typing; the saved value always comes from the server.
 */
export function NumberPref({
  prefs,
  path,
  label,
  hint,
  min,
  max,
  step = 1,
  suffix,
  unit = 1,
}: {
  prefs: Prefs | undefined;
  path: string;
  label: string;
  hint?: React.ReactNode;
  min: number;
  max: number;
  step?: number;
  suffix?: string;
  /** Stored value = shown value × unit (e.g. LPA: unit 100000; percent of 0–1: unit 0.01). */
  unit?: number;
}) {
  const id = useId();
  const set = useSetPref();
  const raw = pick(prefs, path);
  const saved = typeof raw === "number" ? Math.round((raw / unit) * 100) / 100 : null;
  const [draft, setDraft] = useState<string | null>(null);
  const shown = draft ?? (saved === null ? "" : String(saved));
  const n = Number(shown);
  const invalid = shown.trim() === "" || Number.isNaN(n) || n < min || n > max;

  const commit = () => {
    if (draft === null) return;
    if (invalid || n === saved) {
      setDraft(null);
      return;
    }
    set.mutate({ path, value: String(Math.round(n * unit * 10000) / 10000), label }, { onSettled: () => setDraft(null) });
  };

  return (
    <Row label={label} hint={hint} htmlFor={id}>
      <div className="flex items-center gap-2">
        <input
          id={id}
          type="number"
          inputMode="decimal"
          min={min}
          max={max}
          step={step}
          value={shown}
          disabled={saved === null || set.isPending}
          aria-invalid={draft !== null && invalid}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={commit}
          onKeyDown={(e) => {
            if (e.key === "Enter") e.currentTarget.blur();
            if (e.key === "Escape") setDraft(null);
          }}
          className="tabular h-8 w-20 rounded-sm sm:w-24 border border-border bg-surface-1 px-2 text-right text-sm focus:border-accent focus:outline-none aria-[invalid=true]:border-danger"
        />
        {suffix && <span className="w-12 text-xs text-muted sm:w-14">{suffix}</span>}
      </div>
      {draft !== null && invalid && (
        <p className="mt-1 text-right text-xs text-danger">
          {min}–{max}
        </p>
      )}
    </Row>
  );
}

export function BoolPref({ prefs, path, label, hint }: { prefs: Prefs | undefined; path: string; label: string; hint?: React.ReactNode }) {
  const set = useSetPref();
  const raw = pick(prefs, path);
  return (
    <Row label={label} hint={hint}>
      <Switch
        label={label}
        checked={raw === true}
        disabled={typeof raw !== "boolean" || set.isPending}
        onCheckedChange={(v) => set.mutate({ path, value: v ? "true" : "false", label })}
      />
    </Row>
  );
}
