# Information Architecture and UX

Status: **Draft for owner review.** Requirements PRD-UX-001…009. This document also responds to Amit's feedback that the current UI is confusing (§2). Screen ids `SCR-*` are used across the [TRACEABILITY_MATRIX](../09-quality/TRACEABILITY_MATRIX.md).

## 1. UX goals

1. **One question per screen.** Each screen answers a single user question ("what's new for me?", "is this job right?", "where am I in my applications?").
2. **User words, not system words.** No "runs", "pipelines", "priority tiers", "scoring version" in user-facing navigation; those live in an admin or advanced area.
3. **Show why.** Every match shows eligibility, relevance and what is missing; unknowns are labelled, never hidden.
4. **Setup once, daily use anywhere.** Onboarding on the web; daily review on web or Telegram with the same actions.
5. **Honest states.** Loading, empty, error and partial data are designed for every screen (PRD-UX-004); no fake data.

## 2. What is confusing today (expert review, to validate with Amit)

Amit said the UI is "really bad" and some things are confusing, and asked to discuss it after all phases. The redesign merged on 2 Dec 2026 (PR #23) improved the look, so this review focuses on **structure and wording**. It is a heuristic review of the current SPA (`frontend/src/components/shell/nav.ts`, `features/*`), not user research; each point is a hypothesis to check with him. Per DEC-10 these, plus screen-by-screen findings, are prepared for a 15-minute walkthrough in [UI_REVIEW_PREP.md](UI_REVIEW_PREP.md); the walkthrough does not block other work. On 6 Dec 2026 Amit endorsed rows 1, 3, 6 and 9 (and the related findings N1–N3, D1, D2, D4, S1, R1) as **preliminary directions**; they become final only after the walkthrough classifies them (UI_REVIEW_PREP §7).

| # | Observation in the current UI | Why it may confuse | v2 proposal |
|---|---|---|---|
| 1 | Seven top-level items: Overview, Discover, Applications, Automation, Resume Studio, Companies, Settings | Too many peers; "Overview" vs "Discover" overlap (both show jobs) | Six items: Home, Jobs, Applications, Profile, Alerts, Settings (PRD-UX-003) |
| 2 | "Discover" label but `/jobs` URL; job list + detail + filters on one page | Label and URL disagree; dense page | Name it **Jobs**; sections across the top; detail opens in a side panel on desktop, full page on mobile |
| 3 | "Automation" shows schedules and run history (`automation/runs/:runId`) | Exposes the pipeline; a job seeker wants "when do I get alerts?", not run logs | **Alerts** page: schedule, channels, quiet hours, pause; run history moves to Settings → Advanced (self-hosted) or admin (SaaS) |
| 4 | "Resume Studio" holds resumes and tailored materials; profile facts live in a YAML file outside the UI | The user's profile is invisible and not editable in the app | **Profile**: resume(s), extracted profile, approved role families, locations, salary. Tailored materials stay on the job detail (self-hosted) |
| 5 | "Companies" mixes the employer registry, discovery review queue and personal follow/block decisions | Admin work and personal choices in one list | Personal follow/exclude on employer pages and in Profile → Employers; registry and discovery review move to admin (self-hosted: Settings → Sources) |
| 6 | Settings has "Match score" (weights) next to "Search preferences" | Users are asked to tune an algorithm | Preferences in plain terms in Profile; scoring weights become an advanced, self-hosted-only setting |
| 7 | Job detail tabs "Analysis / Description / Application & resume" | "Analysis" is vague | Single scroll: summary → why it matches → details → apply/track; description collapsible |
| 8 | Status badges like "Last search partly failed" in the shell | Alarming without context or action | Shell shows freshness ("Updated 2 h ago · 2 sources delayed"); failures with a next step appear only where relevant |
| 9 | Priority/eligibility terms (e.g., India eligibility, location tiers) shown as labels | Personal rules from code appear as product concepts | Replaced by per-user eligibility with explanation (CANONICAL_DEFINITIONS) |

### 2.1 Principles for the SaaS structure (Amit, 6 Dec 2026)

The goal is an intuitive structure that scales to many users in many countries, not only a better-looking version of today's screens.

1. **Journeys drive the structure.** Navigation must support the whole journey: onboarding, career profile, job discovery, saved jobs, applications, alerts and preferences, account. The section count follows from that; six is the current proposal (PRD-UX-003).
2. **Nothing is hidden to make the menu smaller.** Every current capability has a place (§4 capability placement); a capability is removed only if the walkthrough classes it as unnecessary.
3. **Job seeking and operations are separate.** Background runs, system tasks, source health, backups and the employer registry live in admin (SaaS) or Settings → Advanced/System (self-hosted), never in everyday screens (PRD-UX-012).
4. **Three distinct ideas, three distinct names.** *Search* looks through jobs already in JobRadar; *Check for new jobs* asks JobRadar to collect now; *Alerts* are scheduled deliveries. Proposed labels, to confirm in the walkthrough (Q3) (PRD-UX-011).
5. **Explanations without the algorithm.** Bands and plain reasons come first; how much evidence was available is stated; unknowns read "Not enough information", never 0 (PRD-MATCH-004, PRD-MATCH-006).
6. **Everyday choices separate from advanced tuning.** Preferences are set in plain terms; numeric weights live in Advanced.
7. **Per-user geography.** Eligibility labels use the user's own countries and work authorization ("Remote — open to your country"), never a fixed country (PRD-GEO-004).
8. **Profile in the app.** The career profile is created and edited on the web (PRD-PROFILE-003); Telegram offers the same core actions (PRD-TELEGRAM-006).
9. **Visual direction** is fixed by DEC-08 (§6).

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
| SCR-09 | Home | N | `/home` | What's new since I last looked? | `API-JOB-01`, `API-JOB-10`, `API-NOTIF-01` | Both |
| SCR-10 | Jobs (feed + search) | N | `/jobs` | Which jobs are worth my time? | `API-JOB-02..04` | Both |
| SCR-11 | Role sections | S (within SCR-10) | `/jobs?section=<family>` | Jobs for one target role | `API-JOB-01`, `API-JOB-02` | Both |
| SCR-12 | Grouping view | S (within SCR-10) | `/jobs?group=country,salary_band` | How do jobs split by place and pay? | `API-JOB-02`, `API-JOB-03` | Both |
| SCR-13 | Job detail | S | `/jobs/:id` | Is this job right for me, and how do I apply? | `API-JOB-05`, `API-MATCH-01`, `API-JOB-06..09`, `API-JOB-12` | Both |
| SCR-14 | Employer page | S | `/employers/:id` | What do I know about this employer? | `API-EMP-02..04`, `API-PREF-07`, `API-PREF-08` | Both |
| SCR-15 | Saved jobs | S (Jobs tab) | `/jobs/saved` | What did I shortlist? | `API-JOB-11` | Both |
| SCR-16 | Applications | N | `/applications` | Where am I in each process? | `API-APP-*` | Both |
| SCR-17 | Saved searches | S (Jobs) | `/jobs/searches` | Can I reuse this view? | `API-SRCH-01..06` | Both |
| SCR-18 | Alert schedules | S (Alerts) | `/alerts/schedules` | When do I get digests? | `API-SRCH-07..14` | Both |
| SCR-19 | Telegram | S (Alerts) | `/alerts/telegram` | How do I get alerts on my phone? | `API-TG-01..05` | Both (self-hosted: own bot setup) |
| SCR-20 | Alerts and notification settings | N | `/alerts` | What will you send me, where, how often? | `API-PREF-04`, `API-PREF-05`, `API-NOTIF-*` | Both (+ Gmail in self-hosted) |
| SCR-21 | Resumes | S (Profile) | `/profile/resumes` | Which resume is in use? | `API-RES-02..08` | Both (+ tailored materials self-hosted) |
| SCR-22 | Account, privacy and security | N (Settings) | `/settings/account` | How do I control my account and data? | `API-AUTH-10..21` | Both (subset self-hosted) |
| SCR-23 | Plan and usage | S (Settings) | `/settings/plan` | What does my plan include, how much have I used? | `API-AUTH-22`, `API-AUTH-23` | SaaS (self-hosted shows "unlimited") |
| SCR-24 | Help and support | S (Settings, footer) | `/help` | How do I…? / Something's wrong | — | Both |
| SCR-25 | Admin home | A | `/admin` | Is the platform healthy? | `API-OPS-03`, `API-OPS-06` | Both (owner = admin) |
| SCR-26 | Admin: employers and suggestions | A | `/admin/employers` | Which employers should we add or merge? | `API-ADM-01..05` | Both |
| SCR-27 | Admin: sources and permissions | A | `/admin/sources` | Which sources are approved and healthy? | `API-ADM-06..10`, `API-OPS-03..05` | Both |
| SCR-28 | Admin: tasks, job reports, dedupe | A | `/admin/operations` | What needs fixing? | `API-OPS-06..15` | Both |

`/profile` (Profile nav item) is a hub linking SCR-05..SCR-08 and SCR-21, plus employer follow/exclude preferences (`API-PREF-06..08`).

## 4. Navigation

```mermaid
flowchart TB
    subgraph Primary["Primary navigation (proposed, ≤ 6, PRD-UX-003)"]
        H[Home<br/>SCR-09]
        J[Jobs<br/>SCR-10..13, 15, 17]
        A[Applications<br/>SCR-16]
        P[Profile<br/>SCR-05..08, 21]
        AL[Alerts<br/>SCR-18..20]
        S[Settings<br/>SCR-22..24]
    end
    ADM[Admin - separate entry for admin role<br/>SCR-25..28]
    S -.-> ADM
    J --> E[Employer SCR-14]
```

Mobile: bottom bar with Home, Jobs, Applications, Alerts; Profile and Settings under an avatar menu. Keyboard navigation shortcuts exist today (one key per nav item in `nav.ts`); they are kept and remapped to the new items, with a visible shortcut sheet.

Current → v2 mapping:

| Current (Dec 2026) | v2 |
|---|---|
| Overview | Home |
| Discover (`/jobs`) | Jobs |
| Applications (+ inbox of Gmail suggestions) | Applications (Gmail suggestions as a filter, self-hosted) |
| Automation (schedules, runs) | Alerts (schedules); run history → Settings → Advanced (self-hosted) / admin |
| Resume Studio | Profile → Resumes; tailored materials on job detail (self-hosted) |
| Companies | Employer pages + Profile → Employers; registry → admin |
| Settings (7 sections) | Settings: Account & privacy, Plan, Appearance, Integrations (self-hosted: Telegram bot token, Gmail, apply assist), Advanced (self-hosted: scoring weights, runs) |

Capability placement for operations (nothing is dropped; PRD-UX-012, TC-UX-11):

| Capability today | Self-hosted (personal edition) | SaaS |
|---|---|---|
| Run history and run details | Settings → Advanced → Runs | Admin → Operations (SCR-28) |
| System schedules (backup, Gmail sync, company discovery) | Settings → Advanced → System tasks | Admin → Operations (no Gmail) |
| Source health and permissions | Settings → Advanced → Sources | Admin → Sources (SCR-27) |
| Backups and restore | Settings → Advanced → Backups (plus CLI) | Platform operations, not in the app |
| Employer registry and discovery review | Settings → Advanced → Employers | Admin → Employers (SCR-26) |
| Scoring weights | Settings → Advanced → Matching | Not user-editable; versioned by the platform (PRD-MATCH-010) |
| "Check for new jobs" | Jobs toolbar and Home | Jobs toolbar and Home, within plan quota (PRD-SCHED-004) |

The six-section structure is a proposal; the walkthrough (UI_REVIEW_PREP Q1, Q5, Q7) confirms it against what Amit actually uses.

## 5. Key screen behaviours

### SCR-10 Jobs
- Top: section tabs = approved role families in priority order + "All"; each shows new/strong counts.
- Toolbar: search box (typo-tolerant), filter button (facets per PRD-DISC-005), group-by selector (one or two dimensions), sort (rank, newest, salary), view toggle (list/compact).
- Card: title, employer, location(s) + remote scope chip worded for the user's own countries ("Remote — open to your country", "Remote — US only", "Remote — scope not stated"), salary (original + USD), band chip (strong/good/partial), freshness ("verified 3 h ago"), actions (save, dismiss, applied).
- Grouped view: collapsible groups with counts, e.g. "Netherlands (14) → €90–110k (5), Not disclosed (6)".
- States: loading skeleton; empty with reasons (no approved roles / filters too narrow / no coverage yet in selected countries); partial ("2 sources delayed; results may be incomplete").

### SCR-13 Job detail
Order: summary → **Why this matches** (eligibility checklist, relevance with matched and missing skills, preference fit) → details (all locations, remote evidence quote, compensation with components and FX date, employment type, seniority) → freshness and sources → Apply on employer site + Track → report a problem. Never shows a "chance of getting hired" (AT-35).

### SCR-05 Profile review
Two columns on desktop: extracted fields (editable, confidence flags) and evidence snippets from the resume. Flagged items first. "Confirm profile" is disabled until required fields (at least one experience entry, ≥ 3 skills) exist.

### Telegram parity
Every primary action on SCR-09, SCR-10, SCR-13, SCR-15, SCR-16, SCR-18, SCR-20 has a Telegram command or button; setup-heavy screens (SCR-04 upload works on Telegram too; SCR-05 review and SCR-06 role approval are web-first with a deep link) are documented in the parity registry (AT-32, [TELEGRAM_BOT_SPECIFICATION](../07-integrations/TELEGRAM_BOT_SPECIFICATION.md)).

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
