import { AlertTriangle, CheckCircle2, Info, Quote } from "lucide-react";
import { cn } from "@/lib/cn";
import { experience, pct, salary, shortDate } from "@/lib/format";
import type { JobDetail, MatchExplanation } from "@/lib/types";
import { COMPONENT_LABEL, locationFit, REMOTE_LABEL, sourceLabel } from "@/lib/vocab";

function Section({ title, children, aside }: { title: string; children: React.ReactNode; aside?: React.ReactNode }) {
  return (
    <section className="space-y-3">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="eyebrow">{title}</h3>
        {aside}
      </div>
      {children}
    </section>
  );
}

function Bar({ value }: { value: number | null }) {
  const tone = value === null ? "" : value >= 80 ? "bg-success" : value >= 50 ? "bg-accent" : "bg-warning";
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface-3">
      {value !== null && <div className={cn("h-full rounded-full", tone)} style={{ width: `${Math.max(2, value)}%` }} />}
    </div>
  );
}

/** Turn engine phrasing into plain sentences ("skill not in profile: kubernetes"). */
export function humanize(text: string): string {
  const t = text.trim();
  const m = t.match(/^skill not in profile: (.+)$/i);
  if (m) return `${m[1]} is asked for but isn't in your profile`;
  return t.charAt(0).toUpperCase() + t.slice(1);
}

const REASON_ICON = {
  good: { Icon: CheckCircle2, cls: "text-success" },
  concern: { Icon: AlertTriangle, cls: "text-warning" },
  blocker: { Icon: AlertTriangle, cls: "text-danger" },
  info: { Icon: Info, cls: "text-info" },
} as const;

function Reasons({ items }: { items: MatchExplanation["reasons"] }) {
  return (
    <ul className="space-y-1.5">
      {items.map((r) => {
        const { Icon, cls } = REASON_ICON[r.tone];
        return (
          <li key={r.text} className="flex items-start gap-2 text-sm text-fg">
            <Icon className={cn("mt-0.5 size-4 shrink-0", cls)} aria-hidden />
            <span>{r.text}</span>
          </li>
        );
      })}
    </ul>
  );
}

