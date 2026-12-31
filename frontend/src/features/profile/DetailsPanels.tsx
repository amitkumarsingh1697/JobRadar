import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Briefcase, CircleDollarSign, FileSignature, Gauge, MapPin, Upload, UserRound } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Label, NativeSelect, Textarea } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { api, errorMessage, upload } from "@/lib/api";
import { shortDate } from "@/lib/format";
import { keys } from "@/lib/queries";
import { completeness, formatAmount, parseAmount, PHONE, salaryBody, salaryForm, type Details, type LocationPref, type SearchPrefs } from "./details";

export const DETAILS_KEY = ["careerDetails"] as const;
const CURRENCIES = ["INR", "USD", "EUR", "GBP", "SGD", "AUD", "CAD", "AED"] as const;
const REMOTE_MODES = [
  ["any", "Any arrangement"],
  ["remote_preferred", "Prefer remote"],
  ["remote_only", "Remote only"],
  ["onsite_preferred", "Prefer on-site or hybrid"],
] as const;
const EMPLOYMENT = [
  ["full_time", "Full-time"],
  ["contract", "Contract"],
  ["part_time", "Part-time"],
  ["temporary", "Temporary"],
  ["internship", "Internship"],
] as const;

export function useDetails() {
  return useQuery({ queryKey: DETAILS_KEY, queryFn: () => api.get<{ details: Details }>("/career/details").then((r) => r.details) });
}

function useSaveDetails(message: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Record<string, unknown>) => api.patch<{ details: Details }>("/career/details", body),
    onSuccess: (r) => {
      qc.setQueryData(DETAILS_KEY, r.details);
      toast.success(message);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
}

interface PrefsBody {
  search: SearchPrefs | null;
  locations: LocationPref[];
}

function useSearchPrefs() {
  return useQuery({ queryKey: keys.prefs, queryFn: () => api.get<PrefsBody & Record<string, unknown>>("/preferences") });
}

function changed(form: Record<string, string>, saved: Record<string, string>): Record<string, string | null> {
  const out: Record<string, string | null> = {};
  for (const [k, v] of Object.entries(form)) if (v.trim() !== (saved[k] ?? "")) out[k] = v.trim() || null;
  return out;
}

export function Completeness({ details }: { details: Details }) {
  const c = completeness(details);
  const pct = Math.round((c.done / Math.max(1, c.total)) * 100);
  return (
    <Panel title="Profile completeness" icon={<Gauge />} bodyClassName="space-y-2 p-4 text-sm">
      <div className="flex items-center gap-3">
        <div className="h-2 flex-1 overflow-hidden rounded-full bg-surface-3" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Required details filled">
          <div className="h-full bg-accent" style={{ width: `${pct}%` }} />
        </div>
        <span className="tabular text-muted">
          {c.done} of {c.total} required
        </span>
      </div>
      <p className="text-xs text-muted">
        {c.missing.length ? `Still needed for applications: ${c.missing.join(", ")}.` : "Everything applications need is filled in."} Optional details: {c.optionalDone} of {c.optionalTotal}. Nothing optional is required to use JobRadar.
      </p>
    </Panel>
  );
}

export function PersonalPanel({ details }: { details: Details }) {
  const saved = { full_name: details.full_name ?? "", phone: details.phone ?? "", city: details.city ?? "", country_code: details.country_code ?? "" };
  const [form, setForm] = useState(saved);
  const save = useSaveDetails("Personal details saved.");
  const countries = useQuery({ queryKey: ["countries"], queryFn: () => api.get<{ items: { code: string; name: string }[] }>("/countries").then((r) => r.items), staleTime: Infinity });
  const nameBad = form.full_name.trim() === "";
  const phoneBad = form.phone.trim() !== "" && !PHONE.test(form.phone.trim());
  const body = changed(form, saved);
  return (
    <Panel title="Personal" icon={<UserRound />} bodyClassName="p-4">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (!nameBad && !phoneBad && Object.keys(body).length) save.mutate(body);
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <Label htmlFor="pd-name" hint="Required">
              Full name
            </Label>
            <Input id="pd-name" maxLength={120} autoComplete="name" value={form.full_name} aria-invalid={nameBad} onChange={(e) => setForm({ ...form, full_name: e.target.value })} placeholder="As on your resume" />
            {nameBad && <p className="mt-1 text-xs text-danger">Enter your full name.</p>}
          </div>
          <div>
            <Label htmlFor="pd-email" hint="Your sign-in address">
              Email
            </Label>
            <Input id="pd-email" value={details.email} readOnly disabled />
          </div>
          <div>
            <Label htmlFor="pd-phone" hint="Required">
              Phone
            </Label>
            <Input id="pd-phone" type="tel" maxLength={40} autoComplete="tel" value={form.phone} aria-invalid={phoneBad} onChange={(e) => setForm({ ...form, phone: e.target.value })} placeholder="+91 98xxxxxxxx" />
            {phoneBad && <p className="mt-1 text-xs text-danger">Digits, with an optional + and spaces or dashes.</p>}
          </div>
          <div>
            <Label htmlFor="pd-city" hint="Required">
              Current city
            </Label>
            <Input id="pd-city" maxLength={120} autoComplete="address-level2" value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} placeholder="e.g. Noida" />
          </div>
          <div>
            <Label htmlFor="pd-country" hint="Required">
              Country
            </Label>
            <NativeSelect id="pd-country" value={form.country_code} onChange={(e) => setForm({ ...form, country_code: e.target.value })}>
              <option value="">Not set</option>
              {(countries.data ?? []).map((c) => (
                <option key={c.code} value={c.code}>
                  {c.name}
                </option>
              ))}
            </NativeSelect>
          </div>
        </div>
        <Button type="submit" variant="primary" loading={save.isPending} disabled={nameBad || phoneBad || Object.keys(body).length === 0}>
          Save
        </Button>
      </form>
    </Panel>
  );
}

