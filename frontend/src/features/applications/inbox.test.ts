import { describe, expect, it } from "vitest";
import type { Email } from "@/lib/types";
import { CORRECTABLE, outcome } from "./Inbox";

const base = { review_state: "none", auto_status: null, previous_status: null, action_done_at: null } as unknown as Email;

describe("JR-P1-02 inbox", () => {
  it("says what happened", () => {
    expect(outcome({ ...base, review_state: "auto", auto_status: "interview", previous_status: "applied" })).toBe(
      "Set to Interview automatically (was Applied)",
    );
    expect(outcome({ ...base, review_state: "dismissed" })).toBe("You dismissed this");
    expect(outcome(base)).toBeNull();
  });

  it("never offers promotional or other as a correction", () => {
    expect(CORRECTABLE).toContain("info_request");
    expect(CORRECTABLE).not.toContain("promotional");
    expect(CORRECTABLE).not.toContain("other");
  });
});
