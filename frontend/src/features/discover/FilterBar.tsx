import { ArrowDownWideNarrow, Bookmark, Search, SlidersHorizontal, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/dialog";
import { Kbd } from "@/components/ui/kbd";
import { Menu, MenuContent, MenuRadioGroup, MenuRadioItem, MenuTrigger } from "@/components/ui/menu";
import { Segmented } from "@/components/ui/segmented";
import { cn } from "@/lib/cn";
import { useJobOptions, useSavedSearches, useSources, type FilterOption } from "@/lib/queries";
import type { JobCounts, RemoteType } from "@/lib/types";
import { LOCATION_GROUPS, sourceLabel } from "@/lib/vocab";
import { ExperienceFilter, MultiFilter, PayFilter, SingleFilter, TitleFilter } from "./FilterChip";
import {
  activeFilterCount,
  APPLICATION_OPTIONS,
  clearFilters,
  ELIGIBILITY_OPTIONS,
  LEVEL_OPTIONS,
  MIN_OPTIONS,
  POSTED_OPTIONS,
  QUICK_VIEWS,
  TIER_OPTIONS,
  type DiscoverState,
  type QuickView,
  type Sort,
} from "./filters";
import { SavedViews } from "./SavedViews";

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
        placeholder="Search titles, companies, text"
        aria-label="Search titles, companies, text"
        className="h-7 w-full rounded-sm border border-border bg-surface-1 pr-8 pl-8 text-sm text-fg placeholder:text-faint focus:border-accent focus:outline-none"
      />
      {!text && <Kbd className="absolute top-1/2 right-1.5 -translate-y-1/2">/</Kbd>}
    </div>
  );
}

type Set = (s: DiscoverState) => void;

/** The filters people reach for first, always on screen. */
function MainFilters({ state, onChange }: { state: DiscoverState; onChange: Set }) {
  return (
    <>
      <TitleFilter state={state} onChange={onChange} />
      <ExperienceFilter state={state} onChange={onChange} />
      <SingleFilter label="Match" options={MIN_OPTIONS} value={state.min} onChange={(min) => onChange({ ...state, min })} />
      <MultiFilter label="Work mode" options={MODE_OPTIONS} selected={state.modes} onChange={(modes) => onChange({ ...state, modes })} />
      <MultiFilter
        label="Location fit"
        options={LOCATION_GROUPS.map((g) => ({ value: g.value as string, label: g.label }))}
        selected={state.locations}
        onChange={(locations) => onChange({ ...state, locations })}
      />
      <PayFilter state={state} onChange={onChange} />
      <SingleFilter label="Posted" options={POSTED_OPTIONS} value={state.posted} onChange={(posted) => onChange({ ...state, posted })} />
    </>
  );
}

const withCount = (options: FilterOption[] | undefined) => (options ?? []).map((o) => ({ value: o.value, label: o.label, meta: String(o.count) }));

const MORE = ["countries", "cities", "skills", "tiers", "industries", "levels", "types", "eligibility", "statuses", "sources"] as const;
type MoreKey = (typeof MORE)[number];

function useMoreFilters(): { key: MoreKey; label: string; group: string; options: { value: string; label: string; meta?: string }[] }[] {
  const options = useJobOptions().data;
  const sources = useSources();
  const sourceOptions = (sources.data ?? []).filter((s) => s.enabled).map((s) => ({ value: s.key, label: s.display_name || sourceLabel(s.key) }));
  if (!sourceOptions.some((s) => s.value === "manual")) sourceOptions.push({ value: "manual", label: sourceLabel("manual") });
  return [
    { key: "countries", label: "Country", group: "Place", options: withCount(options?.country) },
    { key: "cities", label: "City", group: "Place", options: withCount(options?.city) },
    { key: "skills", label: "Skill", group: "Role", options: withCount(options?.skill) },
    { key: "levels", label: "Level", group: "Role", options: LEVEL_OPTIONS },
    { key: "types", label: "Employment type", group: "Role", options: withCount(options?.employment_type).map((o) => ({ ...o, label: o.label.replace(/[_-]/g, " ") })) },
    { key: "tiers", label: "Company size", group: "Company", options: TIER_OPTIONS },
    { key: "industries", label: "Industry", group: "Company", options: withCount(options?.industry) },
    { key: "eligibility", label: "Can you apply", group: "Your status", options: ELIGIBILITY_OPTIONS },
    { key: "statuses", label: "Application", group: "Your status", options: APPLICATION_OPTIONS },
    { key: "sources", label: "Source", group: "Where it was found", options: sourceOptions },
  ];
}

