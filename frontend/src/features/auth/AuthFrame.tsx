import type { ReactNode } from "react";
import { Link } from "react-router";
import { BrandMark } from "@/components/shell/Sidebar";
import { useBrand } from "@/lib/queries";

/** The frame shared by every page before sign-in: brand, title, one narrow column. */
export function AuthFrame({ title, subtitle, children, footer }: { title: string; subtitle?: ReactNode; children: ReactNode; footer?: ReactNode }) {
  const brand = useBrand();
  return (
    <div className="grid min-h-full place-items-center px-4 py-12">
      <div className="w-full max-w-[380px]">
        <Link to="/login" className="mb-8 flex items-center gap-2.5">
          <BrandMark className="size-7" />
          <span className="text-lg font-semibold tracking-tight">{brand.name}</span>
        </Link>
        <h1 className="text-xl font-semibold">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
        <div className="mt-6">{children}</div>
        {footer && <div className="mt-6 space-y-1.5 text-sm text-muted">{footer}</div>}
      </div>
    </div>
  );
}

export function FormError({ children }: { children?: ReactNode }) {
  if (!children) return null;
  return (
    <p className="text-sm text-danger" role="alert">
      {children}
    </p>
  );
}

export function Notice({ children }: { children: ReactNode }) {
  return (
    <div className="rounded-md border border-border bg-surface-2 p-3 text-sm text-fg" role="status">
      {children}
    </div>
  );
}

/** Reads `token` from the URL fragment once and removes it from the address bar and history. */
export function takeHashToken(): string {
  const params = new URLSearchParams(window.location.hash.replace(/^#/, ""));
  const token = params.get("token") ?? "";
  if (window.location.hash) window.history.replaceState(null, "", window.location.pathname + window.location.search);
  return token;
}

export const PASSWORD_HINT = "12–128 characters";

/** Client-side mirror of the server's length rule; the server also checks leaked passwords. */
export function passwordProblem(password: string, email?: string): string | null {
  if (password.length < 12) return "Use at least 12 characters.";
  if (password.length > 128) return "Use at most 128 characters.";
  if (email && password.trim().toLowerCase() === email.trim().toLowerCase()) return "The password must differ from the email address.";
  return null;
}
