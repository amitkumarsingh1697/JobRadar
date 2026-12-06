import { describe, expect, it } from "vitest";
import { placesParts, placesSummary } from "./postings";

describe("placesSummary (interim, DEC-10.10)", () => {
  it("lists places in order", () => {
    expect(placesSummary([])).toBe("");
    expect(placesSummary(["Berlin", "London"])).toBe("Berlin, London");
  });
  it("counts postings in the same place instead of dropping them", () => {
    expect(placesSummary(["Pune", "Pune", "Remote"])).toBe("Pune ×2, Remote");
  });
  it("keeps remote and unknown locations explicit", () => {
    expect(placesSummary(["Remote", "Location not stated"])).toBe(
      "Remote, Location not stated",
    );
  });
  it("counts the rest, including postings beyond a capped list", () => {
    expect(placesSummary(["A", "B", "C", "D", "D"])).toBe("A, B, C, +2 more");
    expect(placesSummary(["A"], 5)).toBe("A, +4 more");
  });
  it("returns the unnamed count separately so it stays visible", () => {
    expect(placesParts(["A", "B", "C"], 4, 2)).toEqual({ parts: ["A", "B"], rest: 2 });
  });
});
