import { describe, expect, it } from "vitest";
import { wording } from "@/features/jobs/wording";
import type { AiProvider } from "@/lib/types";
import { parseLimit, step, usage } from "./aiProviders";

const p = (more: Partial<AiProvider> = {}): AiProvider => ({
  provider: "claude",
  name: "Claude",
  company: "Anthropic",
  caution: null,
  keys_url: null,
  base_url: null,
  has_key: false,
  model: null,
  monthly_token_limit: 200_000,
  active: false,
  consented: false,
  tested_at: null,
  last_error: null,
  used: { calls: 0, failed: 0, tokens: 0 },
  ...more,
});

describe("AI settings", () => {
  it("reads a typed limit", () => {
    expect(parseLimit("200,000")).toBe(200_000);
    expect(parseLimit("2,00,000")).toBe(200_000);
    for (const bad of ["", "abc", "999", "1.5", "-5000", "200000000"]) expect(parseLimit(bad)).toBeNull();
  });

  it("goes setup, test, ready, on", () => {
    expect(step(p())).toBe("setup");
    expect(step(p({ has_key: true }))).toBe("setup");
    expect(step(p({ has_key: true, model: "m" }))).toBe("test");
    expect(step(p({ has_key: true, model: "m", tested_at: "2026-12-31" }))).toBe("ready");
    expect(step(p({ has_key: true, model: "m", tested_at: "2026-12-31", active: true }))).toBe("on");
    expect(step(p({ provider: "custom", model: "m" }))).toBe("test"); // a local server needs no key
  });

  it("shows usage against the limit", () => {
    expect(usage(p({ used: { calls: 2, failed: 0, tokens: 12_345 } }))).toBe("12,345 of 2,00,000 tokens this month");
  });
});

describe("who worded a document", () => {
  const m = (validation: Record<string, unknown>, mode = "tailored") => wording({ mode, model: "claude-x", validation });
  it("never credits the AI for the owner's own wording", () => {
    expect(m({ llm: { accepted: 3 } })).toEqual({ label: "tailored with claude-x", problem: null });
    expect(m({ llm: null }, "approved").label).toBe("your approved wording");
    expect(m({ llm: { error: "your monthly limit is reached" } }).problem).toContain("monthly limit");
    expect(m({ llm: { accepted: 0 } }).label).toBe("your approved wording");
  });
});
