import { Compass, ExternalLink } from "lucide-react";
import { Link } from "react-router";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { safeUrl } from "@/features/discover/JobActions";
import { JobMaterials } from "@/features/jobs/Materials";
import { Tracking } from "@/features/jobs/Tracking";
import { useCapabilities, useJob } from "@/lib/queries";
import { locationFit } from "@/lib/vocab";

export function ApplicationSheet({ jobId, onClose }: { jobId: string | null; onClose: () => void }) {
  const detail = useJob(jobId ?? undefined);
  const caps = useCapabilities();
  const d = detail.data;
  const link = d ? safeUrl(d.job.apply_url || d.job.url) : null;
  return (
    <Sheet
      open={!!jobId}
      onOpenChange={(open) => !open && onClose()}
      title={d?.job.title ?? "Application"}
      description={d ? `${d.job.company} · ${locationFit(d.job).label}` : undefined}
      width={520}
      footer={
        d && (
          <>
            <Button asChild variant="ghost">
              <Link to={`/jobs/${d.job.id}`}>
                <Compass /> View analysis
              </Link>
            </Button>
            {link && (
              <Button asChild variant="secondary">
                <a href={link} target="_blank" rel="noopener noreferrer">
                  <ExternalLink /> Open posting
                </a>
              </Button>
            )}
          </>
        )
      }
    >
      {!d ? (
        <div className="space-y-4 p-5">
          <Skeleton className="h-8" />
          <Skeleton className="h-24" />
          <Skeleton className="h-40" />
        </div>
      ) : (
        <div className="space-y-7 p-5">
          <Tracking jobId={d.job.id} title={d.job.title} app={d.application} />
          {caps.has("materials") && (
            <section>
              <p className="mb-3 eyebrow">Documents for this job</p>
              <JobMaterials jobId={d.job.id} materials={d.materials} />
            </section>
          )}
        </div>
      )}
    </Sheet>
  );
}
