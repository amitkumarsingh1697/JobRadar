import { CheckCircle2, Download, FileText, ShieldCheck } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, Navigate } from "react-router";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Label, NativeSelect } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { coverage, JobMaterials } from "@/features/jobs/Materials";
import { wording } from "@/features/jobs/wording";
import { downloadUrl } from "@/lib/api";
import { pct, relativeTime, shortDate } from "@/lib/format";
import { useApplications, useCapabilities, useJob, useMaterials, useProfile } from "@/lib/queries";
import type { MaterialKind } from "@/lib/types";
import { KIND_LABEL } from "@/lib/vocab";
import { CommandLine } from "@/components/ui/command-line";

function ProfilePanel() {
  const profile = useProfile();
  const approved = profile.data?.find((p) => p.status === "approved");
  const latest = profile.data?.[0];
  return (
    <Panel title="Claim profile" icon={<ShieldCheck />}>
      <div className="space-y-4 p-4 text-sm">
        {profile.isPending ? (
          <Skeleton className="h-24" />
        ) : !latest ? (
          <>
            <p className="text-muted">No profile imported yet. Every resume line comes from claims you approve, so start here. On the Mac:</p>
            <CommandLine cmd="uv run jobradar profile import data/profile/profile.yaml" />
          </>
        ) : (
          <>
            <div className="flex items-center gap-2">
              {approved ? <CheckCircle2 className="size-4 text-success" aria-hidden /> : null}
              <span className="font-medium text-fg">{approved ? `Revision ${approved.revision} approved` : "Nothing approved yet"}</span>
              {approved?.approved_at && <span className="text-faint">· {shortDate(approved.approved_at)}</span>}
            </div>
            {approved && (
              <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5">
                {Object.entries(approved.counts).map(([k, v]) => (
                  <div key={k} className="flex justify-between gap-2">
                    <dt className="text-muted capitalize">{k.replace(/_/g, " ")}</dt>
                    <dd className="tabular text-fg">{v}</dd>
                  </div>
                ))}
              </dl>
            )}
            {latest.status !== "approved" && (
              <div>
                <p className="text-muted">Revision {latest.revision} is waiting for your approval. Review it, then on the Mac:</p>
                <CommandLine cmd={`uv run jobradar profile approve ${latest.revision}`} />
              </div>
            )}
            <p className="text-xs text-faint">To change claims, edit your private profile file and import it again. Editing in the browser isn't supported yet.</p>
          </>
        )}
      </div>
    </Panel>
  );
}

function TailorPanel() {
  const apps = useApplications();
  const options = (apps.data ?? []).filter((a) => a.status !== "new" && a.status !== "skipped");
  const [jobId, setJobId] = useState("");
  const job = useJob(jobId || undefined);
  return (
    <Panel title="Tailor for a job" icon={<FileText />}>
      <div className="space-y-4 p-4">
        {options.length === 0 ? (
          <p className="text-sm text-muted">
            Save a job in <Link to="/jobs" className="text-accent hover:underline">Jobs</Link> to tailor documents for it here, or use the Application tab on any job.
          </p>
        ) : (
          <div>
            <Label htmlFor="tailor-job">Job</Label>
            <NativeSelect id="tailor-job" value={jobId} onChange={(e) => setJobId(e.target.value)}>
              <option value="">Choose a saved or applied job…</option>
              {options.map((a) => (
                <option key={a.job_id} value={a.job_id}>
                  {a.title} · {a.company}
                </option>
              ))}
            </NativeSelect>
          </div>
        )}
        {jobId && (job.data ? <JobMaterials jobId={jobId} materials={job.data.materials} /> : <Skeleton className="h-32" />)}
        {job.data && job.data.explanation.gaps.length > 0 && (
          <div className="text-sm">
            <p className="mb-1 eyebrow">Gaps the posting shows</p>
            <ul className="list-disc space-y-0.5 pl-5 text-muted marker:text-faint">
              {job.data.explanation.gaps.slice(0, 6).map((g) => (
                <li key={g}>{g}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </Panel>
  );
}

type KindFilter = "all" | MaterialKind;

export function ResumeStudioPage() {
  const caps = useCapabilities();
  if (caps.ready && !caps.has("materials")) return <Navigate to="/" replace />;
  return <ResumeStudio />;
}

function ResumeStudio() {
  const materials = useMaterials();
  const [kind, setKind] = useState<KindFilter>("all");
  const rows = useMemo(() => (materials.data ?? []).filter((m) => kind === "all" || m.kind === kind), [materials.data, kind]);

  return (
    <div className="mx-auto max-w-[1440px] space-y-5 p-4 md:p-6">
      <div>
        <h1 className="text-xl font-semibold">Tailored documents</h1>
        <p className="mt-0.5 text-sm text-muted">Resumes and cover letters tailored per job, built only from claims you approved.</p>
      </div>
      <div className="grid gap-5 lg:grid-cols-12">
        <div className="space-y-5 lg:col-span-4">
          <ProfilePanel />
          <TailorPanel />
        </div>
        <Panel
          className="lg:col-span-8"
          title="Generated documents"
          action={
            <Segmented<KindFilter>
              label="Document type"
              value={kind}
              onChange={setKind}
              options={[
                { value: "all", label: "All" },
                { value: "resume_in", label: "India" },
                { value: "resume_us", label: "US" },
                { value: "cover_letter", label: "Letters" },
              ]}
            />
          }
        >
          {materials.isPending ? (
            <div className="space-y-2 p-4">{Array.from({ length: 5 }, (_, i) => <Skeleton key={i} className="h-9" />)}</div>
          ) : rows.length === 0 ? (
            <EmptyState icon={FileText} title="No documents yet">
              Generate a tailored resume from any job's Application tab, or pick a job on the left.
            </EmptyState>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border text-left">
                    {["Job", "Document", "Made with", "Pages", "Keywords", "Created", ""].map((h, i) => (
                      <th key={i} className="h-9 px-4 eyebrow font-medium whitespace-nowrap">
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {rows.map((m) => {
                    const cov = coverage(m);
                    return (
                      <tr key={m.id} className="h-11 hover:bg-surface-2">
                        <td className="max-w-64 px-4">
                          <Link to={`/jobs/${m.job_id}`} className="block truncate font-medium text-fg hover:underline">
                            {m.job_title}
                          </Link>
                          <span className="block truncate text-xs text-faint">{m.company}</span>
                        </td>
                        <td className="px-4 whitespace-nowrap text-muted">{KIND_LABEL[m.kind]}</td>
                        <td className="px-4 whitespace-nowrap text-muted" title={wording(m).problem ?? undefined}>{wording(m).label.replace(/^./, (c) => c.toUpperCase())}</td>
                        <td className="tabular px-4 text-muted">
                          {m.page_count ? `${m.page_count}/${m.page_limit}` : <span className="text-faint">not checked</span>}
                        </td>
                        <td className="tabular px-4 text-muted">{cov === null ? "—" : pct(cov)}</td>
                        <td className="px-4 whitespace-nowrap text-faint">{relativeTime(m.created_at)}</td>
                        <td className="px-4 text-right">
                          {m.status === "invalid" && <Badge tone="warning" className="mr-2">Needs review</Badge>}
                          {m.path && (
                            <Button asChild variant="ghost" size="sm">
                              <a href={downloadUrl(m.id)} download aria-label={`Download ${KIND_LABEL[m.kind]} for ${m.job_title}`}>
                                <Download />
                              </a>
                            </Button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}
