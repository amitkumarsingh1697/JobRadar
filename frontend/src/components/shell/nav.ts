import { Building2, Compass, FileText, KanbanSquare, LayoutDashboard, Settings, Workflow, type LucideIcon } from "lucide-react";
import { visible } from "@/lib/capabilities";
import { useCapabilities } from "@/lib/queries";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  /** Two-key shortcut after "g". */
  key: string;
  /** Shown only when this capability is offered (GET /auth/me). */
  capability?: string;
  /** Shown when any of these capabilities is offered. */
  anyOf?: string[];
}

export const PRIMARY_NAV: NavItem[] = [
  { to: "/", label: "Overview", icon: LayoutDashboard, key: "o", capability: "jobs" },
  { to: "/jobs", label: "Discover", icon: Compass, key: "d", capability: "jobs" },
  { to: "/applications", label: "Applications", icon: KanbanSquare, key: "a", capability: "applications" },
  { to: "/automation", label: "Automation", icon: Workflow, key: "r", anyOf: ["discovery_runs", "schedules"] },
  { to: "/resumes", label: "Resume Studio", icon: FileText, key: "m", capability: "materials" },
  { to: "/companies", label: "Companies", icon: Building2, key: "c", capability: "companies" },
];

export const SETTINGS_NAV: NavItem = { to: "/settings", label: "Settings", icon: Settings, key: "s" };

/** The navigation this edition offers: built from capabilities, never hard-coded per mode. */
export function useNav(): { primary: NavItem[]; all: NavItem[] } {
  const primary = visible(PRIMARY_NAV, useCapabilities());
  return { primary, all: [...primary, SETTINGS_NAV] };
}
