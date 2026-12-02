import { Download, FileText, RefreshCw, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tooltip } from "@/components/ui/tooltip";
import { downloadUrl } from "@/lib/api";
import { pct, relativeTime } from "@/lib/format";
import { useProfile } from "@/lib/queries";
import type { Material, MaterialKind } from "@/lib/types";
import { KIND_LABEL } from "@/lib/vocab";
import { useGenerateMaterial } from "./useGenerateMaterial";

const KINDS: MaterialKind[] = ["resume_in", "resume_us", "cover_letter"];

/** Share of the posting's technologies that the document mentions. */
export function coverage(m: Material): number | null {
  const k = m.keyword_coverage ?? {};
  const covered = k.covered?.length ?? 0;
  const total = covered + (k.in_profile_not_used?.length ?? 0) + (k.not_in_profile?.length ?? 0);
  return total ? covered / total : null;
}

/** The three documents for one job: download what exists, generate what doesn't. */
export function JobMaterials({ jobId, materials }: { jobId: string; materials: Material[] }) {
  const profile = useProfile();
  const { generate, busyKind } = useGenerateMaterial(jobId);
  const approved = profile.data?.some((p) => p.status === "approved");

  return (
    <div className="space-y-2">
      {profile.isSuccess && !approved && (
        <p className="rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
          Resumes are built only from your approved claim profile, and none is approved yet. Approve one in{" "}
          <a href="/resumes" className="text-accent hover:underline">
            Resume Studio
          </a>
          .
        </p>
      )}
      <ul className="divide-y divide-border rounded-md border border-border">
        {KINDS.map((kind) => {
          const latest = materials.filter((m) => m.kind === kind).sort((a, b) => (b.created_at ?? "").localeCompare(a.created_at ?? ""))[0];
          const busy = busyKind === kind;
          const cov = latest ? coverage(latest) : null;
          return (
            <li key={kind} className="flex items-center gap-3 px-3 py-2.5">
              <FileText className="size-4 shrink-0 text-muted" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-fg">{KIND_LABEL[kind]}</p>
                <p className="truncate text-xs text-faint">
                  {latest
                    ? [
                        `Made ${relativeTime(latest.created_at)}`,
                        latest.mode === "tailored" ? "tailored by local model" : "your approved wording",
                        latest.page_count ? `${latest.page_count}/${latest.page_limit} pages` : null,
                        cov !== null ? `keywords ${pct(cov)}` : null,
                      ]
                        .filter(Boolean)
                        .join(" · ")
                    : busy
                      ? "Generating…"
                      : "Not generated"}
                </p>
              </div>
              {latest?.path && (
                <Button asChild variant="ghost" size="sm">
                  <a href={downloadUrl(latest.id)} download>
                    <Download /> Download
                  </a>
                </Button>
              )}
              <Tooltip content={latest ? "Make a fresh version" : "Tailor to this job"}>
                <Button
                  variant={latest ? "ghost" : "secondary"}
                  size="sm"
                  loading={busy}
                  disabled={(!!busyKind && !busy) || (profile.isSuccess && !approved)}
                  icon={latest ? <RefreshCw /> : <Sparkles />}
                  onClick={() => generate(kind, !!latest)}
                  aria-label={latest ? `Regenerate ${KIND_LABEL[kind]}` : `Generate ${KIND_LABEL[kind]}`}
                >
                  {latest ? null : "Generate"}
                </Button>
              </Tooltip>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
