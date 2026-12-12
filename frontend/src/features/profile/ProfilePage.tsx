import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Download, ExternalLink, FileText, Link2, Plus, Sparkles, Trash2, Upload, UserRound, X } from "lucide-react";
import { useRef, useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Label, NativeSelect, Textarea } from "@/components/ui/input";
import { PageHeader, Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError, errorMessage, upload } from "@/lib/api";
import { shortDate } from "@/lib/format";
import { useCapabilities } from "@/lib/queries";
import type { ApplyResult, CareerProfile, CareerSkill, HeaderField, ProfileLink, Resume } from "./types";

const PROFILE_KEY = ["careerProfile"] as const;
const RESUMES_KEY = ["resumes"] as const;

const SENIORITY = ["intern", "junior", "mid", "senior", "staff", "principal", "lead", "manager", "senior_manager", "director", "executive"] as const;
const SECTIONS = [
  { key: "experience", title: "Experience" },
  { key: "education", title: "Education" },
  { key: "certifications", title: "Certifications" },
  { key: "projects", title: "Projects" },
] as const;

const humanize = (s: string) => s.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

/** Where a fact came from, in words (CANONICAL §11). Unconfirmed readings are never shown as facts. */
function Source({ fact }: { fact: { provenance: string; verified: boolean } }) {
  if (fact.verified) return <Badge tone="success">{fact.provenance === "user_entered" ? "You entered" : "Confirmed"}</Badge>;
  if (fact.provenance === "unknown") return null;
  return <Badge tone="warning">From resume, not confirmed</Badge>;
}

function useProfileData() {
  return useQuery({
    queryKey: PROFILE_KEY,
    queryFn: () => api.get<{ profile: CareerProfile }>("/career/profile").then((r) => r.profile),
  });
}

function useInvalidate() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: PROFILE_KEY });
    void qc.invalidateQueries({ queryKey: RESUMES_KEY });
  };
}

function Resumes() {
  const refresh = useInvalidate();
  const input = useRef<HTMLInputElement>(null);
  const resumes = useQuery({ queryKey: RESUMES_KEY, queryFn: () => api.get<{ items: Resume[] }>("/resumes").then((r) => r.items) });
  const send = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return upload<{ resume: Resume; duplicate: boolean }>("/resumes", form);
    },
    onSuccess: (r) => {
      toast.success(r.duplicate ? "That file is already here." : "Resume added. Review what was read below.");
      refresh();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const act = useMutation({
    mutationFn: ({ id, what }: { id: string; what: "primary" | "fill" | "delete" }) =>
      what === "primary"
        ? api.post(`/resumes/${id}/primary`)
        : what === "delete"
          ? api.del(`/resumes/${id}`)
          : api.post<{ result: ApplyResult }>("/career/profile/from-resume", { resume_id: id }),
    onSuccess: (r, { what }) => {
      if (what === "fill") {
        const res = (r as { result: ApplyResult }).result;
        const added = Object.values(res.added).reduce((n, l) => n + l.length, 0);
        toast.success(`Profile filled: ${added} new, ${res.kept} of your own entries left as they were.`);
      } else toast.success(what === "primary" ? "This resume is now the one in use." : "Resume deleted.");
      refresh();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  return (
    <Panel
      title="Resumes"
      icon={<FileText />}
      action={
        <>
          <input
            ref={input}
            type="file"
            accept=".pdf,.docx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain"
            className="sr-only"
            aria-label="Choose a resume file"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) send.mutate(f);
              e.target.value = "";
            }}
          />
          <Button size="sm" icon={<Upload />} loading={send.isPending} onClick={() => input.current?.click()}>
            Upload
          </Button>
        </>
      }
      bodyClassName="divide-y divide-border"
    >
      {resumes.isPending ? (
        <Skeleton className="m-4 h-12" />
      ) : !resumes.data?.length ? (
        <p className="p-4 text-sm text-muted">Upload a PDF, Word or text resume (up to 5 MB). Nothing is sent anywhere: it is read on this server.</p>
      ) : (
        resumes.data.map((r) => (
          <div key={r.id} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm">
            <div className="min-w-0 flex-1">
              <p className="flex items-center gap-2 font-medium text-fg">
                <span className="truncate">{r.label}</span>
                {r.is_primary && <Badge tone="accent">In use</Badge>}
              </p>
              <p className="text-xs text-faint">
                {r.file_name} · {Math.max(1, Math.round(r.size_bytes / 1024))} KB · added {shortDate(r.created_at)}
                {r.extraction?.status && ` · reading ${r.extraction.status.replace(/_/g, " ")}`}
              </p>
            </div>
            <div className="flex shrink-0 flex-wrap items-center gap-1.5">
              <Button size="sm" variant="primary" icon={<Sparkles />} loading={act.isPending && act.variables?.id === r.id && act.variables.what === "fill"} onClick={() => act.mutate({ id: r.id, what: "fill" })}>
                Fill profile
              </Button>
              {!r.is_primary && (
                <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: r.id, what: "primary" })}>
                  Use this one
                </Button>
              )}
              {r.has_file && (
                <Button size="sm" variant="ghost" asChild>
                  <a href={`/api/v1/resumes/${r.id}/file`} aria-label={`Download ${r.label}`}>
                    <Download />
                  </a>
                </Button>
              )}
              <Button size="sm" variant="danger-ghost" aria-label={`Delete ${r.label}`} onClick={() => act.mutate({ id: r.id, what: "delete" })}>
                <Trash2 />
              </Button>
            </div>
          </div>
        ))
      )}
    </Panel>
  );
}

