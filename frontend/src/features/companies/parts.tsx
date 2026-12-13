import { ChevronLeft, ChevronRight, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import { Tooltip } from "@/components/ui/tooltip";
import { cn } from "@/lib/cn";
import { TIER_HINT, TIER_LABEL, tierWhy, type TierEvidence } from "./api";

export function SearchBox({ value, onChange, label, placeholder }: { value: string; onChange: (v: string) => void; label: string; placeholder: string }) {
  return (
    <div className="relative w-full sm:w-72">
      <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-faint" aria-hidden />
      <input
        type="search"
        value={value}
        maxLength={100}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        aria-label={label}
        className="h-8 w-full rounded-sm border border-border bg-surface-1 pr-2 pl-8 text-sm placeholder:text-faint focus:border-accent focus:outline-none"
      />
    </div>
  );
}

type TierValue = "all" | "1" | "2" | "3";

export function TierFilter({ value, onChange }: { value: number | null; onChange: (v: number | null) => void }) {
  return (
    <Segmented<TierValue>
      label="Company size"
      value={value ? (String(value) as TierValue) : "all"}
      onChange={(v) => onChange(v === "all" ? null : Number(v))}
      options={[
        { value: "all", label: "Any size" },
        { value: "1", label: "Tier 1" },
        { value: "2", label: "Tier 2" },
        { value: "3", label: "Tier 3" },
      ]}
    />
  );
}

/** Size tier with the registry facts behind it on hover. */
export function TierBadge({ tier, evidence, className }: { tier: number | null; evidence?: TierEvidence; className?: string }) {
  if (!tier) return <span className="text-faint">—</span>;
  const why = tierWhy(evidence);
  return (
    <Tooltip content={why || TIER_HINT[tier]}>
      <span
        tabIndex={0}
        aria-label={`${TIER_LABEL[tier]}: ${why || TIER_HINT[tier]}`}
        className={cn(
          "inline-flex h-5 items-center rounded-sm border px-1.5 text-xs font-medium",
          tier === 1 ? "border-accent/50 text-accent" : tier === 2 ? "border-info/50 text-info" : "border-border text-muted",
          className,
        )}
      >
        {TIER_LABEL[tier]}
      </span>
    </Tooltip>
  );
}

export function pageLabel(offset: number, limit: number, total: number): string {
  if (total === 0) return "0 companies";
  const end = Math.min(offset + limit, total);
  return `${(offset + 1).toLocaleString("en-IN")}–${end.toLocaleString("en-IN")} of ${total.toLocaleString("en-IN")}`;
}

export function Pager({ offset, limit, total, onChange }: { offset: number; limit: number; total: number; onChange: (offset: number) => void }) {
  if (total <= limit && offset === 0) return <p className="text-xs text-faint tabular">{pageLabel(offset, limit, total)}</p>;
  return (
    <nav aria-label="Pages" className="flex items-center justify-end gap-2 text-sm">
      <span className="tabular text-muted">{pageLabel(offset, limit, total)}</span>
      <Button size="sm" variant="ghost" icon={<ChevronLeft />} disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))} aria-label="Previous page" />
      <Button size="sm" variant="ghost" icon={<ChevronRight />} disabled={offset + limit >= total} onClick={() => onChange(offset + limit)} aria-label="Next page" />
    </nav>
  );
}
