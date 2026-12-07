import { useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { api, errorMessage } from "@/lib/api";
import { keys, useBrand, usePublicAuth, useSession } from "@/lib/queries";
import { AuthFrame, FormError } from "./AuthFrame";

export function LoginPage() {
  const session = useSession();
  const brand = useBrand();
  const auth = usePublicAuth();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (session.isSuccess) return <Navigate to="/" replace />;

  const saas = auth.data?.mode === "saas";
  const from = (location.state as { from?: string } | null)?.from ?? "/";
  const notice = (location.state as { notice?: string } | null)?.notice;

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const name = String(form.get("name") ?? "").trim();
    const password = String(form.get("password") ?? "");
    if (!name || !password) {
      setError(saas ? "Enter your email and password." : "Enter your username and password.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await auth.refetch();
      await api.post("/auth/session", saas ? { email: name, password } : { username: name, password });
      await qc.invalidateQueries({ queryKey: keys.session });
      navigate(from.startsWith("/login") ? "/" : from, { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthFrame
      title="Sign in"
      subtitle={saas ? `Welcome back to ${brand.name}.` : "Private to the owner of this machine."}
      footer={
        saas ? (
          <>
            <p>
              New here? <Link to="/signup" className="text-accent hover:underline">Create an account</Link>
            </p>
            <p>
              <Link to="/forgot-password" className="text-accent hover:underline">Forgot your password?</Link>
            </p>
          </>
        ) : (
          <p className="text-xs text-faint">{brand.name} never applies for you. Every status change is yours.</p>
        )
      }
    >
      {notice && <div className="mb-5 rounded-md border border-border bg-surface-2 p-3 text-sm text-fg" role="status">{notice}</div>}
      {auth.data && !saas && auth.data.owner_configured === false && (
        <div className="mb-5 rounded-md border border-warning/40 bg-warning/10 p-3 text-sm text-fg">
          No password is set yet. On this Mac, run
          <code className="mt-1.5 block rounded-sm bg-surface-2 px-2 py-1 font-mono text-xs">uv run jobradar auth set-password</code>
        </div>
      )}
      <form onSubmit={submit} noValidate className="space-y-4">
        <div>
          <Label htmlFor="name">{saas ? "Email" : "Username"}</Label>
          <Input
            id="name"
            name="name"
            type={saas ? "email" : "text"}
            autoComplete={saas ? "email" : "username"}
            maxLength={saas ? 254 : 64}
            autoFocus
            required
          />
        </div>
        <div>
          <Label htmlFor="password">Password</Label>
          <Input id="password" name="password" type="password" autoComplete="current-password" maxLength={256} required />
        </div>
        <FormError>{error}</FormError>
        <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy}>
          Sign in
        </Button>
      </form>
    </AuthFrame>
  );
}
