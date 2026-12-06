import { describe, expect, it } from "vitest";
import { offered, visible } from "./capabilities";
import type { CapabilityLayer } from "./types";

const ALL = ["jobs", "applications", "companies", "find_companies", "preferences", "materials", "apply_assist", "discovery_runs", "schedules", "sources", "own_telegram_bot", "gmail_sync"];
const PERSONAL = new Set(["materials", "apply_assist", "own_telegram_bot", "gmail_sync"]);
const list = (keys: string[]) => keys.map((key) => ({ key, layer: "everyday" as CapabilityLayer }));
const selfHosted = offered(list(ALL));
const saas = offered(list(ALL.filter((k) => !PERSONAL.has(k))));

const NAV = [
  { to: "/", capability: "jobs" },
  { to: "/automation", anyOf: ["discovery_runs", "schedules"] },
  { to: "/resumes", capability: "materials" },
  { to: "/settings" },
];
const SETTINGS = [
  { key: "preferences" },
  { key: "integrations", anyOf: ["own_telegram_bot", "gmail_sync"] },
  { key: "apply", capability: "apply_assist" },
];

describe("capabilities", () => {
  it("offers nothing until the session has loaded", () => {
    const none = offered(undefined);
    expect(none.ready).toBe(false);
    expect(none.has("jobs")).toBe(false);
    expect(visible(NAV, none).map((n) => n.to)).toEqual(["/settings"]);
  });

  it("keeps every item in the personal edition", () => {
    expect(selfHosted.ready).toBe(true);
    expect(visible(NAV, selfHosted)).toHaveLength(NAV.length);
    expect(visible(SETTINGS, selfHosted)).toHaveLength(SETTINGS.length);
  });

  it("drops personal-only items in SaaS, keeping shared ones", () => {
    expect(visible(NAV, saas).map((n) => n.to)).toEqual(["/", "/automation", "/settings"]);
    expect(visible(SETTINGS, saas).map((s) => s.key)).toEqual(["preferences"]);
  });

  it("keeps an anyOf item when one of its capabilities remains", () => {
    const gmailOnly = offered(list(["gmail_sync"]));
    expect(visible(SETTINGS, gmailOnly).map((s) => s.key)).toEqual(["preferences", "integrations"]);
  });

  it("reports each capability's layer", () => {
    expect(offered([{ key: "schedules", layer: "operations" }]).layerOf("schedules")).toBe("operations");
    expect(selfHosted.layerOf("unknown")).toBeUndefined();
  });
});
