import { describe, expect, it } from "vitest";
import { deliveryProblem, linkLife } from "./OfficialTelegram";

describe("official Telegram panel", () => {
  it("explains delivery problems in words", () => {
    expect(deliveryProblem("ok")).toBeNull();
    expect(deliveryProblem(null)).toBeNull();
    expect(deliveryProblem("blocked")).toContain("blocked the bot");
    expect(deliveryProblem("chat_not_found")).toContain("Connect again");
  });

  it("counts down a link's life", () => {
    const now = Date.parse("2026-12-13T09:00:00Z");
    expect(linkLife("2026-12-13T09:10:00Z", now)).toBe("Works once, for 10 more minutes.");
    expect(linkLife("2026-12-13T09:00:30Z", now)).toBe("Works once, for 1 more minute.");
    expect(linkLife("2026-12-13T08:59:00Z", now)).toContain("expired");
  });
});
