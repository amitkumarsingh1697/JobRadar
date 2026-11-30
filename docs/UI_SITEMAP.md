# JobRadar — UI Sitemap, Navigation and User Flows

## 1. Route map (React Router, SPA, library mode)

| Route | Screen | Nav group | Notes |
|---|---|---|---|
| `/login` | Sign in (+ TOTP step) | public | Only public route |
| `/setup` | First-run checklist | — | Shown until required setup steps are done. Can be dismissed. |
| `/` | Dashboard | Primary | |
| `/jobs` | Job Discovery | Primary | URL holds filters/sort/view: `/jobs?view=priority&tier=1&tier=2` |
| `/jobs/:jobId` | Job Detail | — | Drawer over `/jobs` at ≥lg, full page otherwise. Deep-linkable from Telegram. |
| `/jobs/intake` | Add job (URL / paste JD) | action | Also a dialog from the top bar |
| `/tracker` | Application Tracker (Table ⇄ Board) | Primary | `?view=board` |
| `/runs` | Search Runs list | Primary | |
| `/runs/:runId` | Run detail (progress, stages, sources, logs, cost) | — | |
| `/schedules` | Schedules list | Primary | |
| `/schedules/new`, `/schedules/:id` | Schedule editor | — | Sheet |
| `/profile` | Resume Studio: claims | Workspace | |
| `/profile/documents` | Generated documents history | Workspace | |
| `/profile/materials/:materialId` | Material preview + validation report | — | |
| `/companies` | Companies (tabs: Approved · Priority · Watchlist · Blocked · Suggestions) | Workspace | |
| `/preferences` | Preferences (tabs: Roles · Location · Compensation · Experience · Freshness · Scoring · Sources · LLM & budget · Notifications) | Workspace | |
| `/settings` | Settings (tabs: Account & sessions · Security (TOTP) · Integrations → Telegram / LLM / Gmail · Data & retention · Backups · System) | System | |
| `*` | Not found | — | |

## 2. Navigation structure

```mermaid
flowchart TB
  subgraph Sidebar["Desktop sidebar / tablet rail"]
    direction TB
    P1[Dashboard]
    P2[Jobs]
    P3[Tracker]
    P4[Runs]
    P5[Schedules]
    W1[Resume Studio]
    W2[Companies]
    W3[Preferences]
    S1[Settings]
  end
  subgraph Top["Top bar (all sizes)"]
    T1[Global search: jobs/companies, Ctrl+K]
    T2[Run status pill → current run]
    T3[+ Add job]
    T4[Run now]
    T5[Owner menu: sessions, sign out]
  end
  subgraph Mobile["Mobile bottom tabs"]
    M1[Dashboard] --- M2[Jobs] --- M3[Tracker] --- M4[Runs] --- M5[More → Schedules, Resume, Companies, Preferences, Settings]
  end
```

Keyboard: `g d` dashboard, `g j` jobs, `g t` tracker, `g r` runs, `/` focus search, `j/k` move row, `Enter` open, `s` shortlist, `a` applied, `x` skip (with undo toast), `?` shortcut help. All shortcuts also have visible buttons.

## 3. Primary user flows

### F1. First-run setup
```mermaid
flowchart LR
  A[docker compose up] --> B[jobradar owner create CLI]
  B --> C[/login/]
  C --> D[/setup checklist/]
  D --> D1[Review seeded profile claims → approve]
  D --> D2[Confirm preferences: roles, tiers, comp floor, notice/CTC = ask]
  D --> D3[Enable sources: GO list on by default]
  D --> D4[Approve starter company list]
  D --> D5[Optional: LLM provider key + budget]
  D --> D6[Optional: Telegram: paste BotFather token, validate, pair]
  D --> D7[Optional: TOTP]
  D1 & D2 & D3 & D4 --> E[Run first search]
  E --> F[/runs/:id progress/] --> G[/jobs?run=id/]
```

### F2. Daily triage (web)
Dashboard → "12 new priority matches" → Jobs (pre-filtered: new since last visit, eligible, sorted by Priority) → `j/k` through the list, Enter opens the drawer → read the score breakdown and eligibility evidence → Shortlist / Skip → for shortlisted roles: Generate materials → review the validation report → download DOCX → Open original posting → apply manually → mark Applied (follow-up reminder suggested at +7 d).

### F3. Daily triage (Telegram)
Run completes → summary message → top 5 with buttons → tap Shortlist on 2 → tap Materials → receive DOCX → apply on the employer site → tap Applied. The web Tracker shows the same history with source "telegram".

### F4. Secure Telegram linking
```mermaid
sequenceDiagram
  actor O as Owner (web, authenticated)
  participant W as JobRadar web/API
  participant DB as PostgreSQL
  participant B as Bot
  actor T as Owner on Telegram
  O->>W: Settings → Telegram → Link (re-auth if session > 15 min)
  W->>DB: insert pairing_code(hash, expires 10 min), revoke older codes
  W-->>O: deep link t.me/bot?start=CODE + QR + countdown
  T->>B: /start CODE
  B->>DB: lookup hash, check expiry/status, rate limits
  B->>DB: status=claimed, claimed_by=tg_user_id
  B-->>T: "Confirm in JobRadar. Check phrase amber-falcon-42"
  W-->>O: (poll) "Amit K · id 123456789 · amber-falcon-42 — Confirm?"
  O->>W: Confirm
  W->>DB: tx: insert telegram_link, code=confirmed, audit_event
  W->>B: (via DB/notification) send "Linked"
  B-->>T: ✅ Linked + setup checklist test message
```

### F5. Schedule management
Schedules → New → choose a preset ("Weekdays 09:00", "Every 6 hours", "Custom cron") → timezone (default Asia/Kolkata) → the preview shows the next 5 runs in IST → choose parameters (saved preferences, or overrides) → Save. Pause/Resume are inline toggles. Delete uses ConfirmAction. If a scheduled fire overlaps a running run, the run is recorded as `skipped_overlap` and shown in the schedule's history.

### F6. Preference change with impact preview
Preferences → change comp floor ₹60 L → ₹70 L → the "Impact preview" panel (`POST /preferences/preview-impact`) shows "Would move 14 jobs from eligible → uncertain, 3 → rejected. Re-scoring affects 212 jobs." → Save creates a new revision. Re-scoring runs as a background task, and its status appears on the Runs page.

### F7. Company discovery
Paste a careers URL (web or `/addcompany`) → detector identifies ATS + board token → probe → a suggestion card shows "Greenhouse · board 'acme' · 37 open roles · verified just now" → Approve (choose Approved / Priority / Watch) or Reject. Nothing is added without approval.

### F8. Manual intake
+ Add job → paste URL → SSRF-safe fetch → if blocked or restricted: "We can't fetch this page. Paste the job description instead." → normalized preview with unknown fields marked → Save → normal pipeline (eligibility, score) → job detail.

### F9. Recovery
Run failed → Run detail shows the failed stage with a redacted error and source health → "Retry failed sources" or "Re-run with same parameters" → if the worker was lost, the reaper message explains it and the slot is released.
