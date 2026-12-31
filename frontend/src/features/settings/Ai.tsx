import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { StatusDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { FieldError, Input, Label, NativeSelect } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage, v2 } from "@/lib/api";
import { relativeTime } from "@/lib/format";
import { keys, useAi, useAiModels } from "@/lib/queries";
import type { AiChoice, AiProvider } from "@/lib/types";
import type { Tone } from "@/lib/vocab";
import { parseLimit, step, STEP_LABEL, usage } from "./aiProviders";

const TONE: Record<ReturnType<typeof step>, Tone> = { setup: "neutral", test: "warning", ready: "neutral", on: "success" };

/** Which AI words tailored resumes: the model on this computer, or one with your own key. */
export function AiSettings() {
  const ai = useAi();
  if (ai.isPending) return <Skeleton className="h-60" />;
  if (ai.isError) return <p className="text-sm text-danger">Couldn't load your AI settings.</p>;
  return <AiPanels ai={ai.data} />;
}

function AiPanels({ ai }: { ai: AiChoice }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const backToLocal = async () => {
    setBusy(true);
    try {
      const r = await v2.post<{ ai: AiChoice }>("/ai/active", { provider: "local" });
      qc.setQueryData(keys.ai, r.ai);
      void qc.invalidateQueries({ queryKey: keys.consents });
      toast.success(`In use: ${r.ai.label}`);
    } catch (e) {
      toast.error("Could not switch", { description: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-5">
      <Panel title="In use" bodyClassName="space-y-3 p-4 text-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="min-w-0 font-medium break-words text-fg">{ai.label}</p>
          {ai.active !== "local" && ai.active !== null && (
            <Button size="sm" loading={busy} onClick={() => void backToLocal()}>
              {ai.local_model ? "Back to the local model" : "Turn this AI off"}
            </Button>
          )}
        </div>
        <p className="text-muted">
          The AI only rewords lines of your approved profile to fit a job. Every sentence is checked against your profile before it is used. If the AI fails or reaches its limit,
          your approved wording is used, and JobRadar never moves to another provider by itself.
        </p>
      </Panel>
      <Panel title="Use your own key">
        <p className="p-4 text-sm text-muted">
          Optional. The provider bills your account for what is used. Your key is stored encrypted on this computer and is never shown again.
        </p>
        {ai.providers.map((p) => (
          <ProviderRow key={p.provider} p={p} sent={ai.sent} notSent={ai.not_sent} />
        ))}
      </Panel>
    </div>
  );
}

function ProviderRow({ p, sent, notSent }: { p: AiProvider; sent: string; notSent: string }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [dialog, setDialog] = useState<"use" | "remove" | null>(null);
  const [busy, setBusy] = useState<"test" | "use" | "remove" | null>(null);
  const now = step(p);
  const known = p.has_key || p.model !== null || p.base_url !== null;
  const editable = p.has_key || p.model !== null;

  const run = async (what: "test" | "use" | "remove", work: () => Promise<void>) => {
    setBusy(what);
    try {
      await work();
      setDialog(null);
    } catch (e) {
      toast.error("That didn't work", { description: errorMessage(e) });
    } finally {
      setBusy(null);
      void qc.invalidateQueries({ queryKey: keys.ai });
      void qc.invalidateQueries({ queryKey: keys.consents });
    }
  };
  const test = () =>
    run("test", async () => {
      const { result } = await v2.post<{ result: { ok: boolean; message: string } }>(`/ai/providers/${p.provider}/test`);
      if (result.ok) toast.success(`${p.name} works`, { description: result.message });
      else toast.error(`${p.name} didn't pass the test`, { description: result.message });
    });
  const use = () =>
    run("use", async () => {
      await v2.post("/ai/active", { provider: p.provider, agreed: true });
      toast.success(`${p.name} is in use`);
    });
  const remove = () =>
    run("remove", async () => {
      await v2.del(`/ai/providers/${p.provider}`);
      qc.removeQueries({ queryKey: keys.aiModels(p.provider) });
      setOpen(false);
      toast.success(`${p.name} removed`, { description: "Its key is deleted from this computer." });
    });

  return (
    <section aria-label={p.name} className="border-t border-border p-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <h4 className="font-medium text-fg">{p.name}</h4>
          <p className="text-xs break-words text-faint">{p.model ? `${p.model} · ${usage(p)}` : p.provider === "custom" ? "OpenAI-style address" : p.company}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="mr-1 inline-flex items-center gap-1.5 text-xs text-muted">
            <StatusDot tone={TONE[now]} />
            {STEP_LABEL[now]}
          </span>
          {(now === "test" || now === "ready" || now === "on") && (
            <Button size="sm" variant={now === "test" ? "primary" : "ghost"} loading={busy === "test"} onClick={() => void test()}>
              Test
            </Button>
          )}
          {now === "ready" && (
            <Button size="sm" onClick={() => setDialog("use")}>
              Use {p.name}
            </Button>
          )}
          <Button size="sm" variant="secondary" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? "Close" : editable ? "Edit" : "Set up"}
          </Button>
        </div>
      </div>
      {p.last_error && <p className="mt-3 rounded-sm bg-danger/10 px-3 py-2 text-xs break-words text-danger">{p.last_error}</p>}
      {open && (
        <div className="mt-4 space-y-3">
          {p.caution && <p className="rounded-sm bg-warning/10 px-3 py-2 text-xs text-fg">{p.caution}</p>}
          <SetupForm key={`${p.base_url}|${p.has_key}|${p.model}|${p.monthly_token_limit}`} p={p} />
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3 text-xs text-faint">
            <span>{p.tested_at ? `Last test passed ${relativeTime(p.tested_at)}. A test sends one fixed sentence.` : "A test sends one fixed sentence and nothing about you."}</span>
            {known && editable && (
              <Button size="sm" variant="danger-ghost" onClick={() => setDialog("remove")}>
                Remove {p.name}
              </Button>
            )}
          </div>
        </div>
      )}
      <Dialog open={dialog === "use"} onOpenChange={(v) => setDialog(v ? "use" : null)}>
        <DialogContent
          title={`Send this to ${p.company}?`}
          description={sent}
          footer={
            <>
              <Button variant="ghost" onClick={() => setDialog(null)}>
                Not now
              </Button>
              <Button variant="primary" loading={busy === "use"} onClick={() => void use()}>
                Agree and use {p.name}
              </Button>
            </>
          }
        >
          <div className="space-y-2 text-sm text-muted">
            <p>{notSent}</p>
            {p.caution && <p className="text-fg">{p.caution}</p>}
            <p>You can switch back or remove the key here at any time. What was already sent stays under {p.provider === "custom" ? "that service's" : `${p.company}'s`} own terms.</p>
          </div>
        </DialogContent>
      </Dialog>
      <Dialog open={dialog === "remove"} onOpenChange={(v) => setDialog(v ? "remove" : null)}>
        <DialogContent
          title={`Remove ${p.name}?`}
          description="Its key, model and your agreement are deleted from this computer. The key itself stays valid at the provider until you revoke it there."
          footer={
            <>
              <Button variant="ghost" onClick={() => setDialog(null)}>
                Cancel
              </Button>
              <Button variant="danger" loading={busy === "remove"} onClick={() => void remove()}>
                Remove
              </Button>
            </>
          }
        />
      </Dialog>
    </section>
  );
}

function SetupForm({ p }: { p: AiProvider }) {
  const qc = useQueryClient();
  const custom = p.provider === "custom";
  const [address, setAddress] = useState(p.base_url ?? "");
  const [key, setKey] = useState("");
  const [model, setModel] = useState(p.model ?? "");
  const [limit, setLimit] = useState(p.monthly_token_limit.toLocaleString("en-IN"));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const connected = custom ? p.base_url !== null : p.has_key;
  const models = useAiModels(p.provider, connected);
  const tokens = parseLimit(limit);
  const id = (name: string) => `ai-${p.provider}-${name}`;

  const save = async () => {
    if (tokens === null) return setError("The monthly limit is a whole number from 1,000 to 10,00,00,000.");
    if (custom && !address.trim()) return setError("Enter the service's address.");
    if (!custom && !p.has_key && !key.trim()) return setError("Paste a key first.");
    setBusy(true);
    setError(null);
    try {
      await v2.put(`/ai/providers/${p.provider}`, {
        ...(custom ? { base_url: address.trim() } : {}),
        ...(key.trim() ? { api_key: key.trim() } : {}),
        ...(model.trim() ? { model: model.trim() } : {}),
        monthly_token_limit: tokens,
      });
      if (key.trim() || (custom && address.trim() !== p.base_url)) await qc.invalidateQueries({ queryKey: keys.aiModels(p.provider) });
      setKey("");
      toast.success(model.trim() ? "Saved" : "Saved. Now choose a model");
      await qc.invalidateQueries({ queryKey: keys.ai });
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="space-y-3" onSubmit={(e) => (e.preventDefault(), void save())}>
      {custom && (
        <div>
          <Label htmlFor={id("address")} hint="Changing it deletes the saved key.">
            Address
          </Label>
          <Input id={id("address")} value={address} maxLength={300} inputMode="url" placeholder="https://api.example.com/v1" onChange={(e) => setAddress(e.target.value)} />
        </div>
      )}
      <div>
        <Label htmlFor={id("key")} hint={p.has_key ? "A key is saved. Paste a new one to replace it." : custom ? "Leave empty for a server on this computer without one." : undefined}>
          API key
        </Label>
        <Input id={id("key")} type="password" autoComplete="off" spellCheck={false} value={key} maxLength={500} placeholder={p.has_key ? "••••••••••••" : ""} onChange={(e) => setKey(e.target.value)} />
        {p.keys_url && (
          <a href={p.keys_url} target="_blank" rel="noreferrer noopener" className="mt-1 inline-block text-xs text-accent hover:underline">
            Create a key at {p.company}
          </a>
        )}
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <Label htmlFor={id("model")}>Model</Label>
          {!connected ? (
            <p className="flex h-8 items-center text-xs text-faint">Save the {custom ? "address" : "key"} first, then choose from its list.</p>
          ) : models.isPending ? (
            <Skeleton className="h-8" />
          ) : models.data?.length ? (
            <NativeSelect id={id("model")} value={model} onChange={(e) => setModel(e.target.value)}>
              <option value="">Choose a model</option>
              {model && !models.data.includes(model) && <option value={model}>{model}</option>}
              {models.data.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </NativeSelect>
          ) : (
            <Input id={id("model")} value={model} maxLength={100} placeholder="Model name" onChange={(e) => setModel(e.target.value)} />
          )}
          <FieldError>{connected && models.isError ? `Couldn't load its models: ${errorMessage(models.error)}` : null}</FieldError>
        </div>
        <div>
          <Label htmlFor={id("limit")} hint="A resume usually takes a few thousand.">
            Most tokens a month
          </Label>
          <Input id={id("limit")} value={limit} inputMode="numeric" aria-invalid={tokens === null} onChange={(e) => setLimit(e.target.value)} />
        </div>
      </div>
      <FieldError>{error}</FieldError>
      <div className="flex justify-end">
        <Button type="submit" variant="primary" loading={busy}>
          Save
        </Button>
      </div>
    </form>
  );
}
