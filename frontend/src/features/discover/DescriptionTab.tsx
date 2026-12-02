import { ExternalLink } from "lucide-react";
import { useMemo } from "react";
import type { JobDetail } from "@/lib/types";
import { safeUrl } from "./JobActions";

/** The posting as plain text: paragraphs and bullet lines kept, never rendered as HTML. */
export function DescriptionTab({ detail }: { detail: JobDetail }) {
  const text = detail.posting.description.trim();
  const blocks = useMemo(
    () =>
      text
        .split(/\n{2,}/)
        .map((b) => b.trim())
        .filter(Boolean),
    [text],
  );
  const link = safeUrl(detail.job.url);
  return (
    <div className="max-w-[72ch]">
      {link && (
        <a href={link} target="_blank" rel="noopener noreferrer" className="mb-4 inline-flex items-center gap-1.5 text-sm text-accent hover:underline">
          Read the original posting <ExternalLink className="size-3.5" aria-hidden />
        </a>
      )}
      {blocks.length === 0 ? (
        <p className="text-sm text-muted">The source didn't include a description. Open the original posting to read it.</p>
      ) : (
        <div className="space-y-4 text-md leading-6 text-fg/90">
          {blocks.map((b, i) => {
            const lines = b.split("\n").map((l) => l.trim()).filter(Boolean);
            const bullets = lines.length > 1 && lines.every((l) => /^([-*•·▪]|\d+[.)])\s+/.test(l));
            if (bullets)
              return (
                <ul key={i} className="list-disc space-y-1 pl-5 marker:text-faint">
                  {lines.map((l, j) => (
                    <li key={j}>{l.replace(/^([-*•·▪]|\d+[.)])\s+/, "")}</li>
                  ))}
                </ul>
              );
            const heading = lines.length === 1 && b.length < 70 && /[:]$|^[A-Z][A-Za-z &/]+$/.test(b);
            return heading ? (
              <h4 key={i} className="pt-2 text-base font-semibold text-fg">
                {b.replace(/:$/, "")}
              </h4>
            ) : (
              <p key={i} className="whitespace-pre-line">
                {b}
              </p>
            );
          })}
        </div>
      )}
    </div>
  );
}
