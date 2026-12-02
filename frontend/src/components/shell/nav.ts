import { Building2, Compass, FileText, KanbanSquare, LayoutDashboard, Settings, Workflow, type LucideIcon } from "lucide-react";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  /** Two-key shortcut after "g". */
  key: string;
}

export const PRIMARY_NAV: NavItem[] = [
  { to: "/", label: "Overview", icon: LayoutDashboard, key: "o" },
  { to: "/jobs", label: "Discover", icon: Compass, key: "d" },
  { to: "/applications", label: "Applications", icon: KanbanSquare, key: "a" },
  { to: "/automation", label: "Automation", icon: Workflow, key: "r" },
  { to: "/resumes", label: "Resume Studio", icon: FileText, key: "m" },
  { to: "/companies", label: "Companies", icon: Building2, key: "c" },
];

export const SETTINGS_NAV: NavItem = { to: "/settings", label: "Settings", icon: Settings, key: "s" };
