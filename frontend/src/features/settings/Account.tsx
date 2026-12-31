import { useQueryClient } from "@tanstack/react-query";
import { Download, LogOut } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CommandLine } from "@/components/ui/command-line";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Input, Label } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { PASSWORD_HINT, passwordProblem } from "@/features/auth/AuthFrame";
import { api, errorMessage, exportDownloadUrl } from "@/lib/api";
import { dateTime, relativeTime } from "@/lib/format";
import { Switch } from "@/components/ui/switch";
import { keys, useAccount, useCapabilities, useConsents, useDeviceSessions, useExports, useSession } from "@/lib/queries";
import type { Account as AccountT, DataExport, DeviceSession } from "@/lib/types";

/** A readable device name from a user agent, without fingerprinting detail. */
export function deviceName(ua: string | null): string {
  if (!ua) return "Unknown device";
  const browser = /Edg\//.test(ua) ? "Edge" : /Firefox\//.test(ua) ? "Firefox" : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : null;
  const os = /iPhone|iPad/.test(ua) ? "iOS" : /Android/.test(ua) ? "Android" : /Mac OS X/.test(ua) ? "macOS" : /Windows/.test(ua) ? "Windows" : /Linux/.test(ua) ? "Linux" : null;
  if (browser && os) return `${browser} on ${os}`;
  return browser ?? os ?? "Other client";
}

function Rows({ children }: { children: React.ReactNode }) {
  return <dl className="grid grid-cols-[140px_1fr] gap-y-1.5 text-sm">{children}</dl>;
}

