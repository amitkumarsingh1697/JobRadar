import { useQueryClient } from "@tanstack/react-query";
import { Bookmark, X } from "lucide-react";
import { useState, type FormEvent } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Popover, PopoverClose, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { errorMessage, v2 } from "@/lib/api";
import { useSavedSearches } from "@/lib/queries";
import type { SavedSearch } from "@/lib/types";
import { describeFilters } from "./describe";
import { fromSavedFilters, toSavedFilters, type DiscoverState } from "./filters";

/** Named sets of filters: open one, save the one on screen, or delete one. They are the
 *  same saved searches that Settings → Notifications can send alerts for. */
export function SavedViews({ state, onOpen }: { state: DiscoverState; onOpen: (s: DiscoverState) => void }) {
  const qc = useQueryClient();
  const saved = useSavedSearches();
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const refresh = () => qc.invalidateQueries({ queryKey: ["savedSearches"] });

  const run = async (work: () => Promise<unknown>, done: string) => {
    setBusy(true);
    try {
      await work();
      await refresh();
      toast.success(done);
      return true;
    } catch (err) {
      toast.error(errorMessage(err));
      return false;
    } finally {
      setBusy(false);
    }
  };
  const save = async (e: FormEvent) => {
    e.preventDefault();
    const label = name.trim();
    if (!label) return;
    if (await run(() => v2.post("/saved-searches", { name: label, filters: toSavedFilters(state), alert_mode: "none" }), `Saved “${label}”.`)) setName("");
  };
  const remove = (s: SavedSearch) => {
    const alerts = s.alert_mode !== "none" ? " Its alerts stop too." : "";
    void run(() => v2.del(`/saved-searches/${encodeURIComponent(s.id)}`), `Deleted “${s.name}”.${alerts}`);
  };
  const open = (s: SavedSearch) => {
    const { state: next, hidden } = fromSavedFilters(s.filters);
    onOpen(next);
    if (hidden.length) toast.message(`“${s.name}” also uses filters this screen can't show: ${hidden.map((h) => h.replace(/_/g, " ")).join(", ")}.`);
  };

  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="sm" icon={<Bookmark />}>
          Saved views
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-80 p-2">
        {saved.isError ? (
          <p className="px-2 py-2 text-danger">Couldn't load your saved views.</p>
        ) : (saved.data ?? []).length === 0 ? (
          <p className="px-2 py-2 text-muted">{saved.isPending ? "Loading…" : "No saved views yet. Set some filters, then save them here."}</p>
        ) : (
          <ul className="max-h-72 overflow-y-auto">
            {saved.data?.map((s) => (
              <li key={s.id} className="flex items-center gap-1 rounded-sm hover:bg-surface-2">
                <PopoverClose asChild>
                  <button type="button" onClick={() => open(s)} className="min-w-0 flex-1 px-2 py-1.5 text-left">
                    <span className="block truncate text-fg">{s.name}</span>
                    <span className="block truncate text-xs text-faint">{describeFilters(s.filters)}</span>
                  </button>
                </PopoverClose>
                <button type="button" disabled={busy} aria-label={`Delete ${s.name}`} onClick={() => remove(s)} className="mr-1 grid size-6 place-items-center rounded-sm text-muted hover:text-danger">
                  <X className="size-3.5" />
                </button>
              </li>
            ))}
          </ul>
        )}
        <form onSubmit={(e) => void save(e)} className="mt-2 flex gap-2 border-t border-border pt-2">
          <Input value={name} maxLength={80} onChange={(e) => setName(e.target.value)} placeholder="Name this view" aria-label="Name this view" />
          <Button type="submit" size="sm" variant="secondary" disabled={!name.trim()} loading={busy}>
            Save
          </Button>
        </form>
      </PopoverContent>
    </Popover>
  );
}
