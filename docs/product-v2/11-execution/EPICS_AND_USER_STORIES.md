# Epics and User Stories

> Merges the brief's `ENGINEERING_BACKLOG.md` story layer (engineering tasks per phase are in [IMPLEMENTATION_ROADMAP](IMPLEMENTATION_ROADMAP.md)). Each story lists the requirements that make it testable; acceptance is defined by those requirements' tests. Story format: *As a … I want … so that …*.

<!-- GENERATED:STORIES:BEGIN -->
### E0 Deployment modes

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-001 | As the self-hosted owner, I want JobRadar to keep running on my Mac exactly as today after upgrades, so that my job search is never interrupted. | V2-1 | PRD-MODE-001, PRD-MODE-002, PRD-NFR-007 |
| US-002 | As the self-hosted owner, I want my existing jobs, applications and settings preserved by the upgrade, so that I lose no history. | V2-1 | PRD-MODE-003 |
| US-003 | As the self-hosted owner, I want Gmail sync, apply assist and tailored materials to keep working, so that I keep the features I use. | V2-1 | PRD-MODE-004 |
| US-004 | As the owner, I want the personal and SaaS editions cleanly separated and the brand configurable, so that SaaS users never see personal-only features and branding can change without code. | V2-1 | PRD-MODE-005, PRD-MODE-006 |

### E1 Accounts

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-010 | As a visitor, I want to sign up with my email and verify it, so that I have a private account. | V2-1 | PRD-AUTH-001, PRD-AUTH-002, PRD-AUTH-003 |
| US-011 | As a user, I want to sign in securely and stay signed in on my devices, so that access is easy but safe. | V2-1 | PRD-AUTH-004, PRD-AUTH-005 |
| US-012 | As a user who forgot my password, I want a reset link, so that I can regain access. | V2-1 | PRD-AUTH-006 |
| US-013 | As a user, I want to manage my name, timezone, country, password and sessions, so that the account fits me. | V2-1 | PRD-AUTH-007, PRD-AUTH-008 |
| US-014 | As a security-minded user, I want two-factor authentication or Google sign-in, so that my account is harder to take over. | V2-6 | PRD-AUTH-009 |
| US-015 | As a user, I want certainty that nobody else can see my data, so that I can trust JobRadar with my resume. | V2-1 | PRD-ACCT-001, PRD-SEC-001 |
| US-016 | As a user, I want to download all my data, so that I control it. | V2-5 | PRD-ACCT-002 |
| US-017 | As a user, I want to delete my account and data, so that nothing remains when I leave. | V2-5 | PRD-ACCT-003 |
| US-018 | As a user, I want important account actions recorded, so that suspicious activity can be investigated. | V2-1 | PRD-ACCT-004 |
| US-019 | As a user, I want to choose whether AI providers may process my resume, so that I decide about my data. | V2-1 | PRD-ACCT-005, PRD-PRIV-001 |

### E2 Resume

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-020 | As a job seeker, I want to upload my resume as PDF or Word, so that I don't type my profile by hand. | V2-3 | PRD-RESUME-001, PRD-RESUME-002, PRD-RESUME-004 |
| US-021 | As a job seeker, I want JobRadar to extract my experience, skills and education accurately, so that matching starts from facts. | V2-3 | PRD-RESUME-003, PRD-RESUME-005, PRD-RESUME-010 |
| US-022 | As a job seeker, I want uncertain extractions flagged, so that mistakes don't silently affect my matches. | V2-3 | PRD-RESUME-006 |
| US-023 | As a job seeker, I want my personal identifiers kept out of processing, so that my privacy is protected. | V2-3 | PRD-RESUME-007, PRD-PRIV-002 |
| US-024 | As a job seeker, I want to manage several resumes and update them, so that my profile stays current. | V2-3 | PRD-RESUME-008, PRD-RESUME-009 |