function Identity({ account, saas }: { account: AccountT; saas: boolean }) {
  const [busy, setBusy] = useState(false);
  const resend = async () => {
    setBusy(true);
    try {
      await api.post("/auth/verify-email/resend");
      toast.success("A new confirmation link is on its way.");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  if (!saas) return null;
  return (
    <Panel title="Email" bodyClassName="space-y-3 p-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-fg">{account.email}</span>
        {account.email_verified ? <Badge tone="success">Confirmed</Badge> : <Badge tone="warning">Not confirmed</Badge>}
      </div>
      {!account.email_verified && (
        <div className="space-y-2 text-sm text-muted">
          <p>Confirm your email to turn on alerts and reports. The link is in your inbox.</p>
          <Button size="sm" loading={busy} onClick={() => void resend()}>
            Send a new link
          </Button>
        </div>
      )}
    </Panel>
  );
}

function ProfileForm({ account }: { account: AccountT }) {
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const text = (k: string) => String(form.get(k) ?? "").trim();
    const country = text("country_code").toUpperCase();
    if (country && !/^[A-Z]{2}$/.test(country)) return setError("Country: use a two-letter code such as IN or DE.");
    setBusy(true);
    setError(null);
    try {
      const r = await api.patch<{ user: AccountT }>("/me", {
        display_name: text("display_name") || undefined,
        timezone: text("timezone") || undefined,
        country_code: country || undefined,
        locale: text("locale") || undefined,
      });
      qc.setQueryData(keys.account, r.user);
      toast.success("Profile saved");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Panel title="Profile" bodyClassName="p-4">
      <form onSubmit={submit} noValidate className="grid gap-4 sm:grid-cols-2">
        <div>
          <Label htmlFor="display_name">Name</Label>
          <Input id="display_name" name="display_name" defaultValue={account.display_name ?? ""} maxLength={120} autoComplete="name" />
        </div>
        <div>
          <Label htmlFor="timezone" hint="Digests and quiet hours use it">Timezone</Label>
          <Input id="timezone" name="timezone" defaultValue={account.timezone} maxLength={64} placeholder="Asia/Kolkata" />
        </div>
        <div>
          <Label htmlFor="country_code" hint="Where you live">Country</Label>
          <Input id="country_code" name="country_code" defaultValue={account.country_code ?? ""} maxLength={2} placeholder="IN" className="uppercase" />
        </div>
        <div>
          <Label htmlFor="locale">Language</Label>
          <Input id="locale" name="locale" defaultValue={account.locale} maxLength={10} placeholder="en or en-IN" />
        </div>
        {error && (
          <p className="text-sm text-danger sm:col-span-2" role="alert">
            {error}
          </p>
        )}
        <div className="sm:col-span-2">
          <Button type="submit" variant="primary" loading={busy}>
            Save profile
          </Button>
        </div>
      </form>
    </Panel>
  );
}

function ChangePassword({ email }: { email: string }) {
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const formEl = e.currentTarget;
    const form = new FormData(formEl);
    const current = String(form.get("current_password") ?? "");
    const next = String(form.get("new_password") ?? "");
    if (!current) return setError("Enter your current password.");
    const problem = passwordProblem(next, email);
    if (problem) return setError(problem);
    setBusy(true);
    setError(null);
    try {
      await api.post("/auth/password/change", { current_password: current, new_password: next });
      formEl.reset();
      void qc.invalidateQueries({ queryKey: keys.deviceSessions });
      toast.success("Password changed. Your other devices were signed out.");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Panel title="Password" bodyClassName="p-4">
      <form onSubmit={submit} noValidate className="grid gap-4 sm:grid-cols-2">
        <input type="email" name="username" autoComplete="username" value={email} readOnly hidden />
        <div>
          <Label htmlFor="current_password">Current password</Label>
          <Input id="current_password" name="current_password" type="password" autoComplete="current-password" maxLength={256} />
        </div>
        <div>
          <Label htmlFor="new_password" hint={PASSWORD_HINT}>New password</Label>
          <Input id="new_password" name="new_password" type="password" autoComplete="new-password" maxLength={128} />
        </div>
        {error && (
          <p className="text-sm text-danger sm:col-span-2" role="alert">
            {error}
          </p>
        )}
        <div className="sm:col-span-2">
          <Button type="submit" loading={busy}>
            Change password
          </Button>
        </div>
      </form>
    </Panel>
  );
}

function Devices() {
  const sessions = useDeviceSessions();
  const qc = useQueryClient();
  const [ending, setEnding] = useState<string | null>(null);
  const end = async (s: DeviceSession) => {
    setEnding(s.id);
    try {
      await api.del(`/me/sessions/${encodeURIComponent(s.id)}`);
      await qc.invalidateQueries({ queryKey: keys.deviceSessions });
      toast.success("Signed out that device");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setEnding(null);
    }
  };
  return (
    <Panel title="Signed-in devices" bodyClassName="p-0">
      {sessions.isPending ? (
        <Skeleton className="m-4 h-16" />
      ) : sessions.isError ? (
        <p className="p-4 text-sm text-danger">Couldn't load your devices.</p>
      ) : (
        <ul className="divide-y divide-border">
          {sessions.data.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm">
              <div>
                <p className="flex items-center gap-2 text-fg">
                  {deviceName(s.user_agent)}
                  {s.current && <Badge tone="accent">This device</Badge>}
                </p>
                <p className="text-xs text-faint">
                  Signed in {relativeTime(s.created_at)} · last active {relativeTime(s.last_seen_at)}
                </p>
              </div>
              {!s.current && (
                <Button size="sm" variant="danger-ghost" loading={ending === s.id} onClick={() => void end(s)}>
                  Sign out
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

/** Optional consents (EB-034). The AI row names the service that would read a resume. */
function Privacy({ saas }: { saas: boolean }) {
  const consents = useConsents();
  const qc = useQueryClient();
  const [busy, setBusy] = useState<string | null>(null);
  const set = async (kind: string, granted: boolean) => {
    setBusy(kind);
    try {
      await api.post("/me/consents", { kind, granted });
      await qc.invalidateQueries({ queryKey: keys.consents });
      toast.success(granted ? "Turned on." : "Turned off.");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };
  if (consents.isPending) return <Skeleton className="h-24" />;
  if (!consents.data) return null;
  const { ai } = consents.data;
  const granted = (kind: string) => consents.data.consents.some((c) => c.kind === kind && c.granted);
  return (
    <Panel title="Privacy" bodyClassName="space-y-4 p-4 text-sm">
      <div className="space-y-2">
        <div className="flex items-start justify-between gap-4">
          <div>
            <p className="text-fg">AI help reading your resume</p>
            <p className="text-xs text-muted">
              {saas
                ? "When on, your resume is sent to the AI service below, with your name, email, phone, address and links removed, to find skills and jobs JobRadar's own reader missed."
                : ai.provider === "outside"
                  ? "Your resume file is read on this Mac and never sent. Tailoring uses the service below, with only the job description and the profile lines that fit it."
                  : "On this Mac, AI help uses your local model. Nothing is sent anywhere."}
            </p>
          </div>
          {saas && (
            <Switch
              checked={granted("ai_processing")}
              disabled={busy === "ai_processing"}
              onCheckedChange={(v) => void set("ai_processing", v)}
              label="AI help reading your resume"
            />
          )}
        </div>
        <Rows>
          <dt className="text-faint">Service</dt>
          <dd className="text-fg">{ai.label}</dd>
          <dt className="text-faint">Where</dt>
          <dd className="text-fg">{ai.where}</dd>
          <dt className="text-faint">Kept</dt>
          <dd className="text-fg">{ai.retention}</dd>
        </Rows>
        {saas && !ai.available && (
          <p className="text-xs text-faint">Your choice is saved. Nothing is sent until an AI service is switched on and named here.</p>
        )}
      </div>
      {saas && (
        <div className="flex items-start justify-between gap-4 border-t border-border pt-4">
          <div>
            <p className="text-fg">Product news by email</p>
            <p className="text-xs text-muted">Occasional updates about JobRadar. Account emails are always sent.</p>
          </div>
          <Switch
            checked={granted("marketing")}
            disabled={busy === "marketing"}
            onCheckedChange={(v) => void set("marketing", v)}
            label="Product news by email"
          />
        </div>
      )}
    </Panel>
  );
}

export function fileSize(bytes: number | null): string {
  if (bytes == null) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

const EXPORT_STATUS: Record<DataExport["status"], string> = {
  ready: "Ready",
  downloaded: "Downloaded",
  expired: "Expired",
  failed: "Failed",
};

/** Download everything you own (API-AUTH-17..19). */
function YourData() {
  const exports = useExports();
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const request = async () => {
    setBusy(true);
    try {
      await api.post("/me/export");
      await qc.invalidateQueries({ queryKey: keys.exports });
      toast.success("Your export is ready to download.");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const downloaded = () => window.setTimeout(() => void qc.invalidateQueries({ queryKey: keys.exports }), 1500);
  return (
    <Panel title="Your data" bodyClassName="space-y-3 p-4 text-sm">
      <p className="text-muted">
        Download a ZIP of everything you've stored: profile, skills, applications, saved searches, preferences, privacy choices and your
        resumes. Passwords, sign-in tokens and encrypted secrets are left out. Each export can be downloaded once, within 7 days.
      </p>
      <Button onClick={() => void request()} loading={busy}>
        Export my data
      </Button>
      {exports.data && exports.data.length > 0 && (
        <ul className="divide-y divide-border rounded-md border border-border">
          {exports.data.map((e) => (
            <li key={e.id} className="flex flex-wrap items-center justify-between gap-3 px-3 py-2">
              <div>
                <p className="text-fg">
                  {dateTime(e.created_at)} · {fileSize(e.size_bytes)}
                </p>
                <p className="text-xs text-faint">
                  {EXPORT_STATUS[e.status]}
                  {e.status === "ready" && ` · until ${dateTime(e.expires_at)}`}
                </p>
              </div>
              {e.status === "ready" && (
                <a
                  href={exportDownloadUrl(e.id)}
                  onClick={downloaded}
                  className="inline-flex items-center gap-1.5 text-sm text-accent hover:underline"
                >
                  <Download className="size-4" aria-hidden />
                  Download
                </a>
              )}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

/** SaaS only: delete the account after a 14-day grace period (API-AUTH-20..21). */
function DeleteAccount({ account }: { account: AccountT }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const pending = account.deletion_requested_at;
  const refresh = () => qc.invalidateQueries({ queryKey: keys.account });
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const password = String(new FormData(e.currentTarget).get("delete_password") ?? "");
    if (!password) return setError("Enter your password to confirm.");
    setBusy(true);
    setError(null);
    try {
      await api.delWith("/me", { password });
      await refresh();
      setOpen(false);
      toast.success("Your account will be deleted in 14 days. Your other devices were signed out.");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const keep = async () => {
    setBusy(true);
    try {
      await api.post("/me/deletion/cancel");
      await refresh();
      toast.success("Your account is kept.");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Panel title="Delete account" bodyClassName="space-y-3 p-4 text-sm">
      {pending ? (
        <>
          <p className="text-warning" role="status">
            Your account and data will be deleted on {dateTime(addDays(pending, 14))}. Until then you can change your mind.
          </p>
          <Button onClick={() => void keep()} loading={busy}>
            Keep my account
          </Button>
        </>
      ) : (
        <>
          <p className="text-muted">
            Deletes your account and everything you stored, 14 days after you ask. You can cancel during those 14 days. Export your data first if you
            want a copy.
          </p>
          <Button variant="danger-ghost" onClick={() => setOpen(true)}>
            Delete my account
          </Button>
        </>
      )}
      <Dialog open={open} onOpenChange={(v) => (setOpen(v), setError(null))}>
        <DialogContent title="Delete your account?" description="Enter your password to confirm. Your other devices will be signed out.">
          <form onSubmit={submit} noValidate className="space-y-3 pb-1">
            <input type="email" name="username" autoComplete="username" value={account.email} readOnly hidden />
            <div>
              <Label htmlFor="delete_password">Password</Label>
              <Input id="delete_password" name="delete_password" type="password" autoComplete="current-password" maxLength={256} />
            </div>
            {error && (
              <p className="text-sm text-danger" role="alert">
                {error}
              </p>
            )}
            <div className="flex justify-end gap-2">
              <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" variant="danger" loading={busy}>
                Delete in 14 days
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </Panel>
  );
}

export function addDays(iso: string, days: number): string {
  return new Date(new Date(iso).getTime() + days * 86_400_000).toISOString();
}

export function AccountSettings({ revision, savedAt }: { revision: number | undefined; savedAt: string | null | undefined }) {
  const session = useSession();
  const caps = useCapabilities();
  const account = useAccount();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const saas = caps.has("accounts");
  const signOut = async () => {
    await api.del("/auth/session").catch(() => undefined);
    qc.clear();
    navigate("/login", { replace: true });
  };
  return (
    <div className="space-y-5">
      {account.isPending ? <Skeleton className="h-24" /> : account.data ? <Identity account={account.data} saas={saas} /> : null}
      <Panel title="Session" bodyClassName="space-y-3 p-4">
        <Rows>
          <dt className="text-faint">Session expires</dt>
          <dd className="text-fg">{session.data?.expires_at ? dateTime(session.data.expires_at) : "—"}</dd>
          <dt className="text-faint">Preferences</dt>
          <dd className="text-fg">{revision ? `revision ${revision}, saved ${relativeTime(savedAt)}` : "—"}</dd>
        </Rows>
        <Button icon={<LogOut />} onClick={() => void signOut()}>
          Sign out
        </Button>
      </Panel>
      {account.data && <ProfileForm account={account.data} />}
      {saas && account.data && <ChangePassword email={account.data.email} />}
      {caps.has("account") && <Privacy saas={saas} />}
      {caps.has("account") && <Devices />}
      {caps.has("account") && <YourData />}
      {saas && account.data && <DeleteAccount account={account.data} />}
      {!saas && (
        <Panel title="From the Mac's terminal" bodyClassName="space-y-3 p-4 text-sm">
          <div>
            <p className="text-fg">Change the web password</p>
            <CommandLine cmd="uv run jobradar auth set-password" />
          </div>
          <div>
            <p className="text-fg">Sign out every browser</p>
            <CommandLine cmd="uv run jobradar auth sign-out-all" />
          </div>
        </Panel>
      )}
    </div>
  );
}
