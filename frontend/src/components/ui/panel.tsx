import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

/** A bordered section with an optional title row. Never nested inside another Panel. */
export function Panel({
  title,
  icon,
  action,
  children,
  className,
  bodyClassName,
  id,
}: {
  title?: ReactNode;
  icon?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
  id?: string;
}) {
  return (
    <section id={id} className={cn("flex min-w-0 flex-col rounded-md border border-border bg-surface-1", className)}>
      {title && (
        <header className="flex h-11 items-center justify-between gap-3 border-b border-border px-4">
          <h2 className="flex items-center gap-2 text-md font-semibold text-fg [&_svg]:size-4 [&_svg]:text-muted">
            {icon}
            {title}
          </h2>
          {action}
        </header>
      )}
      <div className={cn("min-h-0 flex-1", bodyClassName)}>{children}</div>
    </section>
  );
}

export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-xl font-semibold text-fg">{title}</h1>
        {description && <p className="mt-0.5 text-sm text-muted">{description}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}
