import { Bookmark } from "lucide-react";
import { forwardRef } from "react";
import { StatusDot } from "@/components/ui/badge";
import { ScoreRing } from "@/components/ui/score-ring";
import { Tooltip } from "@/components/ui/tooltip";
import { cn } from "@/lib/cn";
import { age, experience, salary } from "@/lib/format";
import type { Job } from "@/lib/types";
import { isTracked, locationFit, STATUS_LABEL, STATUS_TONE } from "@/lib/vocab";

/** JR-P1-06: a short salary note on the row, only where it tells you something. */
const SALARY_CHIP: Record<string, { label: string; tone: "success" | "warning" }> = {
  meets_target: { label: "Preferred pay", tone: "success" },
  near_floor: { label: "Near your minimum", tone: "warning" },
  below_floor: { label: "Below your minimum", tone: "warning" },
};

export function jobState(job: Job, since: string): { label: string; tone: "accent" | "warning" | "info" | "neutral" | "success" } | null {
  const s = job.application_status;
  if (s === "skipped") return { label: "Dismissed", tone: "neutral" };
  if (isTracked(s)) return { label: STATUS_LABEL[s], tone: STATUS_TONE[s] === "danger" ? "neutral" : (STATUS_TONE[s] as "accent") };
  if (job.eligibility === "uncertain") return { label: "Needs review", tone: "warning" };
  if (job.eligibility_source === "you") return { label: job.eligibility === "eligible" ? "You can apply" : "Not for you", tone: "neutral" };
  if (job.first_seen_at >= since) return { label: "New", tone: "accent" };
  return null;
}

interface Props {
  job: Job;
  selected: boolean;
  since: string;
  onSelect: () => void;
  onToggleSave: () => void;
}

export const JobRow = forwardRef<HTMLDivElement, Props>(function JobRow({ job, selected, since, onSelect, onToggleSave }, ref) {
  const fit = locationFit(job);
  const saved = job.application_status === "shortlisted";
  const state = jobState(job, since);
  const exp = experience(job.experience_min, job.experience_max);
  const pay = salary(job.salary);
  const posted = job.posted_at ? age(job.posted_at) : `seen ${age(job.first_seen_at)}`;
  const meta = [exp, pay, posted].filter(Boolean) as string[];
  const salaryFit = job.salary_status ? SALARY_CHIP[job.salary_status] : undefined;
  const dismissed = job.application_status === "skipped";

  return (
    <div
      ref={ref}
      role="option"
      aria-selected={selected}
      id={`job-${job.id}`}
      tabIndex={-1}
      onClick={onSelect}
      className={cn(
        "group relative flex cursor-pointer gap-3 border-b border-border px-4 py-3 transition-colors duration-100",
        selected ? "bg-surface-3" : "hover:bg-surface-2",
        dismissed && "opacity-60",
      )}
    >
      {selected && <span className="absolute inset-y-0 left-0 w-0.5 bg-accent" aria-hidden />}
      <ScoreRing score={job.priority} band={job.band} className="mt-0.5" />
      <div className="min-w-0 flex-1">
        <div className="flex items-start gap-2">
          <p className="min-w-0 flex-1 truncate text-base font-medium text-fg" title={job.title}>
            {job.title}
          </p>
          <Tooltip content={saved ? "Unsave (S)" : "Save (S)"}>
            {/* Mouse shortcut only: rows are listbox options, which can't hold controls.
                Keyboard and screen-reader users save with S or from the detail pane. */}
            <span
              aria-hidden
              onClick={(e) => {
                e.stopPropagation();
                onToggleSave();
              }}
              className={cn(
                "-mt-0.5 -mr-1 grid size-6 shrink-0 place-items-center rounded-sm transition-opacity hover:bg-surface-3",
                saved ? "text-accent" : "text-faint opacity-0 group-hover:opacity-100",
                selected && "opacity-100",
              )}
            >
              <Bookmark className="size-4" fill={saved ? "currentColor" : "none"} />
            </span>
          </Tooltip>
        </div>
        <p className="mt-0.5 truncate text-sm text-muted">
          {job.company}
          <span className="text-faint"> · </span>
          <span className={fit.tone === "warning" ? "text-warning" : undefined}>{fit.label}</span>
        </p>
        <div className="mt-1 flex items-center gap-1.5 text-sm text-faint">
          <span className="truncate">{meta.join(" · ")}</span>
          {salaryFit && (
            <span className={cn("shrink-0 text-xs", salaryFit.tone === "warning" ? "text-warning" : "text-success")}>{salaryFit.label}</span>
          )}
          {state && (
            <span className="ml-auto inline-flex shrink-0 items-center gap-1.5 text-xs font-medium text-muted">
              <StatusDot tone={state.tone} />
              {state.label}
            </span>
          )}
        </div>
        {!!job.worth_reasons?.length && <p className="mt-0.5 text-sm text-muted">{job.worth_reasons.join(" · ")}</p>}
        {job.also_posted > 0 && (
          // EB-074: the same job, merged by a deterministic key (another site or link).
          <p className="mt-0.5 text-sm text-faint">
            Also posted {job.also_posted} more {job.also_posted === 1 ? "time" : "times"}
          </p>
        )}
      </div>
    </div>
  );
});
