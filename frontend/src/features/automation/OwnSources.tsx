// Operations → Sources: add your own (JR-P2-08). Paste a link, read plainly what JobRadar
// can do with it, then add it. A site that can't be read still leaves single jobs by hand.
import { useQueryClient } from "@tanstack/react-query";
import { MoreHorizontal, Pause, Play, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";
import { Badge, StatusDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { FieldError, Input, Label, Textarea } from "@/components/ui/input";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { Panel } from "@/components/ui/panel";
import { errorMessage, v2 } from "@/lib/api";
import { canAdd, countLine, FEEDS_KEY, feedState, LEVEL, useOwnFeeds, type OwnFeed, type SourceCheck } from "./ownSources";

export function OwnSources() {
  const qc = useQueryClient();
  const [url, setUrl] = useState("");
  const [found, setFound] = useState<SourceCheck | null>(null);
  const [name, setName] = useState("");
  const [company, setCompany] = useState("");
  const [busy, setBusy] = useState<"check" | "add" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [job, setJob] = useState<string | null>(null); // the dialog's first link; null: closed

  const check = async (withCompany = "") => {
    setBusy("check");
    setError(null);
    try {
      const r = await v2.post<{ check: SourceCheck }>("/sources/check", { url: url.trim(), company: withCompany.trim() || null });
      setFound(r.check);
      setName(r.check.name);
    } catch (e) {
      setFound(null);
      setError(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };
  const add = async () => {
    if (!found) return;
    setBusy("add");
    setError(null);
    try {
      const { added } = await v2.post<{ added: SourceCheck }>("/sources", { url: found.url, name: name.trim() || null, company: found.kind === "feed" ? company.trim() || null : null });
      toast.success(`Added ${name.trim() || added.name}`, { description: added.note || "The next job search reads it." });
      setFound(null);
      setUrl("");
      setCompany("");
      void qc.invalidateQueries({ queryKey: FEEDS_KEY });
      void qc.invalidateQueries({ queryKey: ["admin"] });
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <Panel
        title="Add a source"
        bodyClassName="space-y-4 p-4 text-sm"
        action={
          <Button size="sm" variant="ghost" onClick={() => setJob("")}>
            Add one job
          </Button>
        }
      >
        <form className="space-y-2" onSubmit={(e) => (e.preventDefault(), url.trim() && void check())}>
          <Label htmlFor="own-url">Link to a company's careers page or a job feed</Label>
          <div className="flex flex-wrap gap-2">
            <Input
              id="own-url"
              value={url}
              maxLength={1000}
              inputMode="url"
              placeholder="https://jobs.lever.co/acme"
              className="min-w-0 flex-1 basis-60"
              onChange={(e) => (setUrl(e.target.value), setFound(null), setCompany(""), setError(null))}
            />
            <Button type="submit" variant={found ? "secondary" : "primary"} disabled={!url.trim()} loading={busy === "check"}>
              Check
            </Button>
          </div>
        </form>
        {found && (
          <div className="space-y-3 rounded-md border border-border bg-surface-2 p-3" aria-live="polite">
            <div className="space-y-1">
              <Badge tone={LEVEL[found.level].tone}>{LEVEL[found.level].label}</Badge>
              <p className="break-words text-fg">{found.message}</p>
              {countLine(found) && <p className="text-xs text-muted">{countLine(found)}</p>}
            </div>
            {found.sample.length > 0 && (
              <ul className="divide-y divide-border rounded-sm border border-border bg-surface-1">
                {found.sample.map((s, i) => (
                  <li key={i} className="px-3 py-1.5">
                    <p className="break-words text-fg">{s.title}</p>
                    <p className="text-xs break-words text-faint">{[s.company, s.location].filter(Boolean).join(" · ")}</p>
                  </li>
                ))}
              </ul>
            )}
            {found.needs_company && (
              <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => (e.preventDefault(), company.trim() && void check(company))}>
                <div className="min-w-0 flex-1 basis-60">
                  <Label htmlFor="own-company">Company</Label>
                  <Input id="own-company" value={company} maxLength={200} onChange={(e) => setCompany(e.target.value)} />
                </div>
                <Button type="submit" disabled={!company.trim()} loading={busy === "check"}>
                  Check again
                </Button>
              </form>
            )}
            {canAdd(found) && (
              <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => (e.preventDefault(), void add())}>
                <div className="min-w-0 flex-1 basis-60">
                  <Label htmlFor="own-name">{found.kind === "board" ? "Company" : "Name"}</Label>
                  <Input id="own-name" value={name} maxLength={100} onChange={(e) => setName(e.target.value)} />
                </div>
                <Button type="submit" variant="primary" disabled={!name.trim()} loading={busy === "add"}>
                  Add
                </Button>
              </form>
            )}
            {found.kind === "job" && <Button onClick={() => setJob(found.url)}>Add this job</Button>}
          </div>
        )}
        <FieldError>{error}</FieldError>
        <p className="text-xs text-faint">Only public pages are read, only where the site allows apps, and never behind a login.</p>
      </Panel>
      <Feeds />
      {job !== null && <OneJobDialog link={job} onClose={() => setJob(null)} />}
    </>
  );
}

function Feeds() {
  const qc = useQueryClient();
  const feeds = useOwnFeeds();
  const [removing, setRemoving] = useState<OwnFeed | null>(null);
  const [busy, setBusy] = useState(false);
  const act = async (work: Promise<unknown>, done: string) => {
    setBusy(true);
    try {
      await work;
      toast.success(done);
      setRemoving(null);
    } catch (e) {
      toast.error("That didn't work", { description: errorMessage(e) });
    } finally {
      setBusy(false);
      void qc.invalidateQueries({ queryKey: FEEDS_KEY });
    }
  };
  if (!feeds.data?.length) return null;
  return (
    <Panel title="Your job feeds" bodyClassName="p-0 text-sm">
      <ul className="divide-y divide-border">
        {feeds.data.map((f) => {
          const state = feedState(f);
          return (
            <li key={f.id} className="flex items-center gap-3 px-4 py-2.5">
              <div className="min-w-0 flex-1">
                <p className="font-medium break-words text-fg">{f.name}</p>
                <p className="flex items-start gap-1.5 text-xs text-muted">
                  <StatusDot tone={state.tone} className="mt-1 shrink-0" />
                  <span className="min-w-0 break-words">{state.text}</span>
                </p>
              </div>
              <Menu>
                <MenuTrigger asChild>
                  <Button variant="ghost" size="icon-sm" disabled={busy} aria-label={`Actions for ${f.name}`}>
                    <MoreHorizontal />
                  </Button>
                </MenuTrigger>
                <MenuContent>
                  <MenuItem icon={f.paused ? <Play /> : <Pause />} onSelect={() => void act(v2.patch(`/sources/feeds/${f.id}`, { paused: !f.paused }), f.paused ? `${f.name} is on` : `${f.name} is paused`)}>
                    {f.paused ? "Resume" : "Pause"}
                  </MenuItem>
                  <MenuItem icon={<Trash2 />} onSelect={() => setRemoving(f)}>
                    Remove
                  </MenuItem>
                </MenuContent>
              </Menu>
            </li>
          );
        })}
      </ul>
      <Dialog open={removing !== null} onOpenChange={(v) => !v && setRemoving(null)}>
        <DialogContent
          title={`Remove ${removing?.name ?? "this feed"}?`}
          description="JobRadar stops reading it. Jobs it already brought stay."
          footer={
            <>
              <Button variant="ghost" onClick={() => setRemoving(null)}>
                Cancel
              </Button>
              <Button variant="danger" loading={busy} onClick={() => removing && void act(v2.del(`/sources/feeds/${removing.id}`), `Removed ${removing.name}`)}>
                Remove
              </Button>
            </>
          }
        />
      </Dialog>
    </Panel>
  );
}

function OneJobDialog({ link, onClose }: { link: string; onClose: () => void }) {
  const qc = useQueryClient();
  const [paste, setPaste] = useState(false);
  const [f, setF] = useState({ url: link, title: "", company: "", location: "", text: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [added, setAdded] = useState<{ job_id: string; is_new: boolean; warnings: string[] } | null>(null);
  const set = (key: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [key]: e.target.value });
  const ready = paste ? f.title.trim() && f.company.trim() && f.text.trim() : f.url.trim();
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const body = Object.fromEntries(Object.entries(paste ? f : { url: f.url }).map(([k, v]) => [k, v.trim() || null]));
      setAdded((await v2.post<{ job: NonNullable<typeof added> }>("/sources/jobs", body)).job);
      void qc.invalidateQueries();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const field = (key: "url" | "title" | "company" | "location", label: string, hint?: string) => (
    <div>
      <Label htmlFor={`one-${key}`} hint={hint}>
        {label}
      </Label>
      <Input id={`one-${key}`} value={f[key]} maxLength={key === "url" ? 2000 : 200} onChange={set(key)} />
    </div>
  );
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent
        title={added ? (added.is_new ? "Job added" : "You already had this job") : "Add one job"}
        description={added ? undefined : paste ? "For sites that don't let apps read them: copy the posting's text." : "JobRadar opens the link once and reads the posting."}
        footer={
          added ? (
            <Button asChild variant="primary">
              <Link to={`/jobs/${added.job_id}`}>Open the job</Link>
            </Button>
          ) : (
            <>
              <Button variant="ghost" onClick={() => (setPaste(!paste), setError(null))}>
                {paste ? "Use a link instead" : "Paste the text instead"}
              </Button>
              <Button variant="primary" disabled={!ready} loading={busy} onClick={() => void save()}>
                Add job
              </Button>
            </>
          )
        }
      >
        {added ? (
          <div className="space-y-1 text-sm text-muted">{added.warnings.length ? added.warnings.map((w) => <p key={w}>{w}</p>) : <p>It is scored like every other job.</p>}</div>
        ) : (
          <form className="space-y-3" onSubmit={(e) => (e.preventDefault(), ready && void save())}>
            {paste && (
              <>
                <div className="grid gap-3 sm:grid-cols-2">
                  {field("title", "Job title")}
                  {field("company", "Company")}
                </div>
                {field("location", "Location", "optional")}
                <div>
                  <Label htmlFor="one-text">Posting text</Label>
                  <Textarea id="one-text" value={f.text} maxLength={60000} onChange={set("text")} className="min-h-32" />
                </div>
              </>
            )}
            {field("url", "Link", paste ? "optional" : undefined)}
            <FieldError>{error}</FieldError>
            <button type="submit" hidden />
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
