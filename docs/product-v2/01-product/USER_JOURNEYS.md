# User Journeys

Status: **Draft**. Six journeys (A–F) cover the core product; each lists actor, trigger, main flow, error flows, screens ([INFORMATION_ARCHITECTURE](INFORMATION_ARCHITECTURE.md) §3), APIs ([API_SPECIFICATION](../04-api/API_SPECIFICATION.md), all proposed, under `/api/v2`), data changes ([DATA_MODEL](../03-data/DATA_MODEL.md)) and acceptance scenarios ([ACCEPTANCE_CRITERIA](../09-quality/ACCEPTANCE_CRITERIA.md)). A seventh short journey (G) covers the self-hosted owner's upgrade.

| Journey | Actor | Outcome |
|---|---|---|
| A | New user (Arjun) | From sign-up to first relevant jobs in ≤ 10 minutes |
| B | Active user | Daily digest on Telegram, acts from the phone |
| C | Active user (Lena) | Explores role sections, groups by country and salary, inspects a job |
| D | Active user | Applies on the employer site and tracks progress |
| E | Active user (Maya) | Updates resume/preferences and sees re-matched results immediately |
| F | Admin | Adds an employer's career portal safely; handles a failing source |
| G | Self-hosted owner (Amit) | Upgrades to v2 with nothing broken |

---

## Journey A — Onboarding to first relevant jobs

**Actor:** new visitor. **Trigger:** lands on the landing page from a referral. **Goal:** see relevant jobs fast.

```mermaid
journey
    title Journey A: sign-up to first relevant jobs
    section Account
      Read landing page: 4: Visitor
      Register and verify email: 3: Visitor
    section Profile
      Upload resume with AI consent choice: 4: User
      Review extracted profile: 3: User
      Approve suggested role families: 5: User
    section Preferences
      Choose countries, cities, remote: 4: User
      Set salary floor: 4: User
      Link Telegram (optional): 4: User
    section Value
      See sectioned feed with explained matches: 5: User
```

**Main flow**

1. SCR-01 → "Get started" → SCR-02 register (email, password, accept Terms/Privacy) → `API-AUTH-01`, `API-AUTH-02` (always `202 check_email`). Writes `app_user`, `user_identity`, `user_consent`, `email_token`.
2. User clicks the email link → `API-AUTH-03` → verified; signed in (`API-AUTH-05`).
3. SCR-03 welcome explains the 7 steps and privacy stance; progress is saved per step.
4. SCR-04 upload resume + choose "allow AI-assisted extraction" (off by default) → `API-AUTH-16` (consent) and `API-RES-01` with `Idempotency-Key` → `202` with task id; status polled via `API-AUTH-24`/`API-RES-03`. WF-USER `user.resume_scan` → `user.resume_extract`. Writes `resume`, `resume_extraction`, `candidate_*`.
5. SCR-05 profile review: flagged items (confidence < 0.7) shown first; user edits (`API-PRO-02`, `API-PRO-06`…`API-PRO-10`) and confirms (`API-PRO-03`, `API-PRO-08`). `candidate_profile.version` increments.
6. SCR-06 roles: `API-ROLE-03` suggests families with evidence and gaps; user approves 3 and orders them (`API-ROLE-04`, `API-ROLE-05`). Writes `candidate_role`.
7. SCR-07 locations: countries, cities, remote scope, optional work-authorization flags (`API-PREF-10`, `API-PREF-02`). Writes `user_location_preference`.
8. SCR-08 salary floor in any currency + employment types (`API-PREF-03`). Writes `user_search_preference`, `preference_revision`.
9. Optional Telegram link (SCR-19): `API-TG-01` → deep link `t.me/<bot>?start=<token>` → bot confirms. Writes `telegram_account`.
10. Done: WF-MATCH `match.user_rescore` runs against already-collected open jobs; SCR-09 Home shows "Matching… N jobs evaluated" then SCR-10 feed with role sections (`API-JOB-01`, `API-JOB-02`).

**Error and edge flows**

