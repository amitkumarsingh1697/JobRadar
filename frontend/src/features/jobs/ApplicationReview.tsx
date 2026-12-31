import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleCheck, ExternalLink, MonitorUp, Pencil, RefreshCw } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input, NativeSelect, Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage, v2 } from "@/lib/api";
import { keys } from "@/lib/queries";
import type { ApplicationReview, ReviewItem } from "@/lib/types";
import { ApplicationEmail, type EmailChanges } from "./ApplicationEmail";
import { blankRequired } from "./applicationReview";

const ATS_LABEL = { greenhouse: "Greenhouse", lever: "Lever", ashby: "Ashby" } as const;

interface Changes {
  resume_id?: string;
  cover_letter_id?: string | null;
  answers?: Record<string, string | null>;
  email?: EmailChanges;
}

const url = (jobId: string) => `/jobs/${encodeURIComponent(jobId)}/application`;

/**
 * JR-P3-01: every document, field and answer the form would get, with its source, and
 * every question that stays blank. Nothing opens until this exact page is approved.
 */
export function ApplicationReviewPanel({ jobId, busy, opening, onOpen }: { jobId: string; busy: boolean; opening: boolean; onOpen: () => void }) {
  const qc = useQueryClient();
  const key = keys.applicationReview(jobId);
  const review = useQuery({ queryKey: key, queryFn: () => v2.get<{ review: ApplicationReview }>(url(jobId)).then((r) => r.review) });
  const store = (r: ApplicationReview) => qc.setQueryData(key, r);
  const change = useMutation({
    mutationFn: (body: Changes) => v2.patch<{ review: ApplicationReview }>(url(jobId), body).then((r) => r.review),
    onSuccess: store,
    onError: (e) => toast.error("Could not save that", { description: errorMessage(e) }),
  });
  const refresh = useMutation({
    mutationFn: () => v2.get<{ review: ApplicationReview }>(url(jobId), { refresh: true }).then((r) => r.review),
    onSuccess: store,
    onError: (e) => toast.error("Could not check again", { description: errorMessage(e) }),
  });
  const approve = useMutation({
    mutationFn: (fingerprint: string) => v2.post<{ review: ApplicationReview }>(`${url(jobId)}/approve`, { fingerprint }).then((r) => r.review),
    onSuccess: (r) => {
      store(r);
      onOpen();
    },
    onError: (e) => {
      toast.error("Not approved", { description: errorMessage(e) });
      void qc.invalidateQueries({ queryKey: key });
    },
  });

  const draft = useMutation({
    mutationFn: async (fingerprint: string) => {
      await v2.post(`${url(jobId)}/approve`, { fingerprint });
      return v2.post<{ review: ApplicationReview }>(`${url(jobId)}/draft`).then((r) => r.review);
    },
    onSuccess: (r) => {
      store(r);
      toast.success("Saved in your Gmail drafts", { description: "It has not been sent. Check it in Gmail and send it yourself." });
    },
    onError: (e) => {
      toast.error("The draft was not saved", { description: errorMessage(e) });
      void qc.invalidateQueries({ queryKey: key });
    },
  });

  if (review.isPending) return <Skeleton className="h-40" />;
  if (review.isError) return <p className="text-sm text-danger">Couldn't prepare this application: {errorMessage(review.error)}</p>;
  const r = review.data;
  const form = r.route === "form";
  const blank = blankRequired(r);

  return (
    <div className="space-y-4 rounded-md border border-border p-4 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <p className="text-fg">
          {form
            ? `This is everything the ${r.ats ? ATS_LABEL[r.ats] : "application"} form will get. Check it, then approve it.`
            : r.email
              ? "This posting asks for applications by email. Here is the email, ready for you to check."
              : `This one you fill in yourself: ${r.route_note ?? "there is no supported form"}.`}
        </p>
        <Button variant="ghost" size="sm" icon={<RefreshCw />} loading={refresh.isPending} onClick={() => refresh.mutate()}>
          Check again
        </Button>
      </div>

      {(r.gaps.length > 0 || r.not_stated.length > 0) && (
        <div className="space-y-1 text-muted">
          {r.gaps.map((g) => (
            <p key={g}>• {g}</p>
          ))}
          {r.not_stated.length > 0 && <p>The posting doesn't state: {r.not_stated.join(", ").toLowerCase()}.</p>}
        </div>
      )}

      {(form || r.email) && (
        <Section title="Documents">
          {r.resumes.length > 0 && (
            <Row label="Resume">
              <NativeSelect aria-label="Resume" value={r.resume_id ?? ""} onChange={(e) => change.mutate({ resume_id: e.target.value })}>
                {r.resumes.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </NativeSelect>
            </Row>
          )}
          <Row label="Cover letter">
            {r.cover_letters.length > 0 ? (
              <NativeSelect aria-label="Cover letter" value={r.cover_letter_id ?? ""} onChange={(e) => change.mutate({ cover_letter_id: e.target.value || null })}>
                <option value="">{form ? "Don't attach one" : "Use a short message instead"}</option>
                {r.cover_letters.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </NativeSelect>
            ) : (
              <span className="text-muted">None reviewed for this job</span>
            )}
          </Row>
        </Section>
      )}

      {r.email && (
        <ApplicationEmail
          key={`${r.email.to}:${r.email.edited}`}
          review={r}
          email={r.email}
          saving={change.isPending}
          approving={draft.isPending}
          onChange={(email, done) => change.mutate({ email }, { onSuccess: done })}
          onApprove={() => draft.mutate(r.fingerprint)}
        />
      )}

      {r.fields.length > 0 && (
        <Section title="Your details">
          {r.fields.map((f) => (
            <Row key={f.key} label={f.question}>
              {f.value ? <Value text={f.value} source={f.source} /> : <span className="text-muted">{f.note}</span>}
            </Row>
          ))}
        </Section>
      )}

      {r.questions.length > 0 && (
        <Section title="Questions on the form">
          {r.questions.map((q) => (
            <Question key={`${q.key}:${q.value ?? ""}`} item={q} saving={change.isPending} onSave={(text) => change.mutate({ answers: { [q.key]: text } })} />
          ))}
        </Section>
      )}

      {r.if_asked.length > 0 && (
        <Section title={form ? "Used only if the form asks" : "Your saved answers, to copy"}>
          {r.if_asked.map((q) => (
            <Row key={q.key} label={q.question}>
              <Value text={q.value ?? ""} source={q.source} />
            </Row>
          ))}
        </Section>
      )}

      {form && !r.questions_known && <p className="text-muted">This form doesn't publish its questions, so others may come up. They stay blank for you.</p>}
      {!r.email && r.emails.length > 0 && <p className="text-muted">The posting also gives this address for applications: {r.emails.join(", ")}</p>}
      <p className="text-xs text-faint">
        Answers come from{" "}
        <Link to="/profile#saved-answers" className="text-fg hover:underline">
          Saved answers
        </Link>{" "}
        on your profile. JobRadar never makes one up.
      </p>

      {form ? (
        <div className="space-y-2 border-t border-border pt-4">
          {r.blockers.map((b) => (
            <p key={b} className="text-warning">
              {b}
            </p>
          ))}
          {blank > 0 && (
            <p className="text-muted">
              {blank} required {blank === 1 ? "question stays" : "questions stay"} blank for you to answer in the form.
            </p>
          )}
          {r.approved && (
            <p className="flex items-center gap-1.5 text-fg">
              <CircleCheck className="size-4 text-success" aria-hidden /> You approved these values.
            </p>
          )}
          <Button variant="primary" icon={<MonitorUp />} disabled={r.blockers.length > 0 || busy} loading={approve.isPending || opening} onClick={() => approve.mutate(r.fingerprint)}>
            Approve and open on my Mac
          </Button>
          <p className="text-xs text-faint">Opens the form in a window and fills in these values. It never presses Submit and stops at any CAPTCHA or sign-in.</p>
        </div>
      ) : (
        r.posting_url && (
          <a href={r.posting_url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1.5 font-medium text-accent hover:underline">
            Open the posting <ExternalLink className="size-3.5" aria-hidden />
          </a>
        )
      )}
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h4 className="mb-1.5 font-medium text-fg">{title}</h4>
      <dl className="divide-y divide-border rounded-md border border-border">{children}</dl>
    </section>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-1 px-3 py-2 sm:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] sm:gap-4">
      <dt className="text-muted">{label}</dt>
      <dd className="min-w-0 break-words text-fg">{children}</dd>
    </div>
  );
}

function Value({ text, source }: { text: string; source: string | null }) {
  return (
    <>
      <span className="whitespace-pre-line">{text}</span>
      {source && <span className="block text-xs text-faint">{source}</span>}
    </>
  );
}

function Question({ item, saving, onSave }: { item: ReviewItem; saving: boolean; onSave: (text: string | null) => void }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(item.value ?? "");
  const label = item.required ? `${item.question} (required)` : item.question;
  if (editing) {
    const field = { "aria-label": item.question, value: text };
    return (
      <Row label={label}>
        <div className="space-y-2">
          {item.options.length > 0 ? (
            <NativeSelect {...field} onChange={(e) => setText(e.target.value)}>
              <option value="">Leave blank</option>
              {item.options.map((o) => (
                <option key={o}>{o}</option>
              ))}
            </NativeSelect>
          ) : item.question.length > 60 || text.length > 60 ? (
            <Textarea {...field} maxLength={5000} onChange={(e) => setText(e.target.value)} />
          ) : (
            <Input {...field} maxLength={5000} onChange={(e) => setText(e.target.value)} />
          )}
          <div className="flex gap-2">
            <Button
              size="sm"
              loading={saving}
              onClick={() => {
                onSave(text.trim() || null);
                setEditing(false);
              }}
            >
              Use for this job
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </div>
        </div>
      </Row>
    );
  }
  return (
    <Row label={label}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">{item.value ? <Value text={item.value} source={item.source} /> : <span className="text-warning">Left for you. {item.note}</span>}</div>
        {item.editable && (
          <Button size="sm" variant="ghost" icon={<Pencil />} aria-label={`Answer: ${item.question}`} onClick={() => setEditing(true)}>
            {item.value ? "Change" : "Answer"}
          </Button>
        )}
      </div>
    </Row>
  );
}
