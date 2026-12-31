import { AlertCircle, Compass, MousePointerClick } from "lucide-react";
import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Kbd } from "@/components/ui/kbd";
import { Monogram } from "@/components/ui/monogram";
import { ScoreRing } from "@/components/ui/score-ring";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ApplyAssist } from "@/features/jobs/ApplyAssist";
import { JobMaterials } from "@/features/jobs/Materials";
import { Submission } from "@/features/jobs/Submission";
import { Tracking } from "@/features/jobs/Tracking";
import { useSetStatus } from "@/features/jobs/useSetStatus";
import { errorMessage } from "@/lib/api";
import { cn } from "@/lib/cn";
import { relativeTime, shortDate } from "@/lib/format";
import { readLocal, writeLocal } from "@/lib/local";
import { useCapabilities, useJob, useJobV2 } from "@/lib/queries";
import { lifecycleBadge, locationFit, matchBand, sourceLabel } from "@/lib/vocab";
import { AnalysisTab } from "./AnalysisTab";
import { DescriptionTab } from "./DescriptionTab";
import { EligibilityPanel } from "./EligibilityReview";
import { JobActions } from "./JobActions";
import { Postings } from "./Postings";

type Tab = "analysis" | "description" | "application";

function DetailSkeleton() {
  return (
    <div className="space-y-6 p-6" aria-busy aria-label="Loading job">
      <div className="flex gap-4">
        <Skeleton className="size-10" />
        <div className="flex-1 space-y-2">
          <Skeleton className="h-5 w-2/3" />
          <Skeleton className="h-4 w-1/2" />
        </div>
        <Skeleton className="size-14 rounded-full" />
      </div>
      <Skeleton className="h-8 w-80" />
      {Array.from({ length: 6 }, (_, i) => (
        <Skeleton key={i} className="h-4" />
      ))}
    </div>
  );
}

export function EmptyDetail() {
  return (
    <EmptyState icon={MousePointerClick} title="Select a job to see why it matches" className="h-full">
      <span className="inline-flex flex-wrap items-center justify-center gap-1.5">
        Use <Kbd>J</Kbd> <Kbd>K</Kbd> to move, <Kbd>S</Kbd> to save, <Kbd>X</Kbd> to dismiss.
      </span>
    </EmptyState>
  );
}

