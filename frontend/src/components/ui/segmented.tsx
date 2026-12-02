import { cn } from "@/lib/cn";

export interface SegmentOption<V extends string> {
  value: V;
  label: string;
  count?: number;
  icon?: React.ReactNode;
}

/** A row of mutually exclusive options (quick views, Board / Table). */
export function Segmented<V extends string>({
  value,
  onChange,
  options,
  label,
  className,
}: {
  value: V;
  onChange: (value: V) => void;
  options: SegmentOption<V>[];
  label: string;
  className?: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className={cn("flex items-center gap-0.5 rounded-md bg-surface-2 p-0.5", className)}>
      {options.map((o) => {
        const active = o.value === value;
        return (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => onChange(o.value)}
            className={cn(
              "inline-flex h-7 items-center gap-1.5 rounded-sm px-2.5 text-sm font-medium whitespace-nowrap transition-colors [&_svg]:size-3.5",
              active ? "bg-surface-1 text-fg shadow-[0_1px_2px_rgb(0_0_0/0.25)] dark:bg-surface-3" : "text-muted hover:text-fg",
            )}
          >
            {o.icon}
            {o.label}
            {o.count !== undefined && <span className={cn("tabular text-xs", active ? "text-muted" : "text-faint")}>{o.count}</span>}
          </button>
        );
      })}
    </div>
  );
}
