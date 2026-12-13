import { useQuery } from "@tanstack/react-query";
import { v2 } from "@/lib/api";

export type SuggestionStatus = "pending" | "accepted" | "duplicate" | "rejected";
export type ReportKind = "closed" | "wrong_location" | "wrong_salary" | "wrong_employer" | "duplicate" | "spam" | "other";

export interface Suggestion {
  id: string;
  employer_name: string;
  url: string | null;
  note: string | null;
  status: SuggestionStatus;
  employer_id: string | null;
  employer_name_linked: string | null;
  review_note: string | null;
  created_at: string;
  reviewed_at: string | null;
}

export interface JobReport {
  id: string;
  job_id: string;
  job_title: string | null;
  company: string | null;
  kind: ReportKind;
  kind_label: string;
  note: string | null;
  status: "open" | "confirmed" | "rejected";
  resolution_note: string | null;
  created_at: string;
  resolved_at: string | null;
  open_reports_for_job: number;
}

export const REPORT_KINDS: { value: ReportKind; label: string }[] = [
  { value: "closed", label: "The job is closed" },
  { value: "wrong_location", label: "Wrong location" },
  { value: "wrong_salary", label: "Wrong salary" },
  { value: "wrong_employer", label: "Wrong employer" },
  { value: "duplicate", label: "Duplicate of another job" },
  { value: "spam", label: "Spam or not a real job" },
  { value: "other", label: "Something else" },
];

export const SUGGESTION_STATUS_LABEL: Record<SuggestionStatus, string> = {
  pending: "Waiting for review",
  accepted: "Added",
  duplicate: "Already listed",
  rejected: "Not added",
};

/** What is missing before a report can be sent, or null when it is ready. */
export function reportProblem(kind: ReportKind | "", note: string): string | null {
  if (!kind) return "Pick what is wrong.";
  if (kind === "other" && !note.trim()) return "Tell us what is wrong.";
  if (note.length > 1000) return "Keep the note under 1,000 characters.";
  return null;
}

/** An operator can accept a suggestion on its own only when it carries a link. */
export const canAcceptAlone = (s: Pick<Suggestion, "url">) => Boolean(s.url);

export const SUGGESTIONS_KEY = ["contributions", "suggestions"] as const;
export const useMySuggestions = (enabled: boolean) =>
  useQuery({
    queryKey: SUGGESTIONS_KEY,
    queryFn: () => v2.get<{ items: Suggestion[] }>("/employer-suggestions").then((r) => r.items),
    enabled,
  });