| Case | Behaviour | Test |
|---|---|---|
| Email already registered | Same `202`; owner of the address gets a notice email | TC-AUTH-04 |
| Verification link expired | "Link expired" + resend (`API-AUTH-04`), RL-SIGNUP | TC-AUTH-03 |
| File invalid/malicious/too large | Specific reason, nothing stored as active resume | AT-03 |
| Scanned image-only PDF | "We couldn't read text" + suggest DOCX/text | TC-RES-02 |
| Extraction partly fails | Profile shows what was found; missing sections flagged; user can add manually | TC-RES-04 |
| No AI consent | Deterministic extraction; banner explains what is different | TC-PRIV-01 |
| User abandons midway | Next sign-in resumes at the saved step | PRD-UX-002 |
| No matching jobs yet | Empty state explains coverage and suggests widening countries/roles; no fake jobs | PRD-UX-004 |

**Acceptance:** AT-01, AT-02, AT-03, AT-04, AT-05, AT-06, AT-07, AT-08, AT-18.

---

## Journey B — Daily digest on Telegram

**Actor:** user with a linked Telegram account and a 08:30 local digest. **Trigger:** WF-DIGEST.

**Main flow**

1. Scheduler finds `search_schedule.next_run_at ≤ now` → `notify.digest` (key `digest:{user}:telegram:{period_start}`).
2. Digest message: header with counts per role section; up to N cards per section (title, employer, location/remote scope, salary original + USD, band, "why"), each with buttons **Save**, **Dismiss**, **Applied**, **Open**.
3. User taps **Save** → callback → webhook (`API-TG-06`) → dispatcher → same service as `API-JOB-06`; message edited to show "Saved". Writes `job_match.saved_at`.
4. User taps **Dismiss → Wrong location** → `API-JOB-08` equivalent with reason; future matching uses the reason only as feedback signal (no silent preference change).
5. User sends `/jobs backend` → first page of that section, paginated with inline buttons.

**Error flows:** Telegram 429 → retry after `retry_after`; user blocked the bot → notification `suppressed`, web banner "Telegram delivery stopped"; duplicate callback (Telegram redelivery) → `telegram_update.update_id` dedupe, no double action; job closed since the digest → button answers "This job closed on <date>".

**Data:** `notification`, `notification_item`, `job_match.notified_at`, `telegram_update`.
**Acceptance:** AT-21, AT-22, AT-24, AT-32.

---

## Journey C — Role-based discovery on the web

**Actor:** Lena. **Trigger:** opens Jobs (SCR-10).

1. Sections bar (SCR-11) shows her approved families in priority order with new/total/strong counts (`API-JOB-01`).
2. She opens "Staff / Principal Engineer", groups by **country → salary band** (SCR-12, `API-JOB-02?group=country,salary_band`, `API-JOB-03` facets).
3. Filters: Netherlands + Switzerland, salary status "meets floor" or "not disclosed", remote scope "hybrid". Facet counts update; URL encodes the JobFilterV1 so the view can be saved (SCR-17, `API-SRCH-02`).
4. Opens a job (SCR-13, `API-JOB-05`, `API-MATCH-01`): canonical fields, all locations, remote scope with evidence, CHF range with USD conversion and FX date, last verified time, sources, match explanation (eligibility, relevance, coverage, missing skills), official apply link.
5. Saves it; follows the employer (SCR-14, `API-PREF-07`).

**Error/edge flows:** facet query slow → counts shown as "≈"; job became stale → amber "updates delayed since <time>" (PRD-OPS-004); employer excluded → job never appears, even in search (overlay shows "excluded by you"); search with typo "Adyn" finds "Adyen" (`API-JOB-04`).

**Acceptance:** AT-19, AT-20, AT-15, AT-16, AT-17, AT-35.

---

## Journey D — Apply and track

**Actor:** user on a job detail. **Trigger:** decides to apply.

