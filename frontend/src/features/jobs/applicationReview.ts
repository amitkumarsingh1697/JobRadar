import type { ApplicationReview, AppliedVia, EmailDraft } from "@/lib/types";

/** Required questions nobody answers before the form opens. */
export function blankRequired(r: Pick<ApplicationReview, "questions">): number {
  return r.questions.filter((q) => q.required && !q.value).length;
}

export const VIA_LABEL: Record<AppliedVia, string> = {
  form: "Application form",
  email: "Email",
  company_site: "Company website",
  job_board: "Job board",
  referral: "Referral",
  other: "Another way",
};

/** Today as a date input value, in the browser's time zone. */
export function dateInput(when: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${when.getFullYear()}-${pad(when.getMonth() + 1)}-${pad(when.getDate())}`;
}

/** A picked day as a time to store: now for today, else noon that day. */
export function submittedAt(day: string, now: Date): string | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return null;
  if (day === dateInput(now)) return now.toISOString();
  const noon = new Date(`${day}T12:00:00`);
  return Number.isNaN(noon.getTime()) || noon > now ? null : noon.toISOString();
}

/** The whole email as text, for a mail app that JobRadar can't reach. */
export function emailAsText(e: Pick<EmailDraft, "to" | "subject" | "body">): string {
  return `To: ${e.to}\nSubject: ${e.subject}\n\n${e.body}`;
}

export function emailProblem(subject: string, body: string): string | null {
  if (!subject.trim()) return "Give the email a subject.";
  if (!body.trim()) return "Write a message.";
  return null;
}

/** Gmail's Drafts folder, in the account that holds the draft. */
export function draftsUrl(account: string): string {
  return `https://mail.google.com/mail/?authuser=${encodeURIComponent(account)}#drafts`;
}
