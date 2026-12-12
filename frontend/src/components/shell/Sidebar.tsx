import { ChevronsUpDown, Keyboard, LogOut, PanelLeft, Settings } from "lucide-react";
import { NavLink, useNavigate } from "react-router";
import { StatusDot } from "@/components/ui/badge";
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from "@/components/ui/menu";
import { Monogram } from "@/components/ui/monogram";
import { Tooltip } from "@/components/ui/tooltip";
import { cn } from "@/lib/cn";
import type { Tone } from "@/lib/vocab";
import { useBrand, useCapabilities } from "@/lib/queries";
import { SETTINGS_NAV, useNav, type NavItem } from "./nav";
import { useShellCounts } from "./useShellCounts";

/** The brand's logo when one is configured (JR_BRAND_LOGO_PATH), else the built-in mark. */
export function BrandMark({ className }: { className?: string }) {
  const brand = useBrand();
  if (brand.has_logo) return <img src="/api/v1/brand/logo" alt="" className={cn("size-6 rounded-sm object-contain", className)} />;
  return <RadarMark className={className} />;
}

export function RadarMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={cn("size-6", className)} aria-hidden>
      <circle cx="12" cy="12" r="10" fill="none" stroke="var(--accent)" strokeWidth="1.75" />
      <circle cx="12" cy="12" r="5.5" fill="none" stroke="var(--accent)" strokeOpacity="0.45" strokeWidth="1.75" />
      <path d="M12 12 L19.2 5.8" stroke="var(--accent)" strokeWidth="1.75" strokeLinecap="round" />
      <circle cx="12" cy="12" r="1.9" fill="var(--text)" />
    </svg>
  );
}

function NavRow({
  item,
  collapsed,
  count,
  countTone,
  dot,
}: {
  item: NavItem;
  collapsed: boolean;
  count?: number;
  countTone?: Tone;
  dot?: { tone: Tone; label: string; pulse: boolean } | null;
}) {
  const Icon = item.icon;
  const hasCount = count !== undefined && count > 0;
  const tip = [item.label, hasCount ? String(count) : null, dot?.label].filter(Boolean).join(" · ");
  return (
    <Tooltip content={tip} side="right" disabled={!collapsed}>
      <NavLink
        to={item.to}
        end={item.to === "/"}
        className={({ isActive }) =>
          cn(
            "group relative flex h-9 items-center gap-3 rounded-md px-2.5 text-[13.5px] font-medium transition-colors duration-100",
            collapsed && "justify-center px-0",
            isActive ? "bg-accent-soft text-fg" : "text-muted hover:bg-surface-2 hover:text-fg",
          )
        }
      >
        {({ isActive }) => (
          <>
            <Icon className={cn("size-[18px] shrink-0", isActive ? "text-accent" : "text-muted group-hover:text-fg")} strokeWidth={1.75} aria-hidden />
            {!collapsed && <span className="flex-1 truncate">{item.label}</span>}
            {!collapsed && hasCount && (
              <span className={cn("tabular text-xs", countTone === "warning" ? "font-semibold text-warning" : "text-faint")}>{count}</span>
            )}
            {!collapsed && dot && <StatusDot tone={dot.tone} pulse={dot.pulse} className="mr-1" />}
            {collapsed && (hasCount || dot) && (
              <StatusDot tone={dot?.tone ?? (countTone === "warning" ? "warning" : "accent")} pulse={dot?.pulse} className="absolute top-2 right-3" />
            )}
            {hasCount && <span className="sr-only">, {count}</span>}
            {dot && <span className="sr-only">, {dot.label}</span>}
          </>
        )}
      </NavLink>
    </Tooltip>
  );
}

