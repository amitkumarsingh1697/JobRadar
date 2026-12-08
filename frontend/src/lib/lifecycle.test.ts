import { describe, expect, it } from "vitest";
import { every } from "@/features/automation/SourcesTab";
import { lifecycleBadge } from "./vocab";

describe("lifecycle badges", () => {
  it("shows nothing for open jobs", () => {
    for (const s of ["discovered", "open_unverified", "open_verified", undefined, "something_new"]) expect(lifecycleBadge(s)).toBeNull();
  });
  it("explains why a job may be gone", () => {
    expect(lifecycleBadge("stale")?.label).toBe("Not recently confirmed");
    expect(lifecycleBadge("removed_from_source")?.tone).toBe("danger");
  });
});

describe("refresh interval words", () => {
  it("reads naturally", () => {
    expect(every(30)).toBe("every 30 min");
    expect(every(360)).toBe("every 6 h");
    expect(every(1440)).toBe("daily");
    expect(every(2880)).toBe("every 2 days");
  });
});
