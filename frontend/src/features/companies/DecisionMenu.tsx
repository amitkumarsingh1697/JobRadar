import { Ban, ChevronDown, Eye, Star, ThumbsUp } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger } from "@/components/ui/menu";
import { REJECT_REASONS, useDecide, type CompanyItem } from "./api";

export function DecisionMenu({ company, size = "sm" }: { company: CompanyItem; size?: "sm" | "md" }) {
  const decide = useDecide();
  const set = (status: string, reason?: string) => decide.mutate({ id: company.id, status, reason, name: company.name });
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button variant={company.status === "suggested" ? "primary" : "secondary"} size={size} loading={decide.isPending}>
          {company.status === "suggested" ? "Decide" : "Change"} <ChevronDown />
        </Button>
      </MenuTrigger>
      <MenuContent>
        <MenuItem icon={<Star />} onSelect={() => set("priority")}>
          Priority: always search
        </MenuItem>
        <MenuItem icon={<ThumbsUp />} onSelect={() => set("approved")}>
          Approve
        </MenuItem>
        <MenuItem icon={<Eye />} onSelect={() => set("watch")}>
          Watch
        </MenuItem>
        <MenuSeparator />
        <MenuLabel>Reject because…</MenuLabel>
        {REJECT_REASONS.map((r) => (
          <MenuItem key={r.value} icon={<Ban />} onSelect={() => set("rejected", r.value)}>
            {r.label}
          </MenuItem>
        ))}
      </MenuContent>
    </Menu>
  );
}
