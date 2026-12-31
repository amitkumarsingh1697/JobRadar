import { Plus } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { describeFilters } from "@/features/discover/describe";
import { describeProfile } from "@/features/searches/search";
import { SearchEditor } from "@/features/searches/SearchEditor";
import { SearchMenu } from "@/features/searches/SearchMenu";
import { useSavedSearches } from "@/lib/queries";
import type { SavedSearch } from "@/lib/types";

/** Plain words for a saved search's filters, e.g. "“java” · good matches or better". */
export function describe(s: Pick<SavedSearch, "filters" | "min_band">): string {
  const parts: string[] = [];
  const filters = describeFilters(s.filters);
  if (filters !== "All jobs") parts.push(filters);
  if (s.min_band) parts.push(s.min_band === "strong" ? "strong matches only" : `${s.min_band} matches or better`);
  return parts.join(" · ") || "All jobs";
}

/** Saved searches and when to hear about new jobs in them (M5.3, JR-P2-01). */
export function SavedSearches({ telegram }: { telegram: boolean }) {
  const list = useSavedSearches();
  const [editing, setEditing] = useState<SavedSearch | "new" | null>(null);
  return (
    <Panel title="Saved searches and alerts" bodyClassName="space-y-4 p-4 text-sm">
      <p className="text-muted">
        Get new jobs from a search as they arrive, or once a day or week. Each job is sent only once, even when it fits more than one search. Digests
        go out after 8 in the morning in your time zone. To save a set of filters, set them on the <Link to="/jobs" className="text-accent hover:underline">Jobs screen</Link> first.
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
            <li key={s.id} className="flex items-center justify-between gap-3 px-3 py-2.5">
              <div className="min-w-0">
                <p className="text-fg">{s.name}</p>
                <p className="truncate text-xs text-faint">{describe(s)}</p>
                <p className="truncate text-xs text-muted">{describeProfile(s) || "No alerts"}</p>
              </div>
              <SearchMenu search={s} onEdit={setEditing} />
            </li>
          ))}
        </ul>
      )}
      <Button variant="secondary" size="sm" icon={<Plus />} onClick={() => setEditing("new")}>
        New search
      </Button>
      {editing && <SearchEditor search={editing === "new" ? null : editing} telegram={telegram} onClose={() => setEditing(null)} />}
    </Panel>
  );
}
