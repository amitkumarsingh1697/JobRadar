import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { errorMessage, v2 } from "@/lib/api";
import { keys, useRoundUp } from "@/lib/queries";
import type { RoundUpSetting } from "@/lib/types";
import { hhmm, quietProblem } from "./Delivery";

function wholeNumber(text: string, low: number, high: number): number | null {
  const n = Number(text);
  return text.trim() !== "" && Number.isInteger(n) && n >= low && n <= high ? n : null;
}

/** One message with the best new matches every few hours, instead of one per job (JR-P2-06). */
export function RoundUpSettings() {
  const setting = useRoundUp();
  if (setting.isPending) return <Skeleton className="h-40" />;
  if (setting.isError) return <p className="text-sm text-danger">Couldn't load your round-up settings.</p>;
  return <RoundUpForm initial={setting.data} />;
}

function RoundUpForm({ initial }: { initial: RoundUpSetting }) {
  const qc = useQueryClient();
  const [enabled, setEnabled] = useState(initial.enabled);
  const [reminders, setReminders] = useState(initial.reminders);
  const [every, setEvery] = useState(String(initial.every_hours));
  const [score, setScore] = useState(String(initial.min_score));
  const [start, setStart] = useState(hhmm(initial.quiet_start));
  const [end, setEnd] = useState(hhmm(initial.quiet_end));
  const [busy, setBusy] = useState<"save" | "preview" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<string | null>(null);

  const attempt = async (what: "save" | "preview", work: () => Promise<void>) => {
    setBusy(what);
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };
  const save = () => {
    const hours = wholeNumber(every, 1, 24);
    const min = wholeNumber(score, 0, 100);
    if (hours === null) return setError("Hours between messages is a whole number from 1 to 24.");
    if (min === null) return setError("The lowest match is a whole number from 0 to 100.");
    const problem = quietProblem(start, end);
    if (problem) return setError(problem);
    void attempt("save", async () => {
      await v2.patch("/round-up", {
        enabled,
        reminders,
        every_hours: hours,
        min_score: min,
        quiet_start: start || null,
        quiet_end: end || null,
      });
      await qc.invalidateQueries({ queryKey: keys.roundUp });
      setPreview(null);
      toast.success("Round-up settings saved.");
    });
  };
  const show = () =>
    void attempt("preview", async () => {
      const r = await v2.get<{ text: string | null }>("/round-up/preview");
      setPreview(r.text ?? "Nothing new right now, so no message would be sent.");
    });

  return (
    <Panel title="Job round-up" bodyClassName="space-y-4 p-4 text-sm">
      <p className="text-muted">
        One Telegram message with your best new matches every few hours. Each job is announced once, and nothing is sent when there is nothing new.
      </p>
      <div className="divide-y divide-border rounded-md border border-border">
        <div className="flex items-center justify-between gap-4 px-3 py-2.5">
          <div>
            <p className="text-fg">Send the round-up</p>
            <p className="text-xs text-faint">When off, each new match comes as its own message after a search.</p>
          </div>
          <Switch checked={enabled} onCheckedChange={setEnabled} label="Send the round-up" />
        </div>
        <div className="flex items-center justify-between gap-4 px-3 py-2.5">
          <div>
            <p className="text-fg">Remind me once</p>
            <p className="text-xs text-faint">After 3 days, if the job is still open and you haven't saved, applied or dismissed it.</p>
          </div>
          <Switch checked={reminders} onCheckedChange={setReminders} label="Remind me once" />
        </div>
      </div>
      <div className="grid gap-4 sm:grid-cols-4">
        <div>
          <Label htmlFor="ru_every">Hours between messages</Label>
          <Input id="ru_every" inputMode="numeric" value={every} onChange={(e) => setEvery(e.target.value)} maxLength={2} />
        </div>
        <div>
          <Label htmlFor="ru_score">Lowest match</Label>
          <Input id="ru_score" inputMode="numeric" value={score} onChange={(e) => setScore(e.target.value)} maxLength={3} />
        </div>
        <div>
          <Label htmlFor="ru_start">Never from</Label>
          <Input id="ru_start" type="time" value={start} onChange={(e) => setStart(e.target.value)} />
        </div>
        <div>
          <Label htmlFor="ru_end">Until</Label>
          <Input id="ru_end" type="time" value={end} onChange={(e) => setEnd(e.target.value)} />
        </div>
      </div>
      {error && (
        <p className="text-danger" role="alert">
          {error}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button onClick={save} loading={busy === "save"}>
          Save round-up settings
        </Button>
        <Button variant="secondary" onClick={show} loading={busy === "preview"}>
          Preview the next one
        </Button>
      </div>
      {preview && (
        <pre className="rounded-md border border-border bg-surface-2 p-3 font-sans text-sm whitespace-pre-wrap text-fg" aria-label="Preview">
          {preview}
        </pre>
      )}
    </Panel>
  );
}
