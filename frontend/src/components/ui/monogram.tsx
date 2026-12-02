import { cn } from "@/lib/cn";
import { initials } from "@/lib/format";

/** A company or person mark from initials. No remote logos (CSP: images only from this server). */
export function Monogram({ name, size = 32, className }: { name: string; size?: 24 | 28 | 32 | 40; className?: string }) {
  return (
    <span
      aria-hidden
      className={cn(
        "grid shrink-0 place-items-center rounded-md border border-border bg-surface-3 font-semibold text-muted",
        size >= 40 ? "text-base" : size >= 32 ? "text-sm" : "text-xs",
        className,
      )}
      style={{ width: size, height: size }}
    >
      {initials(name).slice(0, size >= 32 ? 2 : 1)}
    </span>
  );
}