1. Clicks **Apply on employer site** → opens the official URL in a new tab; JobRadar asks on return "Did you apply?" (no automatic submission in SaaS).
2. Marks **Applied** → `API-APP-02` (Idempotency-Key) → `application` with stage `applied`, event logged; optional follow-up reminder date (`API-APP-04`).
3. Later moves stage to `interviewing` (`API-APP-05`), adds notes (`API-APP-06`). Reminder fires as a notification (`reminder:{application}:{due_at}`).
4. Outcome `rejected` or `offer` recorded; the tracker board (SCR-16) shows stages and outcomes; Telegram `/applied` and `/apps` mirror it.

**Self-hosted extras:** Gmail suggestions (accept/dismiss) and apply assist (fills Greenhouse/Lever/Ashby forms; the owner always presses Submit) keep working (PRD-MODE-004).

**Error flows:** duplicate "Applied" taps → idempotent; job closed after applying → application unaffected; stage transition not allowed (e.g., `offer` → `applied`) → `409 invalid_transition`.
**Acceptance:** AT-32 (parity), TC-APP-*.

---

## Journey E — Change resume or preferences, see results now

**Actor:** Maya. **Trigger:** adds an LLM project to her resume and widens to remote-US-or-Canada.

1. Uploads a new resume version (SCR-21, `API-RES-01`), sets it primary (`API-RES-05`); reviews the diff of extracted skills (SCR-05) and confirms (`API-PRO-03`).
2. Role suggestion now proposes "Applied AI Engineer"; she approves it (`API-ROLE-04`).
3. Edits location preferences (`API-PREF-02`) → WF-MATCH `match.user_rescore` with key `rescore:{user}:{profile_version}:{prefs_revision}`; eligibility and preference fit recomputed within 5 min p95 (PRD-PREF-006).
4. Clicks **Run discovery** (`API-SRCH-06`) → re-matches against open jobs and requests a coalesced priority refresh of followed employers' sources within their rate limits (AT-33); quota by plan (RL-HEAVY).

**Error flows:** quota exhausted → `429 quota_exceeded` with reset time, UI shows it (TC-BILL-*); rescore running → button shows progress, duplicate clicks coalesce by idempotency key.
**Acceptance:** AT-06, AT-33, AT-36.

---

## Journey F — Admin adds a career portal and handles failure

**Actor:** admin. **Trigger:** a user suggests "Example Corp" (`API-EMP-05`).

1. SCR-26: suggestion appears; admin confirms identity (official domain) → creates employer (`API-ADM-02`, `API-ADM-03`).
2. Board lookup finds a Greenhouse board; verification run matches titles with the careers page → `employer_source` `proposed` (`API-ADM-07`).
3. SCR-27: admin records the permission review (`API-ADM-09`): documented public job-board API, terms reviewed, redistribution allowed with attribution, review due in 90 days → `approved`, cadence 6 h.
4. First WF-COLLECT run → WF-PROCESS → jobs appear for matching users.
5. Weeks later the board returns 404 for 3 runs → health `failing`; jobs become `stale`, not closed (AT-12); admin alert; SCR-27 shows the error kind; admin finds the employer moved to Lever, registers the new source, retires the old one; jobs re-observed through the new source are linked by dedupe keys.

**Error flows:** provider terms prohibit redistribution → review `restricted` (self-hosted use only) or `rejected`; source never collects in SaaS. Employer opt-out request → source paused within 2 business days.
**Acceptance:** AT-09, AT-10, AT-11, AT-12, AT-13, AT-28.

---

## Journey G — Self-hosted owner upgrade

**Actor:** Amit. **Trigger:** a v2 release lands on `main`.

1. `jobradar backup create && jobradar backup verify`.
2. `git pull`, `uv sync`, `uv run jobradar db upgrade`, `uv run jobradar db verify-v2`.
3. Restart via launchd; `jobradar doctor` all OK.
4. Web UI at `http://127.0.0.1:8765` signs in with the same password; Telegram bot (his own, polling) answers `/status`; the next scheduled run sends the usual summary.

**Error flow:** verify fails → `db downgrade` to the previous revision or restore the backup; report the issue. **Acceptance:** AT-27, AT-31.
