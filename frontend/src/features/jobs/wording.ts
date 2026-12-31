import type { Material } from "@/lib/types";

/** Who worded a document. When the AI failed, was at its limit or said nothing usable, the
 * document holds the owner's approved wording, and this says so. */
export function wording(m: Pick<Material, "mode" | "model" | "validation">): { label: string; problem: string | null } {
  const llm = (m.validation?.llm ?? null) as { error?: string | null; accepted?: number } | null;
  if (m.mode !== "tailored") return { label: "your approved wording", problem: null };
  if (llm?.error) return { label: "your approved wording", problem: `The AI didn't help with this one: ${llm.error}.` };
  if (llm?.accepted === 0) return { label: "your approved wording", problem: "Nothing the AI wrote passed the fact check, so none of it was used." };
  return { label: `tailored with ${m.model ?? "AI"}`, problem: null };
}
