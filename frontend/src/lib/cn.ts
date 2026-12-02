import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

// Teach tailwind-merge our token names so `text-sm` (size) and `text-muted` (colour)
// never cancel each other out.
const merge = extendTailwindMerge({
  extend: {
    theme: {
      text: ["2xs", "xs", "sm", "base", "md", "lg", "xl", "2xl"],
      color: [
        "bg", "surface-1", "surface-2", "surface-3", "border", "border-strong", "fg", "muted",
        "faint", "accent", "accent-hover", "accent-soft", "accent-fg", "success", "warning",
        "danger", "info", "ring",
      ],
    },
  },
});

export function cn(...inputs: ClassValue[]): string {
  return merge(clsx(inputs));
}
