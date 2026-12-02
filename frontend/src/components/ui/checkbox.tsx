import { Check } from "lucide-react";
import { Checkbox as C } from "radix-ui";
import { cn } from "@/lib/cn";

export function Checkbox({ checked, onCheckedChange, id, className }: { checked: boolean; onCheckedChange: (v: boolean) => void; id?: string; className?: string }) {
  return (
    <C.Root
      id={id}
      checked={checked}
      onCheckedChange={(v) => onCheckedChange(v === true)}
      className={cn(
        "grid size-4 shrink-0 place-items-center rounded-[4px] border border-border-strong bg-surface-2 transition-colors data-[state=checked]:border-accent data-[state=checked]:bg-accent",
        className,
      )}
    >
      <C.Indicator>
        <Check className="size-3 text-white" strokeWidth={3} />
      </C.Indicator>
    </C.Root>
  );
}
