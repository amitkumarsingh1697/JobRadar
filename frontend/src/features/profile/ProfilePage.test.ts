import { describe, expect, it } from "vitest";
import { linkHref, monthYear } from "./ProfilePage";

describe("monthYear", () => {
  it("shows a month and year", () => {
    expect(monthYear("2020-01-01")).toBe("Jan 2020");
    expect(monthYear("2016-07")).toBe("Jul 2016");
  });
  it("leaves other text alone", () => {
    expect(monthYear("present")).toBe("present");
  });
});

describe("linkHref", () => {
  it("keeps web addresses only", () => {
    expect(linkHref("https://github.com/x")).toBe("https://github.com/x");
    expect(linkHref("javascript:alert(1)")).toBeNull();
    expect(linkHref("not a url")).toBeNull();
  });
});
