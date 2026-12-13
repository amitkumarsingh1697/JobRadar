import { Bookmark, BookmarkCheck, Check, ExternalLink, Flag, Link2, MoreHorizontal, RotateCcw, Send, Sparkles, X } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Label, Textarea } from "@/components/ui/input";
import { Menu, MenuContent, MenuItem, MenuRadioGroup, MenuRadioItem, MenuSeparator, MenuTrigger } from "@/components/ui/menu";
import { Popover, PopoverAnchor, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { ReportJobDialog } from "@/features/contributions/ReportJob";
import { FollowUpSelect, followUpIso } from "@/features/jobs/FollowUpPicker";
import { useSetStatus } from "@/features/jobs/useSetStatus";
import { useCapabilities } from "@/lib/queries";
import type { AppStatus, Job } from "@/lib/types";
import { isTracked, PICKABLE, STATUS_LABEL } from "@/lib/vocab";

export function safeUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const u = new URL(url);
    return u.protocol === "https:" || u.protocol === "http:" ? u.href : null;
  } catch {
    return null;
  }
}

export function MarkAppliedForm({ onSubmit, busy }: { onSubmit: (followUp: string | null, note: string) => void; busy: boolean }) {
  const [days, setDays] = useState("7");
  const [note, setNote] = useState("");
  return (
    <form
      className="space-y-3 p-2"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit(followUpIso(days), note.trim());
      }}
    >
      <p className="text-sm font-medium">Mark as applied today</p>
      <div>
        <Label htmlFor="applied-followup">Remind me to follow up</Label>
        <FollowUpSelect id="applied-followup" value={days} onChange={setDays} />
      </div>
      <div>
        <Label htmlFor="applied-note" hint="optional">
          Note
        </Label>
        <Textarea id="applied-note" value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} placeholder="Referral from…, applied via…" className="min-h-16" />
      </div>
      <Button type="submit" variant="primary" className="w-full" loading={busy} icon={<Check />}>
        Mark applied
      </Button>
    </form>
  );
}

/** One primary action per state, as in the blueprint. */
export function JobActions({ job, onGenerate }: { job: Job; onGenerate: () => void }) {
  const setStatus = useSetStatus();
  const [appliedOpen, setAppliedOpen] = useState(false);
  const [reporting, setReporting] = useState(false);
  const canReport = useCapabilities().has("contributions");
  const status = job.application_status;
  const untracked = !status || status === "new";
  const previous: AppStatus | null = status;
  const link = safeUrl(job.apply_url || job.url);
  const move = (to: AppStatus, extra: { note?: string; followUpAt?: string | null } = {}) =>
    setStatus.mutate({ jobId: job.id, status: to, previous, title: job.title, undoable: true, ...extra });

  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}/jobs/${job.id}`);
      toast.success("Link copied");
    } catch {
      toast.error("Could not copy the link");
    }
  };

  const openPosting = link ? (
    <Button asChild variant="secondary">
      <a href={link} target="_blank" rel="noopener noreferrer">
        <ExternalLink /> Open posting
      </a>
    </Button>
  ) : null;

  const appliedPopover = (primary: boolean) => (
    <Popover open={appliedOpen && !untracked} onOpenChange={setAppliedOpen}>
      <PopoverTrigger asChild>
        <Button variant={primary ? "primary" : "secondary"} icon={<Send />}>
          Mark applied
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-72" align="start">
        <MarkAppliedForm
          busy={setStatus.isPending}
          onSubmit={(followUpAt, note) => {
            move("applied", { followUpAt, note });
            setAppliedOpen(false);
          }}
        />
      </PopoverContent>
    </Popover>
  );

  let primary: React.ReactNode;
  if (status === "skipped") {
    primary = (
      <Button variant="primary" icon={<RotateCcw />} onClick={() => move("new")}>
        Restore
      </Button>
    );
  } else if (status === "shortlisted") {
    primary = appliedPopover(true);
  } else if (isTracked(status)) {
    primary = (
      <Menu>
        <MenuTrigger asChild>
          <Button variant="primary">Stage: {STATUS_LABEL[status]}</Button>
        </MenuTrigger>
        <MenuContent align="start">
          <MenuRadioGroup value={status === "follow_up_due" ? "applied" : status} onValueChange={(v) => move(v as AppStatus)}>
            {PICKABLE.map((s) => (
              <MenuRadioItem key={s} value={s}>
                {STATUS_LABEL[s]}
              </MenuRadioItem>
            ))}
          </MenuRadioGroup>
        </MenuContent>
      </Menu>
    );
  } else {
    primary = (
      <Button variant="primary" icon={<Bookmark />} onClick={() => move("shortlisted")}>
        Save
      </Button>
    );
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      {primary}
      {openPosting}
      {!isTracked(status) && status !== "skipped" && (
        <Button variant="ghost" icon={<X />} onClick={() => move("skipped")}>
          Dismiss
        </Button>
      )}
      {status === "shortlisted" && (
        <Button variant="ghost" icon={<BookmarkCheck />} onClick={() => move("new")}>
          Unsave
        </Button>
      )}
      <Popover open={appliedOpen && untracked} onOpenChange={setAppliedOpen}>
        <PopoverAnchor asChild>
          <span className="inline-flex">
            <Menu>
              <MenuTrigger asChild>
                <Button variant="ghost" size="icon" aria-label="More actions">
                  <MoreHorizontal />
                </Button>
              </MenuTrigger>
              <MenuContent>
                {untracked && (
            <MenuItem icon={<Send />} onSelect={() => setTimeout(() => setAppliedOpen(true), 0)}>
              Mark applied
            </MenuItem>
          )}
                <MenuItem icon={<Sparkles />} onSelect={onGenerate}>
                  Tailor resume…
                </MenuItem>
                <MenuItem icon={<Link2 />} onSelect={copyLink}>
                  Copy link to this job
                </MenuItem>
                {canReport && (
                  <MenuItem icon={<Flag />} onSelect={() => setTimeout(() => setReporting(true), 0)}>
                    Report a problem…
                  </MenuItem>
                )}
                {isTracked(status) && status !== "withdrawn" && (
                  <>
                    <MenuSeparator />
                    <MenuItem icon={<X />} onSelect={() => move("withdrawn")}>
                      Withdraw application
                    </MenuItem>
                  </>
                )}
                {status === "shortlisted" && (
                  <>
                    <MenuSeparator />
                    <MenuItem icon={<X />} onSelect={() => move("skipped")}>
                      Dismiss
                    </MenuItem>
                  </>
                )}
              </MenuContent>
            </Menu>
          </span>
        </PopoverAnchor>
        <PopoverContent className="w-72" align="end">
          <MarkAppliedForm
            busy={setStatus.isPending}
            onSubmit={(followUpAt, note) => {
              move("applied", { followUpAt, note });
              setAppliedOpen(false);
            }}
          />
        </PopoverContent>
      </Popover>
      {canReport && <ReportJobDialog jobId={job.id} open={reporting} onOpenChange={setReporting} />}
    </div>
  );
}
