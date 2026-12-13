import { describe, expect, it } from "vitest";
import { lag } from "./HealthTab";

describe("queue lag", () => {
  it("reads in seconds, minutes or hours", () => {
    expect(lag(12)).toBe("12 s");
    expect(lag(240)).toBe("4 min");
    expect(lag(7200)).toBe("2 h");
  });
});
