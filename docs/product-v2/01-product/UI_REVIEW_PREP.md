# UI Review Preparation (for the 15-minute walkthrough)

Status: **Prepared; reviewed by Amit 6 Dec 2026; walkthrough pending** (DEC-10). Inputs: the current web app as captured in the README screenshots (`docs/screenshots/*.png`, taken 2 Dec 2026 after the redesign, with sample data) and the SPA source (`frontend/src`). This is an expert review, not user research. The walkthrough validates which observations genuinely affect Amit's experience and priorities; it does not turn every observation into a task, and it does not block other documentation, architecture or planning work.

## 1. Agenda (15 minutes)

| Minutes | Topic | Screens |
|---|---|---|
| 0–2 | Which tasks do you do most, and where do you get stuck? | — |
| 2–6 | Scores and match explanations | Overview, Discover job detail, Settings → Match score |
| 6–9 | Navigation and the "Run search" idea | Shell, Automation |
| 9–12 | Companies and Resume Studio | Companies, Resume Studio |
| 12–15 | Confirm the proposed direction (six nav items, dark-first, plain words) | [INFORMATION_ARCHITECTURE](INFORMATION_ARCHITECTURE.md) §3–§4 |

### What the walkthrough must learn (Amit, 6 Dec 2026)

- What he uses most often.
- What he expects each screen and action to do.
- Where terminology or navigation causes confusion.
- Which capabilities must be kept.
- Which features are unnecessary or secondary, or belong somewhere else.

Implementation details are discussed only when they affect a product decision. The agenda stays as above.

## 2. Findings by area

Severity: **H** blocks understanding of a core task, **M** slows it, **L** polish.

### Navigation and information hierarchy

| # | Finding | Where | Sev |
|---|---|---|---|
| N1 | Seven top-level items. Overview and Discover both list jobs, with different counts ("All 6 in Discover" on Overview vs "Top matches 6 · New 9 · All 9" in Discover) | [overview](../../screenshots/overview.png), [discover](../../screenshots/discover.png) | M |
| N2 | "Run search" (top right, every page) runs the collection pipeline, while the search box next to it searches existing jobs. Two different meanings of "search" side by side | All screens | H |
| N3 | Automation mixes your job searches with system tasks (Nightly backup, Gmail sync, Company discovery). It is unclear which ones you are expected to manage | [automation](../../screenshots/automation.png) | M |
| N4 | "Recent searches" on Overview shows "Job search · Terminal · 10 kept · 0s" — "Terminal" (where it was started) and "kept" (jobs that passed filters) are internal words | Overview | M |

### Job discovery and match explanation

| # | Finding | Where | Sev |
|---|---|---|---|
| D1 | A job shows "78 · Good match" while the analysis says "Profile fit 100 · judged on 30 % of the evidence" and "Low evidence". It is hard to tell what 78 means and how much to trust it | Discover job detail | H |
| D2 | In "Why it matches", parts that could not be judged show an empty bar and "–", which reads like a zero score | Discover job detail | H |
| D3 | "Needs review" means "JobRadar couldn't confirm you can work there from India" (eligibility uncertain), but the tab label reads like a to-do list; the same label also marks invalid generated documents in Resume Studio | Discover tabs, Resume Studio | M |
| D4 | "Location fit", "Can you work there from India?" and values like "India OK / India likely" bake one country into the UI; SaaS needs per-user country wording (DEC-04) | Discover filters and detail, Settings | M (H for SaaS) |
| D5 | Salary formats vary: "$150k–190k" on cards, "$90k - $120k" on another card, "Not published" in key facts, with no currency conversion shown | Discover | L |
| D6 | "+1 similar" on a card is not explained (it groups near-duplicate listings) | Discover list | L |
| D7 | The detail splits into "Analysis / Description / Application & resume" tabs; the apply and track actions are on a different tab from the decision information | Discover job detail | M |

### Settings and forms

