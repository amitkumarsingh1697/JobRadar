import { describe, expect, it } from "vitest";
import { matchBand } from "./vocab";

describe("matchBand", () => {
  it("uses the matching's own band over the number", () => {
    expect(matchBand(82, "good").label).toBe("Good match");
    expect(matchBand(66, "strong")).toEqual({ label: "Strong match", tone: "success" });
    expect(matchBand(30, "weak").label).toBe("Weak match");
  });
  it("reads the number when there is no band", () => {
    expect(matchBand(82).label).toBe("Strong match");
    expect(matchBand(66, null).label).toBe("Good match");
    expect(matchBand(20).label).toBe("Fair match");
  });
  it("says when a job has no score, whatever the band", () => {
    expect(matchBand(null, "strong").label).toBe("Not scored yet");
    expect(matchBand(undefined).tone).toBe("neutral");
  });
});
