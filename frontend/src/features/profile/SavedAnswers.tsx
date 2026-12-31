import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageCircleQuestionMark, Pencil, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input, Label, NativeSelect, Textarea } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage, v2 } from "@/lib/api";
import { keys } from "@/lib/queries";
import type { AnswersOverview } from "@/lib/types";

const OWN = "own";
interface Draft {
  topic: string; // a topic key, or OWN for a question in their words
  question: string;
  answer: string;
  country: string;
}
const EMPTY: Draft = { topic: "", question: "", answer: "", country: "" };

/** Answers for application forms, in the user's own words (JR-P3-01). */
export function SavedAnswersPanel() {
  const qc = useQueryClient();
  const data = useQuery({ queryKey: keys.answers, queryFn: () => v2.get<AnswersOverview>("/answers") });
  const [draft, setDraft] = useState<Draft | null>(null);
  const done = () => Promise.all([keys.answers, keys.applicationReviews].map((queryKey) => qc.invalidateQueries({ queryKey })));
  const failed = (e: unknown) => toast.error("Could not save that answer", { description: errorMessage(e) });
  const save = useMutation({
    mutationFn: (d: Draft) =>
      v2.post("/answers", {
        topic: d.topic === OWN ? null : d.topic,
        question: d.topic === OWN ? d.question : null,
        answer: d.answer,
        country_code: d.country.trim() || null,
      }),
    onSuccess: async () => {
      setDraft(null);
      await done();
    },
    onError: failed,
  });
  const remove = useMutation({ mutationFn: (id: string) => v2.del(`/answers/${id}`), onSuccess: done, onError: failed });

  return (
    <div id="saved-answers">
      <Panel title="Saved answers" icon={<MessageCircleQuestionMark />} bodyClassName="space-y-4 p-4 text-sm">
        <p className="text-muted">
          Answers to questions that application forms often ask. JobRadar uses an answer only after you save it here, shows it to you before any form opens, and leaves every other question blank for you.
        </p>
        {data.isPending ? (
          <Skeleton className="h-24" />
        ) : data.isError ? (
          <p className="text-danger">{errorMessage(data.error)}</p>
        ) : (
          <>
            {data.data.answers.length > 0 && (
              <ul className="divide-y divide-border rounded-md border border-border">
                {data.data.answers.map((a) => (
                  <li key={a.id} className="flex items-start justify-between gap-3 px-3 py-2.5">
                    <div className="min-w-0">
                      <p className="text-muted">
                        {a.question}
                        {a.country_code && ` (${a.country_code})`}
                      </p>
                      <p className="break-words whitespace-pre-line text-fg">{a.answer}</p>
                    </div>
                    <div className="flex shrink-0 gap-1">
                      <Button
                        variant="ghost"
                        size="sm"
                        icon={<Pencil />}
                        aria-label={`Change: ${a.question}`}
                        onClick={() => setDraft({ topic: a.topic ?? OWN, question: a.question, answer: a.answer, country: a.country_code ?? "" })}
                      />
                      <Button variant="ghost" size="sm" icon={<Trash2 />} aria-label={`Delete: ${a.question}`} onClick={() => remove.mutate(a.id)} />
                    </div>
                  </li>
                ))}
              </ul>
            )}
            {data.data.suggestions.length > 0 && (
              <div className="space-y-2">
                <p className="font-medium text-fg">From what you already told JobRadar</p>
                <ul className="divide-y divide-border rounded-md border border-border">
                  {data.data.suggestions.map((s) => (
                    <li key={`${s.topic}:${s.country_code ?? ""}`} className="flex items-center justify-between gap-3 px-3 py-2">
                      <div className="min-w-0">
                        <p className="text-fg">
                          {s.label}
                          {s.country_code && ` (${s.country_code})`}: {s.answer}
                        </p>
                        <p className="text-xs text-faint">{s.source}. Not used until you save it.</p>
                      </div>
                      <Button size="sm" onClick={() => setDraft({ topic: s.topic, question: "", answer: s.answer, country: s.country_code ?? "" })}>
                        Check and save
                      </Button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {draft ? (
              <AnswerForm draft={draft} topics={data.data.topics} saving={save.isPending} onChange={setDraft} onSave={() => save.mutate(draft)} onCancel={() => setDraft(null)} />
            ) : (
              <Button onClick={() => setDraft(EMPTY)}>Add an answer</Button>
            )}
          </>
        )}
      </Panel>
    </div>
  );
}

function AnswerForm({
  draft,
  topics,
  saving,
  onChange,
  onSave,
  onCancel,
}: {
  draft: Draft;
  topics: AnswersOverview["topics"];
  saving: boolean;
  onChange: (d: Draft) => void;
  onSave: () => void;
  onCancel: () => void;
}) {
  const topic = topics.find((t) => t.key === draft.topic);
  const ready = draft.topic && draft.answer.trim() && (draft.topic !== OWN || draft.question.trim()) && (!topic?.by_country || /^[A-Za-z]{2}$/.test(draft.country.trim()));
  return (
    <form
      className="space-y-3 rounded-md border border-border p-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (ready) onSave();
      }}
    >
      <div>
        <Label htmlFor="sa-topic">Question about</Label>
        <NativeSelect id="sa-topic" value={draft.topic} onChange={(e) => onChange({ ...draft, topic: e.target.value })}>
          <option value="" disabled>
            Pick one…
          </option>
          {topics.map((t) => (
            <option key={t.key} value={t.key}>
              {t.label}
            </option>
          ))}
          <option value={OWN}>A question in its exact words</option>
        </NativeSelect>
      </div>
      {draft.topic === OWN && (
        <div>
          <Label htmlFor="sa-question" hint="Used only when a form asks exactly this.">
            Question
          </Label>
          <Input id="sa-question" value={draft.question} maxLength={500} onChange={(e) => onChange({ ...draft, question: e.target.value })} />
        </div>
      )}
      {topic?.by_country && (
        <div>
          <Label htmlFor="sa-country" hint="Two letters, such as IN. It is never used for another country.">
            Country
          </Label>
          <Input id="sa-country" value={draft.country} maxLength={2} className="uppercase" onChange={(e) => onChange({ ...draft, country: e.target.value })} />
        </div>
      )}
      <div>
        <Label htmlFor="sa-answer">Your answer</Label>
        <Textarea id="sa-answer" rows={2} value={draft.answer} maxLength={5000} placeholder={topic ? `e.g. ${topic.example}` : ""} onChange={(e) => onChange({ ...draft, answer: e.target.value })} />
      </div>
      <div className="flex gap-2">
        <Button type="submit" size="sm" loading={saving} disabled={!ready}>
          Save answer
        </Button>
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
