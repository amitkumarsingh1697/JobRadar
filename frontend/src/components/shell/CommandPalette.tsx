import { useQuery } from "@tanstack/react-query";
import { Command } from "cmdk";
import { Building2, Moon, Play, Plus, Sun } from "lucide-react";
import { Dialog as D } from "radix-ui";
import { useState } from "react";
import { useNavigate } from "react-router";
import { ScoreRing } from "@/components/ui/score-ring";
import { useRunNow } from "@/features/automation/useRunNow";
import { api } from "@/lib/api";
import { applyTheme, writeLocal } from "@/lib/local";
import { useDebounced } from "@/lib/useDebounced";
import type { Job } from "@/lib/types";
import { locationFit } from "@/lib/vocab";
import { PRIMARY_NAV, SETTINGS_NAV } from "./nav";

interface CompanyHit {
  id: string;
  name: string;
  status: string;
  domain: string | null;
}


const item =
  "flex h-9 cursor-default items-center gap-2.5 rounded-sm px-2 text-sm text-fg outline-none select-none data-[selected=true]:bg-surface-2 [&_svg]:size-4 [&_svg]:text-muted";
const group = "px-1 [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:pt-2 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:eyebrow";

export function CommandPalette({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const navigate = useNavigate();
  const runNow = useRunNow();
  const [search, setSearch] = useState("");
  const q = useDebounced(search.trim(), 200);

  const jobs = useQuery({
    queryKey: ["palette-jobs", q],
    queryFn: () => api.get<{ items: Job[] }>("/jobs", { q, limit: 8, eligibility: ["eligible", "uncertain"] }).then((r) => r.items),
    enabled: open && q.length >= 2,
  });
  const companies = useQuery({
    queryKey: ["palette-companies"],
    queryFn: () =>
      Promise.all(
        (["priority", "approved", "watch"] as const).map((status) =>
          api.get<{ items: CompanyHit[] }>("/companies", { status, limit: 500 }).then((r) => r.items),
        ),
      ).then((lists) => lists.flat()),
    enabled: open,
    staleTime: 5 * 60_000,
  });
  const companyHits =
    q.length >= 2 ? (companies.data ?? []).filter((c) => c.name.toLowerCase().includes(q.toLowerCase())).slice(0, 6) : [];

  const go = (to: string) => {
    onOpenChange(false);
    setSearch("");
    navigate(to);
  };
  const setTheme = (t: "dark" | "light") => {
    writeLocal("theme", t);
    applyTheme(t);
    onOpenChange(false);
  };

  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-40 animate-fade-in bg-black/50" />
        <D.Content className="fixed top-[12vh] left-1/2 z-50 w-[min(620px,calc(100vw-24px))] -translate-x-1/2 animate-slide-up overflow-hidden rounded-lg border border-border bg-surface-1 shadow-overlay outline-none">
          <D.Title className="sr-only">Search and commands</D.Title>
          <D.Description className="sr-only">Find a job or company, or jump to a page.</D.Description>
          <Command shouldFilter={false} loop label="Search and commands">
            <Command.Input
              value={search}
              onValueChange={setSearch}
              placeholder="Search jobs and companies, or type a command…"
              className="h-12 w-full border-b border-border bg-transparent px-4 text-base text-fg placeholder:text-faint focus:outline-none"
            />
            <Command.List className="max-h-[min(440px,60vh)] overflow-y-auto py-1">
              <Command.Empty className="px-4 py-8 text-center text-sm text-muted">
                {jobs.isFetching ? "Searching…" : "Nothing found."}
              </Command.Empty>
              {jobs.data && jobs.data.length > 0 && (
                <Command.Group heading="Jobs" className={group}>
                  {jobs.data.map((j) => (
                    <Command.Item key={j.id} value={`job-${j.id}`} onSelect={() => go(`/jobs/${j.id}`)} className={item}>
                      <ScoreRing score={j.priority} />
                      <span className="min-w-0 flex-1 truncate">
                        {j.title} <span className="text-muted">· {j.company}</span>
                      </span>
                      <span className="hidden text-xs text-faint sm:inline">{locationFit(j).label}</span>
                    </Command.Item>
                  ))}
                </Command.Group>
              )}
              {companyHits.length > 0 && (
                <Command.Group heading="Companies" className={group}>
                  {companyHits.map((c) => (
                    <Command.Item key={c.id} value={`co-${c.id}`} onSelect={() => go(`/companies/${c.id}`)} className={item}>
                      <Building2 />
                      <span className="flex-1 truncate">{c.name}</span>
                      {c.domain && <span className="text-xs text-faint">{c.domain}</span>}
                    </Command.Item>
                  ))}
                </Command.Group>
              )}
              {q.length < 2 && (
                <>
                  <Command.Group heading="Go to" className={group}>
                    {[...PRIMARY_NAV, SETTINGS_NAV].map((n) => (
                      <Command.Item key={n.to} value={`nav-${n.to}`} onSelect={() => go(n.to)} className={item}>
                        <n.icon />
                        <span className="flex-1">{n.label}</span>
                        <span className="text-xs text-faint">G then {n.key.toUpperCase()}</span>
                      </Command.Item>
                    ))}
                  </Command.Group>
                  <Command.Group heading="Actions" className={group}>
                    <Command.Item
                      value="run-search"
                      onSelect={() => {
                        onOpenChange(false);
                        runNow.mutate();
                      }}
                      className={item}
                    >
                      <Play /> Run a job search now
                    </Command.Item>
                    <Command.Item value="add-company" onSelect={() => go("/companies?add=1")} className={item}>
                      <Plus /> Add a company by careers URL
                    </Command.Item>
                    <Command.Item value="theme-dark" onSelect={() => setTheme("dark")} className={item}>
                      <Moon /> Use dark theme
                    </Command.Item>
                    <Command.Item value="theme-light" onSelect={() => setTheme("light")} className={item}>
                      <Sun /> Use light theme
                    </Command.Item>
                  </Command.Group>
                </>
              )}
            </Command.List>
          </Command>
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}
