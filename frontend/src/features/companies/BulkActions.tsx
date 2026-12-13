import { Ban, ChevronDown, Eye, RotateCcw, Star, ThumbsUp, X } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger } from "@/components/ui/menu";
import { errorMessage } from "@/lib/api";
import { bulkSummary, COMPANY_STATUS_LABEL, REJECT_REASONS, useBulkDecide, type BulkResult } from "./api";

interface Pending {
  status: string;
  reason?: string;
}

const VERB: Record<string, string> = { approved: "Approve", priority: "Make priority", watch: "Watch", rejected: "Reject" };

/** Bulk bar for selected companies (JR-P1-04): confirm first, report each company, retry failures. */
export function BulkActions({
  selected,
  names,
  onClear,
}: {
  selected: string[];
  names: Record<string, string>;
  onClear: () => void;
}) {
  const bulk = useBulkDecide();
  const [pending, setPending] = useState<Pending | null>(null);
  const [last, setLast] = useState<{ result: BulkResult; pending: Pending; key: string } | null>(null);

  const run = (ids: string[], p: Pending, key: string) =>
    bulk.mutate(
      { ids, status: p.status, reason: p.reason, key },
      {
        onSuccess: (result) => {
          setLast({ result, pending: p, key });
          if (result.failed) toast.warning(bulkSummary(result), { description: "See the failed companies below. You can retry them." });
          else toast.success(bulkSummary(result));
          onClear();
        },
        onError: (e) => toast.error("Nothing was changed", { description: errorMessage(e) }),
      },
    );

  const failed = last?.result.results.filter((r) => !r.ok) ?? [];
  const reasonLabel = (v?: string) => REJECT_REASONS.find((r) => r.value === v)?.label;

  return (
    <>
      {selected.length > 0 && (
        <div role="toolbar" aria-label="Bulk actions" className="sticky top-2 z-10 flex flex-wrap items-center gap-2 rounded-md border border-accent/40 bg-surface-2 px-3 py-2 shadow-overlay">
          <span className="text-sm font-medium tabular">{selected.length} selected</span>
          <span className="mx-1 h-4 w-px bg-border" aria-hidden />
          <Button size="sm" icon={<ThumbsUp />} onClick={() => setPending({ status: "approved" })}>
            Approve
          </Button>
          <Button size="sm" icon={<Eye />} onClick={() => setPending({ status: "watch" })}>
            Watch
          </Button>
          <Button size="sm" icon={<Star />} onClick={() => setPending({ status: "priority" })}>
            Priority
          </Button>
          <Menu>
            <MenuTrigger asChild>
              <Button size="sm" icon={<Ban />}>
                Reject <ChevronDown />
              </Button>
            </MenuTrigger>
            <MenuContent align="start">
              <MenuLabel>Reject because…</MenuLabel>
              {REJECT_REASONS.map((r) => (
                <MenuItem key={r.value} onSelect={() => setPending({ status: "rejected", reason: r.value })}>
                  {r.label}
                </MenuItem>
              ))}
            </MenuContent>
          </Menu>
          <Button size="sm" variant="ghost" icon={<X />} onClick={onClear} className="ml-auto">
            Clear
          </Button>
        </div>
      )}

      {failed.length > 0 && last && (
        <div role="alert" className="rounded-md border border-warning/50 bg-surface-1 p-3 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="font-medium">
              {failed.length} of {last.result.results.length} companies were not changed
            </p>
            <div className="flex gap-2">
              <Button
                size="sm"
                icon={<RotateCcw />}
                loading={bulk.isPending}
                onClick={() =>
                  run(
                    failed.map((f) => f.id),
                    last.pending,
                    last.key,
                  )
                }
              >
                Retry failed
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setLast(null)}>
                Dismiss
              </Button>
            </div>
          </div>
          <ul className="mt-2 space-y-0.5 text-muted">
            {failed.slice(0, 20).map((f) => (
              <li key={f.id}>
                <span className="text-fg">{names[f.id] ?? f.name ?? f.id.slice(0, 8)}</span>: {f.error ?? "failed"}
              </li>
            ))}
          </ul>
        </div>
      )}

      <Dialog open={pending !== null} onOpenChange={(v) => !v && setPending(null)}>
        {pending && (
          <DialogContent
            title={`${VERB[pending.status] ?? pending.status} ${selected.length} ${selected.length === 1 ? "company" : "companies"}?`}
            description={
              pending.status === "rejected"
                ? `Reason: ${reasonLabel(pending.reason) ?? pending.reason}. Rejected companies aren't suggested again for 6 months.`
                : `They move to ${COMPANY_STATUS_LABEL[pending.status] ?? pending.status} and every job search checks their job boards. You can change each one later.`
            }
            footer={
              <>
                <Button variant="ghost" onClick={() => setPending(null)}>
                  Cancel
                </Button>
                <Button
                  variant={pending.status === "rejected" ? "danger" : "primary"}
                  loading={bulk.isPending}
                  onClick={() => {
                    run(selected, pending, crypto.randomUUID().replace(/-/g, "").slice(0, 32));
                    setPending(null);
                  }}
                >
                  {VERB[pending.status] ?? "Apply"} {selected.length}
                </Button>
              </>
            }
          >
            <ul className="max-h-40 space-y-0.5 overflow-y-auto text-sm text-muted">
              {selected.slice(0, 12).map((id) => (
                <li key={id}>{names[id] ?? id.slice(0, 8)}</li>
              ))}
              {selected.length > 12 && <li className="text-faint">and {selected.length - 12} more</li>}
            </ul>
          </DialogContent>
        )}
      </Dialog>
    </>
  );
}
