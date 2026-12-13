import { describe, expect, it } from "vitest";
import { ENTRY_FIELDS, entryBody, entryForm, linkHref, monthYear, toMonth } from "./ProfilePage";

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

describe("entry editing", () => {
  it("covers every section", () => {
    expect(Object.keys(ENTRY_FIELDS).sort()).toEqual(["certifications", "education", "experience", "projects"]);
  });
  it("loads an entry into the form and sends it back", () => {
    const cert = { id: "c1", name: "AWS Developer", issuer: "Amazon", issued_on: "2023-05-10", expires_on: null, credential_url: null };
    const form = entryForm("certifications", cert);
    expect(form).toEqual({ name: "AWS Developer", issuer: "Amazon", issued_on: "2023-05-10", expires_on: "", credential_url: "" });
    expect(entryBody("certifications", form)).toEqual({ body: { name: "AWS Developer", issuer: "Amazon", issued_on: "2023-05-10", expires_on: null, credential_url: null } });
  });
  it("needs a name for certifications and projects", () => {
    expect(entryBody("projects", { name: " ", description: "x", url: "" })).toHaveProperty("error");
    expect(entryBody("projects", { name: "JobRadar", description: "", url: "https://github.com/x" })).toEqual({ body: { name: "JobRadar", description: null, url: "https://github.com/x" } });
  });
  it("accepts only https links", () => {
    expect(entryBody("projects", { name: "P", description: "", url: "http://x.com" })).toHaveProperty("error");
    expect(entryBody("projects", { name: "P", description: "", url: "javascript:alert(1)" })).toHaveProperty("error");
  });
  it("clears the end of a current job and checks dates", () => {
    const form = entryForm("experience", { title: "Engineer", start_month: "2020-03-01", end_month: "2022-01-01", is_current: false });
    expect(form.start_month).toBe("2020-03");
    const now = entryBody("experience", { ...form, is_current: true });
    expect("body" in now && now.body.end_month).toBeNull();
    expect(entryBody("experience", { ...form, end_month: "2019-01" })).toHaveProperty("error");
    expect(entryBody("experience", { ...form, title: "", employer_name: "" })).toHaveProperty("error");
  });
  it("checks education years", () => {
    expect(entryBody("education", { degree: "B.Tech", field: "", institution: "", start_year: "20x9", end_year: "", grade: "" })).toHaveProperty("error");
    expect(entryBody("education", { degree: "B.Tech", field: "", institution: "", start_year: "2012", end_year: "2016", grade: "" })).toEqual({
      body: { degree: "B.Tech", field: null, institution: null, start_year: 2012, end_year: 2016, grade: null },
    });
  });
});

describe("toMonth", () => {
  it("reads the ways people write a month", () => {
    expect(toMonth("2020-03")).toBe("2020-03");
    expect(toMonth("2020-3")).toBe("2020-03");
    expect(toMonth("03/2020")).toBe("2020-03");
    expect(toMonth("Mar 2020")).toBe("2020-03");
    expect(toMonth("September 2021")).toBe("2021-09");
    expect(toMonth("Sept 2021")).toBe("2021-09");
  });
  it("refuses anything else", () => {
    expect(toMonth("2020-13")).toBeNull();
    expect(toMonth("Marchh 2020")).toBeNull();
    expect(toMonth("2020")).toBeNull();
    expect(toMonth("soon")).toBeNull();
  });
});
