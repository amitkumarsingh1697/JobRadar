import { describe, expect, it } from "vitest";
import { activeFilterCount, clearFilters, parseDiscover, serializeDiscover, toApiQuery } from "./filters";

describe("Discover URL state", () => {
  it("defaults to top matches by match score", () => {
    const s = parseDiscover(new URLSearchParams());
    expect(s).toMatchObject({ view: "top", sort: "priority", q: "", modes: [], min: null });
    expect(serializeDiscover(s).toString()).toBe("");
  });

  it("round-trips every filter", () => {
    const url = "view=new&sort=recent&q=java&mode=remote&mode=hybrid&loc=noida&posted=7&min=80&src=lever";
    const s = parseDiscover(new URLSearchParams(url));
    expect(serializeDiscover(s).toString()).toBe(url);
    expect(activeFilterCount(s)).toBe(6);
    expect(activeFilterCount(clearFilters(s))).toBe(0);
  });

  it("drops values the API would refuse", () => {
    const s = parseDiscover(
      new URLSearchParams("view=hack&sort=x&mode=space&loc=mars&posted=2&min=99&src=Bad%20Source&src=greenhouse"),
    );
    expect(s).toMatchObject({ view: "top", sort: "priority", modes: [], locations: [], posted: null, min: null, sources: ["greenhouse"] });
  });

  it("caps the search text", () => {
    expect(parseDiscover(new URLSearchParams(`q=${"a".repeat(300)}`)).q).toHaveLength(100);
  });
});

describe("quick views map to API filters", () => {
  const since = "2026-12-01T00:00:00.000Z";
  const state = (view: string) => parseDiscover(new URLSearchParams(`view=${view}`));

  it("top = eligible and untouched", () => {
    expect(toApiQuery(state("top"), since)).toMatchObject({ eligibility: ["eligible"], status: ["untracked"] });
  });
  it("new = first seen after the last visit, without dismissed", () => {
    expect(toApiQuery(state("new"), since)).toMatchObject({ first_seen_after: since, exclude_status: ["skipped"] });
  });
  it("review = uncertain only", () => {
    expect(toApiQuery(state("review"), since)).toMatchObject({ eligibility: ["uncertain"] });
  });
  it("saved = shortlisted", () => {
    expect(toApiQuery(state("saved"), since)).toMatchObject({ status: ["shortlisted"] });
  });
  it("all has no status filter", () => {
    const q = toApiQuery(state("all"), since);
    expect(q.status).toBeUndefined();
    expect(q.exclude_status).toBeUndefined();
  });
});
