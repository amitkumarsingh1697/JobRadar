import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate } from "react-router";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { api, errorMessage } from "@/lib/api";
import { usePublicAuth } from "@/lib/queries";
import { AuthFrame, FormError, Notice, PASSWORD_HINT, passwordProblem, takeHashToken } from "./AuthFrame";

export function ForgotPasswordPage() {
  const auth = usePublicAuth();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<string | null>(null);
  if (auth.data && auth.data.mode !== "saas") return <Navigate to="/login" replace />;

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const email = String(new FormData(e.currentTarget).get("email") ?? "").trim();
    if (!email.includes("@")) return setError("Enter a valid email address.");
    setBusy(true);
    setError(null);
    try {
      await auth.refetch();
      const r = await api.post<{ message: string }>("/auth/password/forgot", { email });
      setSent(r.message);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthFrame
      title="Reset your password"
      subtitle={sent ? undefined : "We'll email you a link to set a new one."}
      footer={<Link to="/login" className="text-accent hover:underline">Back to sign in</Link>}
    >
      {sent ? (
        <Notice>{sent} The link works once, for one hour.</Notice>
      ) : (
        <form onSubmit={submit} noValidate className="space-y-4">
          <div>
            <Label htmlFor="email">Email</Label>
            <Input id="email" name="email" type="email" autoComplete="email" maxLength={254} autoFocus required />
          </div>
          <FormError>{error}</FormError>
          <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy}>
            Send reset link
          </Button>
        </form>
      )}
    </AuthFrame>
  );
}

export function ResetPasswordPage() {
  const auth = usePublicAuth();
  const navigate = useNavigate();
  const [token] = useState(takeHashToken);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (auth.data && auth.data.mode !== "saas") return <Navigate to="/login" replace />;

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const password = String(form.get("password") ?? "");
    if (password !== String(form.get("confirm") ?? "")) return setError("The two passwords differ.");
    const problem = passwordProblem(password);
    if (problem) return setError(problem);
    setBusy(true);
    setError(null);
    try {
      await auth.refetch();
      await api.post("/auth/password/reset", { token, password });
      navigate("/login", { replace: true, state: { notice: "Your password was changed. Sign in with the new one." } });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  if (!token) {
    return (
      <AuthFrame title="Link not valid" footer={<Link to="/forgot-password" className="text-accent hover:underline">Ask for a new link</Link>}>
        <Notice>This link is incomplete or was already opened. Ask for a new one.</Notice>
      </AuthFrame>
    );
  }

  return (
    <AuthFrame title="Choose a new password" subtitle="Every device signed in to your account will be signed out.">
      <form onSubmit={submit} noValidate className="space-y-4">
        <div>
          <Label htmlFor="password" hint={PASSWORD_HINT}>New password</Label>
          <Input id="password" name="password" type="password" autoComplete="new-password" minLength={12} maxLength={128} autoFocus required />
        </div>
        <div>
          <Label htmlFor="confirm">Repeat it</Label>
          <Input id="confirm" name="confirm" type="password" autoComplete="new-password" maxLength={128} required />
        </div>
        <FormError>{error}</FormError>
        <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy}>
          Set new password
        </Button>
      </form>
    </AuthFrame>
  );
}
