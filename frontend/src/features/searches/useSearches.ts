import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api, errorMessage, v2 } from "@/lib/api";
import { keys } from "@/lib/queries";
import type { SavedSearch, SearchRun } from "@/lib/types";

export interface RoleFamily {
  slug: string;
  name: string;
  category_name: string;
}

export const useRoleFamilies = () =>
  useQuery({ queryKey: ["roleFamilies"], queryFn: () => api.get<{ items: RoleFamily[] }>("/role-families").then((r) => r.items), staleTime: Infinity });

const path = (id: string) => `/saved-searches/${encodeURIComponent(id)}`;
type One = { saved_search: SavedSearch };

/** Every change to a saved search, shared by the Jobs screen and Settings. */
export function useSearchActions() {
  const qc = useQueryClient();
  const done = async () => {
    await Promise.all([qc.invalidateQueries({ queryKey: ["savedSearches"] }), qc.invalidateQueries({ queryKey: keys.jobsAll })]);
  };
  const onError = (e: unknown) => void toast.error(errorMessage(e));
  return {
    save: useMutation({
      mutationFn: ({ id, body }: { id?: string; body: Record<string, unknown> }) =>
        (id ? v2.patch<One>(path(id), body) : v2.post<One>("/saved-searches", body)).then((r) => r.saved_search),
      onSuccess: done,
      onError,
    }),
    duplicate: useMutation({
      mutationFn: (s: SavedSearch) => v2.post<One>(`${path(s.id)}/duplicate`, {}).then((r) => r.saved_search),
      onSuccess: async (copy) => {
        await done();
        toast.success(`Copied as “${copy.name}”. Its alerts are off.`);
      },
      onError,
    }),
    remove: useMutation({
      mutationFn: (s: SavedSearch) => v2.del(path(s.id)),
      onSuccess: async (_r, s) => {
        await done();
        const { name, filters, alert_mode, min_band, channels, is_default, paused, role_focus, weights, min_score } = s;
        const body = { name, filters, alert_mode, min_band, channels, is_default, paused, role_focus, weights, min_score };
        toast.success(`Deleted “${s.name}”.${s.alert_mode !== "none" ? " Its alerts stop too." : ""}`, {
          action: { label: "Undo", onClick: () => void v2.post("/saved-searches", body).then(done, onError) },
        });
      },
      onError,
    }),
    run: useMutation({
      mutationFn: (s: SavedSearch) => v2.post<SearchRun>(`${path(s.id)}/run`, {}),
      onSuccess: async (r) => {
        await qc.invalidateQueries({ queryKey: ["savedSearches"] });
        const jobs = `${r.total.toLocaleString("en-IN")} job${r.total === 1 ? "" : "s"}`;
        toast.success(`“${r.saved_search.name}”: ${jobs}, ${r.new.toLocaleString("en-IN")} new since the last run.`);
      },
      onError,
    }),
  };
}
