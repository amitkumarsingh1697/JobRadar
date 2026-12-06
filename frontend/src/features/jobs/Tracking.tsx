import { Bookmark, CalendarClock, MessageSquarePlus } from "lucide-react";
import { useState } from "react";
import { StatusDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Label, NativeSelect, Textarea } from "@/components/ui/input";
import { dateTime, relativeTime, shortDate } from "@/lib/format";
import { useNow } from "@/lib/useNow";
import type { AppStatus, Application } from "@/lib/types";
import { isTracked, PICKABLE, STATUS_LABEL, STATUS_TONE } from "@/lib/vocab";
import { FOLLOW_UP_CHOICES, followUpIso } from "./FollowUpPicker";
import { useSetStatus } from "./useSetStatus";
import { useBrand } from "@/lib/queries";

const ACTOR: Record<string, string> = { web: "you, web", cli: "you, terminal", telegram: "you, Telegram", gmail: "from email" };

export function History({ app }: { app: Application }) {
  const brand = useBrand();
  const events = [...app.history].sort((a, b) => b.at.localeCompare(a.at));
  if (events.length === 0) return <p className="text-sm text-muted">No history yet.</p>;
  return (
    <ol className="relative space-y-4 border-l border-border pl-5">
      {events.map((e, i) => (
        <li key={`${e.at}-${i}`} className="relative">
          <span className="absolute top-1.5 -left-[23.5px]">
            <StatusDot tone={STATUS_TONE[e.to_status]} className="size-2 ring-4 ring-surface-1" />
          </span>
          <p className="text-sm text-fg">
            {e.from_status && e.from_status !== e.to_status ? (
              <>
                <span className="text-muted">{STATUS_LABEL[e.from_status]}</span> → {STATUS_LABEL[e.to_status]}
              </>
            ) : e.note ? (
              "Note"
            ) : (
              STATUS_LABEL[e.to_status]
            )}
          </p>
          {e.note && <p className="mt-1 text-sm whitespace-pre-line text-muted">{e.note}</p>}
          <p className="mt-0.5 text-xs text-faint" title={dateTime(e.at)}>
            {relativeTime(e.at)} · {e.actor === "scheduler" || e.actor === "system" ? brand.name : (ACTOR[e.actor] ?? e.actor)}
          </p>
        </li>
      ))}
    </ol>
  );
}

/** Stage, follow-up and notes for a tracked job. Every change is one tracker event. */
export function Tracking({ jobId, title, app, onSave }: { jobId: string; title: string; app: Application | null; onSave?: () => void }) {
  const setStatus = useSetStatus();
  const now = useNow();
  const [note, setNote] = useState("");
  const [followUp, setFollowUp] = useState("");
  const status = app?.status ?? null;

  if (!app || !isTracked(status)) {
    return (
      <EmptyState
        icon={Bookmark}
        title="Not tracked yet"
        action={
          onSave && (
            <Button variant="primary" icon={<Bookmark />} onClick={onSave}>
              Save this job
            </Button>
          )
        }
        className="py-8"
      >
        Save it to follow it through your applications, with notes and follow-up reminders.
      </EmptyState>
    );
  }
  const current: AppStatus = status === "follow_up_due" ? "applied" : status;
  const due = app.follow_up_at ? new Date(app.follow_up_at) : null;
  const overdue = due !== null && due.getTime() <= now;

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <Label htmlFor={`stage-${jobId}`}>Stage</Label>
          <NativeSelect
            id={`stage-${jobId}`}
            value={current}
            onChange={(e) => setStatus.mutate({ jobId, status: e.target.value as AppStatus, previous: status, title, undoable: true })}
          >
            {PICKABLE.map((s) => (
              <option key={s} value={s}>
                {STATUS_LABEL[s]}
              </option>
            ))}
          </NativeSelect>
        </div>
        <div>
          <Label htmlFor={`fu-${jobId}`} hint={due ? <span className={overdue ? "text-warning" : undefined}>{overdue ? "due" : "set for"} {shortDate(app.follow_up_at)}</span> : undefined}>
            Follow-up
          </Label>
          <div className="flex gap-2">
            <NativeSelect id={`fu-${jobId}`} value={followUp} onChange={(e) => setFollowUp(e.target.value)}>
              <option value="">{due ? "Change…" : "Pick…"}</option>
              {FOLLOW_UP_CHOICES.filter((c) => c.value).map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
            </NativeSelect>
            <Button
              icon={<CalendarClock />}
              disabled={!followUp}
              loading={setStatus.isPending && setStatus.variables?.followUpAt !== undefined}
              onClick={() => {
                setStatus.mutate({ jobId, status, previous: status, followUpAt: followUpIso(followUp), title });
                setFollowUp("");
              }}
            >
              Set
            </Button>
          </div>
        </div>
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (!note.trim()) return;
          setStatus.mutate({ jobId, status, previous: status, note: note.trim(), title }, { onSuccess: () => setNote("") });
        }}
        className="space-y-2"
      >
        <Label htmlFor={`note-${jobId}`}>Add a note</Label>
        <Textarea
          id={`note-${jobId}`}
          value={note}
          maxLength={2000}
          onChange={(e) => setNote(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) e.currentTarget.form?.requestSubmit();
          }}
          placeholder="Recruiter name, interview prep, salary discussed…"
        />
        <div className="flex justify-end">
          <Button type="submit" size="sm" icon={<MessageSquarePlus />} disabled={!note.trim()} loading={setStatus.isPending && !!setStatus.variables?.note}>
            Add note
          </Button>
        </div>
      </form>
      <div>
        <p className="mb-3 eyebrow">History</p>
        <History app={app} />
      </div>
    </div>
  );
}
