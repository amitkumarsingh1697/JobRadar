import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, NativeSelect } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { safeUrl } from "@/features/discover/JobActions";
import { canAcceptAlone, type JobReport, type Suggestion } from "@/features/contributions/api";
import { api, errorMessage } from "@/lib/api";
import { relativeTime } from "@/lib/format";
import { useCapabilities } from "@/lib/queries";

interface JobSide {
  id: string;
  title: string;
  company: string | null;
  locations: string[];
  first_seen_at: string;
  lifecycle_status: string;
  postings: number;
  url: string | null;
  merged_into_id: string | null;
}
interface DuplicatePair {
  id: string;
  similarity: number;
  same_place: boolean;
  status: string;
  a: JobSide;
  b: JobSide;
  survivor_id: string | null;
}
interface EmployerPair {
  id: string;
  a: [string, string, string];
  b: [string, string, string];
  similarity: number;
  status: string;
}

/** The job a merge keeps by default: the one seen first. */
export function defaultSurvivor(p: Pick<DuplicatePair, "a" | "b">): string {
  const a = Date.parse(p.a.first_seen_at);
  const b = Date.parse(p.b.first_seen_at);
  return a < b || (a === b && p.a.id <= p.b.id) ? p.a.id : p.b.id;
}

interface CompanyOption {
  id: string;
  name: string;
}

const KEY = ["admin", "review"] as const;

