import { useEffect, useRef } from "react";
import { Skeleton } from "@/components/ui/skeleton";
import type { Job } from "@/lib/types";
import { JobRow } from "./JobRow";

export function JobListSkeleton({ rows = 8 }: { rows?: number }) {
  return (
    <div aria-busy aria-label="Loading jobs">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex gap-3 border-b border-border px-4 py-3">
          <Skeleton className="size-7 rounded-full" />
          <div className="flex-1 space-y-2">
            <Skeleton className="h-4 w-3/4" />
            <Skeleton className="h-3 w-1/2" />
            <Skeleton className="h-3 w-2/5" />
          </div>
        </div>
      ))}
    </div>
  );
}

export function JobList({
  jobs,
  selectedId,
  since,
  onSelect,
  onToggleSave,
}: {
  jobs: Job[];
  selectedId: string | undefined;
  since: string;
  onSelect: (id: string) => void;
  onToggleSave: (job: Job) => void;
}) {
  const rowRefs = useRef(new Map<string, HTMLDivElement>());
  useEffect(() => {
    if (!selectedId) return;
    rowRefs.current.get(selectedId)?.scrollIntoView({ block: "nearest" });
  }, [selectedId]);

  return (
    <div role="listbox" tabIndex={0} aria-label="Jobs" className="focus-visible:outline-none" aria-activedescendant={selectedId ? `job-${selectedId}` : undefined}>
      {jobs.map((job) => (
        <JobRow
          key={job.id}
          ref={(el) => {
            if (el) rowRefs.current.set(job.id, el);
            else rowRefs.current.delete(job.id);
          }}
          job={job}
          since={since}
          selected={job.id === selectedId}
          onSelect={() => onSelect(job.id)}
          onToggleSave={() => onToggleSave(job)}
        />
      ))}
    </div>
  );
}
