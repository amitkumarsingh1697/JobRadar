import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Kbd } from "@/components/ui/kbd";
import { PRIMARY_NAV, SETTINGS_NAV } from "./nav";

const GENERAL: [string, string][] = [
  ["⌘ K", "Search and commands"],
  ["/", "Filter the current list"],
  ["?", "This help"],
];
const DISCOVER: [string, string][] = [
  ["J / ↓", "Next job"],
  ["K / ↑", "Previous job"],
  ["S", "Save or unsave"],
  ["X", "Dismiss"],
  ["O", "Open the posting"],
];

function Rows({ title, rows }: { title: string; rows: [string, string][] }) {
  return (
    <div>
      <p className="mb-1.5 eyebrow">{title}</p>
      <ul className="space-y-1">
        {rows.map(([k, label]) => (
          <li key={k} className="flex items-center justify-between text-sm text-muted">
            <span>{label}</span>
            <span className="flex gap-1">
              {k.split(" ").map((p) => (
                <Kbd key={p}>{p}</Kbd>
              ))}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function ShortcutsDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const nav: [string, string][] = [...PRIMARY_NAV, SETTINGS_NAV].map((n) => [`G ${n.key.toUpperCase()}`, n.label]);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Keyboard shortcuts" className="w-[min(560px,calc(100vw-32px))]">
        <div className="grid gap-6 sm:grid-cols-2">
          <div className="space-y-5">
            <Rows title="General" rows={GENERAL} />
            <Rows title="Discover" rows={DISCOVER} />
          </div>
          <Rows title="Go to" rows={nav} />
        </div>
      </DialogContent>
    </Dialog>
  );
}
