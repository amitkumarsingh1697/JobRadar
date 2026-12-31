import { Bookmark, Plus } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Popover, PopoverClose, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { describeProfile } from "@/features/searches/search";
import { SearchEditor } from "@/features/searches/SearchEditor";
import { SearchMenu } from "@/features/searches/SearchMenu";
import { useCapabilities } from "@/lib/queries";
import { useSavedSearches } from "@/lib/queries";
import type { SavedSearch } from "@/lib/types";
import { describeFilters } from "./describe";
import { fromSavedFilters, toSavedFilters, type DiscoverState } from "./filters";

/** Saved searches on the Jobs screen: open one, save the filters on screen, or change one.
 *  Settings → Notifications lists the same searches. */
export function SavedViews({ state, onOpen }: { state: DiscoverState; onOpen: (s: DiscoverState) => void }) {
  const saved = useSavedSearches();
  const telegram = useCapabilities().has("own_telegram_bot");
  const [editing, setEditing] = useState<SavedSearch | "new" | null>(null);

  const open = (s: SavedSearch) => {
    const { state: next, hidden } = fromSavedFilters(s.filters);
    onOpen({ ...next, search: s.id });
    if (hidden.length) toast.message(`“${s.name}” also uses filters this screen can't show: ${hidden.map((h) => h.replace(/_/g, " ")).join(", ")}.`);
  };

  return (
    <>
      <Popover>
        <PopoverTrigger asChild>
          <Button variant="ghost" size="sm" icon={<Bookmark />}>
            Saved searches
          </Button>
        </PopoverTrigger>
        <PopoverContent align="end" className="w-88 p-2">
          {saved.isError ? (
            <p className="px-2 py-2 text-danger">Couldn't load your saved searches.</p>
          ) : (saved.data ?? []).length === 0 ? (
            <p className="px-2 py-2 text-muted">{saved.isPending ? "Loading…" : "No saved searches yet. Set some filters, then save them here."}</p>
          ) : (
            <ul className="max-h-80 overflow-y-auto">
              {saved.data?.map((s) => {
                const profile = describeProfile(s);
                return (
                  <li key={s.id} className="flex items-center gap-1 rounded-sm pr-1 hover:bg-surface-2">
                    <PopoverClose asChild>
                      <button type="button" onClick={() => open(s)} className="min-w-0 flex-1 px-2 py-1.5 text-left">
                        <span className="block truncate text-fg">{s.name}</span>
                        <span className="block truncate text-xs text-faint">{describeFilters(s.filters)}</span>
                        {profile && <span className="block truncate text-xs text-muted">{profile}</span>}
                      </button>
                    </PopoverClose>
                    <SearchMenu search={s} onEdit={setEditing} />
                  </li>
                );
              })}
            </ul>
          )}
          <div className="mt-2 border-t border-border pt-2">
            <PopoverClose asChild>
              <Button variant="secondary" size="sm" className="w-full" icon={<Plus />} onClick={() => setEditing("new")}>
                Save this search
              </Button>
            </PopoverClose>
          </div>
        </PopoverContent>
      </Popover>
      {editing && (
        <SearchEditor
          search={editing === "new" ? null : editing}
          filters={toSavedFilters(state)}
          telegram={telegram}
          onClose={() => setEditing(null)}
          onSaved={(s) => editing === "new" && open(s)}
        />
      )}
    </>
  );
}
