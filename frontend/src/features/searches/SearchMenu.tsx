import { Copy, MoreHorizontal, Pause, Pencil, Play, RefreshCw, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from "@/components/ui/menu";
import type { SavedSearch } from "@/lib/types";
import { useSearchActions } from "./useSearches";

/** Run, edit, duplicate, pause and delete, for one saved search. */
export function SearchMenu({ search, onEdit }: { search: SavedSearch; onEdit: (s: SavedSearch) => void }) {
  const { save, duplicate, remove, run } = useSearchActions();
  const busy = [save, duplicate, remove, run].some((m) => m.isPending);
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button size="sm" variant="ghost" aria-label={`Actions for ${search.name}`} disabled={busy} icon={<MoreHorizontal />} />
      </MenuTrigger>
      <MenuContent align="end">
        <MenuItem icon={<RefreshCw />} onSelect={() => run.mutate(search)}>
          Run now
        </MenuItem>
        <MenuItem icon={<Pencil />} onSelect={() => onEdit(search)}>
          Edit
        </MenuItem>
        <MenuItem icon={<Copy />} onSelect={() => duplicate.mutate(search)}>
          Duplicate
        </MenuItem>
        <MenuItem icon={search.paused ? <Play /> : <Pause />} onSelect={() => save.mutate({ id: search.id, body: { paused: !search.paused } })}>
          {search.paused ? "Resume alerts" : "Pause alerts"}
        </MenuItem>
        <MenuSeparator />
        <MenuItem icon={<Trash2 />} danger onSelect={() => remove.mutate(search)}>
          Delete
        </MenuItem>
      </MenuContent>
    </Menu>
  );
}
