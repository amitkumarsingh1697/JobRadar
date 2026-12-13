import { ChevronDown, Eye, Library, Plus, Star, ThumbsUp } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { StatusDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { relativeTime } from "@/lib/format";
import { useDebounced } from "@/lib/useDebounced";
import { COMPANY_STATUS_LABEL, STATUS_TONE, useDirectory, useTrack, type DirectoryItem } from "./api";
import { Pager, SearchBox, TierBadge, TierFilter } from "./parts";

type Tracked = "all" | "new" | "mine";
const TRACKED: Record<Tracked, boolean | null> = { all: null, new: false, mine: true };
const MINE = ["priority", "approved", "watch"];

function TrackMenu({ item }: { item: DirectoryItem }) {
  const track = useTrack();
  if (item.company_id && item.company_status && MINE.includes(item.company_status)) {
    return (
      <Link to={`/companies/${item.company_id}`} className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-fg">
        <StatusDot tone={STATUS_TONE[item.company_status] ?? "neutral"} />
        {COMPANY_STATUS_LABEL[item.company_status]}
      </Link>
    );
  }
  const set = (status: string) => track.mutate({ qid: item.qid, status, name: item.name });
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button size="sm" icon={<Plus />} loading={track.isPending}>
          Add <ChevronDown />
        </Button>
      </MenuTrigger>
      <MenuContent>
        <MenuItem icon={<Eye />} onSelect={() => set("watch")}>
          Add to Watchlist
        </MenuItem>
        <MenuItem icon={<ThumbsUp />} onSelect={() => set("approved")}>
          Approve
        </MenuItem>
        <MenuItem icon={<Star />} onSelect={() => set("priority")}>
          Priority: always search
        </MenuItem>
      </MenuContent>
    </Menu>
  );
}

/** Directory: real companies from the open registry (JR-P1-03). Separate from your lists. */
export function DirectoryTab() {
  const [text, setText] = useState("");
  const q = useDebounced(text.trim(), 250);
  const [tier, setTier] = useState<number | null>(null);
  const [tracked, setTracked] = useState<Tracked>("all");
  const [offset, setOffset] = useState(0);
  const dir = useDirectory({ q, tier, tracked: TRACKED[tracked], offset });
  const stats = dir.data?.stats;
  const reset = () => setOffset(0);

  return (
    <div className="space-y-3">
      {stats && (
        <p className="text-sm text-muted">
          {stats.entries > 0 ? (
            <>
              <span className="tabular text-fg">{stats.entries.toLocaleString("en-IN")}</span> companies from Wikidata (free, open data), updated{" "}
              {relativeTime(stats.last_fetched_at)}. <span className="tabular text-fg">{stats.linked_companies.toLocaleString("en-IN")}</span> of your{" "}
              {stats.companies.toLocaleString("en-IN")} companies are recognised;{" "}
              <span className="tabular text-fg">{stats.companies_with_website.toLocaleString("en-IN")}</span> have an official website.
            </>
          ) : (
            "The directory is empty. Run `jobradar companies registry refresh` once to load it."
          )}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <SearchBox value={text} onChange={(v) => (setText(v), reset())} label="Search the directory" placeholder="Name or website" />
        <TierFilter value={tier} onChange={(v) => (setTier(v), reset())} />
        <Segmented
          label="Show"
          value={tracked}
          onChange={(v) => (setTracked(v), reset())}
          options={[
            { value: "all", label: "All" },
            { value: "new", label: "Not in my lists" },
            { value: "mine", label: "In my lists" },
          ]}
        />
      </div>
      {dir.isPending ? (
        <Skeleton className="h-72" />
      ) : !dir.data || dir.data.items.length === 0 ? (
        <div className="rounded-md border border-border bg-surface-1">
          <EmptyState icon={Library} title={q || tier || tracked !== "all" ? "No companies match" : "No companies in the directory yet"} />
        </div>
      ) : (
        <>
          <div className="overflow-x-auto rounded-md border border-border bg-surface-1">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left">
                  {["Company", "Size", "Employees", "Country", "Industry", ""].map((h, i) => (
                    <th key={i} className={`eyebrow h-9 px-4 font-medium whitespace-nowrap ${i === 3 || i === 4 ? "hidden lg:table-cell" : ""}`}>
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {dir.data.items.map((c) => (
                  <tr key={c.qid} className="h-12 hover:bg-surface-2">
                    <td className="max-w-72 px-4">
                      <span className="block truncate font-medium text-fg">{c.name}</span>
                      {c.website && (
                        <a href={c.website} target="_blank" rel="noopener noreferrer nofollow" className="block truncate text-xs text-faint hover:underline">
                          {c.domain ?? c.website}
                        </a>
                      )}
                    </td>
                    <td className="px-4 whitespace-nowrap">
                      <TierBadge tier={c.tier} evidence={c.tier_evidence} />
                    </td>
                    <td className="tabular px-4 text-muted">{c.employees ? c.employees.toLocaleString("en-IN") : "—"}</td>
                    <td className="hidden px-4 text-muted lg:table-cell">{c.country ?? "—"}</td>
                    <td className="hidden max-w-56 truncate px-4 text-muted lg:table-cell">{c.industry ?? "—"}</td>
                    <td className="px-4 text-right">
                      <TrackMenu item={c} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pager offset={dir.data.offset} limit={dir.data.limit} total={dir.data.total} onChange={setOffset} />
        </>
      )}
    </div>
  );
}