| # | Finding | Where | Sev |
|---|---|---|---|
| S1 | "Match score" asks you to tune numeric weights. The nested table shows "Skills — 30 % of the score" inside "Fit with your profile — 45 % of the score"; skills are really 30 % of the 45 %, so the label is misleading | [settings](../../screenshots/settings.png) | H |
| S2 | Search preferences, Notifications and Integrations sit beside scoring weights and Appearance with equal weight; the one-time setup items are mixed with daily ones | Settings | M |
| S3 | Saving weights "re-scores every open job right away" — no preview of what will change | Settings | L |

### Resume Studio and Companies

| # | Finding | Where | Sev |
|---|---|---|---|
| R1 | The starting point (the claim profile) can only be created with a terminal command shown in the page | [resume-studio](../../screenshots/resume-studio.png) | H |
| R2 | "Generated documents" filters "India / US / Letters" mix region and document type | Resume Studio | L |
| C1 | One state has three names: tab "Rejected", status "Blocked", description "Companies you turned down" | [companies](../../screenshots/companies.png) | M |
| C2 | The page title "Company intelligence" and the column "India: India hiring unknown" describe system data, not what you can do here | Companies | M |
| C3 | "Find companies" and "Add company" look like the same action; "Find" runs discovery, "Add" adds one by hand | Companies | L |

## 3. Questions for Amit

1. Which screen do you open first on a normal day, and what are you trying to find out?
2. When you see "78", what do you think it means? Would "Strong / Good / Partial" plus "what's missing" be clearer than a number? (D1, D2)
3. Did you expect "Run search" to search the jobs already in JobRadar, or to fetch new jobs? (N2)
4. Do you ever change the match weights? If not, can they move to an "Advanced" section? (S1)
5. Should Overview disappear into a "Home" that only shows what is new and what needs action? (N1)
6. Before reading the hint, what did you expect under "Needs review"? Would "Location unclear" be clearer? (D3)
7. Is it a problem that backups and Gmail sync appear next to your job searches? (N3)
8. For companies, what do you actually do: follow, block, or check where they hire? (C1–C3)
9. Would you create and edit your profile in the app instead of the YAML file and terminal? (R1)
10. Anything else that confused you that is not on this list?

## 4. SaaS lens (Amit, 6 Dec 2026)

The review is not only about fixing today's screens: the app is moving from a single-user tool to a multi-user, global SaaS. Each finding is also judged against these points, which trace to requirements:

| Consideration | Requirement |
|---|---|
| Country and work-eligibility wording comes from each user's settings, never one fixed country | PRD-GEO-004, PRD-PROFILE-006, PRD-UX-011 |
| Searching jobs, checking for new jobs and scheduled alerts are clearly different things | PRD-UX-011, PRD-SCHED-004, PRD-SCHED-005 |
| Match explanations make sense without knowing the scoring algorithm | PRD-MATCH-004, PRD-MATCH-006, PRD-MATCH-008 |
| Advanced configuration is kept apart from everyday work | PRD-UX-012 |
| The career profile is created and edited in the web app | PRD-PROFILE-001, PRD-PROFILE-003 |
| Navigation covers the whole journey: onboarding, profile, discovery, saved jobs, applications, preferences, account | PRD-UX-002, PRD-UX-003, [USER_JOURNEYS](USER_JOURNEYS.md) |
| Telegram stays consistent with the web app | PRD-TELEGRAM-006 |
| Operations (background runs, source health, backups) live in admin or an advanced area, still reachable | PRD-UX-012, PRD-ADMIN-001..005 |

## 5. Preliminary directions endorsed before the walkthrough

Amit named these as strong candidates for V2-4 on 6 Dec 2026. They are **preliminary design directions, not approved requirements**: the walkthrough and the SaaS PRD confirm or change them.

| Findings | Direction | Backlog |
|---|---|---|
| N2 | Separate fetching new jobs from searching existing jobs | EB-065 |
| D1, D2 | Scores that are understandable, explained and honest about how much evidence was available | EB-066 |
| S1 | Simpler match-score settings without misleading nested percentages | EB-067 |
| R1 | Create and manage the career profile in the app instead of the terminal | EB-038 |
| D4 | No country-specific assumptions; eligibility follows each user's preferences | EB-043 |
| N1, N3 | Simpler navigation; job-seeker work separate from system operations | EB-041, EB-068 |