/** Why the matching gave this score: its reasons, the parts of the role fit, and the sum. */
function MatchSections({ match }: { match: MatchExplanation }) {
  const p = match.score_parts;
  const good = match.reasons.filter((r) => r.tone === "good");
  const other = match.reasons.filter((r) => r.tone !== "good");
  const parts = p.components.filter((c) => c.score !== null);
  const unknown = p.components.filter((c) => c.score === null).map((c) => (COMPONENT_LABEL[c.key] ?? c.key).toLowerCase());
  return (
    <>
      <Section
        title="Why it matches"
        aside={
          <span className="text-xs text-faint">
            Profile fit {match.relevance === null ? "unknown" : Math.round(match.relevance)} · judged on {pct(match.coverage)} of the evidence
          </span>
        }
      >
        <ul className="space-y-2.5">
          {parts.map((c) => (
            <li key={c.key} className="grid grid-cols-[130px_1fr_36px] items-center gap-3 text-sm">
              <span className="text-muted">
                {COMPONENT_LABEL[c.key] ?? c.key}
                <span className="ml-1 text-xs text-faint">{Math.round(c.weight * 100)}%</span>
              </span>
              <Bar value={c.score} />
              <span className="tabular text-right font-medium text-fg">{Math.round(c.score ?? 0)}</span>
            </li>
          ))}
        </ul>
        {good.length > 0 && <Reasons items={good} />}
      </Section>
      <Section title="Gaps and concerns">
        {other.length === 0 ? (
          <p className="flex items-center gap-2 text-sm text-muted">
            <CheckCircle2 className="size-4 text-success" aria-hidden /> Nothing found.
          </p>
        ) : (
          <Reasons items={other} />
        )}
      </Section>
      <Section title="How the match score is built" aside={<span className="tabular text-xs text-faint">Confidence {match.confidence}</span>}>
        <table className="w-full text-sm">
          <tbody>
            {(
              [
                ["Fit with your profile", p.role_fit_share, p.role_fit, "The parts above. Whatever isn't known counts as 50."],
                ["Your preferences", p.preferences_share, p.preferences, "Location, work mode, pay and employer."],
              ] as const
            ).map(([label, share, score, why]) => (
              <tr key={label} className="border-b border-border last:border-0">
                <td className="py-1.5 pr-3 text-muted">{label}</td>
                <td className="tabular py-1.5 pr-3 text-faint">{Math.round(share * 100)}%</td>
                <td className="tabular py-1.5 pr-3 font-medium text-fg">{Math.round(score)}</td>
                <td className="py-1.5 text-xs text-faint">{why}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {unknown.length > 0 && <p className="text-xs text-faint">Not known for this job: {unknown.join(", ")}.</p>}
      </Section>
    </>
  );
}

export function AnalysisTab({ detail }: { detail: JobDetail }) {
  const { job, posting, explanation: x, match } = detail;
  const fit = locationFit(job);
  const fitness = x.fitness_components.filter((c) => c.weight > 0);
  const parts = Object.entries(x.priority_parts).sort((a, b) => b[1].weight - a[1].weight);
  const concerns = [
    ...x.reasons.map((r) => ({ text: humanize(r), tone: "danger" as const })),
    ...x.uncertainties.map((u) => ({ text: humanize(u), tone: "warning" as const })),
    ...x.gaps.map((g) => ({ text: humanize(g), tone: "warning" as const })),
    ...x.flags.map((f) => ({ text: humanize(f), tone: "info" as const })),
    ...x.notes.map((n) => ({ text: humanize(n), tone: "info" as const })),
  ];
  const exp = experience(posting.experience_min, posting.experience_max);
  const pay = salary(job.salary);
  const facts: [string, React.ReactNode][] = [
    ["Location fit", <span className={fit.tone === "warning" ? "text-warning" : undefined}>{fit.label}</span>],
    ["Work mode", REMOTE_LABEL[job.remote_type]],
    ["Locations", job.locations.length ? job.locations.join(", ") : "Not stated"],
    ["Experience", exp ? <span title={posting.experience_evidence ?? undefined}>{exp}{x.experience.ambiguous ? " (mixed in posting)" : ""}</span> : "Not stated"],
    ["Seniority", posting.seniority !== "unknown" ? posting.seniority.replace(/^\w/, (c) => c.toUpperCase()) : "Not stated"],
    ["Salary", pay ?? "Not published"],
    ["Employment", posting.employment_type ?? "Not stated"],
    ["Department", posting.department ?? "Not stated"],
    ["Posted", job.posted_at ? shortDate(job.posted_at) : `Not stated (first seen ${shortDate(job.first_seen_at)})`],
    ["Sources", job.sources.map(sourceLabel).join(", ")],
  ];

  return (
    <div className="space-y-7">
      {match ? <MatchSections match={match} /> : <>
      <Section
        title="Why it matches"
        aside={
          <span className="text-xs text-faint">
            Profile fit {x.fitness === null ? "unknown" : Math.round(x.fitness)} · judged on {pct(x.fitness_coverage)} of the evidence
          </span>
        }
      >
        <ul className="space-y-2.5">
          {fitness.map((c) => (
            <li key={c.name} className="grid grid-cols-[110px_1fr_36px] items-center gap-3 text-sm">
              <span className="text-muted" title={c.evidence.join("\n") || undefined}>
                {COMPONENT_LABEL[c.name] ?? c.name}
                <span className="ml-1 text-xs text-faint">{Math.round(c.weight * 100)}%</span>
              </span>
              <Bar value={c.score} />
              <span className="tabular text-right font-medium text-fg">{c.score === null ? "–" : Math.round(c.score)}</span>
            </li>
          ))}
        </ul>
      </Section>

      <Section title="Gaps and concerns">
        {concerns.length === 0 ? (
          <p className="flex items-center gap-2 text-sm text-muted">
            <CheckCircle2 className="size-4 text-success" aria-hidden /> Nothing found.
          </p>
        ) : (
          <ul className="space-y-1.5">
            {concerns.map((c, i) => (
              <li key={`${c.text}-${i}`} className="flex items-start gap-2 text-sm text-fg">
                {c.tone === "info" ? (
                  <Info className="mt-0.5 size-4 shrink-0 text-info" aria-hidden />
                ) : (
                  <AlertTriangle className={cn("mt-0.5 size-4 shrink-0", c.tone === "danger" ? "text-danger" : "text-warning")} aria-hidden />
                )}
                <span>{c.text}</span>
              </li>
            ))}
          </ul>
        )}
      </Section>

      </>}

      {x.india_evidence.length > 0 && (
        <Section title="Can you work there from India?">
          <ul className="space-y-2">
            {x.india_evidence.slice(0, 4).map((e, i) => (
              <li key={i} className="flex gap-2 text-sm">
                <Quote className="mt-0.5 size-3.5 shrink-0 text-faint" aria-hidden />
                <span className="text-muted italic">
                  “{e.quote}” <span className="not-italic text-faint">— {sourceLabel(e.source)}</span>
                </span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      <Section title="Key facts">
        <dl className="grid grid-cols-1 gap-x-6 gap-y-2.5 sm:grid-cols-2">
          {facts.map(([k, v]) => (
            <div key={k} className="flex min-w-0 gap-3 text-sm">
              <dt className="w-24 shrink-0 text-faint">{k}</dt>
              <dd className="min-w-0 text-fg">{v}</dd>
            </div>
          ))}
        </dl>
        {posting.tags.length > 0 && (
          <div className="flex flex-wrap gap-1.5 pt-1">
            {posting.tags.slice(0, 16).map((t) => (
              <span key={t} className="rounded-sm border border-border bg-surface-2 px-1.5 py-0.5 text-xs text-muted">
                {t}
              </span>
            ))}
          </div>
        )}
      </Section>

      {!match && <Section title="How the match score is built" aside={<span className="tabular text-xs text-faint">Confidence {x.confidence}</span>}>
        <table className="w-full text-sm">
          <tbody>
            {parts.map(([name, p]) => (
              <tr key={name} className="border-b border-border last:border-0">
                <td className="py-1.5 pr-3 text-muted">{COMPONENT_LABEL[name] ?? name}</td>
                <td className="tabular py-1.5 pr-3 text-faint">{Math.round(p.weight * 100)}%</td>
                <td className="tabular py-1.5 pr-3 font-medium text-fg">{Math.round(p.score)}</td>
                <td className="py-1.5 text-xs text-faint">{p.why}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {x.confidence_missing.length > 0 && <p className="text-xs text-faint">Missing from the posting: {x.confidence_missing.join(", ")}.</p>}
      </Section>}
    </div>
  );
}