function About({ profile }: { profile: CareerProfile }) {
  const refresh = useInvalidate();
  const f = profile.fields;
  const text = (h: HeaderField | undefined) => (h?.value == null ? "" : String(h.value));
  const [form, setForm] = useState(() => ({
    headline: text(f.headline),
    summary: text(f.summary),
    seniority_level: text(f.seniority_level),
    years: f.total_experience_months?.value != null ? String(Math.round((Number(f.total_experience_months.value) / 12) * 10) / 10) : "",
  }));
  const save = useMutation({
    mutationFn: async () => {
      const body: Record<string, unknown> = {};
      if (form.headline !== text(f.headline)) body.headline = form.headline || null;
      if (form.summary !== text(f.summary)) body.summary = form.summary || null;
      if (form.seniority_level !== text(f.seniority_level)) body.seniority_level = form.seniority_level || null;
      const months = form.years === "" ? null : Math.round(Number(form.years) * 12);
      if (months !== (f.total_experience_months?.value ?? null)) body.total_experience_months = months;
      if (Object.keys(body).length === 0) throw new ApiError(422, "nothing", "Nothing changed.");
      return api.patchWith<{ profile: CareerProfile }>("/career/profile", body, { "If-Match": `"${profile.version}"` });
    },
    onSuccess: () => {
      toast.success("Saved. Your matches update shortly.");
      refresh();
    },
    onError: (e) => toast.error(e instanceof ApiError && e.status === 412 ? "The profile changed elsewhere. Reload and try again." : errorMessage(e)),
  });
  const yearsBad = form.years !== "" && (!/^\d{1,2}(\.\d)?$/.test(form.years) || Number(form.years) > 60);

  return (
    <Panel title="About you" icon={<UserRound />} bodyClassName="space-y-4 p-4">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (!yearsBad) save.mutate();
        }}
      >
        <div>
          <Label htmlFor="pf-headline" hint={<Source fact={f.headline ?? { provenance: "unknown", verified: false }} />}>
            Headline
          </Label>
          <Input id="pf-headline" maxLength={200} value={form.headline} onChange={(e) => setForm({ ...form, headline: e.target.value })} placeholder="e.g. Senior backend engineer, payments" />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <Label htmlFor="pf-seniority" hint={<Source fact={f.seniority_level ?? { provenance: "unknown", verified: false }} />}>
              Level
            </Label>
            <NativeSelect id="pf-seniority" value={form.seniority_level} onChange={(e) => setForm({ ...form, seniority_level: e.target.value })}>
              <option value="">Not set</option>
              {SENIORITY.map((s) => (
                <option key={s} value={s}>
                  {humanize(s)}
                </option>
              ))}
            </NativeSelect>
          </div>
          <div>
            <Label htmlFor="pf-years" hint={<Source fact={f.total_experience_months ?? { provenance: "unknown", verified: false }} />}>
              Years of experience
            </Label>
            <Input id="pf-years" inputMode="decimal" value={form.years} aria-invalid={yearsBad} onChange={(e) => setForm({ ...form, years: e.target.value.trim() })} placeholder="e.g. 9" />
            {yearsBad && <p className="mt-1 text-xs text-danger">Enter a number of years from 0 to 60, like 9 or 9.5.</p>}
          </div>
        </div>
        <div>
          <Label htmlFor="pf-summary" hint={<Source fact={f.summary ?? { provenance: "unknown", verified: false }} />}>
            Summary
          </Label>
          <Textarea id="pf-summary" rows={4} maxLength={5000} value={form.summary} onChange={(e) => setForm({ ...form, summary: e.target.value })} />
        </div>
        <Button type="submit" variant="primary" loading={save.isPending} disabled={yearsBad}>
          Save
        </Button>
      </form>
    </Panel>
  );
}

