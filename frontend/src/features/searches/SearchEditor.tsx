import { useId, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Sheet } from "@/components/ui/dialog";
import { FieldError, Input, Label, NativeSelect } from "@/components/ui/input";
import { describeFilters } from "@/features/discover/describe";
import type { SavedSearch, SearchWeight } from "@/lib/types";
import { ALERT_LABEL, PART_LABEL, searchBody, searchForm, WEIGHT_LABEL } from "./search";
import { useRoleFamilies, useSearchActions } from "./useSearches";

interface Props {
  /** The search to change, or null for a new one. */
  search: SavedSearch | null;
  /** The filters on screen: what a new search stores, and what an existing one can take over. */
  filters?: Record<string, unknown>;
  telegram: boolean;
  onClose: () => void;
  onSaved?: (s: SavedSearch) => void;
}

export function SearchEditor({ search, filters, telegram, onClose, onSaved }: Props) {
  const id = useId();
  const [f, setF] = useState(() => searchForm(search, telegram));
  const [replace, setReplace] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const families = useRoleFamilies();
  const { save } = useSearchActions();
  const current = search?.filters ?? filters ?? {};
  const canReplace = !!search && !!filters && JSON.stringify(filters) !== JSON.stringify(search.filters);

  const submit = () => {
    const result = searchBody(f);
    if ("error" in result) return setError(result.error);
    setError(null);
    const body = search ? { ...result.body, ...(replace ? { filters } : {}) } : { ...result.body, filters: filters ?? {} };
    save.mutate(
      { id: search?.id, body },
      {
        onSuccess: (s) => {
          toast.success(`Saved “${s.name}”.`);
          onSaved?.(s);
          onClose();
        },
      },
    );
  };

  return (
    <Sheet
      open
      onOpenChange={(open) => !open && onClose()}
      title={search ? `Edit “${search.name}”` : "New saved search"}
      description="A search with its own filters, its own idea of a good match, and its own alerts."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" loading={save.isPending} onClick={submit}>
            Save
          </Button>
        </>
      }
    >
      <form
        className="space-y-6 p-5 text-sm"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <div>
          <Label htmlFor={`${id}-name`}>Name</Label>
          <Input id={`${id}-name`} value={f.name} maxLength={80} autoFocus onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Engineering manager, India" />
        </div>
        <section>
          <p className="eyebrow">Filters</p>
          <p className="mt-1 text-muted">{describeFilters(replace && filters ? filters : current)}</p>
          {canReplace && (
            <label className="mt-2 flex cursor-pointer items-center gap-2">
              <Checkbox id={`${id}-replace`} checked={replace} onCheckedChange={setReplace} />
              Use the filters on the Jobs screen now
            </label>
          )}
        </section>
        <fieldset>
          <legend className="eyebrow">Only these kinds of roles</legend>
          <p className="mt-1 mb-2 text-xs text-faint">Leave all unticked for any role.</p>
          <div className="grid max-h-56 grid-cols-1 gap-1 overflow-y-auto rounded-md border border-border p-2 sm:grid-cols-2">
            {(families.data ?? []).map((r) => (
              <label key={r.slug} className="flex cursor-pointer items-center gap-2 px-1 py-0.5">
                <Checkbox
                  id={`${id}-${r.slug}`}
                  checked={f.role_focus.includes(r.slug)}
                  onCheckedChange={(on) => setF({ ...f, role_focus: on ? [...f.role_focus, r.slug] : f.role_focus.filter((x) => x !== r.slug) })}
                />
                {r.name}
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend className="eyebrow">What makes a good match here</legend>
          <p className="mt-1 mb-2 text-xs text-faint">This changes the match score in this search only.</p>
          <div className="space-y-2">
            {PART_LABEL.map((p) => (
              <div key={p.key} className="flex items-center justify-between gap-3">
                <label htmlFor={`${id}-w-${p.key}`} className="min-w-0">
                  {p.label}
                  <span className="block text-xs text-faint">{p.hint}</span>
                </label>
                <NativeSelect
                  id={`${id}-w-${p.key}`}
                  className="w-36 shrink-0"
                  value={f.weights[p.key]}
                  onChange={(e) => setF({ ...f, weights: { ...f.weights, [p.key]: e.target.value as SearchWeight } })}
                >
                  {Object.entries(WEIGHT_LABEL).map(([v, label]) => (
                    <option key={v} value={v}>
                      {label}
                    </option>
                  ))}
                </NativeSelect>
              </div>
            ))}
          </div>
        </fieldset>
        <fieldset className="space-y-3">
          <legend className="eyebrow mb-2">Alerts</legend>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <Label htmlFor={`${id}-mode`}>New jobs</Label>
              <NativeSelect id={`${id}-mode`} value={f.alert_mode} onChange={(e) => setF({ ...f, alert_mode: e.target.value as SavedSearch["alert_mode"] })}>
                {Object.entries(ALERT_LABEL).map(([v, label]) => (
                  <option key={v} value={v}>
                    {label}
                  </option>
                ))}
              </NativeSelect>
            </div>
            <div>
              <Label htmlFor={`${id}-min`} hint="Empty: all">
                From match score
              </Label>
              <Input id={`${id}-min`} inputMode="numeric" value={f.min_score} disabled={f.alert_mode === "none"} onChange={(e) => setF({ ...f, min_score: e.target.value })} />
            </div>
          </div>
          {telegram && f.alert_mode !== "none" && (
            <label className="flex cursor-pointer items-center gap-2">
              <Checkbox id={`${id}-tg`} checked={f.telegram} onCheckedChange={(telegramOn) => setF({ ...f, telegram: telegramOn })} />
              Send to Telegram too
            </label>
          )}
        </fieldset>
        <FieldError>{error}</FieldError>
        <button type="submit" className="hidden" aria-hidden tabIndex={-1} />
      </form>
    </Sheet>
  );
}