export function Sidebar({
  collapsed,
  onToggle,
  ownerName,
  onSignOut,
  onShortcuts,
}: {
  collapsed: boolean;
  onToggle: () => void;
  ownerName: string;
  onSignOut: () => void;
  onShortcuts: () => void;
}) {
  const counts = useShellCounts();
  const navigate = useNavigate();
  const brand = useBrand();
  const saas = useCapabilities().has("accounts");
  const { primary, operations } = useNav();
  const countFor = (to: string): { count?: number; tone?: Tone } => {
    if (to === "/jobs") return { count: counts.newJobs };
    if (to === "/applications") return { count: counts.followUps, tone: "warning" };
    if (to === "/companies") return { count: counts.suggestions };
    return {};
  };

  return (
    <aside
      className={cn(
        "hidden shrink-0 flex-col border-r border-border bg-surface-1 transition-[width] duration-150 md:flex",
        collapsed ? "w-16" : "w-[232px]",
      )}
      aria-label="Main navigation"
    >
      <div className={cn("group/brand flex h-14 shrink-0 items-center gap-2.5 px-4", collapsed && "justify-center px-0")}>
        <BrandMark />
        {!collapsed && <span className="flex-1 truncate text-md font-semibold tracking-tight text-fg">{brand.name}</span>}
        {!collapsed && (
          <Tooltip content="Collapse sidebar" side="right">
            <button
              type="button"
              onClick={onToggle}
              aria-label="Collapse sidebar"
              className="grid size-7 place-items-center rounded-sm text-faint opacity-0 transition-opacity group-hover/brand:opacity-100 hover:bg-surface-2 hover:text-fg focus-visible:opacity-100"
            >
              <PanelLeft className="size-4" />
            </button>
          </Tooltip>
        )}
      </div>

      <nav className="flex flex-1 flex-col gap-0.5 px-3 pt-2" aria-label="Pages">
        {primary.map((item) => {
          const c = countFor(item.to);
          return (
            <NavRow
              key={item.to}
              item={item}
              collapsed={collapsed}
              count={c.count}
              countTone={c.tone}
            />
          );
        })}
        <div className="flex-1" />
        {operations.map((item) => (
          <NavRow key={item.to} item={item} collapsed={collapsed} dot={counts.automation} />
        ))}
        {collapsed && (
          <Tooltip content="Expand sidebar" side="right">
            <button
              type="button"
              onClick={onToggle}
              aria-label="Expand sidebar"
              className="mb-1 grid h-9 place-items-center rounded-md text-faint hover:bg-surface-2 hover:text-fg"
            >
              <PanelLeft className="size-[18px] rotate-180" />
            </button>
          </Tooltip>
        )}
        <div className="my-2 h-px bg-border" />
        <NavRow item={SETTINGS_NAV} collapsed={collapsed} />
      </nav>

      <div className="p-3">
        <Menu>
          <MenuTrigger asChild>
            <button
              type="button"
              className={cn(
                "flex w-full items-center gap-2.5 rounded-md p-1.5 text-left transition-colors hover:bg-surface-2 data-[state=open]:bg-surface-2",
                collapsed && "justify-center",
              )}
              aria-label="Account menu"
            >
              <Monogram name={ownerName} size={28} className="rounded-full" />
              {!collapsed && (
                <>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium text-fg">{ownerName}</span>
                    <span className="block text-xs text-faint">{saas ? "Your account" : "Owner · this Mac"}</span>
                  </span>
                  <ChevronsUpDown className="size-4 text-faint" aria-hidden />
                </>
              )}
            </button>
          </MenuTrigger>
          <MenuContent align="start" className="w-56">
            <MenuItem icon={<Settings />} onSelect={() => navigate("/settings")}>
              Settings
            </MenuItem>
            <MenuItem icon={<Keyboard />} onSelect={onShortcuts} shortcut="?">
              Keyboard shortcuts
            </MenuItem>
            <MenuSeparator />
            <MenuItem icon={<LogOut />} onSelect={onSignOut}>
              Sign out
            </MenuItem>
          </MenuContent>
        </Menu>
      </div>
    </aside>
  );
}
