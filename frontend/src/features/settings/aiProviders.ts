import type { AiProvider } from "@/lib/types";

export const LIMIT_MIN = 1_000;
export const LIMIT_MAX = 100_000_000;

/** A typed limit such as "200,000", or null when it is not usable. */
export function parseLimit(text: string): number | null {
  const n = Number(text.replace(/[,\s_]/g, ""));
  return text.trim() !== "" && Number.isInteger(n) && n >= LIMIT_MIN && n <= LIMIT_MAX ? n : null;
}

/** What to do next with a provider, in the order it has to happen. */
export function step(p: AiProvider): "setup" | "test" | "ready" | "on" {
  if (p.active) return "on";
  if (!p.model || (!p.has_key && p.provider !== "custom")) return "setup";
  return p.tested_at ? "ready" : "test";
}

export const STEP_LABEL = { setup: "Not set up", test: "Needs a test", ready: "Ready, off", on: "In use" } as const;

export const usage = (p: AiProvider) =>
  `${p.used.tokens.toLocaleString("en-IN")} of ${p.monthly_token_limit.toLocaleString("en-IN")} tokens this month`;
