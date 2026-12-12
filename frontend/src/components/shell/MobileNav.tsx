import { MoreHorizontal } from "lucide-react";
import { NavLink, useNavigate } from "react-router";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { cn } from "@/lib/cn";
import { SETTINGS_NAV, useNav } from "./nav";

/** Bottom tab bar below 768 px: the four daily destinations + More. */
export function MobileNav() {
  const navigate = useNavigate();
  const { primary, operations } = useNav();
  const MAIN = primary.slice(0, 4);
  const MORE = [...primary.slice(4), ...operations, SETTINGS_NAV];
  return (
    <nav
      aria-label="Pages"
      className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t border-border bg-surface-1/95 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden"
    >
      {MAIN.map((n) => (
        <NavLink
          key={n.to}
          to={n.to}
          end={n.to === "/"}
          className={({ isActive }) =>
            cn("flex h-14 flex-col items-center justify-center gap-1 text-[11px] font-medium", isActive ? "text-accent" : "text-muted")
          }
        >
          <n.icon className="size-5" strokeWidth={1.75} aria-hidden />
          {n.label}
        </NavLink>
      ))}
      <Menu>
        <MenuTrigger className="flex h-14 flex-col items-center justify-center gap-1 text-[11px] font-medium text-muted">
          <MoreHorizontal className="size-5" aria-hidden />
          More
        </MenuTrigger>
        <MenuContent align="end">
          {MORE.map((n) => (
            <MenuItem key={n.to} icon={<n.icon />} onSelect={() => navigate(n.to)}>
              {n.label}
            </MenuItem>
          ))}
        </MenuContent>
      </Menu>
    </nav>
  );
}