export function JobDetailPanel({ jobId, className }: { jobId: string; className?: string }) {
  const detail = useJob(jobId);
  const v2 = useJobV2(jobId);
  const pay = v2.data?.pay.filter((p) => p.status !== "not_disclosed") ?? [];
  const contacts = v2.data?.contacts ?? [];
  const setStatus = useSetStatus();
  const caps = useCapabilities();
  const [tab, setTabState] = useState<Tab>(() => (readLocal("discover.tab") as Tab | null) ?? "analysis");
  const setTab = (t: Tab) => {
    setTabState(t);
    writeLocal("discover.tab", t);
  };

  if (detail.isPending) return <DetailSkeleton />;
  if (detail.isError)
    return (
      <EmptyState
        icon={detail.error && "status" in detail.error && detail.error.status === 404 ? Compass : AlertCircle}
        title="Couldn't load this job"
        action={
          <Button onClick={() => void detail.refetch()} variant="secondary">
            Try again
          </Button>
        }
        className="h-full"
      >
        {errorMessage(detail.error)}
      </EmptyState>
    );

  const d = detail.data;
  const { job } = d;
  const fit = locationFit(job);
  const band = matchBand(job.priority, job.band);
  const lifecycle = lifecycleBadge(job.lifecycle_status);
  const posted = job.posted_at ? `Posted ${shortDate(job.posted_at)}` : `First seen ${relativeTime(job.first_seen_at)}`;

  return (
    <div className={cn("flex min-h-0 flex-col", className)}>
      <div className="shrink-0 border-b border-border px-6 pt-5 pb-4">
        <div className="flex items-start gap-4">
          <Monogram name={job.company} size={40} />
          <div className="min-w-0 flex-1">
            <h2 className="text-lg font-semibold text-fg">{job.title}</h2>
            {lifecycle && (
              <span title={lifecycle.hint} className="mt-1 inline-flex">
                <Badge tone={lifecycle.tone}>{lifecycle.label}</Badge>
              </span>
            )}
            <p className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-sm text-muted">
              <span className="font-medium text-fg/90">{job.company}</span>
              <span className="text-faint">·</span>
              <span className={fit.tone === "warning" ? "text-warning" : undefined}>{fit.label}</span>
              <span className="text-faint">·</span>
              <span title={job.posted_at ?? job.first_seen_at}>{posted}</span>
              <span className="text-faint">·</span>
              <span>{job.sources.map(sourceLabel).join(", ")}</span>
            </p>
            {pay.length > 0 && (
              <p className="mt-1 text-sm text-fg/90" aria-label="Pay">
                {pay.map((p, i) => (
                  <span key={i} className="mr-3 inline-block">
                    {p.label && pay.length > 1 && <span className="text-faint">{p.label}: </span>}
                    {p.text}
                    {p.converted && <span className="ml-1.5 text-xs text-faint">{p.converted}</span>}
                  </span>
                ))}
              </p>
            )}
            {contacts.length > 0 && (
              <p className="mt-1 flex flex-wrap items-center gap-x-2 text-sm" aria-label="Contact emails in the posting">
                <span className="text-faint">{contacts.some((c) => c.kind === "hr") ? "HR contact:" : "Contact:"}</span>
                {contacts.map((c) => (
                  <a key={c.email} href={`mailto:${c.email}`} className="text-accent underline-offset-2 hover:underline">
                    {c.email}
                  </a>
                ))}
              </p>
            )}
          </div>
          <div className="flex shrink-0 flex-col items-center gap-1">
            <ScoreRing score={job.priority} band={job.band} size={56} />
            <span className="text-xs text-faint">{band.label}</span>
          </div>
        </div>
        <div className="mt-4">
          <JobActions job={job} onGenerate={() => setTab("application")} />
        </div>
        <Postings job={job} />
        <EligibilityPanel job={job} />
      </div>

      <Tabs value={tab} onValueChange={(v) => setTab(v as Tab)} className="flex min-h-0 flex-1 flex-col">
        <TabsList className="shrink-0 px-6">
          <TabsTrigger value="analysis">Analysis</TabsTrigger>
          <TabsTrigger value="description">Description</TabsTrigger>
          <TabsTrigger value="application">Application & resume</TabsTrigger>
        </TabsList>
        <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
          <TabsContent value="analysis">
            <AnalysisTab detail={d} />
          </TabsContent>
          <TabsContent value="description">
            <DescriptionTab detail={d} />
          </TabsContent>
          <TabsContent value="application" className="space-y-7">
            {caps.has("materials") && (
              <section>
                <p className="mb-3 eyebrow">Tailored documents</p>
                <JobMaterials jobId={job.id} materials={d.materials} />
              </section>
            )}
            {caps.has("apply_assist") && (
              <section>
                <p className="mb-3 eyebrow">Apply assist</p>
                <ApplyAssist jobId={job.id} app={d.application} />
              </section>
            )}
            <section>
              <p className="mb-3 eyebrow">Tracking</p>
              <div className="mb-5">
                <Submission key={d.application?.applied_at ?? "none"} jobId={job.id} app={d.application} defaultVia="company_site" />
              </div>
              <Tracking
                jobId={job.id}
                title={job.title}
                app={d.application}
                onSave={() => setStatus.mutate({ jobId: job.id, status: "shortlisted", previous: job.application_status, title: job.title, undoable: true })}
              />
            </section>
          </TabsContent>
        </div>
      </Tabs>
    </div>
  );
}