### E3 Profile

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-025 | As a job seeker, I want to see where each profile fact came from, so that I know what is verified. | V2-3 | PRD-PROFILE-001, PRD-PROFILE-002 |
| US-026 | As a job seeker, I want to correct and confirm my profile, so that matches reflect reality. | V2-3 | PRD-PROFILE-003, PRD-PROFILE-004, PRD-PROFILE-005, PRD-PROFILE-007 |

### E4 Roles

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-027 | As a job seeker, I want JobRadar to suggest role families I fit, with reasons, so that I discover roles I may not have searched for. | V2-3 | PRD-ROLE-001, PRD-ROLE-002 |
| US-028 | As a job seeker, I want to approve, reject and prioritize roles and titles, so that I stay in control of what I see. | V2-3 | PRD-ROLE-003, PRD-ROLE-004 |
| US-029 | As a job seeker, I want jobs classified into role families, so that they appear in the right sections. | V2-2 | PRD-ROLE-005 |
| US-030 | As a job seeker, I want to see the search strategy behind each role, so that I understand and can adjust it. | V2-3 | PRD-ROLE-006 |

### E5 Preferences

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-031 | As a job seeker, I want to choose countries, cities, priorities and remote preferences, so that I see jobs where I want to work. | V2-3 | PRD-PREF-001, PRD-PREF-002, PRD-PREF-004, PRD-GEO-006 |
| US-032 | As a job seeker, I want to set a salary floor and decide about undisclosed salaries, so that pay fits my needs. | V2-3 | PRD-PREF-003 |
| US-033 | As a job seeker, I want to optionally state work authorization and sponsorship needs per country, so that eligibility is accurate. | V2-3 | PRD-PROFILE-006 |
| US-034 | As a job seeker, I want to follow or exclude employers, so that I see more of what I like and none of what I don't. | V2-4 | PRD-PREF-005 |
| US-035 | As a job seeker, I want preference changes to apply quickly, so that results update without waiting a day. | V2-3 | PRD-PREF-006 |
| US-036 | As an advanced user, I want to tune scoring weights, so that ranking reflects my priorities. | V2-4 | PRD-PREF-007 |

### E6 Geography

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-037 | As a job seeker, I want each job's location and remote scope stated precisely, so that I don't apply to roles I can't take. | V2-2 | PRD-GEO-001, PRD-GEO-002, PRD-GEO-003 |
| US-038 | As a job seeker, I want to know if I am eligible for a job's location, sponsorship and relocation, so that I prioritize realistic options. | V2-3 | PRD-GEO-004, PRD-GEO-005 |

### E7 Employers

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-040 | As a job seeker, I want JobRadar to know relevant employers worldwide without me listing them, so that I find companies I didn't know. | V2-2 | PRD-EMP-001 |
| US-041 | As an admin, I want new employers validated before activation, so that the registry stays accurate. | V2-2 | PRD-EMP-002, PRD-EMP-003 |
| US-042 | As a job seeker, I want to browse employers with their open jobs and data freshness, so that I can research companies. | V2-4 | PRD-EMP-004, PRD-EMP-006 |
| US-043 | As a job seeker, I want to suggest a missing employer, so that coverage improves. | V2-4 | PRD-EMP-005 |
| US-167 | As a job seeker, I want to follow, block, explore and add companies, so that company tracking is part of my job discovery. | V2-4 | PRD-EMP-007 |

### E8 Sources

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-044 | As an admin, I want each employer source configured with interval, adapter and health, so that collection is reliable. | V2-2 | PRD-SOURCE-001, PRD-SOURCE-005, PRD-SOURCE-006 |
| US-045 | As the operator, I want sources collected only when permitted, so that JobRadar respects terms and law. | V2-2 | PRD-SOURCE-002, PRD-COMP-001, PRD-COMP-003 |
| US-046 | As an admin, I want career portals and ATS changes detected, so that coverage survives employer changes. | V2-2 | PRD-SOURCE-003, PRD-SOURCE-004 |
| US-047 | As a job seeker, I want source failures never to hide open jobs, so that outages don't cost me opportunities. | V2-2 | PRD-SOURCE-007, PRD-SOURCE-008 |
| US-048 | As an admin, I want to see and act on source health, so that problems are fixed quickly. | V2-5 | PRD-SOURCE-009, PRD-SOURCE-011 |
| US-049 | As an employer or provider, I want attribution and limited republication, so that our content is used fairly. | V2-2 | PRD-SOURCE-010, PRD-COMP-002 |

