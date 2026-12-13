import { describe, expect, it } from "vitest";
import { share, usageText } from "./Plan";

describe("plan usage", () => {
  it("reads as used of limit", () => {
    expect(usageText({ used: 3, limit: 5, period: "total" })).toBe("3 of 5");
    expect(usageText({ used: 20, limit: 20, period: "day" })).toBe("20 of 20 in the last 24 hours");
    expect(usageText({ used: 4, limit: null, period: "total" })).toBe("4 (no limit)");
  });
  it("fills the bar up to 100", () => {
    expect(share({ used: 1, limit: 4 })).toBe(25);
    expect(share({ used: 9, limit: 5 })).toBe(100);
    expect(share({ used: 9, limit: null })).toBe(0);
  });
});
