import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, HelpCircle, Undo2, XCircle } from "lucide-react";
import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { errorMessage, v2 } from "@/lib/api";
import { keys } from "@/lib/queries";
import type { EligibilityReview, Job } from "@/lib/types";

const CONFIDENCE: Record<EligibilityReview["confidence"], string> = {
  high: "High confidence",
  medium: "Medium confidence",
  low: "Low confidence",
};

/** Who decided, in words. */
export function decidedBy(r: Pick<EligibilityReview, "decided_by">): string {
  if (r.decided_by === "you") return "You decided";
  if (r.decided_by === "matching") return "Decided by matching";
  return "Decided by the old evaluator";
}

/**
 * JR-P1-01: why a job needs your review, and your own verdict. Shown in full for
 * "Needs review" jobs and for jobs you decided; a one-line summary otherwise.
 */
export function EligibilityPanel({ job }: { job: Job }) {
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const review = useQuery({
    queryKey: keys.jobEligibility(job.id),
    queryFn: () => v2.get<EligibilityReview>(`/jobs/${encodeURIComponent(job.id)}/eligibility`),
  });
  const refresh = (data: EligibilityReview) => {
    qc.setQueryData(keys.jobEligibility(job.id), data);
    void qc.invalidateQueries({ queryKey: keys.jobsAll });
    void qc.invalidateQueries({ queryKey: keys.job(job.id) });
    void qc.invalidateQueries({ queryKey: ["jobCounts"] });
    void qc.invalidateQueries({ queryKey: ["review"] });
    setNote("");
  };
  const decide = useMutation({
    mutationFn: (verdict: "eligible" | "ineligible") =>
      v2.put<EligibilityReview>(`/jobs/${encodeURIComponent(job.id)}/eligibility`, {
        verdict,
        note: note.trim() || null,
      }),
    onSuccess: refresh,
  });
  const undo = useMutation({
    mutationFn: () => v2.del<EligibilityReview>(`/jobs/${encodeURIComponent(job.id)}/eligibility`),
    onSuccess: refresh,
  });

  const r = review.data;
  if (!r) return null;
  const full = r.eligibility === "uncertain" || r.decided_by === "you";
  const error = decide.error ?? undo.error;

  if (!full) {
    return (
      <p className="mt-3 flex flex-wrap items-center gap-2 text-xs text-faint">
        {r.eligibility === "eligible" ? <CheckCircle2 className="size-3.5 text-success" /> : <XCircle className="size-3.5 text-danger" />}
        <span>
          {r.eligibility === "eligible" ? "You can likely apply" : "Not eligible"} · {decidedBy(r)} · {CONFIDENCE[r.confidence]}
        </span>
        <button
          type="button"
          className="underline underline-offset-2 hover:text-muted"
          onClick={() => decide.mutate(r.eligibility === "eligible" ? "ineligible" : "eligible")}
          disabled={decide.isPending}
        >
          {r.eligibility === "eligible" ? "Not for me" : "I can apply"}
        </button>
      </p>
    );
  }

  return (
    <section aria-label="Eligibility review" className="mt-4 rounded-md border border-border bg-surface-2 p-4 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        {r.decided_by === "you" ? (
          <Badge tone={r.eligibility === "eligible" ? "success" : "neutral"}>
            {r.eligibility === "eligible" ? "You can apply" : "Not for you"}
          </Badge>
        ) : (
          <Badge tone="warning">
            <HelpCircle className="mr-1 size-3.5" />
            Needs review
          </Badge>
        )}
        <span className="text-xs text-faint">
          {decidedBy(r)} · {CONFIDENCE[r.confidence]}
        </span>
      </div>

      {r.decided_by === "you" && r.your_verdict?.note && <p className="mt-2 text-muted">Your note: {r.your_verdict.note}</p>}

      {r.decided_by !== "you" && (
        <>
          {r.missing.length > 0 && (
            <div className="mt-3">
              <h4 className="eyebrow">What's missing</h4>
              <ul className="mt-1 list-disc space-y-0.5 pl-5 text-muted">
                {r.missing.map((m) => (
                  <li key={m}>{m}</li>
                ))}
              </ul>
            </div>
          )}
          {r.matching && r.matching.explanation.length > 0 && (
            <div className="mt-3">
              <h4 className="eyebrow">Why</h4>
              <ul className="mt-1 list-disc space-y-0.5 pl-5 text-muted">
                {r.matching.explanation.slice(0, 6).map((x) => (
                  <li key={x}>{x}</li>
                ))}
              </ul>
            </div>
          )}
          {(r.evidence.for.length > 0 || r.evidence.against.length > 0) && (
            <div className="mt-3">
              <h4 className="eyebrow">Signals in the posting</h4>
              <p className="mt-1 text-muted">
                {r.evidence.for.length > 0 && <span className="text-success">For India: {r.evidence.for.join(", ")}. </span>}
                {r.evidence.against.length > 0 && <span className="text-warning">Another country: {r.evidence.against.join(", ")}.</span>}
              </p>
            </div>
          )}
        </>
      )}

      <p className="mt-3 text-fg/90">{r.recommended_action}</p>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        {r.decided_by === "you" ? (
          <Button size="sm" variant="ghost" icon={<Undo2 />} loading={undo.isPending} onClick={() => undo.mutate()}>
            Undo my decision
          </Button>
        ) : (
          <>
            <Input
              aria-label="Note (optional)"
              placeholder="Note (optional), e.g. they hire in India"
              value={note}
              maxLength={500}
              onChange={(e) => setNote(e.target.value)}
              className="h-8 min-w-48 flex-1"
            />
            <Button size="sm" variant="primary" icon={<CheckCircle2 />} loading={decide.isPending && decide.variables === "eligible"} onClick={() => decide.mutate("eligible")}>
              I can apply
            </Button>
            <Button size="sm" icon={<XCircle />} loading={decide.isPending && decide.variables === "ineligible"} onClick={() => decide.mutate("ineligible")}>
              Not for me
            </Button>
          </>
        )}
      </div>
      {error && <p className="mt-2 text-xs text-danger">{errorMessage(error)}</p>}
    </section>
  );
}