### E9 Ingestion

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-050 | As the operator, I want one shared ingestion pipeline, so that cost scales with sources, not users. | V2-2 | PRD-JOB-001, PRD-JOB-002, PRD-JOB-003, PRD-JOB-010 |
| US-051 | As a job seeker, I want accurate posted, first-seen and verified dates and lifecycle, so that I trust a job is still open. | V2-2 | PRD-JOB-004, PRD-JOB-008 |
| US-052 | As a job seeker, I want duplicates merged but distinct jobs kept apart, so that the feed is clean and complete. | V2-2 | PRD-JOB-005, PRD-JOB-006, PRD-JOB-007, PRD-JOB-012 |
| US-053 | As a job seeker, I want to report wrong job information, so that it gets fixed. | V2-4 | PRD-JOB-009 |
| US-054 | As a job seeker, I want the apply link to go to the employer's official page, so that I apply safely. | V2-2 | PRD-JOB-011 |

### E10 Matching

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-060 | As a job seeker, I want to receive only jobs that fit my approved roles and preferences, so that I don't waste time. | V2-3 | PRD-MATCH-001, PRD-MATCH-011 |
| US-061 | As a job seeker, I want hard requirements (location, authorization, seniority) checked separately, so that ineligible jobs don't clutter my feed. | V2-3 | PRD-MATCH-002 |
| US-062 | As a job seeker, I want a relevance score that handles missing information honestly, so that scores are meaningful. | V2-3 | PRD-MATCH-003, PRD-MATCH-004, PRD-MATCH-005 |
| US-063 | As a job seeker, I want a clear explanation of matches and gaps, so that I decide quickly whether to apply. | V2-3 | PRD-MATCH-006, PRD-MATCH-007, PRD-MATCH-008, PRD-MATCH-012 |
| US-064 | As a job seeker, I want to see how a job's score changed over time, so that I understand updates. | V2-4 | PRD-MATCH-009 |
| US-065 | As the product team, I want scoring changes evaluated before release, so that quality never regresses silently. | V2-3 | PRD-MATCH-010 |

### E11 Salary

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-070 | As a job seeker, I want salaries normalized to annual USD with the original kept, so that I can compare across countries. | V2-2 | PRD-SALARY-001, PRD-SALARY-002, PRD-SALARY-003, PRD-SALARY-007, PRD-SALARY-010 |
| US-071 | As a job seeker, I want undisclosed salaries labelled, not hidden or invented, so that I see every option honestly. | V2-2 | PRD-SALARY-004, PRD-SALARY-005 |
| US-072 | As a job seeker, I want to filter, group and sort by salary, so that I find well-paid roles fast. | V2-4 | PRD-SALARY-006, PRD-SALARY-008, PRD-SALARY-009 |

### E12 Discovery UX

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-080 | As a job seeker, I want my feed organized into my role sections, so that I scan the roles I care about. | V2-4 | PRD-DISC-001, PRD-DISC-002 |
| US-081 | As a job seeker, I want to group a section by country and then salary (or the reverse), so that I compare markets. | V2-4 | PRD-DISC-003, PRD-DISC-004 |
| US-082 | As a job seeker, I want fast, combinable filters, so that I narrow results precisely. | V2-4 | PRD-DISC-005, PRD-DISC-006 |
| US-083 | As a job seeker, I want to save, dismiss and mark jobs seen, so that my list stays manageable. | V2-4 | PRD-DISC-007, PRD-DISC-011 |
| US-084 | As a job seeker, I want a complete job detail page, so that I can decide without opening five tabs. | V2-4 | PRD-DISC-008, PRD-UX-016 |
| US-085 | As a job seeker, I want to know when data is stale, so that I trust what I see. | V2-4 | PRD-DISC-009, PRD-OPS-004, PRD-NFR-004 |
| US-086 | As a job seeker, I want to search all jobs by keyword, so that I can look beyond my sections. | V2-4 | PRD-DISC-010 |

