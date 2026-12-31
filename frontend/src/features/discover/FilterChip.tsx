import { ChevronDown, X } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Input, Label, NativeSelect } from "@/components/ui/input";
import { cn } from "@/lib/cn";
import { experienceLabel, payLabel, type DiscoverState, type PayCurrency } from "./filters";

interface Option<V> {
  value: V;
  label: string;
  meta?: string;
}

function summary<V>(options: Option<V>[], selected: V[]): string | null {
  if (selected.length === 0) return null;
  const first = options.find((o) => o.value === selected[0])?.label ?? String(selected[0]);
  return selected.length === 1 ? first : `${first} +${selected.length - 1}`;
}

function ChipButton({ label, value, onClear }: { label: string; value: string | null; onClear: () => void }) {
  const active = value !== null;
  return (
    <span
      className={cn(
        "inline-flex h-7 items-center rounded-sm border text-sm transition-colors",
        active ? "border-accent/40 bg-accent-soft text-fg" : "border-border bg-surface-1 text-muted hover:border-border-strong hover:text-fg",
      )}
    >
      <PopoverTrigger className="inline-flex h-full items-center gap-1 rounded-sm pr-1.5 pl-2.5 font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring">
        <span className={active ? "text-muted" : undefined}>{label}</span>
        {active && <span className="max-w-36 truncate text-fg">: {value}</span>}
        {!active && <ChevronDown className="size-3.5 text-faint" aria-hidden />}
      </PopoverTrigger>
      {active && (
        <button
          type="button"
          onClick={onClear}
          aria-label={`Clear ${label}`}
          className="mr-1 grid size-5 place-items-center rounded-[4px] text-muted hover:bg-surface-3 hover:text-fg"
        >
          <X className="size-3.5" />
        </button>
      )}
    </span>
  );
}

export function MultiFilter<V extends string>({
  label,
  options,
  selected,
  onChange,
}: {
  label: string;
  options: Option<V>[];
  selected: V[];
  onChange: (next: V[]) => void;
}) {
  const [find, setFind] = useState("");
  // A chosen value stays in the list even when no job has it right now.
  const all = [...selected.filter((v) => !options.some((o) => o.value === v)).map((v) => ({ value: v, label: v as string }) as Option<V>), ...options];
  const needle = find.trim().toLowerCase();
  const shown = needle ? all.filter((o) => o.label.toLowerCase().includes(needle)) : all;
  const toggle = (v: V, on: boolean) => onChange(on ? [...selected, v] : selected.filter((s) => s !== v));
  return (
    <Popover>
      <ChipButton label={label} value={summary(all, selected)} onClear={() => onChange([])} />
      <PopoverContent className="w-60">
        <p className="px-2 pt-1.5 pb-1 eyebrow">{label}</p>
        {all.length > 12 && (
          <div className="px-1 pb-1">
            <Input type="search" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find" aria-label={`Find in ${label}`} />
          </div>
        )}
        {shown.length === 0 && <p className="px-2 py-2 text-xs text-faint">{needle ? "Nothing with that name." : "No jobs state this yet."}</p>}
        <ul className="max-h-72 overflow-y-auto">
          {shown.map((o) => {
            const id = `f-${label}-${o.value}`.replace(/\W+/g, "-");
            const on = selected.includes(o.value);
            return (
              <li key={o.value}>
                <label htmlFor={id} className="flex h-8 cursor-pointer items-center gap-2.5 rounded-sm px-2 text-sm text-fg hover:bg-surface-2">
                  <Checkbox id={id} checked={on} onCheckedChange={(v) => toggle(o.value, v)} />
                  <span className="flex-1">{o.label}</span>
                  {o.meta && <span className="text-xs text-faint">{o.meta}</span>}
                </label>
              </li>
            );
          })}
        </ul>
      </PopoverContent>
    </Popover>
  );
}

export function SingleFilter({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: readonly { value: number; label: string }[];
  value: number | null;
  onChange: (next: number | null) => void;
}) {
  const current = options.find((o) => o.value === value)?.label ?? null;
  return (
    <Popover>
      <ChipButton label={label} value={current} onClear={() => onChange(null)} />
      <PopoverContent className="w-52">
        <p className="px-2 pt-1.5 pb-1 eyebrow">{label}</p>
        <div role="radiogroup" aria-label={label}>
          {[{ value: null, label: "Any" } as { value: number | null; label: string }, ...options].map((o) => (
            <button
              key={String(o.value)}
              type="button"
              role="radio"
              aria-checked={value === o.value}
              onClick={() => onChange(o.value)}
              className="flex h-8 w-full items-center gap-2.5 rounded-sm px-2 text-left text-sm text-fg hover:bg-surface-2"
            >
              <span className={cn("grid size-4 place-items-center rounded-full border", value === o.value ? "border-accent" : "border-border-strong")}>
                {value === o.value && <span className="size-2 rounded-full bg-accent" />}
              </span>
              {o.label}
            </button>
          ))}
        </div>
      </PopoverContent>
    </Popover>
  );
}

const field = (form: FormData, name: string): number | null => {
  const raw = String(form.get(name) ?? "").trim();
  const n = Number(raw);
  return raw === "" || !Number.isFinite(n) ? null : Math.max(0, Math.round(n));
};