## 6. Answers to the ten questions

Filled in during or right after the walkthrough.

| Q | Amit's answer | Findings affected |
|---|---|---|
| 1 | *(pending)* | N1 |
| 2 | *(pending)* | D1, D2 |
| 3 | *(pending)* | N2 |
| 4 | *(pending)* | S1, S3 |
| 5 | *(pending)* | N1 |
| 6 | *(pending)* | D3 |
| 7 | *(pending)* | N3 |
| 8 | *(pending)* | C1, C2, C3 |
| 9 | *(pending)* | R1 |
| 10 | *(pending)* | — |

## 7. Findings register

Each finding ends in one class: **Confirmed** (becomes or keeps a task), **Partially Confirmed** (task with the scope Amit agreed), **Rejected** (dropped, reason recorded) or **Requires Further Discussion** (no task yet). "Endorsed direction" means Amit named it on 6 Dec, before the walkthrough.

| Finding | Status | Requirement | Backlog | Acceptance / test |
|---|---|---|---|---|
| N1 | Endorsed direction; to classify | PRD-UX-003, PRD-UX-012 | EB-041 | TC-UX-03, TC-UX-11 |
| N2 | Endorsed direction; to classify | PRD-UX-011, PRD-SCHED-004, PRD-DISC-010 | EB-065 | TC-UX-10, AT-33 |
| N3 | Endorsed direction; to classify | PRD-UX-012 | EB-068 | TC-UX-11 |
| N4 | To classify | PRD-UX-011 | EB-065 (if confirmed) | TC-UX-10 |
| D1 | Endorsed direction; to classify | PRD-MATCH-004, PRD-MATCH-006, PRD-MATCH-008 | EB-066 | TC-MATCH-05, AT-35 |
| D2 | Endorsed direction; to classify | PRD-MATCH-004, PRD-MATCH-006 | EB-066 | TC-MATCH-07 |
| D3 | To classify | PRD-GEO-004, PRD-UX-011 | — | — |
| D4 | Endorsed direction; to classify | PRD-GEO-004, PRD-PROFILE-006, PRD-UX-011 | EB-043 | TC-UX-10, AT-17 |
| D5 | To classify | PRD-DISC-008 | — | — |
| D6 | To classify | PRD-DISC-002 | — | — |
| D7 | To classify | PRD-DISC-008 | — | — |
| S1 | Endorsed direction; to classify | PRD-UX-012, PRD-MATCH-010 | EB-067 | TC-UX-11 |
| S2 | To classify | PRD-UX-012 | — | — |
| S3 | To classify | PRD-MATCH-010 | EB-067 (if confirmed) | — |
| R1 | Endorsed direction; to classify | PRD-PROFILE-001, PRD-PROFILE-003 | EB-038 | AT-04, AT-06, TC-PRO-03 |
| R2 | To classify | — (self-hosted materials) | — | — |
| C1 | To classify | PRD-UX-011 | — | — |
| C2 | To classify | PRD-UX-012 | EB-068 (if confirmed) | TC-UX-11 |
| C3 | To classify | PRD-ADMIN-001 | — | — |

## 8. What happens with the answers

1. Record Amit's answers in §6.
2. Classify every finding in §7.
3. Update [INFORMATION_ARCHITECTURE](INFORMATION_ARCHITECTURE.md) §2–§5.
4. Update the UX items in the [ENGINEERING_BACKLOG](../11-execution/ENGINEERING_BACKLOG.md): Confirmed and Partially Confirmed findings become Ready; Rejected ones are removed.
5. Update the PRD and TDD only where a product or architecture requirement changes.
6. Keep §7 traceable from finding to requirement, task and acceptance test.

Findings are not implemented automatically. The visual direction is already decided (DEC-08: premium, dark-first, restrained motion, subtle depth, clear hierarchy, responsive, no heavy 3D).