### E13 Automation

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-090 | As the operator, I want durable, idempotent background workflows, so that the system recovers from failures without duplicates. | V2-5 | PRD-SCHED-001, PRD-SCHED-002, PRD-SCHED-003, PRD-SCHED-007 |
| US-091 | As a job seeker, I want a Run discovery action, so that I see new jobs and matches immediately after changes. | V2-4 | PRD-SCHED-004 |
| US-092 | As a job seeker, I want daily or weekly digests at my local time, so that I review jobs on my schedule. | V2-5 | PRD-SCHED-005 |
| US-093 | As a job seeker, I want saved searches, so that I revisit specific filters quickly. | V2-4 | PRD-SCHED-006 |

### E14 Notifications

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-094 | As a job seeker, I want timely alerts without repeats, so that I act early and am not spammed. | V2-5 | PRD-NOTIF-001, PRD-NOTIF-002, PRD-NOTIF-003, PRD-NOTIF-006, PRD-NOTIF-007, PRD-NFR-003 |
| US-095 | As a job seeker, I want quiet hours, caps and pause, so that alerts respect my time. | V2-5 | PRD-NOTIF-004, PRD-NOTIF-005 |

### E15 Telegram

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-100 | As a job seeker, I want to use the official JobRadar bot without creating my own, so that setup takes a minute. | V2-5 | PRD-TELEGRAM-001, PRD-TELEGRAM-004, PRD-TELEGRAM-010 |
| US-101 | As a job seeker, I want to link and unlink Telegram securely, so that only I receive my jobs. | V2-5 | PRD-TELEGRAM-002, PRD-TELEGRAM-003, PRD-TELEGRAM-011 |
| US-102 | As a job seeker, I want to do everything important from Telegram, so that I can job-hunt from my phone. | V2-5 | PRD-TELEGRAM-005, PRD-TELEGRAM-006 |
| US-103 | As a job seeker, I want compact, complete job messages, so that I can judge a job inside Telegram. | V2-5 | PRD-TELEGRAM-007, PRD-TELEGRAM-008 |
| US-104 | As a job seeker, I want buttons that act once even if I tap twice, so that my tracker stays correct. | V2-5 | PRD-TELEGRAM-009 |

### E16 Applications

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-110 | As a job seeker, I want to save jobs and record applications, so that I know where I applied. | V2-4 | PRD-APP-001 |
| US-111 | As a job seeker, I want stages and outcomes with history, so that I track progress. | V2-4 | PRD-APP-002, PRD-APP-007 |
| US-112 | As a job seeker, I want notes and reminders, so that I follow up on time. | V2-4 | PRD-APP-003, PRD-APP-004 |
| US-113 | As a job seeker, I want a board and a table, so that I see my pipeline at a glance. | V2-4 | PRD-APP-005 |
| US-114 | As a job seeker, I want to submit applications myself on the employer's site, so that I stay in control. | V2-4 | PRD-APP-006 |

### E17 Security

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-120 | As a user, I want the service hardened against common attacks, so that my data stays safe. | V2-1 | PRD-SEC-002, PRD-SEC-003, PRD-SEC-004, PRD-SEC-005, PRD-SEC-006, PRD-SEC-007, PRD-SEC-008, PRD-SEC-009, PRD-SEC-010 |
| US-121 | As a user, I want data kept only as long as needed and never in logs, so that exposure is minimal. | V2-5 | PRD-PRIV-003, PRD-PRIV-004, PRD-PRIV-006 |
| US-122 | As the business, I want legal documents reviewed, so that we launch compliantly. | V2-6 | PRD-PRIV-005 |

