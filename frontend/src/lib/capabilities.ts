// What this edition offers (GET /auth/me → capabilities). Navigation and pages are
// built from this list, so the SaaS edition never shows a personal-only feature
// (EDITIONS.md, ADR-V2-023). The server enforces the same boundary with 404s.
import type { Brand, CapabilityLayer } from "./types";

export const DEFAULT_BRAND: Brand = { name: "JobRadar", url: "", support_email: "", bot_username: "", has_logo: false };

export interface Offered {
  /** False until the session has loaded, so nothing personal-only flashes in. */
  has: (key: string) => boolean;
  layerOf: (key: string) => CapabilityLayer | undefined;
  ready: boolean;
}

export function offered(list: { key: string; layer: CapabilityLayer }[] | undefined): Offered {
  const byKey = new Map((list ?? []).map((c) => [c.key, c.layer]));
  return { has: (k) => byKey.has(k), layerOf: (k) => byKey.get(k), ready: list !== undefined };
}

/** Items that name a capability are kept only when it is offered; the rest always stay. */
export function visible<T extends { capability?: string; anyOf?: string[] }>(items: readonly T[], caps: Offered): T[] {
  return items.filter((i) => (!i.capability || caps.has(i.capability)) && (!i.anyOf || i.anyOf.some((k) => caps.has(k))));
}
