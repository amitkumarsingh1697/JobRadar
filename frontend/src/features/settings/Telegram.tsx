import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Link2, Send, Unlink, X } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { StatusDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { FieldError, Input, Label } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError, errorMessage } from "@/lib/api";
import { relativeTime, shortDate } from "@/lib/format";
import { keys } from "@/lib/queries";
import { useNow } from "@/lib/useNow";
import type { Tone } from "@/lib/vocab";

interface TelegramStatus {
  status: string;
  bot_id: number | null;
  bot_username: string | null;
  fingerprint: string | null;
  connected_at: string | null;
  heartbeat_at: string | null;
  last_error: string | null;
  linked_user_id: number | null;
  linked_name: string | null;
  linked_at: string | null;
  delivery: string | null;
}
interface Claim {
  id: string;
  user_id: number;
  name: string;
  check_phrase: string;
  claimed_at: string;
}
interface Pairing {
  id: string;
  code: string;
  link: string | null;
  expires_at: string;
}

const STATUS: Record<string, [string, Tone]> = {
  not_configured: ["Not set up", "neutral"],
  connected: ["Connected", "success"],
  invalid_token: ["Token rejected", "danger"],
  network_error: ["Can't reach Telegram", "warning"],
  disconnected: ["Disconnected", "neutral"],
};

function useTelegram(polling: boolean) {
  return useQuery({
    queryKey: keys.telegram,
    queryFn: () => api.get<{ telegram: TelegramStatus; pending_claims: Claim[] }>("/integrations/telegram"),
    refetchInterval: polling ? 2000 : false,
  });
}

function safeTelegramLink(link: string | null): string | null {
  if (!link) return null;
  try {
    const u = new URL(link);
    return u.protocol === "https:" && u.hostname === "t.me" ? u.href : null;
  } catch {
    return null;
  }
}

