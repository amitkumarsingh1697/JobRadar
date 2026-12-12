import { Building2, Compass, Home, KanbanSquare, Settings, UserRound, Workflow, type LucideIcon } from "lucide-react";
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

/** Layer 1 · Everyday (DEC-10.5, ADR-V2-023): five sections set by the user's journey. */
export const PRIMARY_NAV: NavItem[] = [
  { to: "/", label: "Home", icon: Home, key: "h", capability: "jobs" },
  { to: "/jobs", label: "Jobs", icon: Compass, key: "j", capability: "jobs" },
  { to: "/applications", label: "Applications", icon: KanbanSquare, key: "a", capability: "applications" },
  { to: "/companies", label: "Companies", icon: Building2, key: "c", capability: "companies" },
  { to: "/profile", label: "Profile", icon: UserRound, key: "p", anyOf: ["career_profile", "resumes", "materials"] },
];

/** Layer 2 · Operations: discovery runs, schedules and sources. Kept apart from everyday
 * work and always one click away (PRD-UX-012: nothing is hidden). */
export const OPERATIONS_NAV: NavItem[] = [
  { to: "/automation", label: "Operations", icon: Workflow, key: "r", anyOf: ["discovery_runs", "schedules"] },
];

export const SETTINGS_NAV: NavItem = { to: "/settings", label: "Settings", icon: Settings, key: "s" };

/** The navigation this edition offers: built from capabilities, never hard-coded per mode. */
export function useNav(): { primary: NavItem[]; operations: NavItem[]; all: NavItem[] } {
  const caps = useCapabilities();
  const primary = visible(PRIMARY_NAV, caps);
  const operations = visible(OPERATIONS_NAV, caps);
  return { primary, operations, all: [...primary, ...operations, SETTINGS_NAV] };
}
