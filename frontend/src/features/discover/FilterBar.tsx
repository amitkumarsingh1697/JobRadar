import { ArrowDownWideNarrow, Search, SlidersHorizontal } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/dialog";
import { Kbd } from "@/components/ui/kbd";
import { Menu, MenuContent, MenuRadioGroup, MenuRadioItem, MenuTrigger } from "@/components/ui/menu";
import { Segmented } from "@/components/ui/segmented";
import { cn } from "@/lib/cn";
import { useSources } from "@/lib/queries";
import type { JobCounts, RemoteType } from "@/lib/types";
import { LOCATION_GROUPS, sourceLabel } from "@/lib/vocab";
import { MultiFilter, SingleFilter } from "./FilterChip";
import { activeFilterCount, clearFilters, MIN_OPTIONS, POSTED_OPTIONS, QUICK_VIEWS, type DiscoverState, type QuickView, type Sort } from "./filters";

const MODE_OPTIONS: { value: RemoteType; label: string }[] = [
  { value: "remote", label: "Remote" },
  { value: "hybrid", label: "Hybrid" },
  { value: "onsite", label: "On-site" },
  { value: "unknown", label: "Not stated" },
];

function SearchInput({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const [text, setText] = useState(value);
  const [synced, setSynced] = useState(value);
  const ref = useRef<HTMLInputElement>(null);
  if (value !== synced) {
    // The URL changed (Back, Clear filters): show its value.
    setSynced(value);
    setText(value);
  }
  useEffect(() => {
    if (text === value) return;
    const t = setTimeout(() => onChange(text.trim()), 250);
    return () => clearTimeout(t);
  }, [text, value, onChange]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "/" && !(e.target instanceof HTMLInputElement) && !(e.target instanceof HTMLTextAreaElement)) {
        e.preventDefault();
        ref.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return (
    <div className="relative w-full sm:w-64">
      <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-faint" aria-hidden />
      <input
        ref={ref}
        type="search"
        value={text}
        maxLength={100}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => e.key === "Escape" && (e.currentTarget.blur(), setText(""), onChange(""))}
        placeholder="Filter by title or company"
        aria-label="Filter by title or company"
        className="h-7 w-full rounded-sm border border-border bg-surface-1 pr-8 pl-8 text-sm text-fg placeholder:text-faint focus:border-accent focus:outline-none"
      />
      {!text && <Kbd className="absolute top-1/2 right-1.5 -translate-y-1/2">/</Kbd>}
    </div>
  );
}

function Filters({ state, onChange }: { state: DiscoverState; onChange: (s: DiscoverState) => void }) {
  const sources = useSources();
  const sourceOptions = (sources.data ?? []).filter((s) => s.enabled).map((s) => ({ value: s.key, label: s.display_name || sourceLabel(s.key) }));
  if (!sourceOptions.some((s) => s.value === "manual")) sourceOptions.push({ value: "manual", label: sourceLabel("manual") });
  return (
    <>
      <MultiFilter label="Work mode" options={MODE_OPTIONS} selected={state.modes} onChange={(modes) => onChange({ ...state, modes })} />
      <MultiFilter
        label="Location fit"
        options={LOCATION_GROUPS.map((g) => ({ value: g.value as string, label: g.label }))}
        selected={state.locations}
        onChange={(locations) => onChange({ ...state, locations })}
      />
      <SingleFilter label="Posted" options={POSTED_OPTIONS} value={state.posted} onChange={(posted) => onChange({ ...state, posted })} />
      <SingleFilter label="Match" options={MIN_OPTIONS} value={state.min} onChange={(min) => onChange({ ...state, min })} />
      {sourceOptions.length > 0 && (
        <MultiFilter label="Source" options={sourceOptions} selected={state.sources} onChange={(src) => onChange({ ...state, sources: src })} />
      )}
    </>
  );
}

export function FilterBar({
  state,
  onChange,
  counts,
  resultCount,
  loading,
}: {
  state: DiscoverState;
  onChange: (s: DiscoverState) => void;
  counts: JobCounts | undefined;
  resultCount: number | undefined;
  loading: boolean;
}) {
  const [sheetOpen, setSheetOpen] = useState(false);
  const active = activeFilterCount(state);
  const countFor = (v: QuickView) => (counts ? counts[v] : undefined);
  return (
    <div className="shrink-0 border-b border-border bg-surface-1">
      <div className="flex items-center gap-3 overflow-x-auto px-4 pt-3 pb-2 [scrollbar-width:none]">
        <Segmented<QuickView>
          label="Quick views"
          value={state.view}
          onChange={(view) => onChange({ ...state, view })}
          options={QUICK_VIEWS.map((v) => ({ value: v.value, label: v.label, count: countFor(v.value) }))}
        />
        <div className="ml-auto flex items-center gap-2">
          <Menu>
            <MenuTrigger asChild>
              <Button variant="ghost" size="sm" icon={<ArrowDownWideNarrow />}>
                {state.sort === "priority" ? "Best match" : "Newest"}
              </Button>
            </MenuTrigger>
            <MenuContent>
              <MenuRadioGroup value={state.sort} onValueChange={(v) => onChange({ ...state, sort: v as Sort })}>
                <MenuRadioItem value="priority">Best match</MenuRadioItem>
                <MenuRadioItem value="recent">Newest first</MenuRadioItem>
              </MenuRadioGroup>
            </MenuContent>
          </Menu>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2 px-4 pb-3">
        <SearchInput value={state.q} onChange={(q) => onChange({ ...state, q })} />
        <div className="hidden flex-wrap items-center gap-2 md:flex">
          <Filters state={state} onChange={onChange} />
        </div>
        <Button variant="secondary" size="sm" className="md:hidden" icon={<SlidersHorizontal />} onClick={() => setSheetOpen(true)}>
          Filters{active > 0 ? ` (${active})` : ""}
        </Button>
        <div className="ml-auto flex items-center gap-3 text-sm">
          <span className={cn("tabular text-faint", loading && "opacity-60")} aria-live="polite">
            {resultCount === undefined ? "" : `${resultCount}${resultCount === 200 ? "+" : ""} job${resultCount === 1 ? "" : "s"}`}
          </span>
          {active > 0 && (
            <Button variant="link" size="sm" onClick={() => onChange(clearFilters(state))}>
              Clear filters
            </Button>
          )}
        </div>
      </div>
      <Sheet open={sheetOpen} onOpenChange={setSheetOpen} title="Filters" width={420}>
        <div className="flex flex-wrap gap-2 p-5">
          <Filters state={state} onChange={onChange} />
        </div>
      </Sheet>
    </div>
  );
}
