import { ChevronDown, X } from "lucide-react";
import { Checkbox } from "@/components/ui/checkbox";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/cn";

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
  const toggle = (v: V, on: boolean) => onChange(on ? [...selected, v] : selected.filter((s) => s !== v));
  return (
    <Popover>
      <ChipButton label={label} value={summary(options, selected)} onClear={() => onChange([])} />
      <PopoverContent className="w-60">
        <p className="px-2 pt-1.5 pb-1 eyebrow">{label}</p>
        <ul className="max-h-72 overflow-y-auto">
          {options.map((o) => {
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
