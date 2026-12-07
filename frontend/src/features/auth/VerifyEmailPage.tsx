import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { api, errorMessage } from "@/lib/api";
import { keys } from "@/lib/queries";
import { AuthFrame, Notice, takeHashToken } from "./AuthFrame";

type State = { kind: "working" } | { kind: "done" } | { kind: "failed"; message: string };

export function VerifyEmailPage() {
  const qc = useQueryClient();
  const [token] = useState(takeHashToken);
  const [state, setState] = useState<State>(() =>
    token ? { kind: "working" } : { kind: "failed", message: "This link is incomplete. Open the link from the email again." },
  );
  const started = useRef(false);

  useEffect(() => {
    if (!token || started.current) return; // StrictMode runs effects twice; the link works once
    started.current = true;
    api
      .get("/auth/csrf")
      .then(() => api.post("/auth/verify-email", { token }))
      .then(() => {
        setState({ kind: "done" });
        void qc.invalidateQueries({ queryKey: keys.account });
      })
      .catch((err: unknown) => setState({ kind: "failed", message: errorMessage(err) }));
  }, [qc, token]);

  return (
    <AuthFrame
      title={state.kind === "done" ? "Email confirmed" : state.kind === "failed" ? "Link not valid" : "Confirming your email…"}
      footer={<Link to="/" className="text-accent hover:underline">Continue</Link>}
    >
      {state.kind === "done" && <Notice>Thanks. Your email address is confirmed.</Notice>}
      {state.kind === "failed" && (
        <Notice>
          {state.message} Signed in? Settings → Account can send a new link.
        </Notice>
      )}
    </AuthFrame>
  );
}
