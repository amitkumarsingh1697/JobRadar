# JobRadar — Screen Specifications and UI Acceptance Criteria

Low-fidelity wireframes for every primary screen are in `wireframes/WIREFRAMES.md` (ASCII). They are layout sketches, **not visual mockups**. No design-tool mockups were created in Phase 0.

Global rules that apply to every screen:
- **G1** All data comes from `/api/v1`. No mock data in production builds. Fixture or test records always show the **FIXTURE** badge.
- **G2** Every list has loading (skeleton), empty (explains why and offers the next action), error (message + retry + request ID) and partial states.
- **G3** Unknown values are shown as "Unknown", "Not disclosed" or "Date unknown" in muted text with a tooltip explaining why. They are never blank and never 0.
- **G4** Filter, sort and pagination state lives in the URL, so back/forward and sharing restore the view.
- **G5** Destructive actions use ConfirmAction. Status changes show an Undo toast for 8 s.
- **G6** Keyboard and screen-reader requirements from DESIGN_SYSTEM §8.
- **G7** No horizontal page overflow at 360 px width for core workflows.

---

## 1. Dashboard `/`
**Purpose:** answer "what needs my attention today?" in 10 seconds.
**Hierarchy:**
1. Header: greeting-free title "Today", last run time (IST), next scheduled run, `Run now` button, run status pill.
2. Alert strip (only if needed): failed or partial last run, source failing ≥2 runs, Telegram unreachable, LLM budget ≥80%, backup older than 48 h.
3. KPI tiles: New today · Priority matches (Priority ≥ threshold, eligible) · Needs review (eligibility uncertain / dedupe grey band) · Follow-ups due.
4. Priority list (top 10): title, company, tier badge, Priority, Fitness, eligibility badge, posted age, quick actions (Shortlist / Skip / Open).
5. Application funnel: New → Shortlisted → Applied → Interview → Offer. Shown as a bar list with counts. A chart appears only when ≥10 applications exist; below that, counts only with the note "Funnel chart appears after 10 applications".
6. Source health: per-source status, last success, last run counts.
7. Recent activity: last 10 audit/status events.
**Interactions:** KPI tiles link to pre-filtered Jobs. Quick actions are idempotent and show Undo.
**Empty state (no runs yet):** "No searches yet. Run your first search, or finish setup (3 of 6 steps done)."
**Acceptance:**
- [ ] Renders within 1 s on a local network with 5k jobs (API `dashboard/summary` p95 < 300 ms).
- [ ] No chart with fewer than the documented minimum data points.
- [ ] Last/next run times are shown in the owner's timezone and include the timezone label.

## 2. Job Discovery `/jobs`
**Hierarchy:** PageHeader (count "214 jobs · 37 eligible new"), saved-view tabs (Priority · New · Needs review · All · custom), FilterBar, DataTable (desktop) / JobCard list (mobile), bulk action bar when rows are selected.
**Columns (default visible):** select · Title + company · Tier · Priority · Fitness (meter + coverage) · Confidence · Eligibility (India) · Salary · Posted (age + kind) · Source(s) · Verification · Status. Hidden by default: Seniority, Remote type, Experience, Domain, First seen, Last seen.
**Filters (spec-mandated):** Fitness range, Priority range, Confidence, Application status, Source, Location tier, Remote eligibility (confirmed/likely/unknown/excluded), Salary min + "include undisclosed" (on by default), Freshness (posted within N days, include date-unknown toggle), Company (combobox), Role/keyword `q`, Verification state, Fixture toggle (hidden unless fixtures exist).
**Bulk actions:** Set status, Shortlist, Skip, Export selected (CSV/XLSX), Re-verify. Bulk changes report per-item results.
**Export:** "Export view" exports the current filter set, not just the current page.
**Pagination:** cursor-based, 50 per page, "Load more" on mobile.
**Acceptance:**
- [ ] All spec filters present and URL-synced. "Clear all" resets them and shows the result count.
- [ ] Sorting by Priority puts null/unknown last.
- [ ] Mobile shows cards with title, company, Priority, eligibility, salary and age, with no horizontal page scroll.
- [ ] Bulk status update of 50 jobs returns per-item results. A double submit creates no duplicate events (Idempotency-Key).

