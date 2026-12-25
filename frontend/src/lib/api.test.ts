import { afterEach, describe, expect, it } from "vitest";
import { csrfToken } from "./api";

const g = globalThis as unknown as { window?: unknown; document?: unknown };

function page(port: string, cookies: string): void {
  g.window = { location: { port } };
  g.document = { cookie: cookies };
}

afterEach(() => {
  delete g.window;
  delete g.document;
});

describe("csrfToken", () => {
  it("reads jr_csrf on the default instance even when a second instance's cookie exists", () => {
    page("8765", "jr_csrf_8766=theirs; jr_csrf=mine");
    expect(csrfToken()).toBe("mine");
  });

  it("reads jr_csrf_<port> on a second instance on another port", () => {
    page("8766", "jr_csrf=other; jr_csrf_8766=mine");
    expect(csrfToken()).toBe("mine");
  });

  it("reads the SaaS cookie", () => {
    page("", "__Host-jr_csrf=tok%3D");
    expect(csrfToken()).toBe("tok=");
  });

  it("returns empty when there is no token", () => {
    page("8766", "other=1");
    expect(csrfToken()).toBe("");
  });
});
