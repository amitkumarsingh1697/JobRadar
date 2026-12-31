// The one place where engine values become words people read. Matches the Telegram wording.
import type { AppStatus, Eligibility, IndiaEligibility, Job, MaterialKind, RemoteType } from "./types";

export type Tone = "neutral" | "accent" | "success" | "warning" | "danger" | "info";

export const STATUS_LABEL: Record<AppStatus, string> = {
  new: "Not tracked",
  shortlisted: "Saved",
  applied: "Applied",
  assessment: "Assessment",
  interview: "Interview",
  offer: "Offer",
  rejected: "Rejected",
  skipped: "Dismissed",
  withdrawn: "Withdrawn",
  closed: "Closed",
  follow_up_due: "Follow-up due",
  no_response: "No response",
};

export const STATUS_TONE: Record<AppStatus, Tone> = {
  new: "neutral",
  shortlisted: "accent",
  applied: "info",
  assessment: "info",
  interview: "accent",
  offer: "success",
  rejected: "neutral",
  skipped: "neutral",
  withdrawn: "neutral",
  closed: "neutral",
  follow_up_due: "warning",
  no_response: "neutral",
};

/** Pipeline columns, in order. "follow_up_due" is shown as a flag on Applied cards. */
export const PIPELINE: AppStatus[] = ["shortlisted", "applied", "assessment", "interview", "offer"];
export const CLOSED: AppStatus[] = ["rejected", "withdrawn", "no_response", "closed"];
/** Statuses the owner can pick for a tracked job (engine-only states are left out). */
export const PICKABLE: AppStatus[] = [...PIPELINE, "rejected", "withdrawn", "no_response"];

export const ACTIVE_STATUSES: AppStatus[] = ["applied", "assessment", "interview", "follow_up_due", "offer"];

export function stageOf(status: AppStatus): AppStatus {
  return status === "follow_up_due" ? "applied" : status;
}

export function isTracked(status: AppStatus | null | undefined): status is AppStatus {
  return !!status && status !== "new" && status !== "skipped";
}

export const ELIGIBILITY_LABEL: Record<Eligibility, string> = {
  eligible: "Eligible",
  uncertain: "Needs review",
  rejected: "Filtered out",
  unevaluated: "Not scored yet",
};

export const REMOTE_LABEL: Record<RemoteType, string> = {
  remote: "Remote",
  hybrid: "Hybrid",
  onsite: "On-site",
  unknown: "Work mode unknown",
};

export const LOCATION_GROUPS = [
  { value: "remote_india", label: "Remote, India OK" },
  { value: "noida", label: "Noida" },
  { value: "ncr", label: "Gurugram / NCR" },
  { value: "india", label: "Elsewhere in India" },
  { value: "abroad", label: "Abroad" },
  { value: "unknown", label: "Unclear" },
] as const;

export const KIND_LABEL: Record<MaterialKind, string> = {
  resume_in: "India resume",
  resume_us: "US resume",
  cover_letter: "Cover letter",
};

export const COMPONENT_LABEL: Record<string, string> = {
  skills: "Skills",
  experience: "Experience",
  role: "Role",
  domain: "Domain",
  projects: "Projects",
  leadership: "Leadership",
  education: "Education",
  fitness: "Profile fit",
  location: "Location",
  compensation: "Compensation",
  freshness: "Freshness",
  eligibility: "Eligibility",
  company: "Company",
  core_skills: "Skills",
  role_alignment: "Role",
  seniority_experience: "Level",
  technical_depth: "Technical depth",
  education_certs: "Education",
};

export const SOURCE_LABEL: Record<string, string> = {
  greenhouse: "Greenhouse",
  lever: "Lever",
  ashby: "Ashby",
  workable: "Workable",
  remotive: "Remotive",
  remoteok: "Remote OK",
  himalayas: "Himalayas",
  wwr: "We Work Remotely",
  hackernews: "Hacker News",
  manual: "Added by you",
  own_feed: "Your job feeds",
  gmail: "Email alert",
};

export const sourceLabel = (key: string) => SOURCE_LABEL[key] ?? key.replace(/_/g, " ");

const INDIA_OK: IndiaEligibility[] = ["confirmed", "likely"];

