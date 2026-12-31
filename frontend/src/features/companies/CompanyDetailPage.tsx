import { AlertCircle, ArrowLeft, Briefcase, ExternalLink, History, Layers, LineChart, ListChecks } from "lucide-react";
import { Link, useParams } from "react-router";
import { StatusDot } from "@/components/ui/badge";
import { EmptyState } from "@/components/ui/empty-state";
import { Monogram } from "@/components/ui/monogram";
import { Panel } from "@/components/ui/panel";
import { ScoreRing } from "@/components/ui/score-ring";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage } from "@/lib/api";
import { cn } from "@/lib/cn";
import { relativeTime, shortDate } from "@/lib/format";
import { useBrand, useJobs } from "@/lib/queries";
import { STATUS_LABEL, STATUS_TONE as APP_TONE } from "@/lib/vocab";
import { TierBadge } from "./parts";
import { COMPANY_STATUS_LABEL, INDIA, REJECT_REASONS, STATUS_TONE, useCompany, type CompanyDetail } from "./api";
import { DecisionMenu } from "./DecisionMenu";
import { FollowControl } from "./FollowControl";

const PART_LABEL: Record<string, string> = {
  tech_stack: "Tech stack fit",
  senior_activity: "Senior hiring",
  india: "India hiring",
  remote: "Remote roles",
  compensation: "Pay transparency",
  category: "Company type",
  credibility: "Credibility",
};

const FACT_LABEL: Record<string, string> = {
  hq_country: "Headquarters",
  employee_count: "Employees",
  founded: "Founded",
  industry: "Industry",
  category: "Category",
  india_offices: "India offices",
};

const ACTOR: Record<string, string> = { owner: "You", cli: "You (terminal)", telegram: "You (Telegram)" };

function safeHref(url: string | null): string | null {
  if (!url) return null;
  try {
    const u = new URL(url);
    return u.protocol === "https:" || u.protocol === "http:" ? u.href : null;
  } catch {
    return null;
  }
}

function factValue(v: Record<string, unknown>): string {
  const keys = Object.keys(v);
  if (keys.length === 1) return String(v[keys[0]!]);
  if ("value" in v) return String(v.value);
  return keys.map((k) => `${k.replace(/_/g, " ")}: ${String(v[k])}`).join(", ");
}

