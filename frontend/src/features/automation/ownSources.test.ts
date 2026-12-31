import { describe, expect, it } from "vitest";
import { canAdd, countLine, feedState, type OwnFeed, type SourceCheck } from "./ownSources";

const check = (more: Partial<SourceCheck>): SourceCheck => ({ level: "fully", kind: "board", message: "", url: "", name: "", jobs: 0, unreadable: 0, needs_company: false, note: "", sample: [], ...more });
const feed = (more: Partial<OwnFeed>): OwnFeed => ({ id: "1", name: "F", url: "", company: null, paused: false, last_checked_at: null, last_job_count: null, last_error: null, ...more });

describe("own sources", () => {
  it("adds only what can be read", () => {
    expect(["fully", "partly", "already", "manual", "unsupported"].filter((level) => canAdd(check({ level: level as SourceCheck["level"] })))).toEqual(["fully", "partly"]);
  });
  it("says how many jobs there are and how many were left out", () => {
    expect(countLine(check({}))).toBeNull();
    expect(countLine(check({ jobs: 1 }))).toBe("1 job now");
    expect(countLine(check({ jobs: 12, unreadable: 2 }))).toBe("12 jobs now, 2 could not be read");
  });
  it("shows a feed's problem before its old count", () => {
    expect(feedState(feed({ paused: true, last_error: "x" })).text).toBe("Paused");
    expect(feedState(feed({ last_checked_at: "2026-12-31T00:00:00Z", last_job_count: 3, last_error: "The page is gone (404)." })).tone).toBe("danger");
    expect(feedState(feed({})).text).toContain("next job search");
  });
});