## 3. Job Detail `/jobs/:id`
**Layout:** drawer (≥lg) or page. Sticky header: title, company, location(s), tier badge, status selector, **Open original posting ↗** (apply URL; opens in a new tab, noopener), Shortlist/Skip, overflow (Re-verify, Merge/mark duplicate, Copy link).
**Sections (tabs on mobile, stacked on desktop):**
1. **Summary**: remote type, India eligibility badge with the **evidence quote and its source**, salary (raw + normalized + FX date or "Not disclosed"), experience required (with evidence), seniority, posted date + kind ("last updated per Himalayas") + first seen, verification state + checked-at + method.
2. **Match**: Fitness (meter, coverage), Priority (component values table), Confidence with reasons, ScoreBreakdown (component · score · weight · known? · top evidence chips linking to claim IDs and JD lines), **Gaps** (missing or weak requirements), red flags with evidence.
3. **Description**: safely extracted plain text. "Show raw source fields" toggle (JSON viewer, read-only).
4. **Sources & history**: every source observation (source, ID, first/last seen, changes diff), dedupe links, verification check history.
5. **Application**: status timeline (from → to, when, via web/telegram/cli), notes (markdown-lite, plain text stored), follow-up date, interview/assessment date fields.
6. **Materials**: generated documents with validation status, keyword coverage diagnostic, download, "Generate" (shows estimated LLM cost and remaining budget before confirming).
**Acceptance:**
- [ ] Every uncertain field visibly says it is uncertain and why. No eligibility badge reads "Confirmed" without an evidence quote.
- [ ] The Open original posting action is always visible above the fold.
- [ ] Generating materials when the budget is exhausted shows a blocked state with the reason, and no call is made.

## 4. Application Tracker `/tracker`
**Views:** Table (default) and Board (Kanban columns per status; columns can be collapsed). The status set is the 12 spec statuses. Board drag-and-drop is optional (dnd library ADR-015, deferred). Each card has a status menu so drag is never required.
**Table columns:** Company, Role, Status, Last change, Applied on, Next event (interview/assessment date), Follow-up due, Source, Priority.
**Filters:** status, follow-up due (overdue/this week), company, has interview.
**Reminders:** follow-up due date per job. Overdue items are highlighted and feed the Dashboard KPI and Telegram digest. "No response" is applied only after the configurable period **and** shown as a suggestion the owner accepts. It is never set silently.
**Acceptance:**
- [ ] Every status change is possible by keyboard without drag.
- [ ] The status history shows actor source (web/telegram/cli/system).
- [ ] Changing status twice quickly results in exactly the latest state and two history entries, with no duplicate from retries.

## 5. Search Runs `/runs`, `/runs/:id`
**List:** run ID (short), trigger (manual web/telegram/CLI/schedule name), started (IST), duration, status badge, new/eligible/total counts, sources ok/failed, LLM cost, FIXTURE badge for fixture runs.
**Detail:** RunProgress stepper (14 stages) with live counts. Per-source table (status, fetched/normalized/rejected/deduped/retained, duration, rate-limit flag, error). Cost panel (LLM calls by task, tokens, USD, cache hits). Logs tab (redacted, level filter, paginated). Actions: Cancel (when queued/running; explains "stops at the next safe point"), Re-run with parameters (prefilled form), Retry failed sources.
**Acceptance:**
- [ ] Progress updates within 5 s while the run is active (polling).
- [ ] Cancel results in `cancelled` with partial counts preserved.
- [ ] Fixture runs are visually distinct in the list and detail and are excluded from Dashboard KPIs by default.
- [ ] No secret, token, email address or pairing code appears in the logs view (security test asserts this).

