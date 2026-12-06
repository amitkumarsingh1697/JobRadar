import { ChevronDown, ExternalLink } from "lucide-react";
import { useState } from "react";
import { Link, useLocation } from "react-router";
import { StatusDot } from "@/components/ui/badge";
import { cn } from "@/lib/cn";
import { placesSummary } from "@/lib/postings";
import type { Job } from "@/lib/types";
import {
  ELIGIBILITY_LABEL,
  isTracked,
  REMOTE_LABEL,
  sourceLabel,
  STATUS_LABEL,
  STATUS_TONE,
} from "@/lib/vocab";
import { safeUrl } from "./JobActions";

/**
 * Interim (DEC-10.10): every other stored posting with this job's company and title.
 * The list groups by company + title only, so these may be separate openings. Each one
 * opens as its own job, with its own source and links. EB-074 (V2-4) replaces this.
 */
export function OtherPostings({ job }: { job: Job }) {
  const [open, setOpen] = useState(false);
  const { search } = useLocation();
  const postings = job.other_postings;
  if (postings.length === 0) return null;
  const total = job.other_postings_total;
  const summary = placesSummary(postings.map((p) => p.place), total);
  const listId = `other-postings-${job.id}`;

  return (
    <section
      className="mt-3 rounded-md border border-border bg-surface-1"
      aria-label="Other postings with this title"
    >
      <button
        type="button"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-muted hover:text-fg"
      >
        <span className="min-w-0 flex-1 truncate">
          Also listed in {summary}
          <span className="text-faint">
            {" "}
            · {total} other {total === 1 ? "posting" : "postings"} with this
            title
          </span>
        </span>
        <ChevronDown
          className={cn(
            "size-4 shrink-0 transition-transform",
            open && "rotate-180",
          )}
          aria-hidden
        />
      </button>
      {open && (
        <div id={listId} className="border-t border-border">
          <ul className="max-h-64 divide-y divide-border overflow-y-auto">
            {postings.map((p) => {
              const posting = safeUrl(p.url);
              const apply = safeUrl(p.apply_url);
              const status = p.application_status;
              return (
                <li
                  key={p.id}
                  className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-sm"
                >
                  <div className="min-w-0 flex-1">
                    <p
                      className="truncate font-medium text-fg"
                      title={p.locations.join(", ") || p.place}
                    >
                      {p.place}
                    </p>
                    <p className="flex flex-wrap items-center gap-x-1.5 text-xs text-faint">
                      <span>{REMOTE_LABEL[p.remote_type]}</span>
                      <span>·</span>
                      <span>
                        {p.sources.map(sourceLabel).join(", ") ||
                          "Source unknown"}
                      </span>
                      <span>·</span>
                      <span>{ELIGIBILITY_LABEL[p.eligibility]}</span>
                      <span>·</span>
                      <span className="inline-flex items-center gap-1">
                        {isTracked(status) && (
                          <StatusDot tone={STATUS_TONE[status]} />
                        )}
                        {isTracked(status)
                          ? STATUS_LABEL[status]
                          : status === "skipped"
                            ? "Dismissed"
                            : "Not tracked"}
                      </span>
                      <span className="font-mono">
                        #{p.id.replace(/-/g, "").slice(0, 8)}
                      </span>
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-3 text-xs">
                    <Link
                      to={{ pathname: `/jobs/${p.id}`, search }}
                      className="font-medium text-accent hover:underline"
                    >
                      Open
                    </Link>
                    {posting && (
                      <a
                        href={posting}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-muted hover:text-fg"
                      >
                        Posting <ExternalLink className="size-3" aria-hidden />
                      </a>
                    )}
                    {apply && apply !== posting && (
                      <a
                        href={apply}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-muted hover:text-fg"
                      >
                        Apply <ExternalLink className="size-3" aria-hidden />
                      </a>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
          <p className="border-t border-border px-3 py-2 text-xs text-faint">
            Grouped by company and title only. These may be separate openings.
            {total > postings.length &&
              ` Showing the first ${postings.length} of ${total}.`}
          </p>
        </div>
      )}
    </section>
  );
}
