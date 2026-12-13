import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Building2, Lightbulb, Play, Plus, Search, Sparkles } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { toast } from "sonner";
import { StatusDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { FieldError, Input, Label } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage } from "@/lib/api";
import { cn } from "@/lib/cn";
import { relativeTime } from "@/lib/format";
import { MySuggestions, SuggestEmployerDialog } from "@/features/contributions/SuggestEmployer";
import { useCapabilities, useSummary } from "@/lib/queries";
import { CLOSED, COMPANY_STATUS_LABEL, INDIA, REVIEW, STATUS_TONE, useCompanyLists, WATCH, type CompanyItem } from "./api";
import { DecisionMenu } from "./DecisionMenu";

type Tab = "watchlist" | "suggestions" | "rejected";
const STATUSES: Record<Tab, readonly string[]> = { watchlist: WATCH, suggestions: REVIEW, rejected: CLOSED };

function AddCompanyDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const qc = useQueryClient();
  const [url, setUrl] = useState("");
  const [error, setError] = useState<string | null>(null);
  const add = useMutation({
    mutationFn: () => api.post<{ company: CompanyItem }>("/companies", { url: url.trim() }),
    onSuccess: (r) => {
      toast.success(`Added ${r.company.name}`, { description: "It is checked in the next discovery run." });
      void qc.invalidateQueries({ queryKey: ["companies"] });
      setUrl("");
      onOpenChange(false);
    },
    onError: (e) => setError(errorMessage(e)),
  });
  const valid = /^https?:\/\/\S+\.\S+/.test(url.trim());
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        title="Add a company"
        description="Paste its careers page or job board link (Greenhouse, Lever, Ashby, Workable or the company site)."
        footer={
          <>
            <Button variant="ghost" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button variant="primary" disabled={!valid} loading={add.isPending} onClick={() => (setError(null), add.mutate())}>
              Add company
            </Button>
          </>
        }
      >
        <form onSubmit={(e) => (e.preventDefault(), valid && add.mutate())}>
          <Label htmlFor="co-url">Careers URL</Label>
          <Input id="co-url" type="url" value={url} maxLength={2000} autoFocus onChange={(e) => setUrl(e.target.value)} placeholder="https://jobs.lever.co/company" aria-invalid={!!error} />
          <FieldError>{error}</FieldError>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function CompaniesPage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const tab = (["watchlist", "suggestions", "rejected"].includes(params.get("tab") ?? "") ? params.get("tab") : "watchlist") as Tab;
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(params.get("add") === "1");
  const [suggesting, setSuggesting] = useState(false);
  const canSuggest = useCapabilities().has("contributions");
  const summary = useSummary();
  const lists = useCompanyLists(STATUSES[tab]);
  const counts = summary.data?.companies_by_status ?? {};
  const count = (t: Tab) => STATUSES[t].reduce((n, s) => n + (counts[s] ?? 0), 0);
  const rows = lists.data
    .filter((c) => !q || `${c.name} ${c.domain ?? ""}`.toLowerCase().includes(q.toLowerCase()))
    .sort((a, b) => (b.relevance ?? -1) - (a.relevance ?? -1));
  const discover = useMutation({
    mutationFn: () => api.post("/discovery/runs"),
    onSuccess: () => {
      toast.success("Company discovery started", { description: "New suggestions appear here when it finishes." });
      void qc.invalidateQueries({ queryKey: ["runs"] });
    },
    onError: (e) => toast.error("Could not start discovery", { description: errorMessage(e) }),
  });

  const tabLink = (t: Tab, label: string) => (
    <button
      type="button"
      onClick={() => setParams(t === "watchlist" ? {} : { tab: t }, { replace: true })}
      aria-current={tab === t ? "page" : undefined}
      className={cn("-mb-px inline-flex h-10 items-center gap-1.5 border-b-2 text-sm font-medium", tab === t ? "border-accent text-fg" : "border-transparent text-muted hover:text-fg")}
    >
      {label}
      <span className={cn("tabular text-xs", t === "suggestions" && count(t) > 0 ? "font-semibold text-warning" : "text-faint")}>{count(t)}</span>
    </button>
  );

  return (
    <div>
      <div className="flex gap-5 border-b border-border bg-surface-1 px-4 md:px-6">
        {tabLink("watchlist", "Watchlist")}
        {tabLink("suggestions", "Suggestions")}
        {tabLink("rejected", "Rejected")}
      </div>
      <div className="mx-auto max-w-[1440px] space-y-4 p-4 md:p-6">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-xl font-semibold">Company intelligence</h1>
            <p className="mt-0.5 text-sm text-muted">
              {tab === "suggestions"
                ? "Companies found that hire for your profile. Nothing is searched until you approve it."
                : tab === "watchlist"
                  ? "Companies whose job boards every search checks."
                  : "Companies you turned down. They aren't suggested again for 6 months."}
            </p>
          </div>
          <div className="flex gap-2">
            <Button icon={<Sparkles />} loading={discover.isPending} onClick={() => discover.mutate()}>
              Find companies
            </Button>
            {canSuggest && (
              <Button icon={<Lightbulb />} onClick={() => setSuggesting(true)}>
                Suggest an employer
              </Button>
            )}
            <Button variant="primary" icon={<Plus />} onClick={() => setAdding(true)}>
              Add company
            </Button>
          </div>
        </div>
        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-faint" aria-hidden />
          <input
            type="search"
            value={q}
            maxLength={100}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Filter companies"
            aria-label="Filter companies"
            className="h-8 w-full rounded-sm border border-border bg-surface-1 pr-2 pl-8 text-sm placeholder:text-faint focus:border-accent focus:outline-none"
          />
        </div>
        {lists.isPending ? (
          <Skeleton className="h-72" />
        ) : rows.length === 0 ? (
          <div className="rounded-md border border-border bg-surface-1">
            <EmptyState
              icon={Building2}
              title={q ? "No companies match" : tab === "suggestions" ? "No suggestions waiting" : tab === "watchlist" ? "Your watchlist is empty" : "Nothing rejected"}
              action={
                tab !== "rejected" && !q ? (
                  <Button icon={<Play />} onClick={() => discover.mutate()} loading={discover.isPending}>
                    Run company discovery
                  </Button>
                ) : undefined
              }
            />
          </div>
        ) : (
          <div className="overflow-x-auto rounded-md border border-border bg-surface-1">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left">
                  {["Company", "Status", "Job board", "Open roles", "India", "Relevance", "Found", ""].map((h, i) => (
                    <th key={i} className={cn("h-9 px-4 eyebrow font-medium whitespace-nowrap", (i === 2 || i === 4 || i === 6) && "hidden lg:table-cell")}>
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {rows.map((c) => (
                  <tr key={c.id} className="h-12 cursor-pointer hover:bg-surface-2" onClick={() => navigate(`/companies/${c.id}`)}>
                    <td className="max-w-72 px-4">
                      <Link to={`/companies/${c.id}`} className="block truncate font-medium text-fg hover:underline" onClick={(e) => e.stopPropagation()}>
                        {c.name}
                      </Link>
                      <span className="block truncate text-xs text-faint">{c.domain ?? "no website yet"}{c.is_staffing ? " · staffing" : ""}</span>
                    </td>
                    <td className="px-4 whitespace-nowrap">
                      <span className="inline-flex items-center gap-1.5 text-muted">
                        <StatusDot tone={STATUS_TONE[c.status] ?? "neutral"} />
                        {COMPANY_STATUS_LABEL[c.status] ?? c.status}
                      </span>
                    </td>
                    <td className="hidden px-4 text-muted lg:table-cell">{c.ats_status.replace(/_/g, " ")}</td>
                    <td className="tabular px-4 text-muted">
                      {c.matching_vacancies ?? "—"}
                      <span className="text-faint"> / {c.active_vacancies ?? "—"}</span>
                    </td>
                    <td className="hidden px-4 text-muted lg:table-cell">{INDIA[c.india_evidence] ?? c.india_evidence}</td>
                    <td className="tabular px-4 font-medium text-fg">{c.relevance === null ? "—" : Math.round(c.relevance)}</td>
                    <td className="hidden px-4 whitespace-nowrap text-faint lg:table-cell">{relativeTime(c.first_discovered_at)}</td>
                    <td className="px-4 text-right" onClick={(e) => e.stopPropagation()}>
                      <DecisionMenu company={c} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {canSuggest && <MySuggestions />}
      </div>
      <AddCompanyDialog open={adding} onOpenChange={setAdding} />
      {canSuggest && <SuggestEmployerDialog open={suggesting} onOpenChange={setSuggesting} />}
    </div>
  );
}
