# UI Review Preparation (for the 15-minute walkthrough)

Status: **Prepared** (DEC-10, 6 Dec 2026). Inputs: the current web app as captured in the README screenshots (`docs/screenshots/*.png`, taken 2 Dec 2026 after the redesign, with sample data) and the SPA source (`frontend/src`). This is an expert review, not user research. The walkthrough confirms which of these points are what confuses Amit; it does not block other work.

## 1. Agenda (15 minutes)

| Minutes | Topic | Screens |
|---|---|---|
| 0–2 | Which tasks do you do most, and where do you get stuck? | — |
| 2–6 | Scores and match explanations | Overview, Discover job detail, Settings → Match score |
| 6–9 | Navigation and the "Run search" idea | Shell, Automation |
| 9–12 | Companies and Resume Studio | Companies, Resume Studio |
| 12–15 | Confirm the proposed direction (six nav items, dark-first, plain words) | [INFORMATION_ARCHITECTURE](INFORMATION_ARCHITECTURE.md) §3–§4 |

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

## 4. What happens with the answers

Confirmed findings become V2-4 tasks in the [ENGINEERING_BACKLOG](../11-execution/ENGINEERING_BACKLOG.md) (UX items) and refine [INFORMATION_ARCHITECTURE](INFORMATION_ARCHITECTURE.md) §2–§5. Points Amit does not find confusing are dropped. The visual direction is already decided (dark-first, restrained motion, DEC-08).
