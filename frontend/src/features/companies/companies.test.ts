import { describe, expect, it } from "vitest";
import { bulkSummary, tierWhy } from "./api";
import { pageLabel } from "./parts";

describe("bulk decisions", () => {
  it("summarises applied, unchanged and failed", () => {
    expect(bulkSummary({ status: "approved", results: [], applied: 3, unchanged: 0, failed: 0 })).toBe("3 approved");
    expect(bulkSummary({ status: "rejected", results: [], applied: 2, unchanged: 1, failed: 4 })).toBe("2 rejected, 1 already rejected, 4 failed");
    expect(bulkSummary({ status: "watch", results: [], applied: 1, unchanged: 0, failed: 0 })).toBe("1 watching");
  });
});

describe("tiers", () => {
  it("explains a tier from the registry facts", () => {
    expect(tierWhy({ rule: "10,000+ employees", employees: 300000, listed_on: ["NSE"], source: "wikidata" })).toBe(
      "10,000+ employees · 3,00,000 employees · listed on NSE (source: Wikidata)",
    );
    expect(tierWhy({})).toBe("");
    expect(tierWhy(undefined)).toBe("");
  });
});

describe("paging", () => {
  it("labels the visible range", () => {
    expect(pageLabel(0, 50, 0)).toBe("0 companies");
    expect(pageLabel(0, 50, 20)).toBe("1–20 of 20");
    expect(pageLabel(50, 50, 2655)).toBe("51–100 of 2,655");
  });
});
