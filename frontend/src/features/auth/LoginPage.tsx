import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";
import { BrandMark } from "@/components/shell/Sidebar";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { api, errorMessage } from "@/lib/api";
import { keys, useBrand, useSession } from "@/lib/queries";

export function LoginPage() {
  const session = useSession();
  const brand = useBrand();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const csrf = useQuery({
    queryKey: ["csrf"],
    queryFn: () => api.get<{ csrf_token: string; owner_configured: boolean }>("/auth/csrf"),
    staleTime: Infinity,
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (session.isSuccess) return <Navigate to="/" replace />;

  const from = (location.state as { from?: string } | null)?.from ?? "/";

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const username = String(form.get("username") ?? "").trim();
    const password = String(form.get("password") ?? "");
    if (!username || !password) {
      setError("Enter your username and password.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await csrf.refetch();
      await api.post("/auth/session", { username, password });
      await qc.invalidateQueries({ queryKey: keys.session });
      navigate(from.startsWith("/login") ? "/" : from, { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid min-h-full place-items-center px-4 py-12">
      <div className="w-full max-w-[360px]">
        <div className="mb-8 flex items-center gap-2.5">
          <BrandMark className="size-7" />
          <span className="text-lg font-semibold tracking-tight">{brand.name}</span>
        </div>
        <h1 className="text-xl font-semibold">Sign in</h1>
        <p className="mt-1 text-sm text-muted">Private to the owner of this machine.</p>

        {csrf.data && !csrf.data.owner_configured && (
          <div className="mt-5 rounded-md border border-warning/40 bg-warning/10 p-3 text-sm text-fg">
            No password is set yet. On this Mac, run
            <code className="mt-1.5 block rounded-sm bg-surface-2 px-2 py-1 font-mono text-xs">uv run jobradar auth set-password</code>
          </div>
        )}

        <form onSubmit={submit} noValidate className="mt-6 space-y-4">
          <div>
            <Label htmlFor="username">Username</Label>
            <Input id="username" name="username" autoComplete="username" maxLength={64} autoFocus required />
          </div>
          <div>
            <Label htmlFor="password">Password</Label>
            <Input id="password" name="password" type="password" autoComplete="current-password" maxLength={256} required />
          </div>
          {error && (
            <p className="text-sm text-danger" role="alert">
              {error}
            </p>
          )}
          <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy}>
            Sign in
          </Button>
        </form>
        <p className="mt-8 text-xs text-faint">{brand.name} never applies for you. Every status change is yours.</p>
      </div>
    </div>
  );
}
