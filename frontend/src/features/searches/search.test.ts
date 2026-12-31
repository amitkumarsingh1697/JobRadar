import { describe, expect, it } from "vitest";
import type { SavedSearch } from "@/lib/types";
import { describeProfile, searchBody, searchForm } from "./search";

const SAVED: SavedSearch = {
  id: "1", name: "EM India", filters: {}, alert_mode: "daily", min_band: null, channels: ["web", "telegram"], is_default: false,
  paused: false, role_focus: ["engineering_manager"], weights: { leadership: "more", skills: "off" }, min_score: 75, last_run_at: null, created_at: "2026-12-31T00:00:00Z",
};

describe("search editor", () => {
  it("round-trips a saved search", () => {
    expect(searchBody(searchForm(SAVED, false))).toEqual({
      body: { name: "EM India", role_focus: ["engineering_manager"], weights: { leadership: "more", skills: "off" }, alert_mode: "daily", min_score: 75, channels: ["web", "telegram"] },
    });
  });
  it("a new search counts everything as usual", () => {
    const f = { ...searchForm(null, true), name: "  Java   jobs " };
    expect(searchBody(f)).toEqual({ body: { name: "Java jobs", role_focus: [], weights: {}, alert_mode: "none", min_score: null, channels: ["web", "telegram"] } });
  });
  it("says what to fix", () => {
    const f = { ...searchForm(null, false), name: "x" };
    expect(searchBody({ ...f, name: " " })).toHaveProperty("error");
    expect(searchBody({ ...f, min_score: "101" })).toHaveProperty("error");
    expect(searchBody({ ...f, min_score: "high" })).toHaveProperty("error");
    expect(searchBody({ ...f, weights: { skills: "off", role: "off", experience: "off", leadership: "off", preferences: "more" } })).toHaveProperty("error");
  });
  it("describes the profile in plain words", () => {
    expect(describeProfile(SAVED)).toBe("only engineering manager · skills ignored · leadership counts more · daily digest from 75");
    expect(describeProfile({ ...SAVED, role_focus: [], weights: {}, paused: true })).toBe("paused");
  });
});
