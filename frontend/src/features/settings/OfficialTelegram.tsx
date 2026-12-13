import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Send, Unlink } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { StatusDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage, v2 } from "@/lib/api";
import { shortDate } from "@/lib/format";

export interface Connection {
  bot_username: string;
  available: boolean;
  connected: boolean;
  name: string | null;
  linked_at: string | null;
  delivery: string | null;
}
interface LinkToken {
  token_id: string;
  deep_link: string;
  expires_at: string;
}

const KEY = ["me", "telegram"] as const;

/** Why messages might not arrive, in words; null when delivery is fine. */
export function deliveryProblem(delivery: string | null): string | null {
  if (!delivery || delivery === "ok") return null;
  if (delivery === "blocked") return "Telegram says you blocked the bot. Unblock it in Telegram to get alerts again.";
  if (delivery === "chat_not_found") return "Telegram can't find this chat any more. Connect again.";
  return "Messages to this chat are failing. Connect again if it continues.";
}

/** "Works for 10 more minutes" style countdown for a link; "expired" when past. */
export function linkLife(expiresAt: string, now = Date.now()): string {
  const minutes = Math.ceil((Date.parse(expiresAt) - now) / 60_000);
  if (minutes <= 0) return "This link expired. Create a new one.";
  return `Works once, for ${minutes} more minute${minutes === 1 ? "" : "s"}.`;
}

/** Settings → Integrations (SaaS): connect a Telegram chat through the official bot (DEC-05.3). */
export function OfficialTelegramPanel() {
  const qc = useQueryClient();
  const [link, setLink] = useState<LinkToken | null>(null);
  const status = useQuery({
    queryKey: KEY,
    queryFn: () => v2.get<{ telegram: Connection }>("/me/telegram").then((r) => r.telegram),
    // While a link is open, watch for the bot's Confirm so the page updates by itself.
    refetchInterval: (q) => (link && !q.state.data?.connected ? 3000 : false),
  });
  const create = useMutation({
    mutationFn: () => v2.post<{ link: LinkToken }>("/me/telegram/link-token").then((r) => r.link),
    onSuccess: (l) => setLink(l),
    onError: (err) => toast.error(errorMessage(err)),
  });
  const disconnect = useMutation({
    mutationFn: () => v2.del<{ telegram: Connection }>("/me/telegram").then((r) => r.telegram),
    onSuccess: (t) => {
      qc.setQueryData(KEY, t);
      setLink(null);
      toast.success("Telegram disconnected");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  if (status.isPending) return <Skeleton className="h-32" />;
  if (!status.data) return <p className="text-sm text-danger">Couldn't load your Telegram connection.</p>;
  const t = status.data;
  const problem = deliveryProblem(t.delivery);

  return (
    <Panel title="Telegram" bodyClassName="space-y-3 p-4 text-sm">
      {!t.available ? (
        <p className="text-muted">Telegram isn't switched on for this server yet. Alerts still reach your inbox here.</p>
      ) : t.connected ? (
        <>
          <p className="flex items-center gap-2 text-fg">
            <StatusDot tone={problem ? "warning" : "success"} />
            Connected{t.name ? ` as ${t.name}` : ""}
            {t.linked_at && <span className="text-faint">· since {shortDate(t.linked_at)}</span>}
          </p>
          {problem && <p className="text-warning">{problem}</p>}
          <p className="text-muted">
            Alerts go to <span className="text-fg">@{t.bot_username}</span> as set in Settings → Notifications.
          </p>
          <Button variant="danger-ghost" icon={<Unlink className="size-4" />} loading={disconnect.isPending} onClick={() => disconnect.mutate()}>
            Disconnect
          </Button>
        </>
      ) : (
        <>
          <p className="text-muted">
            Get alerts and use {`@${t.bot_username}`} from your phone. Press Connect, open the link in Telegram and press Confirm there.
          </p>
          {link ? (
            <div className="space-y-2 rounded-md border border-border bg-surface-2 p-3">
              <a href={link.deep_link} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1.5 font-medium text-accent hover:underline">
                <ExternalLink className="size-4" aria-hidden /> Open @{t.bot_username} in Telegram
              </a>
              <p className="text-xs text-faint">{linkLife(link.expires_at)} Waiting for you to press Confirm in Telegram…</p>
            </div>
          ) : null}
          <Button variant={link ? "secondary" : "primary"} icon={<Send className="size-4" />} loading={create.isPending} onClick={() => create.mutate()}>
            {link ? "New link" : "Connect"}
          </Button>
        </>
      )}
    </Panel>
  );
}