export function ProfessionalPanel({ details }: { details: Details }) {
  const ctc = details.current_ctc;
  const saved = {
    amount: ctc ? String(Number(ctc.amount)) : "",
    currency: ctc?.currency ?? "INR",
    period: ctc?.period ?? "year",
    notice: details.notice_period_days != null ? String(details.notice_period_days) : "",
  };
  const [form, setForm] = useState(saved);
  const [negotiable, setNegotiable] = useState(Boolean(details.notice_negotiable));
  const save = useSaveDetails("Professional details saved.");
  const amount = parseAmount(form.amount);
  const notice = form.notice.trim() === "" ? null : Number(form.notice);
  const amountBad = amount === "invalid";
  const noticeBad = notice !== null && (!Number.isInteger(notice) || notice < 0 || notice > 365);
  const submit = () => {
    const body: Record<string, unknown> = {
      current_ctc_amount: amount === null ? null : amount,
      current_ctc_currency: amount === null ? null : form.currency,
      current_ctc_period: amount === null ? null : form.period,
      notice_period_days: notice,
      notice_negotiable: negotiable,
    };
    save.mutate(body);
  };
  return (
    <Panel title="Professional" icon={<Briefcase />} bodyClassName="space-y-4 p-4">
      <div className="grid gap-4 text-sm sm:grid-cols-2">
        <div>
          <p className="text-xs text-faint">Current designation</p>
          <p className="font-medium text-fg">{details.current_designation ?? "Not set"}</p>
        </div>
        <div>
          <p className="text-xs text-faint">Current company</p>
          <p className="font-medium text-fg">{details.current_company ?? "Not set"}</p>
        </div>
        <p className="text-xs text-muted sm:col-span-2">
          {details.current_designation
            ? details.current_role_is_current
              ? "From your current role in Experience below. Edit it there."
              : "From your latest role in Experience below. Mark a role as current there if this has changed."
            : "Add your current role under Experience below."}
        </p>
      </div>
      <form
        className="space-y-4 border-t border-border pt-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (!amountBad && !noticeBad) submit();
        }}
      >
        <div className="grid gap-4 sm:grid-cols-[1fr_7rem_8rem]">
          <div>
            <Label htmlFor="pd-ctc" hint="Optional, private">
              Current CTC
            </Label>
            <Input id="pd-ctc" inputMode="decimal" value={form.amount} aria-invalid={amountBad} onChange={(e) => setForm({ ...form, amount: e.target.value })} placeholder="e.g. 4500000" />
            {amountBad ? <p className="mt-1 text-xs text-danger">Enter a number above 0.</p> : amount ? <p className="mt-1 text-xs text-faint">{formatAmount(amount, form.currency)} {form.currency}</p> : null}
          </div>
          <div>
            <Label htmlFor="pd-ctc-cur">Currency</Label>
            <NativeSelect id="pd-ctc-cur" value={form.currency} onChange={(e) => setForm({ ...form, currency: e.target.value })}>
              {CURRENCIES.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </NativeSelect>
          </div>
          <div>
            <Label htmlFor="pd-ctc-per">Per</Label>
            <NativeSelect id="pd-ctc-per" value={form.period} onChange={(e) => setForm({ ...form, period: e.target.value as "year" | "month" })}>
              <option value="year">Year</option>
              <option value="month">Month</option>
            </NativeSelect>
          </div>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <Label htmlFor="pd-notice" hint="Optional">
              Notice period (days)
            </Label>
            <Input id="pd-notice" inputMode="numeric" value={form.notice} aria-invalid={noticeBad} onChange={(e) => setForm({ ...form, notice: e.target.value })} placeholder="e.g. 60" />
            {noticeBad && <p className="mt-1 text-xs text-danger">A whole number of days, 0 to 365.</p>}
          </div>
          <div className="flex items-end gap-3 pb-2">
            <Switch id="pd-negotiable" checked={negotiable} onCheckedChange={setNegotiable} label="Notice period is negotiable" />
            <label htmlFor="pd-negotiable" className="text-sm text-fg">
              Notice period is negotiable
            </label>
          </div>
        </div>
        <p className="text-xs text-muted">CTC and notice period stay on this computer. They are never sent to an AI model and Apply Assist never types them into a form.</p>
        <Button type="submit" variant="primary" loading={save.isPending} disabled={amountBad || noticeBad}>
          Save
        </Button>
      </form>
    </Panel>
  );
}

