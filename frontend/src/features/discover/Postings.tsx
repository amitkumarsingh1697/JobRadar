import { ChevronDown, ExternalLink } from "lucide-react";
import { useState } from "react";
import { Link, useLocation } from "react-router";
import { cn } from "@/lib/cn";
import { shortDate } from "@/lib/format";
import { useJobPostings } from "@/lib/queries";
import type { Job } from "@/lib/types";
import { sourceLabel } from "@/lib/vocab";
import { safeUrl } from "./JobActions";

/**
 * EB-074 (PRD-JOB-012): "Also posted N more times" lists every posting merged into this
 * job by a deterministic key, with its site, link and place as posted. Possible duplicates
 * (same company and title only) are listed apart with the reason, and are never merged.
 */
export function Postings({ job }: { job: Job }) {
  const [open, setOpen] = useState(false);
  const { search } = useLocation();
  const info = useJobPostings(job.id);
  const data = info.data;
  if (!data) return null;
  const more = data.also_posted;
  const dupes = data.possible_duplicates;
  if (more === 0 && dupes.length === 0) return null;
  const listId = `postings-${job.id}`;
  const label = [
    more > 0 ? `Also posted ${more} more ${more === 1 ? "time" : "times"}` : null,
    dupes.length > 0 ? `${dupes.length} possible ${dupes.length === 1 ? "duplicate" : "duplicates"}` : null,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <section className="mt-3 rounded-md border border-border bg-surface-1" aria-label="Where this job is posted">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-muted hover:text-fg"
      >
        <span className="min-w-0 flex-1 truncate">{label}</span>
        <ChevronDown className={cn("size-4 shrink-0 transition-transform", open && "rotate-180")} aria-hidden />
      </button>
      {open && (
        <div id={listId} className="border-t border-border">
          {data.postings.length > 0 && (
            <ul className="max-h-64 divide-y divide-border overflow-y-auto" aria-label="Postings of this job">
              {data.postings.map((p, i) => {
                const url = safeUrl(p.url);
                return (
                  <li key={`${p.source}-${i}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-sm">
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium text-fg">{p.source_name || sourceLabel(p.source)}</p>
                      <p className="text-xs text-faint">
                        {p.location_as_posted ?? "Location as posted not stated"}
                        {p.first_seen_at && ` · first seen ${shortDate(p.first_seen_at)}`}
                        {p.last_seen_at && ` · last seen ${shortDate(p.last_seen_at)}`}
                      </p>
                    </div>
                    {url && (
                      <a href={url} target="_blank" rel="noopener noreferrer" className="inline-flex shrink-0 items-center gap-1 text-xs text-muted hover:text-fg">
                        Posting <ExternalLink className="size-3" aria-hidden />
                      </a>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
          {dupes.length > 0 && (
            <div className="border-t border-border">
              <p className="px-3 pt-2 text-xs font-medium text-muted">Possible duplicates, not merged</p>
              <ul className="divide-y divide-border" aria-label="Possible duplicates">
                {dupes.map((d) => (
                  <li key={d.job_id} className="flex items-center gap-3 px-3 py-2 text-sm">
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-fg">
                        {d.title} · {d.employer.name}
                      </p>
                      <p className="text-xs text-faint">{d.reason}</p>
                    </div>
                    <Link to={{ pathname: `/jobs/${d.job_id}`, search }} className="shrink-0 text-xs font-medium text-accent hover:underline">
                      Open
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
