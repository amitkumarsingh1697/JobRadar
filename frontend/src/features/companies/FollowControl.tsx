import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { EyeOff, Star } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { api, errorMessage } from "@/lib/api";
import { useCapabilities } from "@/lib/queries";

interface EmployerPref {
  employer_id: string;
  name: string;
  preference: "follow" | "exclude";
  reason: string | null;
}

const KEY = ["employerPrefs"] as const;

/**
 * EB-071 (PRD-EMP-007): your own follow / hide choice for one company. It shapes your
 * matches only (matching reads user_employer_preference); the shared company registry
 * and its review status are unchanged.
 */
export function FollowControl({ companyId, name }: { companyId: string; name: string }) {
  const caps = useCapabilities();
  const qc = useQueryClient();
  const prefs = useQuery({
    queryKey: KEY,
    queryFn: () => api.get<{ items: EmployerPref[] }>("/preferences/employers").then((r) => r.items),
    enabled: caps.has("preferences"),
  });
  const current = prefs.data?.find((p) => p.employer_id === companyId)?.preference ?? null;
  const set = useMutation({
    mutationFn: (pref: "follow" | "exclude" | null) =>
      pref ? api.put(`/preferences/employers/${companyId}`, { preference: pref }) : api.del(`/preferences/employers/${companyId}`),
    onSuccess: (_r, pref) => {
      toast.success(pref === "follow" ? `Following ${name}.` : pref === "exclude" ? `${name} is hidden from your matches.` : `${name} is back to normal.`);
      void qc.invalidateQueries({ queryKey: KEY });
      void qc.invalidateQueries({ queryKey: ["jobs"] });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  if (!caps.has("preferences") || prefs.isPending) return null;
  return (
    <div className="flex items-center gap-2" role="group" aria-label="Your choice for this company">
      <Button
        size="sm"
        variant={current === "follow" ? "primary" : "secondary"}
        icon={<Star />}
        aria-pressed={current === "follow"}
        loading={set.isPending && set.variables === (current === "follow" ? null : "follow")}
        onClick={() => set.mutate(current === "follow" ? null : "follow")}
      >
        {current === "follow" ? "Following" : "Follow"}
      </Button>
      <Button
        size="sm"
        variant={current === "exclude" ? "danger" : "ghost"}
        icon={<EyeOff />}
        aria-pressed={current === "exclude"}
        onClick={() => set.mutate(current === "exclude" ? null : "exclude")}
      >
        {current === "exclude" ? "Hidden" : "Hide"}
      </Button>
    </div>
  );
}
