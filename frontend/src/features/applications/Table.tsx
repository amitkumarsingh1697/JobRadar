import { createColumnHelper, flexRender, getCoreRowModel, getSortedRowModel, useReactTable, type SortingState } from "@tanstack/react-table";
import { ArrowDown, ArrowUp, CalendarClock } from "lucide-react";
import { useState } from "react";
import { StatusDot } from "@/components/ui/badge";
import { cn } from "@/lib/cn";
import { relativeTime, shortDate } from "@/lib/format";
import type { Application } from "@/lib/types";
import { useNow } from "@/lib/useNow";
import { STATUS_LABEL, STATUS_TONE } from "@/lib/vocab";

const col = createColumnHelper<Application>();

export function ApplicationsTable({ apps, onOpen }: { apps: Application[]; onOpen: (id: string) => void }) {
  const now = useNow();
  const [sorting, setSorting] = useState<SortingState>([{ id: "changed", desc: true }]);
  const columns = [
    col.accessor("title", {
      header: "Role",
      cell: (c) => <span className="font-medium text-fg">{c.getValue()}</span>,
    }),
    col.accessor("company", { header: "Company", cell: (c) => <span className="text-muted">{c.getValue()}</span> }),
    col.accessor("status", {
      header: "Stage",
      cell: (c) => (
        <span className="inline-flex items-center gap-1.5 text-fg">
          <StatusDot tone={STATUS_TONE[c.getValue()]} />
          {STATUS_LABEL[c.getValue()]}
        </span>
      ),
    }),
    col.accessor("applied_at", {
      header: "Applied",
      sortUndefined: "last",
      cell: (c) => <span className="text-muted">{c.getValue() ? shortDate(c.getValue()) : "—"}</span>,
    }),
    col.accessor("follow_up_at", {
      header: "Follow-up",
      sortUndefined: "last",
      cell: (c) => {
        const v = c.getValue();
        if (!v) return <span className="text-faint">—</span>;
        const due = Date.parse(v) <= now;
        return (
          <span className={cn("inline-flex items-center gap-1", due ? "font-medium text-warning" : "text-muted")}>
            <CalendarClock className="size-3.5" aria-hidden />
            {due ? "Due" : shortDate(v)}
          </span>
        );
      },
    }),
    col.accessor("status_changed_at", {
      id: "changed",
      header: "Last change",
      cell: (c) => <span className="text-faint">{relativeTime(c.getValue())}</span>,
    }),
  ];
  // TanStack Table returns fresh functions each render; we do not use the React Compiler.
  // eslint-disable-next-line react-hooks/incompatible-library
  const table = useReactTable({
    data: apps,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  return (
    <div className="p-4">
      {/* Desktop: a real table. Below 768 px: stacked rows with the same data. */}
      <div className="hidden overflow-hidden rounded-md border border-border bg-surface-1 md:block">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-surface-1">
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id} className="border-b border-border">
                {hg.headers.map((h) => {
                  const sorted = h.column.getIsSorted();
                  return (
                    <th key={h.id} scope="col" aria-sort={sorted ? (sorted === "asc" ? "ascending" : "descending") : "none"} className="h-9 px-4 text-left font-normal">
                      <button type="button" onClick={h.column.getToggleSortingHandler()} className="inline-flex items-center gap-1 eyebrow hover:text-fg">
                        {flexRender(h.column.columnDef.header, h.getContext())}
                        {sorted === "asc" && <ArrowUp className="size-3" />}
                        {sorted === "desc" && <ArrowDown className="size-3" />}
                      </button>
                    </th>
                  );
                })}
              </tr>
            ))}
          </thead>
          <tbody className="divide-y divide-border">
            {table.getRowModel().rows.map((r) => (
              <tr
                key={r.id}
                tabIndex={0}
                onClick={() => onOpen(r.original.job_id)}
                onKeyDown={(e) => e.key === "Enter" && onOpen(r.original.job_id)}
                className="h-10 cursor-pointer transition-colors hover:bg-surface-2 focus-visible:bg-surface-2 focus-visible:outline-none"
              >
                {r.getVisibleCells().map((c) => (
                  <td key={c.id} className="max-w-72 truncate px-4">
                    {flexRender(c.column.columnDef.cell, c.getContext())}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="divide-y divide-border rounded-md border border-border bg-surface-1 md:hidden">
        {table.getRowModel().rows.map(({ original: a }) => (
          <li key={a.job_id}>
            <button type="button" onClick={() => onOpen(a.job_id)} className="w-full px-4 py-3 text-left">
              <p className="truncate text-sm font-medium text-fg">{a.title}</p>
              <p className="mt-0.5 flex items-center gap-1.5 text-sm text-muted">
                <span className="truncate">{a.company}</span>
                <span className="ml-auto inline-flex shrink-0 items-center gap-1.5 text-xs">
                  <StatusDot tone={STATUS_TONE[a.status]} />
                  {STATUS_LABEL[a.status]}
                </span>
              </p>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