/** Designations: type one, add it; similar titles count unless you ask for the exact words. */
export function TitleFilter({ state, onChange }: { state: DiscoverState; onChange: (s: DiscoverState) => void }) {
  const [text, setText] = useState("");
  const add = (e: FormEvent) => {
    e.preventDefault();
    const title = text.replace(/,/g, " ").replace(/\s+/g, " ").trim();
    if (!title) return;
    if (!state.titles.includes(title)) onChange({ ...state, titles: [...state.titles, title].slice(0, 5) });
    setText("");
  };
  const value = state.titles.length === 0 ? null : state.titles.length === 1 ? state.titles[0]! : `${state.titles[0]} +${state.titles.length - 1}`;
  return (
    <Popover>
      <ChipButton label="Designation" value={value} onClear={() => onChange({ ...state, titles: [], exact: false })} />
      <PopoverContent className="w-72 p-3">
        <form onSubmit={add} className="flex gap-2">
          <Input value={text} maxLength={100} onChange={(e) => setText(e.target.value)} placeholder="Senior Backend Engineer" aria-label="Designation" disabled={state.titles.length >= 5} />
          <Button type="submit" size="sm" variant="secondary" disabled={!text.trim() || state.titles.length >= 5}>
            Add
          </Button>
        </form>
        {state.titles.length > 0 && (
          <ul className="mt-2 space-y-1">
            {state.titles.map((t) => (
              <li key={t} className="flex items-center justify-between gap-2 rounded-sm bg-surface-2 px-2 py-1 text-sm">
                <span className="min-w-0 truncate">{t}</span>
                <button
                  type="button"
                  aria-label={`Remove ${t}`}
                  onClick={() => onChange({ ...state, titles: state.titles.filter((x) => x !== t) })}
                  className="text-muted hover:text-fg"
                >
                  <X className="size-3.5" />
                </button>
              </li>
            ))}
          </ul>
        )}
        <label htmlFor="f-title-exact" className="mt-3 flex cursor-pointer items-center gap-2 text-sm">
          <Checkbox id="f-title-exact" checked={state.exact} onCheckedChange={(v) => onChange({ ...state, exact: v })} />
          Only these exact words
        </label>
        <p className="mt-2 text-xs text-faint">Otherwise similar titles at a close level count too, such as Lead Backend Engineer.</p>
      </PopoverContent>
    </Popover>
  );
}

export function ExperienceFilter({ state, onChange }: { state: DiscoverState; onChange: (s: DiscoverState) => void }) {
  const apply = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const cap = (n: number | null) => (n === null ? null : Math.min(50, n));
    const a = cap(field(form, "from"));
    const b = cap(field(form, "to"));
    const swap = a !== null && b !== null && a > b;
    onChange({ ...state, expMin: swap ? b : a, expMax: swap ? a : b });
  };
  return (
    <Popover>
      <ChipButton label="Experience" value={experienceLabel(state)} onClear={() => onChange({ ...state, expMin: null, expMax: null, expStated: false })} />
      <PopoverContent className="w-64 p-3">
        <form key={`${state.expMin}-${state.expMax}`} onSubmit={apply} className="flex items-end gap-2">
          <div className="flex-1">
            <Label htmlFor="f-exp-from">From (years)</Label>
            <Input id="f-exp-from" name="from" type="number" min={0} max={50} defaultValue={state.expMin ?? ""} />
          </div>
          <div className="flex-1">
            <Label htmlFor="f-exp-to">To</Label>
            <Input id="f-exp-to" name="to" type="number" min={0} max={50} defaultValue={state.expMax ?? ""} />
          </div>
          <Button type="submit" size="sm" variant="secondary">
            Apply
          </Button>
        </form>
        <label htmlFor="f-exp-stated" className="mt-3 flex cursor-pointer items-center gap-2 text-sm">
          <Checkbox id="f-exp-stated" checked={state.expStated} onCheckedChange={(v) => onChange({ ...state, expStated: v })} />
          Hide jobs that don't say
        </label>
        <p className="mt-2 text-xs text-faint">Shows jobs whose range overlaps yours.</p>
      </PopoverContent>
    </Popover>
  );
}

export function PayFilter({ state, onChange }: { state: DiscoverState; onChange: (s: DiscoverState) => void }) {
  const apply = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const pay = field(form, "pay");
    onChange({ ...state, pay: pay ? Math.min(10_000, pay) : null, payCurrency: form.get("cur") as PayCurrency });
  };
  return (
    <Popover>
      <ChipButton label="Pay" value={payLabel(state)} onClear={() => onChange({ ...state, pay: null })} />
      <PopoverContent className="w-72 p-3">
        <form key={`${state.pay}-${state.payCurrency}`} onSubmit={apply} className="flex items-end gap-2">
          <div className="w-20">
            <Label htmlFor="f-pay">From</Label>
            <Input id="f-pay" name="pay" type="number" min={1} max={10_000} defaultValue={state.pay ?? ""} />
          </div>
          <div className="flex-1">
            <Label htmlFor="f-pay-cur">A year, in</Label>
            <NativeSelect id="f-pay-cur" name="cur" defaultValue={state.payCurrency}>
              <option value="INR">₹ lakh</option>
              <option value="USD">$ thousand</option>
            </NativeSelect>
          </div>
          <Button type="submit" size="sm" variant="secondary">
            Apply
          </Button>
        </form>
        <p className="mt-2 text-xs text-faint">Only jobs that publish their pay. Other currencies are converted at the latest daily rate.</p>
      </PopoverContent>
    </Popover>
  );
}
