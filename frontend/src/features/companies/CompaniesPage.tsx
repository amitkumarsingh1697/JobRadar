import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Building2, Lightbulb, Play, Plus, Sparkles } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { toast } from "sonner";
import { StatusDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { FieldError, Input, Label } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { api, errorMessage } from "@/lib/api";
import { cn } from "@/lib/cn";
import { relativeTime } from "@/lib/format";
import { MySuggestions, SuggestEmployerDialog } from "@/features/contributions/SuggestEmployer";
import { useCapabilities, useSummary } from "@/lib/queries";
import { useDebounced } from "@/lib/useDebounced";
import { CLOSED, COMPANY_STATUS_LABEL, INDIA, REVIEW, STATUS_TONE, useCompanyPage, WATCH, type CompanyItem } from "./api";
import { BulkActions } from "./BulkActions";
import { DecisionMenu } from "./DecisionMenu";
import { DirectoryTab } from "./DirectoryTab";
import { Pager, SearchBox, TierBadge, TierFilter } from "./parts";

type Tab = "watchlist" | "suggestions" | "directory" | "rejected";
type ListTab = Exclude<Tab, "directory">;
const TABS: Tab[] = ["watchlist", "suggestions", "directory", "rejected"];
const STATUSES: Record<ListTab, readonly string[]> = { watchlist: WATCH, suggestions: REVIEW, rejected: CLOSED };
const INTRO: Record<Tab, string> = {
  watchlist: "Companies whose job boards every search checks.",
  suggestions: "Companies found that hire for your profile. Nothing is searched until you approve it.",
  directory: "Real companies from an open registry, with official websites and size tiers. Add any of them to your lists.",
  rejected: "Companies you turned down. They aren't suggested again for 6 months.",
};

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

/** Watchlist, Suggestions and Rejected: server-side search and paging, bulk decisions (JR-P1-04). */
function CompanyList({ tab, onDiscover, discovering }: { tab: ListTab; onDiscover: () => void; discovering: boolean }) {
  const navigate = useNavigate();
  const [text, setText] = useState("");
  const q = useDebounced(text.trim(), 250);
  const [tier, setTier] = useState<number | null>(null);
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<Record<string, string>>({});
  const page = useCompanyPage(STATUSES[tab], { q, tier, offset });
  const rows = page.data?.items ?? [];
  const ids = Object.keys(selected);
  const onPage = rows.filter((c) => c.id in selected).length;
  const toggle = (c: CompanyItem, on: boolean) =>
    setSelected((s) => {
      const next = { ...s };
      if (on) next[c.id] = c.name;
      else delete next[c.id];
      return next;
    });
  const toggleAll = (on: boolean) => rows.forEach((c) => toggle(c, on));

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <SearchBox value={text} onChange={(v) => (setText(v), setOffset(0))} label="Filter companies" placeholder="Name or website" />
        <TierFilter value={tier} onChange={(v) => (setTier(v), setOffset(0))} />
      </div>
      <BulkActions selected={ids} names={selected} onClear={() => setSelected({})} />
      {page.isPending ? (
        <Skeleton className="h-72" />
      ) : rows.length === 0 ? (
        <div className="rounded-md border border-border bg-surface-1">
          <EmptyState
            icon={Building2}
            title={q || tier ? "No companies match" : tab === "suggestions" ? "No suggestions waiting" : tab === "watchlist" ? "Your watchlist is empty" : "Nothing rejected"}
            action={
              tab !== "rejected" && !q && !tier ? (
                <Button icon={<Play />} onClick={onDiscover} loading={discovering}>
                  Run company discovery
                </Button>
              ) : undefined
            }
          />
        </div>
      ) : (
        <>
          <div className="overflow-x-auto rounded-md border border-border bg-surface-1">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left">
                  <th className="h-9 w-10 pl-4">
                    <Checkbox
                      label="Select all companies on this page"
                      checked={onPage === 0 ? false : onPage === rows.length ? true : "indeterminate"}
                      onCheckedChange={(v) => toggleAll(v && onPage !== rows.length)}
                    />
                  </th>
                  {["Company", "Status", "Size", "Job board", "Open roles", "India", "Relevance", "Found", ""].map((h, i) => (
                    <th key={i} className={cn("h-9 px-4 eyebrow font-medium whitespace-nowrap", (i === 3 || i === 5 || i === 7) && "hidden lg:table-cell")}>
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {rows.map((c) => (
                  <tr key={c.id} className={cn("h-12 cursor-pointer hover:bg-surface-2", c.id in selected && "bg-accent/5")} onClick={() => navigate(`/companies/${c.id}`)}>
                    <td className="pl-4" onClick={(e) => e.stopPropagation()}>
                      <Checkbox label={`Select ${c.name}`} checked={c.id in selected} onCheckedChange={(v) => toggle(c, v)} />
                    </td>
                    <td className="max-w-72 px-4">
                      <Link to={`/companies/${c.id}`} className="block truncate font-medium text-fg hover:underline" onClick={(e) => e.stopPropagation()}>
                        {c.name}
                      </Link>
                      <span className="block truncate text-xs text-faint">
                        {c.domain ?? "no website yet"}
                        {c.website_verified === "registry" ? " · from registry" : ""}
                        {c.is_staffing ? " · staffing" : ""}
                      </span>
                    </td>
                    <td className="px-4 whitespace-nowrap">
                      <span className="inline-flex items-center gap-1.5 text-muted">
                        <StatusDot tone={STATUS_TONE[c.status] ?? "neutral"} />
                        {COMPANY_STATUS_LABEL[c.status] ?? c.status}
                      </span>
                    </td>
                    <td className="px-4 whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                      <TierBadge tier={c.tier} evidence={c.tier_evidence} />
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
          {page.data && <Pager offset={page.data.offset} limit={page.data.limit} total={page.data.total} onChange={setOffset} />}
        </>
      )}
    </div>
  );
}

const LABEL: Record<Tab, string> = { watchlist: "Watchlist", suggestions: "Suggestions", directory: "Directory", rejected: "Rejected" };

export function CompaniesPage() {
  const [params, setParams] = useSearchParams();
  const qc = useQueryClient();
  const tab = (TABS as string[]).includes(params.get("tab") ?? "") ? (params.get("tab") as Tab) : "watchlist";
  const [adding, setAdding] = useState(params.get("add") === "1");
  const [suggesting, setSuggesting] = useState(false);
  const canSuggest = useCapabilities().has("contributions");
  const summary = useSummary();
  const counts = summary.data?.companies_by_status ?? {};
  const count = (t: Tab) => (t === "directory" ? null : STATUSES[t].reduce((n, s) => n + (counts[s] ?? 0), 0));
  const discover = useMutation({
    mutationFn: () => api.post("/discovery/runs"),
    onSuccess: () => {
      toast.success("Company discovery started", { description: "New suggestions appear here when it finishes." });
      void qc.invalidateQueries({ queryKey: ["runs"] });
    },
    onError: (e) => toast.error("Could not start discovery", { description: errorMessage(e) }),
  });

  const tabLink = (t: Tab) => {
    const n = count(t);
    return (
      <button
        key={t}
        type="button"
        onClick={() => setParams(t === "watchlist" ? {} : { tab: t }, { replace: true })}
        aria-current={tab === t ? "page" : undefined}
        className={cn("-mb-px inline-flex h-10 items-center gap-1.5 border-b-2 text-sm font-medium", tab === t ? "border-accent text-fg" : "border-transparent text-muted hover:text-fg")}
      >
        {LABEL[t]}
        {n !== null && <span className={cn("tabular text-xs", t === "suggestions" && n > 0 ? "font-semibold text-warning" : "text-faint")}>{n}</span>}
      </button>
    );
  };

  return (
    <div>
      <div className="flex gap-5 border-b border-border bg-surface-1 px-4 md:px-6">{TABS.map(tabLink)}</div>
      <div className="mx-auto max-w-[1440px] space-y-4 p-4 md:p-6">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-xl font-semibold">Company intelligence</h1>
            <p className="mt-0.5 text-sm text-muted">{INTRO[tab]}</p>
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
        {tab === "directory" ? (
          <DirectoryTab />
        ) : (
          <CompanyList key={tab} tab={tab} onDiscover={() => discover.mutate()} discovering={discover.isPending} />
        )}
        {canSuggest && <MySuggestions />}
      </div>
      <AddCompanyDialog open={adding} onOpenChange={setAdding} />
      {canSuggest && <SuggestEmployerDialog open={suggesting} onOpenChange={setSuggesting} />}
    </div>
  );
}