/** Matching open roles over time, from the stored snapshots (oldest left). */
function RolesChart({ snapshots }: { snapshots: CompanyDetail["snapshots"] }) {
  const points = [...snapshots].reverse().map(([at, total, matching]) => ({ at, total, matching }));
  const max = Math.max(1, ...points.map((p) => p.total));
  const W = 560;
  const H = 120;
  const x = (i: number) => (points.length === 1 ? W / 2 : (i / (points.length - 1)) * (W - 8) + 4);
  const y = (v: number) => H - 6 - (v / max) * (H - 16);
  const line = (k: "total" | "matching") => points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p[k]).toFixed(1)}`).join(" ");
  return (
    <figure>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-32 w-full" preserveAspectRatio="none" role="img" aria-label={`Open roles over ${points.length} checks`}>
        <title>{points.map((p) => `${shortDate(p.at)}: ${p.matching} matching of ${p.total}`).join("\n")}</title>
        <line x1="0" x2={W} y1={H - 6} y2={H - 6} className="stroke-border" strokeWidth="1" vectorEffect="non-scaling-stroke" />
        <path d={line("total")} fill="none" className="stroke-faint" strokeWidth="1.5" strokeDasharray="3 3" vectorEffect="non-scaling-stroke" />
        <path d={line("matching")} fill="none" className="stroke-accent" strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
      </svg>
      <figcaption className="mt-2 flex flex-wrap items-center gap-4 text-xs text-muted">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4 rounded bg-accent" /> Matching your targets
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0 w-4 border-t border-dashed border-faint" /> All open roles
        </span>
        <span className="ml-auto text-faint">
          {shortDate(points[0]?.at)} – {shortDate(points.at(-1)?.at)}
        </span>
      </figcaption>
    </figure>
  );
}

function Trend({ value, label }: { value: number; label: string }) {
  return (
    <div>
      <div className={cn("tabular text-lg font-semibold", value > 0 ? "text-success" : value < 0 ? "text-danger" : "text-fg")}>
        {value > 0 ? "+" : ""}
        {value}
      </div>
      <div className="text-xs text-muted">{label}</div>
    </div>
  );
}

export function CompanyDetailPage() {
  const { id = "" } = useParams();
  const company = useCompany(id);
  const jobs = useJobs({ company_id: id, limit: 50 });
  const brand = useBrand();

  if (company.isPending)
    return (
      <div className="mx-auto max-w-[1200px] space-y-4 p-4 md:p-6">
        <Skeleton className="h-20" />
        <Skeleton className="h-64" />
      </div>
    );
  if (company.isError)
    return (
      <EmptyState icon={AlertCircle} title="Couldn't load this company">
        {errorMessage(company.error)}
      </EmptyState>
    );

  const d = company.data;
  const c = d.company;
  const website = safeHref(c.domain ? `https://${c.domain}` : null);
  const tracked = (jobs.data ?? []).filter((j) => j.application_status && j.application_status !== "new");

  return (
    <div className="mx-auto max-w-[1200px] space-y-5 p-4 md:p-6">
      <Link to="/companies" className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-fg">
        <ArrowLeft className="size-4" /> Companies
      </Link>

      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 items-start gap-3">
          <Monogram name={c.name} size={40} />
          <div className="min-w-0">
            <h1 className="truncate text-xl font-semibold">{c.name}</h1>
            <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted">
              <span className="inline-flex items-center gap-1.5">
                <StatusDot tone={STATUS_TONE[c.status] ?? "neutral"} />
                {COMPANY_STATUS_LABEL[c.status] ?? c.status}
              </span>
              {c.tier && <TierBadge tier={c.tier} evidence={c.tier_evidence} />}
              {website && (
                <a href={website} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 hover:text-fg">
                  {c.domain} <ExternalLink className="size-3" />
                </a>
              )}
              <span>{INDIA[c.india_evidence] ?? c.india_evidence}</span>
              {d.hq_country && <span>HQ {d.hq_country}</span>}
              {c.is_staffing && <span className="text-warning">Staffing firm</span>}
            </div>
            {d.parent && (
              <p className="mt-1 text-xs text-faint">
                Part of{" "}
                <Link to={`/companies/${d.parent[0]}`} className="text-muted hover:underline">
                  {d.parent[1]}
                </Link>
              </p>
            )}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <FollowControl companyId={c.id} name={c.name} />
          <DecisionMenu company={c} size="md" />
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0 space-y-5">
          <Panel title="Open roles" icon={<LineChart />} bodyClassName="p-4">
            {c.active_vacancies === null && c.matching_vacancies === null && d.snapshots.length === 0 ? (
              <p className="text-sm text-muted">No job board check yet, so there's no count of open roles. Jobs below come from your search sources.</p>
            ) : (
              <>
                <div className="flex flex-wrap gap-8">
                  <div>
                    <div className="tabular text-lg font-semibold">{c.matching_vacancies ?? "—"}</div>
                    <div className="text-xs text-muted">Match your targets</div>
                  </div>
                  <div>
                    <div className="tabular text-lg font-semibold">{c.active_vacancies ?? "—"}</div>
                    <div className="text-xs text-muted">Open in total</div>
                  </div>
                  {d.trend && (
                    <>
                      <Trend value={d.trend.change_4w} label="Matching, last 4 weeks" />
                      <Trend value={d.trend.change_12w} label="Matching, last 12 weeks" />
                    </>
                  )}
                </div>
                {d.snapshots.length >= 3 ? (
                  <div className="mt-4">
                    <RolesChart snapshots={d.snapshots} />
                  </div>
                ) : (
                  <p className="mt-3 text-xs text-faint">A trend appears after three job board checks.</p>
                )}
              </>
            )}
          </Panel>

          <Panel
            title="Jobs here"
            icon={<Briefcase />}
            action={
              (jobs.data?.length ?? 0) > 0 ? (
                <Link to={`/jobs?view=all&q=${encodeURIComponent(c.name.slice(0, 100))}`} className="text-sm text-muted hover:text-fg">
                  Open in Jobs
                </Link>
              ) : undefined
            }
          >
            {jobs.isPending ? (
              <Skeleton className="m-4 h-24" />
            ) : (jobs.data?.length ?? 0) === 0 ? (
              <p className="px-4 py-6 text-sm text-muted">No open jobs from this company yet.</p>
            ) : (
              <ul className="divide-y divide-border">
                {jobs.data!.map((j) => (
                  <li key={j.id}>
                    <Link to={`/jobs/${j.id}`} className="flex items-center gap-3 px-4 py-2.5 hover:bg-surface-2">
                      <ScoreRing score={j.priority} band={j.band} />
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-sm font-medium text-fg">{j.title}</div>
                        <div className="truncate text-xs text-muted">
                          {j.locations.join(", ") || "Location not stated"} · {relativeTime(j.posted_at ?? j.first_seen_at)}
                        </div>
                      </div>
                      {j.application_status && j.application_status !== "new" && (
                        <span className="inline-flex items-center gap-1.5 text-xs text-muted">
                          <StatusDot tone={APP_TONE[j.application_status]} />
                          {STATUS_LABEL[j.application_status]}
                        </span>
                      )}
                    </Link>
                  </li>
                ))}
              </ul>
            )}
            {tracked.length > 0 && (
              <p className="border-t border-border px-4 py-2 text-xs text-muted">
                You're tracking {tracked.length} of these in{" "}
                <Link to="/applications" className="text-fg hover:underline">
                  Applications
                </Link>
                .
              </p>
            )}
          </Panel>

          {d.score_parts.length > 0 && (
            <Panel
              title="Why this relevance"
              icon={<ListChecks />}
              action={
                <span className="tabular text-sm text-muted">
                  {c.relevance === null ? "—" : Math.round(c.relevance)}
                  {c.coverage !== null && <span className="text-faint"> · {Math.round(c.coverage * 100)}% known</span>}
                </span>
              }
            >
              <ul className="divide-y divide-border">
                {d.score_parts.map((p) => {
                  const score = typeof p.score === "number" ? p.score : null;
                  return (
                    <li key={p.name} className="grid grid-cols-[140px_1fr_40px] items-center gap-3 px-4 py-2.5 text-sm">
                      <span className="text-muted">{PART_LABEL[p.name] ?? p.name.replace(/_/g, " ")}</span>
                      <div className="min-w-0">
                        <div className="h-1.5 overflow-hidden rounded-full bg-surface-3">
                          {score !== null && <div className="h-full rounded-full bg-accent" style={{ width: `${Math.max(2, score)}%` }} />}
                        </div>
                        <div className="mt-1 truncate text-xs text-faint" title={String(p.why ?? "")}>
                          {String(p.why ?? "")}
                        </div>
                      </div>
                      <span className="tabular text-right text-fg">{score === null ? "—" : Math.round(score)}</span>
                    </li>
                  );
                })}
              </ul>
            </Panel>
          )}
        </div>

        <div className="min-w-0 space-y-5">
          <Panel title="Job boards" icon={<Layers />}>
            {d.boards.length === 0 ? (
              <p className="px-4 py-4 text-sm text-muted">No job board found yet. The next discovery run looks for one.</p>
            ) : (
              <ul className="divide-y divide-border">
                {d.boards.map((b) => (
                  <li key={`${b.ats}:${b.board_token}`} className="px-4 py-2.5 text-sm">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-fg capitalize">{b.ats}</span>
                      <span className="inline-flex items-center gap-1.5 text-xs text-muted">
                        <StatusDot tone={b.verification_status === "verified" ? "success" : b.last_error ? "danger" : "neutral"} />
                        {b.verification_status.replace(/_/g, " ")}
                      </span>
                    </div>
                    <div className="mt-0.5 truncate text-xs text-faint">
                      {b.board_token}
                      {b.last_job_count !== null && ` · ${b.last_job_count} jobs`}
                      {b.verified_at && ` · checked ${relativeTime(b.verified_at)}`}
                    </div>
                    {b.last_error && <div className="mt-1 text-xs text-danger">{b.last_error}</div>}
                  </li>
                ))}
              </ul>
            )}
          </Panel>

          {d.facts.length > 0 && (
            <Panel title="Facts">
              <dl className="divide-y divide-border">
                {d.facts.map((f, i) => {
                  const href = safeHref(f.source_url);
                  return (
                    <div key={`${f.field}-${i}`} className="px-4 py-2.5 text-sm">
                      <dt className="text-xs text-faint">{FACT_LABEL[f.field] ?? f.field.replace(/_/g, " ")}</dt>
                      <dd className="mt-0.5 text-fg">{factValue(f.value)}</dd>
                      {f.quote && <dd className="mt-1 line-clamp-2 text-xs text-muted italic">"{f.quote}"</dd>}
                      <dd className="mt-1 text-xs text-faint">
                        {href ? (
                          <a href={href} target="_blank" rel="noopener noreferrer" className="hover:text-muted hover:underline">
                            {f.source_key}
                          </a>
                        ) : (
                          f.source_key
                        )}{" "}
                        · {f.confidence} confidence · {relativeTime(f.observed_at)}
                      </dd>
                    </div>
                  );
                })}
              </dl>
            </Panel>
          )}

          <Panel title="Decisions" icon={<History />}>
            {d.decisions.length === 0 ? (
              <p className="px-4 py-4 text-sm text-muted">No decisions yet.</p>
            ) : (
              <ol className="divide-y divide-border">
                {d.decisions.map(([at, from, to, actor, reason], i) => (
                  <li key={`${at}-${i}`} className="px-4 py-2.5 text-sm">
                    <div className="text-fg">
                      {from ? `${COMPANY_STATUS_LABEL[from] ?? from} → ` : ""}
                      {COMPANY_STATUS_LABEL[to] ?? to}
                    </div>
                    <div className="mt-0.5 text-xs text-faint">
                      {actor === "system" ? brand.name : (ACTOR[actor] ?? actor)} · {relativeTime(at)}
                      {reason && ` · ${REJECT_REASONS.find((r) => r.value === reason)?.label ?? reason.replace(/_/g, " ")}`}
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </Panel>

          {d.subsidiaries.length > 0 && (
            <Panel title="Related companies">
              <ul className="divide-y divide-border">
                {d.subsidiaries.map(([sid, name]) => (
                  <li key={sid}>
                    <Link to={`/companies/${sid}`} className="block px-4 py-2 text-sm text-fg hover:bg-surface-2">
                      {name}
                    </Link>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}
