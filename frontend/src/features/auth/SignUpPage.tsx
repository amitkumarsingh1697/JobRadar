import { useState, type FormEvent } from "react";
import { Link, Navigate } from "react-router";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input, Label } from "@/components/ui/input";
import { api, errorMessage } from "@/lib/api";
import { useBrand, usePublicAuth, useSession } from "@/lib/queries";
import { AuthFrame, FormError, Notice, PASSWORD_HINT, passwordProblem } from "./AuthFrame";

function browserTimezone(): string | undefined {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || undefined;
  } catch {
    return undefined;
  }
}

export function SignUpPage() {
  const session = useSession();
  const auth = usePublicAuth();
  const brand = useBrand();
  const [accepted, setAccepted] = useState(false);
  const [aiConsent, setAiConsent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<string | null>(null);

  if (session.isSuccess) return <Navigate to="/" replace />;
  if (auth.data && auth.data.mode !== "saas") return <Navigate to="/login" replace />;

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const email = String(form.get("email") ?? "").trim();
    const password = String(form.get("password") ?? "");
    const displayName = String(form.get("display_name") ?? "").trim();
    if (!email.includes("@")) return setError("Enter a valid email address.");
    const problem = passwordProblem(password, email);
    if (problem) return setError(problem);
    if (!accepted) return setError("Accept the Terms and Privacy notice to continue.");
    if (!auth.data?.terms_version || !auth.data.privacy_version) return setError("Still loading. Try again in a moment.");
    setBusy(true);
    setError(null);
    try {
      await auth.refetch();
      const r = await api.post<{ message: string }>("/auth/register", {
        email,
        password,
        display_name: displayName || undefined,
        timezone: browserTimezone(),
        consents: { terms: auth.data.terms_version, privacy: auth.data.privacy_version, ai_processing: aiConsent, marketing: false },
      });
      setSent(r.message);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  if (sent) {
    return (
      <AuthFrame title="Check your email" footer={<Link to="/login" className="text-accent hover:underline">Back to sign in</Link>}>
        <Notice>{sent} The link works once, for 24 hours.</Notice>
      </AuthFrame>
    );
  }

  return (
    <AuthFrame
      title="Create your account"
      subtitle={`${brand.name} finds jobs that match you and explains why.`}
      footer={
        <p>
          Already have an account? <Link to="/login" className="text-accent hover:underline">Sign in</Link>
        </p>
      }
    >
      <form onSubmit={submit} noValidate className="space-y-4">
        <div>
          <Label htmlFor="email">Email</Label>
          <Input id="email" name="email" type="email" autoComplete="email" maxLength={254} autoFocus required />
        </div>
        <div>
          <Label htmlFor="password" hint={PASSWORD_HINT}>Password</Label>
          <Input id="password" name="password" type="password" autoComplete="new-password" minLength={12} maxLength={128} required />
        </div>
        <div>
          <Label htmlFor="display_name" hint="Optional">Name</Label>
          <Input id="display_name" name="display_name" autoComplete="name" maxLength={120} />
        </div>
        <label htmlFor="accept" className="flex items-start gap-2.5 text-sm text-fg">
          <Checkbox id="accept" checked={accepted} onCheckedChange={setAccepted} className="mt-0.5" />
          <span>
            I accept the Terms and the Privacy notice <span className="text-faint">(version {auth.data?.terms_version ?? "…"})</span>.
          </span>
        </label>
        <label htmlFor="ai" className="flex items-start gap-2.5 text-sm text-fg">
          <Checkbox id="ai" checked={aiConsent} onCheckedChange={setAiConsent} className="mt-0.5" />
          <span>
            Allow AI processing of my profile to improve matches. <span className="text-faint">Optional; you can change it later.</span>
          </span>
        </label>
        <FormError>{error}</FormError>
        <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy}>
          Create account
        </Button>
      </form>
    </AuthFrame>
  );
}
