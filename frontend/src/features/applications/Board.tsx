import { CalendarClock, ChevronDown, ChevronRight, GripVertical } from "lucide-react";
import { useState, type DragEvent } from "react";
import { Menu, MenuContent, MenuRadioGroup, MenuRadioItem, MenuTrigger } from "@/components/ui/menu";
import { useSetStatus } from "@/features/jobs/useSetStatus";
import { cn } from "@/lib/cn";
import { relativeTime, shortDate } from "@/lib/format";
import type { AppStatus, Application } from "@/lib/types";
import { useNow } from "@/lib/useNow";
import { CLOSED, PICKABLE, PIPELINE, STATUS_LABEL, stageOf } from "@/lib/vocab";

function Card({ app, onOpen, now }: { app: Application; onOpen: () => void; now: number }) {
  const setStatus = useSetStatus();
  const due = app.follow_up_at ? Date.parse(app.follow_up_at) <= now : app.status === "follow_up_due";
  const when = app.applied_at ? `Applied ${shortDate(app.applied_at)}` : `Updated ${relativeTime(app.status_changed_at)}`;
  return (
    <div
      draggable
      onDragStart={(e: DragEvent) => {
        e.dataTransfer.setData("text/job", app.job_id);
        e.dataTransfer.effectAllowed = "move";
      }}
      className="group relative rounded-md border border-border bg-surface-1 p-3 transition-colors hover:border-border-strong"
    >
      <button type="button" onClick={onOpen} className="block w-full text-left">
        <p className="line-clamp-2 pr-5 text-sm font-medium text-fg">{app.title}</p>
        <p className="mt-0.5 truncate text-sm text-muted">{app.company}</p>
        <p className="mt-2 flex items-center gap-1.5 text-xs text-faint">
          {when}
          {app.follow_up_at && (
            <span className={cn("ml-auto inline-flex items-center gap-1", due && "font-medium text-warning")}>
              <CalendarClock className="size-3.5" aria-hidden />
              {due ? "Follow up" : shortDate(app.follow_up_at)}
            </span>
          )}
        </p>
      </button>
      <Menu>
        <MenuTrigger
          className="absolute top-2 right-2 grid size-6 place-items-center rounded-sm text-faint opacity-0 group-hover:opacity-100 hover:bg-surface-3 hover:text-fg focus-visible:opacity-100 data-[state=open]:opacity-100"
          aria-label={`Move ${app.title}`}
        >
          <GripVertical className="size-4" />
        </MenuTrigger>
        <MenuContent>
          <MenuRadioGroup
            value={stageOf(app.status)}
            onValueChange={(v) => setStatus.mutate({ jobId: app.job_id, status: v as AppStatus, previous: app.status, title: app.title, undoable: true })}
          >
            {PICKABLE.map((s) => (
              <MenuRadioItem key={s} value={s}>
                Move to {STATUS_LABEL[s]}
              </MenuRadioItem>
            ))}
          </MenuRadioGroup>
        </MenuContent>
      </Menu>
    </div>
  );
}

function Column({
  status,
  apps,
  onOpen,
  onDropJob,
  now,
  narrow,
}: {
  status: AppStatus;
  apps: Application[];
  onOpen: (id: string) => void;
  onDropJob: (jobId: string, status: AppStatus) => void;
  now: number;
  narrow?: boolean;
}) {
  const [over, setOver] = useState(false);
  const sorted = [...apps].sort((a, b) => {
    const ad = a.follow_up_at && Date.parse(a.follow_up_at) <= now ? 0 : 1;
    const bd = b.follow_up_at && Date.parse(b.follow_up_at) <= now ? 0 : 1;
    return ad - bd || b.status_changed_at.localeCompare(a.status_changed_at);
  });
  return (
    <section
      aria-label={`${STATUS_LABEL[status]}, ${apps.length}`}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        const id = e.dataTransfer.getData("text/job");
        if (id) onDropJob(id, status);
      }}
      className={cn("flex min-h-0 flex-col rounded-md bg-surface-1/50", narrow ? "w-56 shrink-0" : "min-w-[208px] max-w-[320px] flex-1 basis-0", over && "ring-2 ring-accent/50")}
    >
      <header className="flex h-10 items-center gap-2 px-3">
        <span className="text-sm font-semibold text-fg">{STATUS_LABEL[status]}</span>
        <span className="tabular text-xs text-faint">{apps.length}</span>
      </header>
      <div className="min-h-24 flex-1 space-y-2 overflow-y-auto px-2 pb-2">
        {sorted.map((a) => (
          <Card key={a.job_id} app={a} onOpen={() => onOpen(a.job_id)} now={now} />
        ))}
        {apps.length === 0 && <p className="rounded-md border border-dashed border-border px-3 py-6 text-center text-xs text-faint">Drop a card here</p>}
      </div>
    </section>
  );
}

export function Board({ apps, onOpen }: { apps: Application[]; onOpen: (id: string) => void }) {
  const now = useNow();
  const setStatus = useSetStatus();
  const onDropJob = (jobId: string, status: AppStatus) => {
    const app = apps.find((a) => a.job_id === jobId);
    if (!app || stageOf(app.status) === status) return;
    setStatus.mutate({ jobId, status, previous: app.status, title: app.title, undoable: true });
  };
  const [showClosed, setShowClosed] = useState(false);
  const by = (s: AppStatus) => apps.filter((a) => stageOf(a.status) === s);
  const closed = apps.filter((a) => CLOSED.includes(a.status));
  return (
    <div className="flex h-full min-h-0 gap-3 overflow-x-auto p-4">
      {PIPELINE.map((s) => (
        <Column key={s} status={s} apps={by(s)} onOpen={onOpen} onDropJob={onDropJob} now={now} />
      ))}
      {showClosed ? (
        CLOSED.slice(0, 3).map((s) => <Column key={s} status={s} apps={by(s)} onOpen={onOpen} onDropJob={onDropJob} now={now} narrow />)
      ) : null}
      <button
        type="button"
        onClick={() => setShowClosed((v) => !v)}
        className="flex h-10 shrink-0 items-center gap-1.5 rounded-md px-3 text-sm text-muted hover:bg-surface-2 hover:text-fg"
        aria-expanded={showClosed}
      >
        {showClosed ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
        Closed <span className="tabular text-faint">{closed.length}</span>
      </button>
    </div>
  );
}
