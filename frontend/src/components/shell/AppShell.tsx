import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Navigate, Outlet, useLocation, useNavigate } from "react-router";
import { api } from "@/lib/api";
import { readLocal, writeLocal } from "@/lib/local";
import { useAccount, useProfile, useSession } from "@/lib/queries";
import { CommandPalette } from "./CommandPalette";
import { Header } from "./Header";
import { MobileNav } from "./MobileNav";
import { useNav } from "./nav";
import { BrandMark, Sidebar } from "./Sidebar";
import { ShortcutsDialog } from "./ShortcutsDialog";

function isTyping(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el) return false;
  return el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName) || el.getAttribute("role") === "combobox";
}

function SplashScreen() {
  return (
    <div className="grid h-full place-items-center" aria-busy>
      <BrandMark className="size-8 animate-pulse" />
    </div>
  );
}

export function AppShell() {
  const session = useSession();
  const profile = useProfile();
  const account = useAccount();
  const location = useLocation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [collapsed, setCollapsed] = useState(() => readLocal("sidebar.collapsed") === "1");
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const pendingG = useRef<number | null>(null);
  const nav = useNav().all;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey || isTyping(e.target) || document.querySelector("[role=dialog]")) return;
      if (e.key === "?") {
        e.preventDefault();
        setHelpOpen(true);
        return;
      }
      if (pendingG.current !== null) {
        window.clearTimeout(pendingG.current);
        pendingG.current = null;
        const dest = nav.find((n) => n.key === e.key.toLowerCase());
        if (dest) {
          e.preventDefault();
          navigate(dest.to);
        }
        return;
      }
      if (e.key === "g") pendingG.current = window.setTimeout(() => (pendingG.current = null), 900);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navigate, nav]);

  if (session.isPending) return <SplashScreen />;
  if (session.isError) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;

  const approved = profile.data?.find((p) => p.status === "approved") ?? profile.data?.[0];
  // Personal edition: the approved profile's name. SaaS: the account's display name or email.
  const ownerName = approved?.name?.trim() || account.data?.display_name?.trim() || session.data?.username || "Owner";

  const signOut = async () => {
    await api.del("/auth/session").catch(() => undefined);
    qc.clear();
    navigate("/login", { replace: true });
  };
  const toggle = () =>
    setCollapsed((v) => {
      writeLocal("sidebar.collapsed", v ? "0" : "1");
      return !v;
    });

  return (
    <div className="flex h-full">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-sm focus:bg-surface-1 focus:px-3 focus:py-2">
        Skip to content
      </a>
      <Sidebar collapsed={collapsed} onToggle={toggle} ownerName={ownerName} onSignOut={signOut} onShortcuts={() => setHelpOpen(true)} />
      <div className="flex min-w-0 flex-1 flex-col">
        <Header onSearch={() => setPaletteOpen(true)} mobileBrand={<BrandMark />} />
        <main id="main" className="min-h-0 flex-1 overflow-y-auto pb-16 md:pb-0">
          <Outlet />
        </main>
      </div>
      <MobileNav />
      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} />
      <ShortcutsDialog open={helpOpen} onOpenChange={setHelpOpen} />
    </div>
  );
}