export function SearchPrefsPanel() {
  const prefs = useSearchPrefs();
  if (prefs.isPending) return <Skeleton className="h-40" />;
  if (prefs.isError) return <Panel bodyClassName="p-4 text-sm text-danger">{errorMessage(prefs.error)}</Panel>;
  return <SearchPrefsForm key={JSON.stringify([prefs.data.search, prefs.data.locations])} search={prefs.data.search} locations={prefs.data.locations} />;
}

function SearchPrefsForm({ search, locations }: { search: SearchPrefs | null; locations: LocationPref[] }) {
  const qc = useQueryClient();
  const [mode, setMode] = useState(search?.remote_mode ?? "any");
  const [types, setTypes] = useState<string[]>(search?.employment_types ?? ["full_time"]);
  const [places, setPlaces] = useState<LocationPref[]>(locations);
  const countries = useQuery({ queryKey: ["countries"], queryFn: () => api.get<{ items: { code: string; name: string }[] }>("/countries").then((r) => r.items), staleTime: Infinity });
  const save = useMutation({
    mutationFn: async () => {
      await api.patch("/preferences/search", { remote_mode: mode, employment_types: types });
      await api.put(
        "/preferences/locations",
        places.map(({ id: _id, ...p }) => ({ ...p, city: p.city?.trim() || null })),
      );
    },
    onSuccess: () => {
      toast.success("Job-search preferences saved. Your matches update shortly.");
      void qc.invalidateQueries({ queryKey: keys.prefs });
      void qc.invalidateQueries({ queryKey: keys.jobsAll });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const name = (code: string) => countries.data?.find((c) => c.code === code)?.name ?? code;
  const set = (i: number, patch: Partial<LocationPref>) => setPlaces(places.map((p, j) => (j === i ? { ...p, ...patch } : p)));
  return (
    <Panel title="Job-search preferences" icon={<MapPin />} bodyClassName="space-y-4 p-4">
      <div>
        <p className="mb-2 text-sm font-medium text-fg">Where you want to work</p>
        <p className="mb-3 text-xs text-muted">Priority 1 places rank highest. Remote jobs are judged against your first country. Leave the city empty to mean the whole country.</p>
        <ul className="space-y-2">
          {places.map((p, i) => (
            <li key={i} className="grid items-center gap-2 sm:grid-cols-[1fr_1fr_8rem_auto]">
              <NativeSelect aria-label="Country" value={p.country_code} onChange={(e) => set(i, { country_code: e.target.value })}>
                {(countries.data ?? [{ code: p.country_code, name: name(p.country_code) }]).map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.name}
                  </option>
                ))}
              </NativeSelect>
              <Input aria-label="City" maxLength={120} value={p.city ?? ""} placeholder="Any city" onChange={(e) => set(i, { city: e.target.value })} />
              <NativeSelect aria-label="Priority" value={String(p.priority)} onChange={(e) => set(i, { priority: Number(e.target.value) })}>
                <option value="1">Priority 1</option>
                <option value="2">Priority 2</option>
                <option value="3">Priority 3</option>
              </NativeSelect>
              <Button size="sm" variant="ghost" aria-label={`Remove ${p.city || name(p.country_code)}`} onClick={() => setPlaces(places.filter((_, j) => j !== i))}>
                Remove
              </Button>
            </li>
          ))}
        </ul>
        <Button size="sm" className="mt-2" disabled={places.length >= 30} onClick={() => setPlaces([...places, { country_code: places[0]?.country_code ?? "IN", city: "", priority: 2 }])}>
          Add a place
        </Button>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <Label htmlFor="sp-mode">Remote, hybrid or on-site</Label>
          <NativeSelect id="sp-mode" value={mode} onChange={(e) => setMode(e.target.value)}>
            {REMOTE_MODES.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </NativeSelect>
        </div>
        <fieldset>
          <legend className="mb-1.5 text-sm font-medium text-fg">Employment type</legend>
          <div className="flex flex-wrap gap-x-4 gap-y-1.5">
            {EMPLOYMENT.map(([v, l]) => (
              <label key={v} className="inline-flex items-center gap-1.5 text-sm text-fg">
                <input type="checkbox" className="accent-[var(--color-accent)]" checked={types.includes(v)} onChange={(e) => setTypes(e.target.checked ? [...types, v] : types.filter((t) => t !== v))} />
                {l}
              </label>
            ))}
          </div>
        </fieldset>
      </div>
      <p className="text-xs text-muted">Target roles come from the role families on your profile and resume. For a search with its own focus, use Saved searches on the Jobs screen.</p>
      <Button variant="primary" loading={save.isPending} disabled={places.length === 0 || types.length === 0} onClick={() => save.mutate()}>
        Save
      </Button>
      {(places.length === 0 || types.length === 0) && <p className="text-xs text-danger">Keep at least one place and one employment type.</p>}
    </Panel>
  );
}

export function ExpectedSalaryPanel() {
  const prefs = useSearchPrefs();
  if (prefs.isPending) return <Skeleton className="h-40" />;
  if (prefs.isError) return <Panel bodyClassName="p-4 text-sm text-danger">{errorMessage(prefs.error)}</Panel>;
  return <SalaryForm key={JSON.stringify(prefs.data.search)} search={prefs.data.search} />;
}

function SalaryForm({ search }: { search: SearchPrefs | null }) {
  const qc = useQueryClient();
  const [f, setF] = useState(() => salaryForm(search));
  const result = salaryBody(f);
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.patch("/preferences/search", body),
    onSuccess: () => {
      toast.success("Expected salary saved. Your matches update shortly.");
      for (const k of [keys.prefs, keys.jobsAll, ["job"], ["jobCounts"]]) void qc.invalidateQueries({ queryKey: k });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Panel id="expected-salary" title="Expected salary" icon={<CircleDollarSign />} bodyClassName="p-4">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if ("body" in result) save.mutate(result.body);
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <Label htmlFor="sal-min" hint="The lowest you would accept">
              Minimum
            </Label>
            <Input id="sal-min" inputMode="decimal" value={f.min} onChange={(e) => setF({ ...f, min: e.target.value })} placeholder="e.g. 6000000" />
            {parseAmount(f.min) && parseAmount(f.min) !== "invalid" && <p className="mt-1 text-xs text-faint">{formatAmount(parseAmount(f.min) as number, f.currency)} {f.currency}</p>}
          </div>
          <div>
            <Label htmlFor="sal-target" hint="Optional: what you are aiming for">
              Preferred
            </Label>
            <Input id="sal-target" inputMode="decimal" value={f.target} onChange={(e) => setF({ ...f, target: e.target.value })} placeholder="e.g. 8000000" />
            {parseAmount(f.target) && parseAmount(f.target) !== "invalid" && <p className="mt-1 text-xs text-faint">{formatAmount(parseAmount(f.target) as number, f.currency)} {f.currency}</p>}
          </div>
          <div>
            <Label htmlFor="sal-cur">Currency</Label>
            <NativeSelect id="sal-cur" value={f.currency} onChange={(e) => setF({ ...f, currency: e.target.value })}>
              {[...new Set([f.currency, ...CURRENCIES])].map((c) => (
                <option key={c}>{c}</option>
              ))}
            </NativeSelect>
          </div>
          <div>
            <Label htmlFor="sal-period">Pay period</Label>
            <NativeSelect id="sal-period" value={f.period} onChange={(e) => setF({ ...f, period: e.target.value })}>
              <option value="year">Per year</option>
              <option value="month">Per month</option>
              <option value="hour">Per hour</option>
            </NativeSelect>
          </div>
          <div>
            <Label htmlFor="sal-comp">Compare with</Label>
            <NativeSelect id="sal-comp" value={f.component} onChange={(e) => setF({ ...f, component: e.target.value })}>
              <option value="base">Base (fixed) pay</option>
              <option value="total">Total pay</option>
            </NativeSelect>
          </div>
          <div>
            <Label htmlFor="sal-flex" hint="0 to 50%">
              Flexibility below the minimum
            </Label>
            <Input id="sal-flex" inputMode="numeric" value={f.flex} onChange={(e) => setF({ ...f, flex: e.target.value })} />
          </div>
        </div>
        <fieldset className="grid gap-4 border-t border-border pt-4 sm:grid-cols-2">
          <legend className="sr-only">Worth a look</legend>
          <p className="text-sm text-muted sm:col-span-2">
            <span className="font-medium text-fg">Worth a look</span> collects strong matches that pay a little under your minimum when the company is large or mid-size, you follow
            it, or the role is a step up. Company size says nothing about how good a company is.
          </p>
          <div>
            <Label htmlFor="worth-pct" hint="0 turns it off">
              Up to this % below the minimum
            </Label>
            <Input id="worth-pct" inputMode="numeric" value={f.worthPct} onChange={(e) => setF({ ...f, worthPct: e.target.value })} />
          </div>
          <div>
            <Label htmlFor="worth-score">Match score from</Label>
            <Input id="worth-score" inputMode="numeric" value={f.worthScore} onChange={(e) => setF({ ...f, worthScore: e.target.value })} />
          </div>
        </fieldset>
        <div className="flex items-center gap-3">
          <Switch id="sal-neg" checked={f.negotiable} onCheckedChange={(v) => setF({ ...f, negotiable: v })} label="Salary is negotiable" />
          <label htmlFor="sal-neg" className="text-sm text-fg">
            My salary expectation is negotiable
          </label>
        </div>
        <div className="space-y-1 rounded-md bg-surface-2 p-3 text-xs text-muted">
          <p>Salary never hides or rejects a job. It only moves where the job ranks, and each job card says how its pay compares.</p>
          <p>A job counts as "just below your minimum" when it is within your flexibility, so it ranks above jobs that are clearly lower. Your minimum itself never changes.</p>
          <p>Jobs with no salary, no currency or no pay period are marked "not disclosed" or "not comparable", never "below". The currency is never guessed from the location.</p>
        </div>
        {"error" in result && <p className="text-xs text-danger">{result.error}</p>}
        <Button type="submit" variant="primary" loading={save.isPending} disabled={"error" in result}>
          Save
        </Button>
      </form>
    </Panel>
  );
}

export function CoverLetterPanel({ details }: { details: Details }) {
  const qc = useQueryClient();
  const [text, setText] = useState(details.cover_letter_text ?? "");
  const input = useRef<HTMLInputElement>(null);
  const save = useSaveDetails("Cover letter saved.");
  const send = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return upload<{ details: Details }>("/career/details/cover-letter", form);
    },
    onSuccess: (r) => {
      qc.setQueryData(DETAILS_KEY, r.details);
      setText(r.details.cover_letter_text ?? "");
      toast.success("Cover letter read from the file and saved.");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const tooLong = text.length > 20000;
  return (
    <Panel
      title="Default cover letter"
      icon={<FileSignature />}
      action={
        <>
          <input
            ref={input}
            type="file"
            accept=".pdf,.docx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain"
            className="sr-only"
            aria-label="Choose a cover letter file"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) send.mutate(file);
              e.target.value = "";
            }}
          />
          <Button size="sm" icon={<Upload />} loading={send.isPending} onClick={() => input.current?.click()}>
            Upload
          </Button>
        </>
      }
      bodyClassName="space-y-3 p-4"
    >
      <p className="text-xs text-muted">
        Your starting point for applications. One letter rarely fits every job: job-specific letters are written from it under Tailored documents.
        {details.cover_letter_updated_at && <> Last saved {shortDate(details.cover_letter_updated_at)}.</>}
      </p>
      <Textarea aria-label="Default cover letter" rows={10} value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste or type your cover letter, or upload a .docx, .pdf or .txt file." />
      <div className="flex items-center justify-between gap-3">
        <span className={tooLong ? "text-xs text-danger" : "text-xs text-faint"}>{text.length.toLocaleString()} / 20,000 characters</span>
        <div className="flex gap-2">
          {details.cover_letter_text && <Badge tone="success">Saved</Badge>}
          <Button variant="primary" loading={save.isPending} disabled={tooLong || text === (details.cover_letter_text ?? "")} onClick={() => save.mutate({ cover_letter_text: text })}>
            Save
          </Button>
        </div>
      </div>
    </Panel>
  );
}
