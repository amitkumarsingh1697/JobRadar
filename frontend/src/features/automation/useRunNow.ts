import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { keys } from "@/lib/queries";

/** Start a job search now (all enabled sources). The server refuses a second active run. */
export function useRunNow() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<{ run_id: string; status: string }>("/runs", {}),
    onSuccess: () => {
      toast.success("Search started", { description: "New jobs appear in Discover as soon as it finishes." });
      void qc.invalidateQueries({ queryKey: keys.runs });
    },
    onError: (err) => toast.error("Could not start a search", { description: errorMessage(err) }),
  });
}
