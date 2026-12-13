import { describe, expect, it } from "vitest";
import { passwordProblem } from "@/features/auth/AuthFrame";
import { addDays, deviceName, fileSize } from "./Account";

describe("deviceName", () => {
  it("names common browsers and systems", () => {
    expect(deviceName("Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 Version/17.5 Safari/605.1.15")).toBe("Safari on macOS");
    expect(deviceName("Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 Chrome/131.0 Safari/537.36 Edg/131.0")).toBe("Edge on Windows");
    expect(deviceName("Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36")).toBe("Chrome on Android");
  });
  it("falls back without guessing", () => {
    expect(deviceName(null)).toBe("Unknown device");
    expect(deviceName("curl/8.5")).toBe("Other client");
  });
});

describe("passwordProblem", () => {
  it("mirrors the server's length and email rules", () => {
    expect(passwordProblem("short")).toMatch(/12/);
    expect(passwordProblem("x".repeat(129))).toMatch(/128/);
    expect(passwordProblem("asha@example.com", "Asha@Example.com")).toMatch(/differ/);
    expect(passwordProblem("violet-harbor-71-quietly")).toBeNull();
  });
});

describe("your data helpers", () => {
  it("sizes files plainly", () => {
    expect(fileSize(null)).toBe("—");
    expect(fileSize(512)).toBe("512 B");
    expect(fileSize(20_480)).toBe("20 KB");
    expect(fileSize(3 * 1024 * 1024)).toBe("3.0 MB");
  });
  it("adds the grace period in days", () => {
    expect(addDays("2026-12-13T00:00:00.000Z", 14)).toBe("2026-12-27T00:00:00.000Z");
  });
});