## 6. Schedules `/schedules`
**List:** name, human description ("Weekdays at 09:00 IST"), cron (mono), timezone, enabled toggle, next run, last outcome badge, actions (Edit, Run now, Delete).
**Editor (sheet):** name; CronField (presets: hourly, every N hours, daily at, weekdays at, weekly on; or custom cron); timezone combobox (default Asia/Kolkata); parameters (use saved preferences, or overrides: sources subset, max materials, notify on/off); preview of the next 5 fire times in the chosen timezone and in IST. Validation is server-side as well.
**Concurrency notice:** "If a run from this schedule is still active, the next fire is skipped and logged."
**Acceptance:**
- [ ] DST-observing timezones show correct next fire times (tests use America/New_York around DST changes).
- [ ] Pause/resume takes effect immediately (next_run_at recomputed on resume, no catch-up storm).
- [ ] Deleting a schedule keeps its historic runs.

## 7. Resume Studio / Profile `/profile`
**Claims editor:** grouped by kind (Experience by employer, Projects, Skills, Education, Certifications, Awards). Each claim shows ID (mono), text, dates, numbers (highlighted), source and approved wording variants. Editing creates a draft profile revision. "Approve revision" validates and publishes it.
**Validation panel:** flags overlapping or invalid dates, numbers without context, skills claimed without any experience or project evidence (warning), and items marked "confirm with user" (notice period, current CTC: these are never inferred).
**Documents** (`/profile/documents`): table of generated materials (job, kind, template version, model, profile revision, validation status, created). Preview pane renders DOCX→PDF if LibreOffice is available; otherwise the message "Preview unavailable (renderer not installed)". Never claims a render check that did not run.
**Material view:** content with claim-ID annotations on hover, validation findings (unsupported claim, number mismatch, wrong date or employer), keyword diagnostic (supported matched / unsupported missing, not a percentage target), actions: Download DOCX/PDF, Regenerate, Mark reviewed.
**YAML:** import (with diff preview before applying) and export.
**Acceptance:**
- [ ] A material with any validation failure is labelled **Invalid** and cannot be marked reviewed without regenerating or editing.
- [ ] Every sentence in a generated summary or cover letter links to ≥1 claim ID.

## 8. Companies `/companies`
Tabs: Approved · Priority · Watchlist · Blocked · Suggestions. Row: name, domain, ATS + board token, verification status + date, open roles last run, notes, actions (move between lists, re-verify, remove). **Suggestions** tab: cards with detected ATS, board, probe result and Approve-as (Approved/Priority/Watch) / Reject. An "Add from careers URL" input runs detection. CLOUDSUFI appears as blocked with the note "Current employer (default)".
**Acceptance:** [ ] No suggestion is ever applied without an explicit click. [ ] Blocking a company removes its jobs from eligible views at once (eligibility recomputed) and keeps history.

## 9. Preferences `/preferences`
Tabs listed in UI_SITEMAP. Each field shows a validation message and a one-line "effect" explanation (e.g. "Jobs below this floor are ranked lower, not hidden. Undisclosed pay is unaffected."). Scoring weights: sliders with live-normalized percentages (sum shown, always 100%). Location tiers: ordered list with drag handle **and** up/down buttons. LLM & budget: provider status (SecretStatus), model per task, price fields with "price last confirmed" date, per-run and monthly caps, month-to-date spend. Sources: enable toggles with feasibility status and attribution notes. **Impact preview** before saving. Save creates a revision; revision history with diff and restore.
**Acceptance:** [ ] Invalid input cannot be saved, and server errors map to fields. [ ] Impact preview is shown for filter/scoring changes. [ ] Weights always normalize. [ ] Notice period and current CTC show "Not set — confirm" until the owner enters them.

