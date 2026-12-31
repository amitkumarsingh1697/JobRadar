import { cn } from "@/lib/cn";
import { matchBand } from "@/lib/vocab";

const STROKE: Record<string, string> = {
  success: "stroke-success",
  accent: "stroke-accent",
  neutral: "stroke-faint",
};
const TEXT: Record<string, string> = {
  success: "text-success",
  accent: "text-fg",
  neutral: "text-muted",
};

/** The match score (0–100) as a ring with the number inside. */
export function ScoreRing({
  score,
  band: named,
  size = 28,
  className,
}: {
  score: number | null | undefined;
  band?: string | null;
  size?: 28 | 36 | 56;
  className?: string;
}) {
  const band = matchBand(score, named);
  const stroke = size >= 56 ? 4 : 2.5;
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const value = score == null ? 0 : Math.max(0, Math.min(100, score));
  return (
    <span
      className={cn("relative inline-grid shrink-0 place-items-center", className)}
      style={{ width: size, height: size }}
      role="img"
      aria-label={score == null ? "Not scored yet" : `Match ${Math.round(value)} of 100, ${band.label.toLowerCase()}`}
    >
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="-rotate-90" aria-hidden>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={stroke} className="stroke-surface-3" strokeDasharray={score == null ? "2 3" : undefined} />
        {score != null && (
          <circle
            cx={size / 2}
            cy={size / 2}
            r={r}
            fill="none"
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={c}
            strokeDashoffset={c * (1 - value / 100)}
            className={cn(STROKE[band.tone], "transition-[stroke-dashoffset] duration-300")}
          />
        )}
      </svg>
      <span
        className={cn(
          "absolute tabular font-semibold",
          size >= 56 ? "text-lg" : size >= 36 ? "text-sm" : "text-[11px]",
          TEXT[band.tone],
        )}
        aria-hidden
      >
        {score == null ? "–" : Math.round(value)}
      </span>
    </span>
  );
}
