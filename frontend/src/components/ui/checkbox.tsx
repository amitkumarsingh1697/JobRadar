import { Check, Minus } from "lucide-react";
import { Checkbox as C } from "radix-ui";
import { cn } from "@/lib/cn";

export function Checkbox({
  checked,
  onCheckedChange,
  id,
  className,
  label,
}: {
  checked: boolean | "indeterminate";
  onCheckedChange: (v: boolean) => void;
  id?: string;
  className?: string;
  /** Accessible name when no visible <label> points at it. */
  label?: string;
}) {
  return (
    <C.Root
      id={id}
      aria-label={label}
      checked={checked}
      onCheckedChange={(v) => onCheckedChange(v === true)}
      className={cn(
        "grid size-4 shrink-0 place-items-center rounded-[4px] border border-border-strong bg-surface-2 transition-colors data-[state=checked]:border-accent data-[state=checked]:bg-accent data-[state=indeterminate]:border-accent data-[state=indeterminate]:bg-accent",
        className,
      )}
    >
      <C.Indicator>
        {checked === "indeterminate" ? <Minus className="size-3 text-white" strokeWidth={3} /> : <Check className="size-3 text-white" strokeWidth={3} />}
      </C.Indicator>
    </C.Root>
  );
}
