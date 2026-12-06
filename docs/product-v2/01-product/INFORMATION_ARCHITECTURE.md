# Information Architecture and UX

Status: **Draft for owner review.** Requirements PRD-UX-001…009. This document also responds to Amit's feedback that the current UI is confusing (§2). Screen ids `SCR-*` are used across the [TRACEABILITY_MATRIX](../09-quality/TRACEABILITY_MATRIX.md).

## 1. UX goals

1. **One question per screen.** Each screen answers a single user question ("what's new for me?", "is this job right?", "where am I in my applications?").
2. **User words, not system words.** No "runs", "pipelines", "priority tiers", "scoring version" in user-facing navigation; those live in an admin or advanced area.
3. **Show why.** Every match shows eligibility, relevance and what is missing; unknowns are labelled, never hidden.
4. **Setup once, daily use anywhere.** Onboarding on the web; daily review on web or Telegram with the same actions.
5. **Honest states.** Loading, empty, error and partial data are designed for every screen (PRD-UX-004); no fake data.

## 2. What is confusing today (expert review, validated with Amit)

Amit said the UI is "really bad" and some things are confusing, and asked to discuss it after all phases. The redesign merged on 2 Dec 2026 (PR #23) improved the look, so this review focuses on **structure and wording**. It is a heuristic review of the current SPA (`frontend/src/components/shell/nav.ts`, `features/*`), not user research; each point is a hypothesis to check with him. Per DEC-10 these, plus screen-by-screen findings, are prepared for a 15-minute walkthrough in [UI_REVIEW_PREP.md](UI_REVIEW_PREP.md); the walkthrough does not block other work. The walkthrough was completed in writing on 6 Dec 2026; answers and the classification of every finding are in UI_REVIEW_PREP §6–§7. The last column below gives the outcome.

| # | Observation in the current UI | Why it may confuse | v2 proposal |
|---|---|---|---|
| 1 | Seven top-level items: Overview, Discover, Applications, Automation, Resume Studio, Companies, Settings | Too many peers; "Overview" vs "Discover" overlap (both show jobs) | **Confirmed, revised:** five everyday sections (Home, Jobs, Applications, Companies, Profile) plus Settings in the account menu; Operations and Advanced separate (§4, ADR-V2-023) |
| 2 | "Discover" label but `/jobs` URL; job list + detail + filters on one page | Label and URL disagree; dense page | Name it **Jobs**; sections across the top; detail opens in a side panel on desktop, full page on mobile |
| 3 | "Automation" shows schedules and run history (`automation/runs/:runId`) | Exposes the pipeline; a job seeker wants "when do I get alerts?", not run logs | **Confirmed, refined 6 Dec:** alerts are consumed on Home and in Telegram, configured in Settings → Notifications; discovery-run schedules, system jobs and run history go to Operations → Schedules (§2.2) |
| 4 | "Resume Studio" holds resumes and tailored materials; profile facts live in a YAML file outside the UI | The user's profile is invisible and not editable in the app | **Confirmed, extended:** Profile is created and edited in the app with version history, preserved original resume and per-change accept/reject (PRD-PROFILE-007); YAML only as optional import/export. Tailored materials stay on the job detail (self-hosted) |
| 5 | "Companies" mixes the employer registry, discovery review queue and personal follow/block decisions | Admin work and personal choices in one list | **Revised:** Companies stays an everyday section for tracking hiring activity: follow, block, explore, add with careers URL, discovered companies (PRD-EMP-007). Registry maintenance and discovery tuning move to Operations/Advanced |
| 6 | Settings has "Match score" (weights) next to "Search preferences" | Users are asked to tune an algorithm | **Confirmed:** sensible defaults; weights in Advanced; everyday screens still show which factors produced each band (PRD-MATCH-012) |
| 7 | Job detail tabs "Analysis / Description / Application & resume" | "Analysis" is vague | **Confirmed (DEC-10.8):** fixed header plus three tabs, Job details (requirements merged with match analysis), Company, Application (PRD-UX-016) |
| 8 | Status badges like "Last search partly failed" in the shell | Alarming without context or action | Shell shows freshness ("Updated 2 h ago · 2 sources delayed"); failures with a next step appear only where relevant |
| 9 | Priority/eligibility terms (e.g., India eligibility, location tiers) shown as labels | Personal rules from code appear as product concepts | **Confirmed:** per-user eligibility with explanation (CANONICAL_DEFINITIONS) |

### 2.1 Three functional layers (Amit's product decision, 6 Dec 2026)

JobRadar is split into three layers (DEC-10.5, ADR-V2-023). The aim is a polished product someone can use every day without understanding its technical operations, while keeping every capability.

| Layer | Purpose | Contents | Where |
|---|---|---|---|
| **1 · Everyday** | Job-search experience | Home, Jobs, Applications, Companies, Profile (new alerts and notifications on Home); notification preferences, connections and account in Settings | Primary navigation and account menu |
| **2 · Operations** | System management | Integrations and their sync controls, Gmail sync, backups, system schedules, run history, sources, system health | Self-hosted: Settings → Operations. SaaS: admin only (users see only their own connections) |
| **3 · Advanced** | Power-user configuration | Match weights, scoring rules, discovery controls, advanced preferences | Self-hosted: Settings → Advanced. SaaS: scoring rules admin-only; user-level advanced preferences under Settings → Advanced |

Principles that follow from the walkthrough:

1. **Journeys drive the structure.** Navigation supports onboarding, profile, discovery, saved jobs, applications, alerts, preferences and account (PRD-UX-003).
2. **Nothing is dropped to simplify.** Access is simplified, not capability; every current capability has a place (§4).
3. **Distinct actions, distinct names** (PRD-UX-011): *Browse jobs* explores jobs already in JobRadar (search and filters); *Run discovery* fetches new jobs from configured sources now; *Refresh* re-checks configured sources for updates; *Alerts* are scheduled deliveries; *Find companies* discovers employers.
4. **Bands first, numbers second** (PRD-MATCH-012): Strong / Good / Partial with the factors behind them; missing requirements are told apart from ones not yet verified in the profile (PRD-MATCH-006).
5. **Home is for action** (PRD-UX-013), and the **review queue holds only human decisions** (PRD-UX-014).
6. **Per-user geography.** Eligibility labels use the user's own countries and work authorization ("Remote — open to your country"), never a fixed country (PRD-GEO-004).
7. **Gmail-derived jobs appear in Jobs** like any other source (self-hosted); the sync controls stay in Operations.
8. **Telegram is first-class**: every Everyday capability, including discovery, browsing, applications, profile actions, alerts and company sources, works in the bot (PRD-TELEGRAM-005, PRD-TELEGRAM-006).
9. **Visual direction** is fixed by DEC-08 (§6).

### 2.2 Personal notifications vs system operations (Amit, 6 Dec 2026, DEC-10.6)

Both involve schedules, but they are different features and are never merged (PRD-UX-015). A scheduled job-discovery run is a system operation; an alert about a newly discovered job is a personal notification.

| Concern | Where | Layer |
|---|---|---|
| Consuming alerts: new alerts, important notifications, items needing attention | Home (and the review queue for decisions) | Everyday |
| Configuring alerts: preferences, channels, frequency, delivery rules, digest times, quiet hours | Settings → Notifications (SCR-18, SCR-20) | Everyday (settings) |
| Scheduling discovery runs, execution schedules and system jobs | Operations → Schedules (self-hosted owner; SaaS admin) | Operations |
| Delivering and acting on alerts on the phone | Telegram (`/today`, inline actions; `/alerts`, `/digest` for preferences) | Everyday |

## 3. Screen catalogue

Navigation key: **N** = primary nav item, **O** = onboarding, **P** = public, **A** = admin, **S** = sub-screen.

| Id | Screen | Type | Route (proposed) | User question | Main APIs | Modes |
|---|---|---|---|---|---|---|
| SCR-01 | Landing page | P | `/` (static site) | What is this, is it safe, what does it cost? | `API-AUTH-23` | SaaS |
| SCR-02 | Sign up / sign in / verify / reset | P | `/auth/*` | How do I get in? | `API-AUTH-01..09` | Both (self-hosted: sign-in only) |
| SCR-03 | Onboarding welcome and progress | O | `/start` | What will setup involve? | `API-AUTH-11` | Both |
| SCR-04 | Resume upload and consent | O | `/start/resume` | Can I trust you with my resume? | `API-RES-01`, `API-RES-03`, `API-AUTH-16` | Both |
| SCR-05 | Profile review | O / S | `/start/profile`, `/profile/details` | Did you understand me correctly? | `API-PRO-*`, `API-RES-07` | Both |
| SCR-06 | Role families | O / S | `/start/roles`, `/profile/roles` | Which jobs should I be shown? | `API-ROLE-*` | Both |
| SCR-07 | Locations and remote | O / S | `/start/locations`, `/profile/locations` | Where can and will I work? | `API-PREF-02`, `API-PREF-10` | Both |
| SCR-08 | Salary and job type | O / S | `/start/salary`, `/profile/salary` | What is my floor? | `API-PREF-03` | Both |
| SCR-09 | Home | N | `/home` | What's new, and what needs my action? | `API-JOB-01`, `API-JOB-10`, `API-NOTIF-01` | Both |
| SCR-10 | Jobs (feed + search) | N | `/jobs` | Which jobs are worth my time? | `API-JOB-02..04` | Both |
| SCR-11 | Role sections | S (within SCR-10) | `/jobs?section=<family>` | Jobs for one target role | `API-JOB-01`, `API-JOB-02` | Both |
| SCR-12 | Grouping view | S (within SCR-10) | `/jobs?group=country,salary_band` | How do jobs split by place and pay? | `API-JOB-02`, `API-JOB-03` | Both |
| SCR-13 | Job detail | S | `/jobs/:id` | Is this job right for me, and how do I apply? | `API-JOB-05`, `API-MATCH-01`, `API-JOB-06..09`, `API-JOB-12` | Both |
| SCR-14 | Employer page | S | `/employers/:id` | What do I know about this employer? | `API-EMP-02..04`, `API-PREF-07`, `API-PREF-08` | Both |
| SCR-15 | Saved jobs | S (Jobs tab) | `/jobs/saved` | What did I shortlist? | `API-JOB-11` | Both |
| SCR-16 | Applications | N | `/applications` | Where am I in each process? | `API-APP-*` | Both |
| SCR-17 | Saved searches | S (Jobs) | `/jobs/searches` | Can I reuse this view? | `API-SRCH-01..06` | Both |
| SCR-18 | Digest and alert delivery rules | S (Settings → Notifications) | `/settings/notifications/delivery` | When and how often do I get alerts? | `API-SRCH-07..14` | Both |
| SCR-19 | Telegram | S (Settings → Connections) | `/settings/connections/telegram` | How do I get alerts on my phone? | `API-TG-01..05` | Both (self-hosted: own bot setup) |
| SCR-20 | Notification settings | S (Settings → Notifications) | `/settings/notifications` | What will you send me, where, how often? | `API-PREF-04`, `API-PREF-05`, `API-NOTIF-*` | Both |
| SCR-21 | Resumes | S (Profile) | `/profile/resumes` | Which resume is in use? | `API-RES-02..08` | Both (+ tailored materials self-hosted) |
| SCR-22 | Account, privacy and security | N (Settings) | `/settings/account` | How do I control my account and data? | `API-AUTH-10..21` | Both (subset self-hosted) |
| SCR-23 | Plan and usage | S (Settings) | `/settings/plan` | What does my plan include, how much have I used? | `API-AUTH-22`, `API-AUTH-23` | SaaS (self-hosted shows "unlimited") |
| SCR-24 | Help and support | S (Settings, footer) | `/help` | How do I…? / Something's wrong | — | Both |
| SCR-25 | Admin home | A | `/admin` | Is the platform healthy? | `API-OPS-03`, `API-OPS-06` | Both (owner = admin) |
| SCR-26 | Admin: employers and suggestions | A | `/admin/employers` | Which employers should we add or merge? | `API-ADM-01..05` | Both |
| SCR-27 | Admin: sources and permissions | A | `/admin/sources` | Which sources are approved and healthy? | `API-ADM-06..10`, `API-OPS-03..05` | Both |
| SCR-28 | Admin: tasks, job reports, dedupe | A | `/admin/operations` | What needs fixing? | `API-OPS-06..15` | Both |
| SCR-29 | Companies | N | `/companies` | Which companies am I tracking, and where are they hiring? | `API-EMP-01..05`, `API-PREF-07`, `API-PREF-08` | Both |
| SCR-30 | Review queue | S (Home) | `/home/review` | What needs my decision? | `API-NOTIF-01` | Both |

`/profile` (Profile nav item) is a hub linking SCR-05..SCR-08 and SCR-21 and the profile version history. Company follow/block lives in Companies (SCR-29). In self-hosted mode the admin screens SCR-25..SCR-28 form Settings → Operations, where Gmail sync, backups and system schedules are added.

## 4. Navigation

```mermaid
flowchart TB
    subgraph L1["Layer 1 · Everyday (primary navigation, PRD-UX-003)"]
        H[Home<br/>SCR-09, 30]
        J[Jobs<br/>SCR-10..13, 15, 17]
        A[Applications<br/>SCR-16]
        C[Companies<br/>SCR-29, 14]
        P[Profile<br/>SCR-05..08, 21]
    end
    S[Settings - account menu<br/>SCR-18..20, 22..24]
    subgraph L2["Layer 2 · Operations"]
        OPS[Integrations, Gmail sync, backups,<br/>schedules, runs, sources, health<br/>SCR-25..28]
    end
    subgraph L3["Layer 3 · Advanced"]
        ADV[Match weights, scoring rules,<br/>discovery controls]
    end
    S -.-> OPS
    S -.-> ADV
```

Mobile: bottom bar with Home, Jobs, Applications, Companies, Profile; Settings under the avatar menu. Keyboard shortcuts (one key per nav item in `nav.ts`) are kept and remapped, with a visible shortcut sheet.

Current → v2 mapping:

| Current (Dec 2026) | v2 |
|---|---|
| Overview | Home (action page, PRD-UX-013) with the review queue |
| Discover (`/jobs`) | Jobs (Browse jobs; Run discovery and Refresh in the toolbar) |
| Applications (+ inbox of Gmail suggestions) | Applications (Gmail suggestions appear in the review queue as "Needs my decision", self-hosted) |
| Automation (schedules, runs) | Discovery-run schedules, system jobs and runs → Operations → Schedules; alert preferences and digest timing → Settings → Notifications; new alerts and upcoming activities on Home |
| Resume Studio | Profile → Resumes and profile editor; tailored materials on job detail (self-hosted) |
| Companies | Companies (follow, block, explore, add, discovered); registry maintenance → Operations |
| Settings (7 sections) | Settings: Account and privacy, Plan, Appearance, Notifications (preferences, channels, frequency, delivery rules), Connections (Telegram), Operations (self-hosted: Gmail, backups, integrations, runs, sources, health), Advanced (weights, scoring rules, discovery controls) |

Capability placement for operations (nothing is dropped; PRD-UX-012, TC-UX-11):

| Capability today | Self-hosted (personal edition) | SaaS |
|---|---|---|
| Run history and run details | Settings → Operations → Runs | Admin → Operations (SCR-28) |
| System schedules (backup, Gmail sync, company discovery) | Settings → Operations → Schedules | Admin → Operations (no Gmail) |
| Gmail sync controls and integrations | Settings → Operations → Integrations | Not offered (DEC-12); Telegram link in Settings → Connections |
| Source health and permissions | Settings → Operations → Sources | Admin → Sources (SCR-27) |
| Backups and restore | Settings → Operations → Backups (plus CLI) | Platform operations, not in the app |
| Employer registry maintenance and discovery review | Settings → Operations → Employers | Admin → Employers (SCR-26) |
| Scoring weights and rules | Settings → Advanced → Matching | Not user-editable; versioned by the platform (PRD-MATCH-010) |
| Discovery controls (company discovery settings, source preferences) | Settings → Advanced → Discovery | Admin |
| Run discovery / Refresh | Jobs toolbar and Home | Jobs toolbar and Home, within plan quota (PRD-SCHED-004) |

This structure follows the walkthrough answers (UI_REVIEW_PREP Q1, Q5, Q7, Q8, Q10). Notification placement was decided by Amit on 6 Dec 2026 (§2.2); placement of Connections inside Settings can change at design review.

## 5. Key screen behaviours

### SCR-09 Home
An action page, not an analytics dashboard (PRD-UX-013). Blocks in order: review queue summary (count per category) → new alerts and important notifications → new jobs since the last visit → strong and good matches → applications needing attention with their status → problems (failed integrations or source sync) → upcoming scheduled activities. Each item links to its screen or action. Charts and history live elsewhere.

### SCR-30 Review queue
Only items that need a human (PRD-UX-014), in four categories: **Needs my decision** (Gmail-suggested status changes, profile changes from a new resume, discovered companies to follow), **Needs verification** (eligibility unclear, possible duplicates, incomplete job information), **System issue** (an integration or source needing the user's action, e.g. Gmail sign-in expired), **Awaiting external response** (applications waiting on an employer past a threshold). Routine notifications (digest sent, run finished) never appear here.

### SCR-29 Companies
Tabs: Following, Discovered, Blocked, All. Each company shows hiring locations, open roles and job count, careers page link and data freshness. Actions: follow, block, add (name + careers URL), Find companies. The words used match one state each ("Blocked" everywhere).

### SCR-10 Jobs
- Top: section tabs = approved role families in priority order + "All"; each shows new/strong counts.
- Toolbar: search box (typo-tolerant), filter button (facets per PRD-DISC-005), group-by selector (one or two dimensions), sort (rank, newest, salary), view toggle (list/compact).
- Toolbar actions: **Run discovery** and **Refresh** (with progress), distinct from the search box.
- Card: title, employer, location(s) + remote scope chip worded for the user's own countries ("Remote — open to your country", "Remote — US only", "Remote — scope not stated"), salary from the shared formatter (original amount, currency and pay period first; conversion labelled, PRD-SALARY-009), band chip (Strong/Good/Partial; number shown as secondary text), a separate eligibility chip (shown when there is an issue or it is unknown), freshness ("verified 3 h ago"), "Also posted N more times" when the job has duplicate postings (PRD-JOB-012), actions (save, dismiss, applied).
- Grouped view: collapsible groups with counts, e.g. "Netherlands (14) → €90–110k (5), Not disclosed (6)".
- States: loading skeleton; empty with reasons (no approved roles / filters too narrow / no coverage yet in selected countries); partial ("2 sources delayed; results may be incomplete").

### SCR-13 Job detail
Approved layout (DEC-10.8, PRD-UX-016):

- **Fixed header**, visible while scrolling and switching tabs: title, company, location and remote scope, salary (shared formatter), and two separate indicators: **Match** (band with top reasons: how closely the job fits the profile) and **Eligibility** (whether the stated mandatory criteria are met, with the reason when not). They are never combined into one score or status; a Strong match can show an eligibility issue. Then **Apply**, **Save** and **Track**.
- **Job details** (default tab): description, responsibilities, then the requirements and skills list where each item shows its match status (you have it / missing / not yet verified in your profile), then the match explanation (eligibility checklist, relevance with evidence coverage, preference fit), then facts (all locations, remote evidence quote, compensation components with conversion details, employment type, seniority), freshness, and every posting ("Also posted N more times", PRD-JOB-012). Requirements and match analysis are one view; nothing from the match explanation is dropped.
- **Company**: company information and hiring context (careers page, hiring locations, other open roles, follow/block).
- **Application**: resume and documents, application assistance (self-hosted edition only, DEC-12), application status and tracking. In SaaS it shows the resume used, status and tracking.
- Report a problem stays in the page footer. Never shows a "chance of getting hired" (AT-35).

### SCR-05 Profile review
Two columns on desktop: extracted fields (editable, confidence flags) and evidence snippets from the resume. Flagged items first. "Confirm profile" is disabled until required fields (at least one experience entry, ≥ 3 skills) exist.

### Telegram parity
Every primary action on SCR-09, SCR-10, SCR-13, SCR-15, SCR-16, SCR-18, SCR-20, SCR-29 and SCR-30 has a Telegram command or button; setup-heavy screens (SCR-04 upload works on Telegram too; SCR-05 review and SCR-06 role approval are web-first with a deep link) are documented in the parity registry (AT-32, [TELEGRAM_BOT_SPECIFICATION](../07-integrations/TELEGRAM_BOT_SPECIFICATION.md)).

## 6. Design system

Builds on the existing implementation (React 19, Tailwind v4, Radix primitives, Lucide icons, Sonner toasts) and [docs/DESIGN_SYSTEM.md](../../DESIGN_SYSTEM.md).

| Topic | Decision |
|---|---|
| Typography | Inter Variable (current); tabular numbers for salaries and counts; type scale 12/14/16/20/24/32 |
| Themes | Dark-first (DEC-08): dark is the default and the design reference; light stays available as an option; contrast ≥ 4.5:1 text, ≥ 3:1 UI elements in both themes |
| Colour semantics | Band strong/good/partial/weak; status info/success/warning/danger; never colour alone (icons + text) |
| Density | Comfortable default, compact option for the job list |
| Motion | Transitions ≤ 200 ms for state changes only; none under `prefers-reduced-motion` (PRD-UX-007) |
| Components | Card, chip, badge, tabs, data table, side panel, dialog, toast, skeleton, empty state, stepper (onboarding), facet panel |
| Copy | Plain words; numbers with units and dates; unknowns stated ("Salary not disclosed", "Remote scope unknown") |
| Accessibility | WCAG 2.2 AA; axe 0 violations (current CI check kept); focus visible; skip link; labelled form errors; touch targets ≥ 44 px |
| Responsive | 360 / 768 / 1024 / 1440 px breakpoints, no horizontal scroll (PRD-UX-006) |

**Visual direction (decided 6 Dec 2026, DEC-08, Confirmed):** premium, modern and dark-first, with strong typography, a consistent design system, restrained motion used only where it aids understanding, and subtle depth from layered surfaces and shadows. No heavy or decorative 3D. Clarity and speed come first. This replaces the 1 Dec 2026 "3D-motion, multilayer" direction and matches PRD-UX-007 and PRD-UX-010.

## 7. Content and empty states (examples)

| Situation | Message |
|---|---|
| No approved roles | "Pick at least one target role so we know which jobs to show you." → button to SCR-06 |
| Filters return nothing | "No jobs match all these filters. Remove 'Switzerland' to see 12 more." |
| Coverage gap | "We don't monitor many employers in Portugal yet. Suggest an employer." |
| Source delayed | "Some job updates are delayed (2 sources). Last full refresh 7 h ago." |
| Quota reached | "You've used today's 3 searches. More tomorrow at 00:00 your time, or upgrade." |