function MoreFilters({ state, onChange, only }: { state: DiscoverState; onChange: Set; only?: MoreKey[] }) {
  const all = useMoreFilters();
  const one = (f: (typeof all)[number]) => (
    <MultiFilter key={f.key} label={f.label} options={f.options} selected={state[f.key]} onChange={(v) => onChange({ ...state, [f.key]: v })} />
  );
  if (only) return <>{all.filter((f) => only.includes(f.key)).map(one)}</>;
  const groups = [...new Set(all.map((f) => f.group))];
  return (
    <div className="space-y-5">
      {groups.map((g) => (
        <section key={g}>
          <p className="mb-2 eyebrow">{g}</p>
          <div className="flex flex-wrap gap-2">{all.filter((f) => f.group === g).map(one)}</div>
        </section>
      ))}
    </div>
  );
}

/** The saved search whose focus and weights score this list. */
function OpenSearch({ id, onClose }: { id: string; onClose: () => void }) {
  const name = useSavedSearches().data?.find((s) => s.id === id)?.name ?? "Saved search";
  return (
    <span className="inline-flex h-7 items-center gap-1.5 rounded-sm border border-accent/50 bg-accent/10 pr-1 pl-2 text-sm text-fg">
      <Bookmark className="size-3.5 text-accent" aria-hidden />
      <span className="max-w-48 truncate">{name}</span>
      <button type="button" aria-label={`Close ${name}`} onClick={onClose} className="grid size-5 place-items-center rounded-sm text-muted hover:text-fg">
        <X className="size-3.5" />
      </button>
    </span>
  );
}

export function FilterBar({
  state,
  onChange,
  counts,
  resultCount,
  loading,
  onOpenView,
}: {
  state: DiscoverState;
  onChange: (s: DiscoverState) => void;
  counts: JobCounts | undefined;
  resultCount: number | undefined;
  loading: boolean;
  onOpenView: (s: DiscoverState) => void;
}) {
  const [sheetOpen, setSheetOpen] = useState(false);
  const active = activeFilterCount(state);
  const moreSet = MORE.filter((k) => state[k].length > 0);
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
          <SavedViews state={state} onOpen={onOpenView} />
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
        {state.search && <OpenSearch id={state.search} onClose={() => onChange({ ...state, search: null })} />}
        <SearchInput value={state.q} onChange={(q) => onChange({ ...state, q })} />
        <div className="hidden flex-wrap items-center gap-2 md:flex">
          <MainFilters state={state} onChange={onChange} />
          {/* Every filter you set shows here, so nothing narrows the list out of sight. */}
          <MoreFilters state={state} onChange={onChange} only={moreSet} />
          <Button variant="ghost" size="sm" icon={<SlidersHorizontal />} onClick={() => setSheetOpen(true)}>
            More filters
          </Button>
        </div>
        <Button variant="secondary" size="sm" className="md:hidden" icon={<SlidersHorizontal />} onClick={() => setSheetOpen(true)}>
          Filters{active > 0 ? ` (${active})` : ""}
        </Button>
        <div className="ml-auto flex items-center gap-3 text-sm">
          <span className={cn("tabular text-faint", loading && "opacity-60")} aria-live="polite">
            {resultCount === undefined ? "" : `${resultCount.toLocaleString("en-IN")} job${resultCount === 1 ? "" : "s"}`}
          </span>
          {active > 0 && (
            <Button variant="link" size="sm" onClick={() => onChange(clearFilters(state))}>
              Reset filters
            </Button>
          )}
        </div>
      </div>
      <Sheet open={sheetOpen} onOpenChange={setSheetOpen} title="Filters" width={420}>
        <div className="space-y-5 p-5">
          <section className="md:hidden">
            <p className="mb-2 eyebrow">Main filters</p>
            <div className="flex flex-wrap gap-2">
              <MainFilters state={state} onChange={onChange} />
            </div>
          </section>
          <MoreFilters state={state} onChange={onChange} />
          {active > 0 && (
            <Button variant="secondary" size="sm" onClick={() => onChange(clearFilters(state))}>
              Reset filters
            </Button>
          )}
        </div>
      </Sheet>
    </div>
  );
}
