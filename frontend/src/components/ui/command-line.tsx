import { Copy } from "lucide-react";
import { toast } from "sonner";
import { Button } from "./button";

/** A terminal command the owner runs on the Mac, with a copy button. */
export function CommandLine({ cmd }: { cmd: string }) {
  return (
    <span className="mt-1 flex items-center gap-2 rounded-sm bg-surface-2 py-1 pr-1 pl-2 font-mono text-xs text-fg">
      <span className="flex-1 truncate">{cmd}</span>
      <Button
        variant="ghost"
        size="icon-sm"
        aria-label="Copy command"
        onClick={() => navigator.clipboard.writeText(cmd).then(() => toast.success("Copied"), () => toast.error("Could not copy"))}
      >
        <Copy />
      </Button>
    </span>
  );
}