### E18 Plans

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-130 | As the business, I want plans and entitlements, so that the service can be sustainable. | V2-6 | PRD-BILL-001, PRD-BILL-003, PRD-BILL-005 |
| US-131 | As a user, I want to see my plan, limits and usage, so that limits never surprise me. | V2-6 | PRD-BILL-002, PRD-UX-009 |
| US-132 | As a user, I want to upgrade with a secure checkout, so that I can unlock more. | Later | PRD-BILL-004 |
| US-133 | As a beta user, I want JobRadar free with clear fair-use limits, so that I can try it without paying. | V2-5 | PRD-BILL-006 |

### E19 Admin

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-140 | As an admin, I want to manage employers and suggestions, so that the registry grows with quality. | V2-5 | PRD-ADMIN-001 |
| US-141 | As an admin, I want to manage sources and permissions, so that collection is compliant. | V2-5 | PRD-ADMIN-002 |
| US-142 | As an admin, I want to retry or cancel failed tasks, so that I recover from incidents. | V2-5 | PRD-ADMIN-003 |
| US-143 | As an admin, I want to resolve reports and duplicates, so that data quality improves. | V2-5 | PRD-ADMIN-004 |
| US-144 | As a user, I want admin access to my data restricted and audited, so that staff can't snoop. | V2-5 | PRD-ADMIN-005 |

### E20 Operations

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-150 | As the operator, I want logs, metrics, alerts and SLOs, so that I know the service is healthy. | V2-5 | PRD-OPS-001, PRD-OPS-002, PRD-NFR-001, PRD-NFR-002 |
| US-151 | As the operator, I want tested backups, so that data survives disasters. | V2-6 | PRD-OPS-003, PRD-NFR-005 |
| US-152 | As the operator, I want an incident process, so that outages are handled well. | V2-6 | PRD-OPS-005 |
| US-153 | As the owner, I want every recurring cost tracked against my monthly ceiling, so that spending never surprises me. | V2-4 | PRD-OPS-006 |

### E21 Experience

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-160 | As a visitor, I want a clear landing page, so that I understand the product before signing up. | V2-6 | PRD-UX-001 |
| US-161 | As a new user, I want a short guided onboarding, so that I get value in minutes. | V2-4 | PRD-UX-002 |
| US-162 | As a user, I want simple navigation and clear states, so that the app never confuses me. | V2-4 | PRD-UX-003, PRD-UX-004, PRD-UX-007, PRD-UX-010, PRD-UX-011, PRD-UX-012, PRD-UX-015 |
| US-163 | As a user with any device or ability, I want an accessible, responsive app, so that I can use it anywhere. | V2-4 | PRD-UX-005, PRD-UX-006 |
| US-164 | As a user, I want help and a way to report problems, so that I get unstuck. | V2-6 | PRD-UX-008 |
| US-165 | As a user, I want Home to show what is new and what needs my action, so that I know where to start without visiting every section. | V2-4 | PRD-UX-013 |
| US-166 | As a user, I want one review queue of decisions that need me, separated by kind, so that routine notices do not bury real decisions. | V2-4 | PRD-UX-014 |

### E22 Quality

| ID | Story | Phase | Requirements |
|---|---|---|---|
| US-170 | As the team, I want every requirement tested and traced, so that releases are safe. | V2-1 | PRD-NFR-006 |

<!-- GENERATED:STORIES:END -->

## Definition of done (every story)

1. Requirements' tests exist and pass in both modes where applicable.
2. API changes reflected in the committed OpenAPI and generated TS types.
3. Web and Telegram behaviour covered (or documented web-only exception).
4. Audit events, metrics and logs added where the requirement asks.
5. Docs in `docs/product-v2/` updated if behaviour differs from this design.
