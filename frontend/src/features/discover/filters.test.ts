import { describe, expect, it } from "vitest";
import { describeFilters } from "./describe";
import { activeFilterCount, clearFilters, experienceLabel, fromSavedFilters, parseDiscover, payLabel, serializeDiscover, toApiQuery, toSavedFilters } from "./filters";

const parse = (url: string) => parseDiscover(new URLSearchParams(url));
const FULL =
  "view=new&sort=recent&q=java&title=Senior+Java+Engineer&title=Staff+Engineer&mode=remote&mode=hybrid&loc=noida&src=lever&country=IN&city=Pune&skill=kafka&industry=Finance&type=full+time&level=senior&tier=1&status=applied&elig=eligible&exact=1&exp=8&expmax=12&expstated=1&posted=7&min=80&pay=60";

describe("Jobs URL state", () => {
  it("defaults to top matches by match score", () => {
    const s = parse("");
    expect(s).toMatchObject({ view: "top", sort: "priority", q: "", modes: [], titles: [], min: null, pay: null });
    expect(serializeDiscover(s).toString()).toBe("");
  });

  it("round-trips every filter", () => {
    const s = parse(FULL);
    expect(serializeDiscover(s).toString()).toBe(FULL);
    expect(activeFilterCount(s)).toBe(18);
    expect(activeFilterCount(clearFilters(s))).toBe(0);
  });

  it("drops values the API would refuse", () => {
    const s = parse("view=hack&sort=x&mode=space&loc=mars&posted=2&min=99&src=Bad%20Source&src=greenhouse&country=india&exp=-1&expmax=2.5&tier=9&pay=0");
    expect(s).toMatchObject({ view: "top", sort: "priority", modes: [], locations: [], posted: null, min: null, sources: ["greenhouse"] });
    expect(s).toMatchObject({ countries: [], expMin: null, expMax: null, tiers: [], pay: null });
  });

  it("caps the search text and turns a reversed range round", () => {
    expect(parse(`q=${"a".repeat(300)}`).q).toHaveLength(100);
    expect(parse("exp=12&expmax=5")).toMatchObject({ expMin: 5, expMax: 12 });
  });
});

describe("the API query", () => {
  const since = "2026-12-01T00:00:00.000Z";

  it("each quick view has its own rules", () => {
    expect(toApiQuery(parse("view=top"), since)).toMatchObject({ eligibility: ["eligible"], application_status: ["untracked"], sort: "score" });
    expect(toApiQuery(parse("view=new"), since)).toMatchObject({ first_seen_after: since });
    expect(toApiQuery(parse("view=review"), since)).toMatchObject({ eligibility: ["uncertain"] });
    expect(toApiQuery(parse("view=saved"), since)).toMatchObject({ application_status: ["shortlisted"] });
    const all = toApiQuery(parse("view=all"), since);
    expect(all.application_status).toBeUndefined();
    expect(all.include_dismissed).toBe(true);
  });

  it("your own filter wins over the view's", () => {
    expect(toApiQuery(parse("view=top&status=applied&elig=rejected"), since)).toMatchObject({ application_status: ["applied"], eligibility: ["rejected"] });
    expect(toApiQuery(parse("view=top&status=skipped"), since).include_dismissed).toBe(true);
  });

  it("sends pay in full units with its currency", () => {
    expect(toApiQuery(parse("pay=60"), since)).toMatchObject({ salary_min: 6_000_000, salary_currency: "INR" });
    expect(toApiQuery(parse("pay=150&cur=USD"), since)).toMatchObject({ salary_min: 150_000, salary_currency: "USD" });
  });
});

describe("saved searches and worth a look", () => {
  const id = "0f0e1d2c-3b4a-4c5d-8e6f-7a8b9c0d1e2f";

  it("an open saved search scores the list and survives a reload", () => {
    const s = parse(`search=${id}&q=java`);
    expect(serializeDiscover(s).toString()).toBe(`search=${id}&q=java`);
    expect(toApiQuery(s, "").search_id).toBe(id);
    expect(toSavedFilters(s)).not.toHaveProperty("search_id");
    expect(parse("search=../../etc").search).toBeNull();
    expect(clearFilters(s).search).toBeNull();
  });

  it("worth a look is its own view, saved and opened again", () => {
    const s = parse("view=worth");
    expect(toApiQuery(s, "")).toMatchObject({ worth_a_look: true, application_status: ["untracked"] });
    expect(fromSavedFilters(toSavedFilters(s))).toMatchObject({ state: { view: "worth" }, hidden: [] });
  });
});

describe("saved views", () => {
  it("open with the same filters they were saved with", () => {
    const s = parse(FULL.replace("view=new&sort=recent&", ""));
    const { state, hidden } = fromSavedFilters(toSavedFilters(s));
    expect(hidden).toEqual([]);
    expect({ ...state, view: "top" }).toEqual(s);
  });

  it("write the quick view's rules out, without a frozen date", () => {
    expect(toSavedFilters(parse("view=top"))).toEqual({ eligibility: ["eligible"], application_status: ["untracked"] });
    expect(toSavedFilters(parse("view=new")).first_seen_after).toBeUndefined();
  });

  it("name filters this screen cannot show", () => {
    expect(fromSavedFilters({ q: "java", remote_scope: ["worldwide"], relevance_min: 60 }).hidden).toEqual(["remote_scope", "relevance_min"]);
  });

  it("read as plain words", () => {
    expect(describeFilters({ title: ["Java Lead"], experience_min: 8, company_tier: ["1"], score_min: 70, salary_min: 6_000_000, salary_currency: "INR" })).toBe(
      "Java Lead · Tier 1 (large) · 8+ years · 70+ match · ₹60 lakh+",
    );
    expect(describeFilters({})).toBe("All jobs");
  });
});

it("labels ranges and pay", () => {
  expect(experienceLabel({ expMin: 5, expMax: 8, expStated: false })).toBe("5–8 years");
  expect(experienceLabel({ expMin: null, expMax: 2, expStated: true })).toBe("Up to 2 years, stated");
  expect(experienceLabel({ expMin: null, expMax: null, expStated: false })).toBeNull();
  expect(payLabel({ pay: 60, payCurrency: "INR" })).toBe("₹60 lakh+");
});