/** http(s) addresses only; shown as links only when they parse as one (no javascript: etc.). */
export function linkHref(url: string): string | null {
  try {
    const u = new URL(url);
    return u.protocol === "https:" || u.protocol === "http:" ? u.href : null;
  } catch {
    return null;
  }
}

function Links({ profile }: { profile: CareerProfile }) {
  const refresh = useInvalidate();
  const [rows, setRows] = useState<ProfileLink[]>(() => (profile.links.length ? profile.links : [{ label: "", url: "" }]));
  const save = useMutation({
    mutationFn: () =>
      api.putWith<{ profile: CareerProfile }>(
        "/career/profile/links",
        { links: rows.filter((r) => r.url.trim()).map((r) => ({ label: r.label.trim() || null, url: r.url.trim() })) },
        { "If-Match": `"${profile.version}"` },
      ),
    onSuccess: () => {
      toast.success("Links saved.");
      refresh();
    },
    onError: (e) => toast.error(e instanceof ApiError && e.status === 412 ? "The profile changed elsewhere. Reload and try again." : errorMessage(e)),
  });
  const set = (i: number, patch: Partial<ProfileLink>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  return (
    <Panel title="Links" icon={<Link2 />} bodyClassName="space-y-3 p-4">
      <p className="text-sm text-muted">Portfolio, GitHub, LinkedIn or any page that shows your work. Up to 10.</p>
      <form
        className="space-y-2"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        {rows.map((r, i) => {
          const href = linkHref(r.url.includes("://") ? r.url : `https://${r.url}`);
          return (
            <div key={i} className="flex flex-wrap items-center gap-2">
              <Input aria-label={`Link ${i + 1} name`} className="w-40" maxLength={40} placeholder="Name (optional)" value={r.label} onChange={(e) => set(i, { label: e.target.value })} />
              <Input aria-label={`Link ${i + 1} address`} className="min-w-56 flex-1" maxLength={300} placeholder="https://…" value={r.url} onChange={(e) => set(i, { url: e.target.value })} />
              {href && r.url.trim() && (
                <a href={href} target="_blank" rel="noopener noreferrer" aria-label={`Open link ${i + 1}`} className="grid size-8 place-items-center rounded-md text-muted hover:bg-surface-2 hover:text-fg">
                  <ExternalLink className="size-4" />
                </a>
              )}
              <Button type="button" size="sm" variant="ghost" aria-label={`Remove link ${i + 1}`} onClick={() => setRows(rows.filter((_, j) => j !== i))}>
                <X />
              </Button>
            </div>
          );
        })}
        <div className="flex flex-wrap gap-2 pt-1">
          <Button type="button" size="sm" icon={<Plus />} disabled={rows.length >= 10} onClick={() => setRows([...rows, { label: "", url: "" }])}>
            Add a link
          </Button>
          <Button type="submit" size="sm" variant="primary" loading={save.isPending}>
            Save links
          </Button>
        </div>
      </form>
    </Panel>
  );
}

function Skills({ skills }: { skills: CareerSkill[] }) {
  const refresh = useInvalidate();
  const [name, setName] = useState("");
  const [tier, setTier] = useState<"primary" | "secondary">("secondary");
  const add = useMutation({
    mutationFn: () => api.post("/career/skills", { name: name.trim(), tier }),
    onSuccess: () => {
      setName("");
      refresh();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.del(`/career/skills/${id}`),
    onSuccess: refresh,
    onError: (e) => toast.error(errorMessage(e)),
  });
  const groups = [
    { tier: "primary", label: "Main skills" },
    { tier: "secondary", label: "Other skills" },
  ] as const;
  return (
    <Panel title="Skills" icon={<Sparkles />} bodyClassName="space-y-4 p-4">
      {groups.map((g) => {
        const list = skills.filter((s) => s.tier === g.tier);
        return (
          <div key={g.tier}>
            <p className="mb-2 eyebrow">{g.label}</p>
            {list.length === 0 ? (
              <p className="text-sm text-faint">None yet.</p>
            ) : (
              <ul className="flex flex-wrap gap-1.5">
                {list.map((s) => (
                  <li key={s.id} className="inline-flex items-center gap-1 rounded-full border border-border bg-surface-2 py-0.5 pr-1 pl-2.5 text-sm text-fg" title={s.verified ? "Confirmed" : "Read from your resume, not confirmed"}>
                    {s.raw_name}
                    {s.years != null && <span className="text-xs text-faint">{s.years}y</span>}
                    {!s.verified && <span className="size-1.5 rounded-full bg-warning" aria-label="not confirmed" />}
                    <button type="button" className="grid size-5 place-items-center rounded-full text-faint hover:bg-surface-3 hover:text-fg" aria-label={`Remove ${s.raw_name}`} onClick={() => remove.mutate(s.id)}>
                      <X className="size-3" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        );
      })}
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim()) add.mutate();
        }}
      >
        <div className="min-w-48 flex-1">
          <Label htmlFor="pf-skill">Add a skill</Label>
          <Input id="pf-skill" maxLength={100} value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Kafka" />
        </div>
        <NativeSelect aria-label="Main or other skill" value={tier} onChange={(e) => setTier(e.target.value as "primary" | "secondary")} className="w-36">
          <option value="primary">Main skill</option>
          <option value="secondary">Other skill</option>
        </NativeSelect>
        <Button type="submit" icon={<Plus />} loading={add.isPending} disabled={!name.trim()}>
          Add
        </Button>
      </form>
    </Panel>
  );
}

/** "2020-01-01" or "2020-01" → "Jan 2020"; anything else unchanged. */
export function monthYear(v: string): string {
  const m = /^(\d{4})-(\d{2})/.exec(v);
  if (!m) return v;
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, 1));
  return d.toLocaleDateString("en-GB", { month: "short", year: "numeric", timeZone: "UTC" });
}

function entryText(section: string, e: Record<string, unknown>): { title: string; sub: string } {
  const s = (k: string) => (e[k] == null ? "" : String(e[k]));
  if (section === "experience")
    return { title: [s("title"), s("employer_name")].filter(Boolean).join(" at "), sub: [s("start_month") && monthYear(s("start_month")), e.is_current ? "now" : s("end_month") && monthYear(s("end_month"))].filter(Boolean).join(" – ") };
  if (section === "education") return { title: [s("degree"), s("field")].filter(Boolean).join(", ") || s("institution"), sub: [s("institution"), s("end_year")].filter(Boolean).join(" · ") };
  if (section === "certifications") return { title: s("name"), sub: [s("issuer"), s("issued_on")].filter(Boolean).join(" · ") };
  return { title: s("name"), sub: s("description").slice(0, 140) };
}

function Section({ section, title, items }: { section: string; title: string; items: Record<string, unknown>[] }) {
  const refresh = useInvalidate();
  const remove = useMutation({
    mutationFn: (id: string) => api.del(`/career/${section}/${id}`),
    onSuccess: refresh,
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Panel title={title} bodyClassName="divide-y divide-border">
      {items.length === 0 ? (
        <p className="p-4 text-sm text-faint">Nothing yet. Fill it from a resume.</p>
      ) : (
        items.map((e) => {
          const t = entryText(section, e);
          const fact = { provenance: String(e.provenance ?? "unknown"), verified: Boolean(e.verified) };
          return (
            <div key={String(e.id)} className="flex items-start gap-3 px-4 py-3 text-sm">
              <div className="min-w-0 flex-1">
                <p className="font-medium text-fg">{t.title || "Untitled"}</p>
                {t.sub && <p className="text-xs text-faint">{t.sub}</p>}
              </div>
              <Source fact={fact} />
              <Button size="sm" variant="ghost" aria-label={`Remove ${t.title}`} onClick={() => remove.mutate(String(e.id))}>
                <Trash2 />
              </Button>
            </div>
          );
        })
      )}
    </Panel>
  );
}

export function ProfilePage() {
  const caps = useCapabilities();
  const profile = useProfileData();
  const refresh = useInvalidate();
  const confirm = useMutation({
    mutationFn: () => api.post("/career/profile/confirm"),
    onSuccess: () => {
      toast.success("Profile confirmed.");
      refresh();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const p = profile.data;
  const confirmed = p?.status === "confirmed";

  return (
    <div className="mx-auto max-w-4xl space-y-5 p-4 md:p-6">
      <PageHeader
        title="Profile"
        description="What JobRadar knows about you. Matches use what you confirm here; readings from a resume stay marked until you do."
        actions={
          p && (
            <>
              {confirmed ? (
                <Badge tone="success">
                  <CheckCircle2 className="size-3.5" aria-hidden /> Confirmed {p.confirmed_at ? shortDate(p.confirmed_at) : ""}
                </Badge>
              ) : (
                <Badge tone="warning">Not confirmed yet</Badge>
              )}
              <Button variant={confirmed ? "secondary" : "primary"} loading={confirm.isPending} onClick={() => confirm.mutate()}>
                {confirmed ? "Confirm again" : "Confirm profile"}
              </Button>
            </>
          )
        }
      />
      {caps.has("resumes") && <Resumes />}
      {profile.isPending ? (
        <Skeleton className="h-64" />
      ) : profile.isError ? (
        <Panel bodyClassName="p-4 text-sm text-danger">{errorMessage(profile.error)}</Panel>
      ) : p ? (
        <>
          <About key={p.version} profile={p} />
          <Links key={`links-${p.version}`} profile={p} />
          <Skills skills={p.skills} />
          {SECTIONS.map((s) => (
            <Section key={s.key} section={s.key} title={s.title} items={p[s.key] as unknown as Record<string, unknown>[]} />
          ))}
        </>
      ) : null}
      {caps.has("materials") && (
        <Panel title="Tailored documents" icon={<FileText />} bodyClassName="flex flex-wrap items-center justify-between gap-3 p-4 text-sm">
          <p className="text-muted">Resumes and cover letters written for one job, from claims you approved.</p>
          <Button asChild size="sm">
            <Link to="/resumes">Open tailored documents</Link>
          </Button>
        </Panel>
      )}
    </div>
  );
}