function Suggestions() {
  const qc = useQueryClient();
  const queue = useQuery({ queryKey: [...KEY, "suggestions"], queryFn: () => api.get<{ items: Suggestion[] }>("/admin/employer-suggestions").then((r) => r.items) });
  const companies = useQuery({
    queryKey: ["companies", "all-approved"],
    queryFn: () => api.get<{ items: CompanyOption[] }>("/companies", { status: "approved", limit: 500 }).then((r) => r.items),
  });
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [links, setLinks] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const decide = async (s: Suggestion, decision: "accepted" | "duplicate" | "rejected") => {
    setBusy(s.id);
    try {
      await api.post(`/admin/employer-suggestions/${encodeURIComponent(s.id)}/decision`, {
        decision,
        employer_id: links[s.id] || null,
        note: notes[s.id]?.trim() || null,
      });
      await qc.invalidateQueries({ queryKey: KEY });
      toast.success(decision === "accepted" ? `Added ${s.employer_name}. The sender was told.` : "Done. The sender was told.");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };
  return (
    <Panel title="Employer suggestions" bodyClassName="p-0 text-sm">
      {queue.isPending ? (
        <Skeleton className="m-4 h-16" />
      ) : !queue.data?.length ? (
        <p className="p-4 text-muted">No suggestions waiting.</p>
      ) : (
        <ul className="divide-y divide-border">
          {queue.data.map((s) => {
            const link = safeUrl(s.url);
            const linked = links[s.id] ?? "";
            return (
              <li key={s.id} className="space-y-2 px-4 py-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="font-medium text-fg">{s.employer_name}</p>
                    <p className="text-xs text-faint">
                      Sent {relativeTime(s.created_at)}
                      {link && (
                        <>
                          {" · "}
                          <a href={link} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 hover:underline">
                            careers link <ExternalLink className="size-3" />
                          </a>
                        </>
                      )}
                    </p>
                    {s.note && <p className="mt-1 max-w-[70ch] text-muted">“{s.note}”</p>}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <NativeSelect aria-label={`Existing employer for ${s.employer_name}`} value={linked} onChange={(e) => setLinks({ ...links, [s.id]: e.target.value })} className="w-56">
                    <option value="">Not in our list yet</option>
                    {(companies.data ?? []).map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </NativeSelect>
                  <Input aria-label="Note to the sender" placeholder="Note to the sender (optional)" value={notes[s.id] ?? ""} maxLength={500} onChange={(e) => setNotes({ ...notes, [s.id]: e.target.value })} className="w-64" />
                  {linked ? (
                    <Button size="sm" loading={busy === s.id} onClick={() => void decide(s, "duplicate")}>
                      Already listed
                    </Button>
                  ) : (
                    <Button size="sm" variant="primary" disabled={!canAcceptAlone(s)} title={canAcceptAlone(s) ? undefined : "No link: pick the employer it matches"} loading={busy === s.id} onClick={() => void decide(s, "accepted")}>
                      Add employer
                    </Button>
                  )}
                  <Button size="sm" variant="danger-ghost" loading={busy === s.id} onClick={() => void decide(s, "rejected")}>
                    Reject
                  </Button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}

function Reports() {
  const qc = useQueryClient();
  const queue = useQuery({ queryKey: [...KEY, "reports"], queryFn: () => api.get<{ items: JobReport[] }>("/admin/job-reports").then((r) => r.items) });
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const resolve = async (r: JobReport, decision: "confirmed" | "rejected") => {
    setBusy(r.id);
    try {
      await api.post(`/admin/job-reports/${encodeURIComponent(r.id)}/resolve`, { decision, note: notes[r.id]?.trim() || null });
      await qc.invalidateQueries({ queryKey: KEY });
      toast.success("Resolved. The reporter was told.");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };
  return (
    <Panel title="Job reports" bodyClassName="p-0 text-sm">
      {queue.isPending ? (
        <Skeleton className="m-4 h-16" />
      ) : !queue.data?.length ? (
        <p className="p-4 text-muted">No open reports.</p>
      ) : (
        <ul className="divide-y divide-border">
          {queue.data.map((r) => (
            <li key={r.id} className="space-y-2 px-4 py-3">
              <div className="min-w-0">
                <p className="flex flex-wrap items-center gap-2 text-fg">
                  <Badge tone="warning">{r.kind_label}</Badge>
                  <Link to={`/jobs/${r.job_id}`} className="font-medium hover:underline">
                    {r.job_title ?? "A job"}
                  </Link>
                  {r.company && <span className="text-muted">at {r.company}</span>}
                </p>
                <p className="text-xs text-faint">
                  Reported {relativeTime(r.created_at)}
                  {r.open_reports_for_job > 1 ? ` · ${r.open_reports_for_job} open reports on this job` : ""}
                </p>
                {r.note && <p className="mt-1 max-w-[70ch] text-muted">“{r.note}”</p>}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Input aria-label="Note to the reporter" placeholder="Note to the reporter (optional)" value={notes[r.id] ?? ""} maxLength={500} onChange={(e) => setNotes({ ...notes, [r.id]: e.target.value })} className="w-64" />
                <Button size="sm" variant="primary" loading={busy === r.id} onClick={() => void resolve(r, "confirmed")}>
                  Confirm and fixed
                </Button>
                <Button size="sm" variant="ghost" loading={busy === r.id} onClick={() => void resolve(r, "rejected")}>
                  Reject
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function Side({ job, keep }: { job: JobSide; keep: boolean }) {
  return (
    <div className="min-w-0 flex-1 rounded-md border border-border px-3 py-2">
      <p className="flex items-center gap-2 font-medium text-fg">
        <Link to={`/jobs/${job.id}`} className="truncate hover:underline">
          {job.title}
        </Link>
        {keep && <Badge tone="success">kept</Badge>}
      </p>
      <p className="truncate text-xs text-faint">
        {[job.company, job.locations.join(", ") || "no location"].filter(Boolean).join(" · ")}
      </p>
      <p className="text-xs text-faint">
        First seen {relativeTime(job.first_seen_at)} · {job.postings} posting{job.postings === 1 ? "" : "s"}
      </p>
    </div>
  );
}

function Duplicates() {
  const qc = useQueryClient();
  const queue = useQuery({ queryKey: [...KEY, "duplicates"], queryFn: () => api.get<{ items: DuplicatePair[] }>("/admin/dedupe-candidates").then((r) => r.items) });
  const [busy, setBusy] = useState<string | null>(null);
  const [keep, setKeep] = useState<Record<string, string>>({});
  const decide = async (p: DuplicatePair, decision: "merge" | "distinct") => {
    setBusy(p.id);
    try {
      const body = decision === "merge" ? { decision, keep: keep[p.id] ?? defaultSurvivor(p) } : { decision };
      await api.post(`/admin/dedupe-candidates/${encodeURIComponent(p.id)}/decision`, body);
      await qc.invalidateQueries({ queryKey: KEY });
      await qc.invalidateQueries({ queryKey: ["jobs"] });
      toast.success(decision === "merge" ? "Merged. Saved jobs and applications moved to the job kept." : "Marked as different jobs.");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };
  return (
    <Panel title="Possible duplicate jobs" bodyClassName="p-0 text-sm">
      {queue.isPending ? (
        <Skeleton className="m-4 h-16" />
      ) : !queue.data?.length ? (
        <p className="p-4 text-muted">No possible duplicates waiting.</p>
      ) : (
        <ul className="divide-y divide-border">
          {queue.data.map((p) => {
            const kept = keep[p.id] ?? defaultSurvivor(p);
            return (
              <li key={p.id} className="space-y-2 px-4 py-3">
                <p className="text-xs text-faint">
                  {Math.round(p.similarity)}% similar title · {p.same_place ? "same place" : "different places"}
                </p>
                <div className="flex flex-col gap-2 md:flex-row">
                  <Side job={p.a} keep={kept === p.a.id} />
                  <Side job={p.b} keep={kept === p.b.id} />
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <NativeSelect aria-label="Job to keep" value={kept} onChange={(e) => setKeep({ ...keep, [p.id]: e.target.value })} className="w-48">
                    <option value={p.a.id}>Keep the first job</option>
                    <option value={p.b.id}>Keep the second job</option>
                  </NativeSelect>
                  <Button size="sm" variant="primary" loading={busy === p.id} onClick={() => void decide(p, "merge")}>
                    Merge
                  </Button>
                  <Button size="sm" variant="ghost" loading={busy === p.id} onClick={() => void decide(p, "distinct")}>
                    Different jobs
                  </Button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}

function EmployerMerges() {
  const qc = useQueryClient();
  const queue = useQuery({ queryKey: [...KEY, "employers"], queryFn: () => api.get<{ items: EmployerPair[] }>("/admin/employer-merge-candidates").then((r) => r.items) });
  const [busy, setBusy] = useState<string | null>(null);
  const decide = async (p: EmployerPair, decision: "merge" | "keep_separate") => {
    setBusy(p.id);
    try {
      await api.post(`/admin/employer-merge-candidates/${encodeURIComponent(p.id)}/decision`, { decision });
      await qc.invalidateQueries({ queryKey: KEY });
      await qc.invalidateQueries({ queryKey: ["companies"] });
      toast.success(decision === "merge" ? "Employers merged." : "Kept as separate employers.");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };
  if (!queue.isPending && !queue.data?.length) return null;
  return (
    <Panel title="Employers that may be the same company" bodyClassName="p-0 text-sm">
      {queue.isPending ? (
        <Skeleton className="m-4 h-16" />
      ) : (
        <ul className="divide-y divide-border">
          {(queue.data ?? []).map((p) => (
            <li key={p.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
              <p className="text-fg">
                <Link to={`/companies/${p.a[0]}`} className="font-medium hover:underline">
                  {p.a[1]}
                </Link>
                <span className="text-muted"> and </span>
                <Link to={`/companies/${p.b[0]}`} className="font-medium hover:underline">
                  {p.b[1]}
                </Link>
                <span className="text-xs text-faint"> · {Math.round(p.similarity)}% similar</span>
              </p>
              <div className="flex gap-2">
                <Button size="sm" variant="primary" loading={busy === p.id} onClick={() => void decide(p, "merge")}>
                  Merge
                </Button>
                <Button size="sm" variant="ghost" loading={busy === p.id} onClick={() => void decide(p, "keep_separate")}>
                  Keep separate
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

/** SCR-26 and SCR-28 (queues): what people sent in and what collection flagged. */
export function ReviewTab() {
  const caps = useCapabilities();
  return (
    <div className="mx-auto max-w-[1100px] space-y-5 p-4 md:p-6">
      {caps.has("admin_review") && (
        <p className="text-sm text-muted">Fix a confirmed job report with the usual tools (Sources, the employer page) before you confirm it. Senders are never shown here.</p>
      )}
      {caps.has("admin_dedupe") && <Duplicates />}
      {caps.has("admin_review") && <Suggestions />}
      {caps.has("admin_review") && <Reports />}
      {caps.has("admin_dedupe") && <EmployerMerges />}
    </div>
  );
}
