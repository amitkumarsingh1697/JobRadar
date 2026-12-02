import { Popover as P } from "radix-ui";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export const Popover = P.Root;
export const PopoverTrigger = P.Trigger;
export const PopoverClose = P.Close;
export const PopoverAnchor = P.Anchor;

export function PopoverContent({
  children,
  className,
  align = "start",
  side,
}: {
  children: ReactNode;
  className?: string;
  align?: "start" | "center" | "end";
  side?: "top" | "bottom" | "left" | "right";
}) {
  return (
    <P.Portal>
      <P.Content
        align={align}
        side={side}
        sideOffset={6}
        collisionPadding={12}
        className={cn(
          "z-50 w-64 animate-slide-up rounded-md border border-border bg-surface-1 p-1 text-sm text-fg shadow-overlay outline-none",
          className,
        )}
      >
        {children}
      </P.Content>
    </P.Portal>
  );
}