/** Ask for the web password again before a sensitive Telegram step. */
function PasswordDialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  submitLabel,
  onSubmit,
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  title: string;
  description: string;
  children?: React.ReactNode;
  submitLabel: string;
  onSubmit: (password: string) => Promise<unknown>;
}) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    if (!password) return;
    setBusy(true);
    setError(null);
    try {
      await onSubmit(password);
      setPassword("");
      onOpenChange(false);
    } catch (e) {
      setError(e instanceof ApiError && e.code === "password_incorrect" ? "That password isn't right." : errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={open} onOpenChange={(v) => (onOpenChange(v), setError(null))}>
      <DialogContent
        title={title}
        description={description}
        footer={
          <>
            <Button variant="ghost" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button variant="primary" loading={busy} disabled={!password} onClick={() => void submit()}>
              {submitLabel}
            </Button>
          </>
        }
      >
        <form className="space-y-3" onSubmit={(e) => (e.preventDefault(), void submit())}>
          {children}
          <div>
            <Label htmlFor="tg-pw">Your JobRadar password</Label>
            <Input id="tg-pw" type="password" autoComplete="current-password" value={password} maxLength={256} onChange={(e) => setPassword(e.target.value)} autoFocus={!children} />
          </div>
          <FieldError>{error}</FieldError>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function TelegramPanel() {
  const qc = useQueryClient();
  const [pairing, setPairing] = useState<Pairing | null>(null);
  const [dialog, setDialog] = useState<"token" | "pair" | null>(null);
  const [token, setToken] = useState("");
  const tg = useTelegram(pairing !== null);
  const now = useNow();
  const refresh = () => qc.invalidateQueries({ queryKey: keys.telegram });

  const act = useMutation({
    mutationFn: ({ path, method }: { path: string; method: "post" | "del"; done: string }) =>
      method === "post" ? api.post(path) : api.del(path),
    onSuccess: (_r, v) => {
      toast.success(v.done);
      void refresh();
    },
    onError: (e) => toast.error("Telegram", { description: errorMessage(e) }),
  });

  if (tg.isPending) return <Skeleton className="h-40" />;
  if (tg.isError) return <Panel title="Telegram"><p className="p-4 text-sm text-danger">{errorMessage(tg.error)}</p></Panel>;

  const s = tg.data.telegram;
  const claims = tg.data.pending_claims;
  const [label, tone] = STATUS[s.status] ?? [s.status.replace(/_/g, " "), "neutral" as Tone];
  const hasToken = s.fingerprint !== null;
  const linked = s.linked_user_id !== null;
  const expired = pairing !== null && Date.parse(pairing.expires_at) < now;
  const link = safeTelegramLink(pairing?.link ?? null);

  return (
    <Panel
      title="Telegram"
      action={
        <span className="inline-flex items-center gap-1.5 text-xs text-muted">
          <StatusDot tone={tone} />
          {label}
        </span>
      }
    >
      <div className="space-y-4 p-4 text-sm">
        <p className="text-muted">
          Alerts and the full JobRadar bot on your phone. Your bot is private: only the Telegram account you link can use it.
        </p>

        {hasToken && (
          <dl className="grid grid-cols-[120px_1fr] gap-y-1.5 text-sm">
            <dt className="text-faint">Bot</dt>
            <dd className="text-fg">{s.bot_username ? `@${s.bot_username}` : "—"}</dd>
            <dt className="text-faint">Bot process</dt>
            <dd className="text-fg">{s.heartbeat_at ? `active ${relativeTime(s.heartbeat_at)}` : "hasn't started yet"}</dd>
            <dt className="text-faint">Linked account</dt>
            <dd className="text-fg">{linked ? `${s.linked_name ?? "Telegram user"} · since ${shortDate(s.linked_at)}` : "None yet"}</dd>
          </dl>
        )}
        {s.last_error && <p className="rounded-sm bg-danger/10 px-3 py-2 text-xs text-danger">{s.last_error}</p>}

        {pairing && !linked && (
          <div className="rounded-md border border-border bg-surface-2 p-3">
            {claims.length > 0 ? (
              claims.map((c) => (
                <div key={c.id} className="space-y-2">
                  <p className="text-fg">Is this you?</p>
                  <p className="text-muted">
                    {c.name || "Telegram user"} · id {c.user_id} · check phrase <span className="font-mono text-fg">{c.check_phrase}</span>
                  </p>
                  <p className="text-xs text-faint">The bot sent the same check phrase to that account. Link only if they match.</p>
                  <div className="flex gap-2">
                    <Button
                      variant="primary"
                      size="sm"
                      icon={<Check />}
                      loading={act.isPending}
                      onClick={() => act.mutate({ path: `/integrations/telegram/pairing/${c.id}/confirm`, method: "post", done: "Telegram linked" }, { onSuccess: () => setPairing(null) })}
                    >
                      Yes, link it
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      icon={<X />}
                      onClick={() => act.mutate({ path: `/integrations/telegram/pairing/${c.id}/reject`, method: "post", done: "Rejected. Nothing was linked." }, { onSuccess: () => setPairing(null) })}
                    >
                      Not me
                    </Button>
                  </div>
                </div>
              ))
            ) : expired ? (
              <p className="text-muted">The code expired. Start linking again.</p>
            ) : (
              <div className="space-y-1.5">
                <p className="text-fg">Open the bot on your phone and tap Start.</p>
                {link && (
                  <a href={link} target="_blank" rel="noopener noreferrer" className="block truncate text-accent hover:underline">
                    {link}
                  </a>
                )}
                <p className="text-muted">
                  Or send the bot <span className="font-mono text-fg">/start {pairing.code}</span>
                </p>
                <p className="text-xs text-faint">Waiting… The code works once and expires {relativeTime(pairing.expires_at)}.</p>
              </div>
            )}
          </div>
        )}

        <div className="flex flex-wrap gap-2">
          {!hasToken || s.status === "invalid_token" ? (
            <Button variant="primary" onClick={() => setDialog("token")}>
              {hasToken ? "Replace bot token" : "Set up the bot"}
            </Button>
          ) : !linked ? (
            <Button variant="primary" icon={<Link2 />} onClick={() => setDialog("pair")} disabled={pairing !== null && !expired}>
              Link your Telegram
            </Button>
          ) : (
            <>
              <Button icon={<Send />} loading={act.isPending} onClick={() => act.mutate({ path: "/integrations/telegram/test", method: "post", done: "Test message queued" })}>
                Send a test message
              </Button>
              <Button variant="ghost" icon={<Unlink />} onClick={() => act.mutate({ path: "/integrations/telegram/unlink", method: "post", done: "Telegram account unlinked" })}>
                Unlink account
              </Button>
            </>
          )}
          {hasToken && (
            <Button variant="danger-ghost" onClick={() => act.mutate({ path: "/integrations/telegram", method: "del", done: "Bot disconnected" })}>
              Disconnect bot
            </Button>
          )}
        </div>
      </div>

      <PasswordDialog
        open={dialog === "token"}
        onOpenChange={(v) => setDialog(v ? "token" : null)}
        title={hasToken ? "Replace the bot token" : "Set up your Telegram bot"}
        description="In Telegram, message @BotFather, send /newbot and paste the token it gives you. The token is stored encrypted."
        submitLabel="Save token"
        onSubmit={async (password) => {
          await api.post("/integrations/telegram/token", { token: token.trim(), password, rotate: hasToken });
          setToken("");
          toast.success("Bot token saved", { description: "Next, link your Telegram account." });
          await refresh();
        }}
      >
        <div>
          <Label htmlFor="tg-token">Bot token</Label>
          <Input id="tg-token" value={token} maxLength={100} autoComplete="off" spellCheck={false} placeholder="123456789:AA…" onChange={(e) => setToken(e.target.value)} autoFocus />
        </div>
      </PasswordDialog>
      <PasswordDialog
        open={dialog === "pair"}
        onOpenChange={(v) => setDialog(v ? "pair" : null)}
        title="Link your Telegram"
        description="You'll get a one-time code to send to your bot."
        submitLabel="Get code"
        onSubmit={async (password) => {
          const r = await api.post<{ pairing: Pairing }>("/integrations/telegram/pairing", { password });
          setPairing(r.pairing);
        }}
      />
    </Panel>
  );
}