## 10. Settings / Operations `/settings`
- **Account & sessions:** change password, active sessions list with revoke, sign out everywhere.
- **Security:** TOTP enrol (QR + confirm code) and disable (password + TOTP), recovery codes (shown once).
- **Integrations → Telegram:** *Connect bot* form (write-only password field for the BotFather token + password re-check → validates with getMe → shows bot @username, ID, fingerprint; token never redisplayed), bot status (not configured / connecting / connected / invalid token / unreachable / conflict / disconnected) with heartbeat, actions **Send test notification**, **Rotate token** (same bot required), **Disconnect** (deletes stored token), **Reconnect**, **Reconnect polling**; plus linked account (name, numeric ID, linked at, last seen), Link / Unlink / Run checks, setup checklist results, delivery log (last 50 notifications). Pairing UI per TELEGRAM_SETUP §D1 (code, QR, countdown, pending claim confirmation card with check phrase).
- **Integrations:** LLM providers (SecretStatus only), Gmail (Phase 6: connect, scopes, label/sender filters, last sync).
- **Data & retention:** retention settings, export all (ZIP), delete data (typed confirmation).
- **Backups:** last backup time, size, location, last restore test date and result. Reports "never tested" honestly.
- **System:** version, git SHA, migration revision, worker/bot/scheduler heartbeats, queue depth, DB size.
**Acceptance:** [ ] No secret value is ever displayed or sent to the browser (API contract test). [ ] The Telegram token field is write-only: after saving, only bot identity and fingerprint are shown; reload never repopulates it. [ ] Invalid token or network error stores nothing and shows a generic message. [ ] Connect, rotate, disconnect and reconnect each update status within 15 s without a container restart. [ ] Rotation to a different bot is refused. [ ] Unlink and disconnect require confirmation and are audited. [ ] The page states that JobRadar does not create bots and links to the BotFather steps.

## 11. Responsive & navigation
Per DESIGN_SYSTEM §6. **Acceptance:** [ ] Playwright runs the core flows (login, triage, status change, schedule create, Telegram link page) at 390×844 and 1440×900. [ ] axe has 0 serious/critical violations on all primary routes. [ ] Telegram is never the only way to perform an action.

---

## Frontend module structure (`web/`)
```
web/
├─ index.html  vite.config.ts  tsconfig.json  eslint.config.js  components.json (shadcn)
├─ src/
│  ├─ main.tsx                 # QueryClient, Router, Toaster, ThemeProvider (dark)
│  ├─ app/
│  │  ├─ routes.tsx            # route table (lazy-loaded pages)
│  │  ├─ AppShell.tsx          # sidebar / rail / bottom tabs, top bar
│  │  └─ RequireAuth.tsx
│  ├─ api/
│  │  ├─ schema.d.ts           # generated by openapi-typescript (never hand-edited)
│  │  ├─ client.ts             # fetch wrapper: CSRF header, error envelope → ApiError, Idempotency-Key
│  │  └─ queries/              # TanStack Query hooks per resource (jobs.ts, runs.ts, …), query keys
│  ├─ features/
│  │  ├─ dashboard/  jobs/  job-detail/  tracker/  runs/  schedules/
│  │  ├─ profile/  companies/  preferences/  settings/  telegram/  auth/  setup/
│  │  │   (each: components/, hooks/, schemas.ts (zod), *.test.tsx)
│  ├─ components/
│  │  ├─ ui/                   # shadcn-generated primitives (owned code)
│  │  └─ common/               # DataTable, FilterBar, ScoreMeter, badges, EmptyState, ConfirmAction, …
│  ├─ lib/                     # formatters (money, dates IST), url-state helpers, keyboard shortcuts
│  ├─ styles/ tokens.css  globals.css
│  └─ test/ setup.ts  msw/ (component-test handlers, clearly named *.fixture.ts)
└─ e2e/                        # Playwright specs + axe checks, run against the real API with a seeded test DB
```
Rules: features may import `components`, `lib` and `api`, never other features' internals (shared things move to `components/common`). Server state lives only in TanStack Query. No global state library. Form state uses React Hook Form + zod schemas. Route-level code splitting.