/** One line answering "can I do this job from Noida?". */
export function locationFit(job: Pick<Job, "location_tier" | "india_eligibility" | "remote_type" | "locations">): {
  label: string;
  tone: Tone;
} {
  const tier = job.location_tier;
  const first = job.locations[0];
  switch (tier) {
    case 1:
    case 2:
      return { label: job.india_eligibility === "confirmed" ? "Remote, India OK" : "Remote, India likely", tone: "success" };
    case 3:
      return { label: `Noida${job.remote_type === "hybrid" ? " · hybrid" : ""}`, tone: "success" };
    case 4:
      return { label: `Gurugram${job.remote_type === "hybrid" ? " · hybrid" : ""}`, tone: "success" };
    case 5:
      return { label: `${first ?? "Delhi NCR"}`, tone: "success" };
    case 6:
      return { label: first ? `${first}` : "India", tone: "neutral" };
    case 7:
      return { label: first ? `${first} · abroad` : "Abroad", tone: "warning" };
    default:
      if (job.remote_type === "remote") {
        return INDIA_OK.includes(job.india_eligibility)
          ? { label: "Remote, India likely", tone: "success" }
          : { label: "Remote · India unclear", tone: "warning" };
      }
      return { label: first ?? "Location unclear", tone: "warning" };
  }
}

const BAND: Record<string, { label: string; tone: Tone }> = {
  strong: { label: "Strong match", tone: "success" },
  good: { label: "Good match", tone: "accent" },
  partial: { label: "Fair match", tone: "neutral" },
  weak: { label: "Weak match", tone: "neutral" },
};

/**
 * The words and colour for a match score. The matching's own band wins (it reads how well
 * the job fits the profile); the score alone decides only for the old evaluator's jobs.
 */
export function matchBand(score: number | null | undefined, band?: string | null): { label: string; tone: Tone } {
  if (score === null || score === undefined) return { label: "Not scored yet", tone: "neutral" };
  const named = band ? BAND[band] : undefined;
  if (named) return named;
  if (score >= 80) return { label: "Strong match", tone: "success" };
  if (score >= 65) return { label: "Good match", tone: "accent" };
  return { label: "Fair match", tone: "neutral" };
}

export const TRIGGER_LABEL: Record<string, string> = {
  schedule: "Scheduled",
  manual_web: "Manual",
  manual_telegram: "Telegram",
  cli: "Terminal",
};

export const RUN_STATUS_TONE: Record<string, Tone> = {
  succeeded: "success",
  partial: "warning",
  failed: "danger",
  running: "info",
  queued: "info",
  cancelled: "neutral",
};

export const SCHEDULE_KIND_LABEL: Record<string, string> = {
  pipeline: "Job search",
  company_discovery: "Company discovery",
  gmail_sync: "Gmail check",
  backup: "Backup",
};

const CRON_WORDS: Record<string, string> = {
  "0 * * * *": "Every hour",
  "0 */3 * * *": "Every 3 hours",
  "0 */6 * * *": "Every 6 hours",
  "0 */12 * * *": "Every 12 hours",
  "0 9 * * *": "Daily at 9 AM",
  "0 9,18 * * *": "Daily at 9 AM and 6 PM",
  "0 9 * * 1-5": "Weekdays at 9 AM",
  "0 7 * * 0": "Sundays at 7 AM",
  "20 * * * *": "Every hour (at :20)",
  "30 2 * * *": "Daily at 2:30 AM",
};

/** A cron line in words when it's a common one, else the cron itself. */
export function cronWords(cron: string): string {
  const known = CRON_WORDS[cron.trim()];
  if (known) return known;
  const m = cron.trim().match(/^(\d{1,2}) (\d{1,2}) \* \* \*$/);
  if (m) return `Daily at ${String(m[2]).padStart(2, "0")}:${String(m[1]).padStart(2, "0")}`;
  return cron;
}

export const EMAIL_KIND_LABEL: Record<string, string> = {
  application_received: "Application received",
  rejection: "Rejection",
  interview: "Interview invite",
  assessment: "Assessment",
  offer: "Offer",
  recruiter: "Recruiter message",
  job_alert: "Job alert",
  info_request: "Asks for details",
  position_closed: "Position closed",
  promotional: "Promotional",
  other: "Other",
};

/**
 * Lifecycle badge for a job (CANONICAL §3). Open jobs need no badge; the others say
 * plainly why the job may no longer be available. Unknown values show nothing.
 */
export function lifecycleBadge(status: string | undefined): { label: string; tone: Tone; hint: string } | null {
  switch (status) {
    case "stale":
      return { label: "Not recently confirmed", tone: "warning", hint: "Its job board hasn't been fetched in full lately, so it may have closed." };
    case "removed_from_source":
      return { label: "Removed from the board", tone: "danger", hint: "It was missing from two complete fetches of the employer's board." };
    case "closed":
      return { label: "Closed", tone: "danger", hint: "The employer closed this job." };
    case "expired":
      return { label: "Expired", tone: "danger", hint: "The posting passed its closing date." };
    case "restricted":
      return { label: "Restricted", tone: "warning", hint: "The source limits who can see or apply to this job." };
    default:
      return null;
  }
}
