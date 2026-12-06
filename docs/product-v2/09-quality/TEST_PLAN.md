# Test Plan — test case catalogue

> Strategy and levels: [QA_STRATEGY](QA_STRATEGY.md). Scenario-level acceptance: [ACCEPTANCE_CRITERIA](ACCEPTANCE_CRITERIA.md). The "Requirements" column is generated from the traceability source, so every case shows what it proves.
>
> **Kinds:** positive, negative, boundary, concurrency, failure. **Levels:** Unit, Integration, API contract, E2E, Migration, Security, Performance, Accessibility, Evaluation (golden sets), Static (analysis/scans), Manual.
>
> Existing v1 suites (555 test functions: 254 unit, 301 integration; 599 unit cases passed on 5 Dec 2026 in this assessment) remain and must keep passing in self-hosted mode (TC-MODE-04).

## Test case catalogue

<!-- GENERATED:CATALOG:BEGIN -->
#### MODE

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-MODE-01 | E2E | positive | Self-hosted smoke after upgrade: sign in with existing username/password, open Discover, run a search, receive a Telegram alert via polling, generate a tailored resume with a stubbed Ollama | PRD-MODE-001 |
| TC-MODE-02 | Integration | positive | Self-hosted mode starts with no SaaS-only configuration (no email provider, no object store, no secret manager) and `jobradar doctor` is all OK | PRD-MODE-001 |
| TC-MODE-03 | API contract | negative | SaaS-only endpoints return 404 not_available_in_mode in self-hosted and vice versa (registration, Gmail, apply assist) | PRD-MODE-002 |
| TC-MODE-04 | Integration | positive | Gmail sync, apply assist and materials tests (existing suites) pass unchanged in self-hosted mode on the v2 schema | PRD-MODE-004 |
| TC-MODE-05 | Performance | boundary | Self-hosted api + worker + PostgreSQL resident memory ≤ 2 GB with 50k jobs (LLM excluded) | PRD-NFR-007 |
| TC-MODE-06 | Integration | negative | In saas mode: Gmail/apply-assist/materials endpoints return 404 not_available_in_mode, onboarding and nav omit them, bot commands /gmail /assist /materials are absent, and no Google OAuth scope is configured | PRD-MODE-005 |
| TC-MODE-07 | Unit | positive | Changing JR_BRAND_* settings changes product name, support address and bot username in web, emails and bot texts without code changes | PRD-MODE-006 |

#### MIG

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-MIG-01 | Migration | positive | Upgrade 0010→head on the realistic self-hosted fixture dump; `db verify-v2` row-conservation checks all pass | PRD-MODE-003 |
| TC-MIG-02 | Migration | positive | Values preserved: owner password hash, Telegram chat id, application statuses mapped per CANONICAL §9 with event notes | PRD-MODE-003 |
| TC-MIG-03 | Migration | positive | Every revision 0011–0021 downgrades and re-upgrades with identical data checksums | PRD-MODE-003 |
| TC-MIG-04 | Migration | failure | Backfill mismatch (injected) aborts 0016 and leaves the database at 0015 | PRD-MODE-003 |
| TC-MIG-05 | Migration | boundary | Upgrade on an empty database (new SaaS) and on a database with 0 applications | PRD-MODE-003 |
| TC-MIG-06 | Migration | negative | `db upgrade` refuses without a verified backup < 24 h unless --i-have-a-backup | PRD-MODE-003 |
| TC-MIG-07 | Static | positive | Before 0022: grep/AST test proves no code reads dropped job columns | PRD-MODE-003 |

#### AUTH

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-AUTH-01 | API contract | positive | Register with valid data → 202, user pending_verification, consents stored | PRD-AUTH-001 |
| TC-AUTH-02 | API contract | negative | Register with 11-char, 129-char, breached or email-equal password → 422 with field details | PRD-AUTH-001 |
| TC-AUTH-03 | Integration | negative | Verify token: expired → 410 token_expired; reused → 410 token_used; tampered → 410 | PRD-AUTH-002 |
| TC-AUTH-04 | Security | negative | Registration/forgot-password responses for existing vs new email are identical in body and status; timing difference < 50 ms p95 | PRD-AUTH-003 |
| TC-AUTH-05 | API contract | boundary | 5 failed logins → 6th returns 429 with Retry-After; success after window | PRD-AUTH-004 |
| TC-AUTH-06 | Integration | positive | Session rotation on login and refresh; old id invalid; idle and absolute expiry enforced | PRD-AUTH-005 |
| TC-AUTH-07 | Integration | positive | Password reset revokes all sessions and sends a security email | PRD-AUTH-006 |
| TC-AUTH-08 | API contract | negative | Change password with wrong current password → 401; revoke other session → it gets 401 | PRD-AUTH-007 |
| TC-AUTH-09 | API contract | positive | PATCH /me timezone change moves next digest time | PRD-AUTH-008 |
| TC-AUTH-10 | Integration | positive | TOTP enrolment and login; Google OIDC login links to existing verified email account only after password confirmation | PRD-AUTH-009 |

#### ISO

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-ISO-01 | Integration | negative | For every user-scoped endpoint, user B requesting user A's resource id gets 404 (generated from the route table) | PRD-ACCT-001 |
| TC-ISO-02 | Integration | negative | List endpoints never return other users' rows (seed 3 users, compare sets) | PRD-ACCT-001 |
| TC-ISO-03 | Integration | negative | Telegram commands with another user's job ref or application ref act only within the caller's scope | PRD-ACCT-001 |
| TC-ISO-04 | Integration | negative | Resume file download by another user → 404; object key never exposed | PRD-RESUME-003 |
| TC-ISO-05 | Integration | negative | With the repository user filter removed (test hook), RLS still returns 0 foreign rows | PRD-SEC-001 |
| TC-ISO-06 | Integration | negative | Support role cannot read resumes, profile or application notes; admin reads are audited | PRD-ADMIN-005 |

#### ACCT

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-ACCT-01 | Integration | positive | Export archive contains all documented files, valid JSON, and only the requesting user's data | PRD-ACCT-002 |
| TC-ACCT-02 | Integration | positive | Deletion after grace: all U rows gone, resume objects 404, audit anonymised, Telegram final message sent | PRD-ACCT-003 |
| TC-ACCT-03 | Integration | positive | Cancel within grace restores account; second delete request is idempotent | PRD-ACCT-003 |

#### AUD

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-AUD-01 | Integration | positive | Each audited action writes exactly one audit row in the same transaction | PRD-ACCT-004 |
| TC-AUD-02 | Security | negative | Audit details never contain resume text, tokens, passwords or salary expectations (pattern scan) | PRD-ACCT-004 |

#### PRIV

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-PRIV-01 | Integration | negative | Without ai_processing consent no LLM call is made for the user; withdrawal stops future calls | PRD-ACCT-005, PRD-PRIV-001 |
| TC-PRIV-02 | Unit | negative | Profile builder discards email, phone, DOB, address, gender and nationality from extraction output | PRD-RESUME-007 |
| TC-PRIV-03 | Integration | positive | Authorization/sponsorship fields default unknown, can be cleared, and are excluded from exports to other users and from logs | PRD-PROFILE-006 |
| TC-PRIV-04 | Unit | negative | LLM cache key includes user id for private tasks; cross-user cache hit impossible | PRD-PRIV-002 |
| TC-PRIV-05 | Integration | positive | Retention task deletes/clears each class at its boundary (time-travel test) | PRD-PRIV-003 |
| TC-PRIV-06 | Unit | negative | Log redaction for emails, tokens, resume text samples (extends existing test_logging_redaction) | PRD-PRIV-004 |
| TC-PRIV-07 | Integration | negative | With no approved provider configured, SaaS extraction makes zero external AI calls and still produces a profile deterministically | PRD-PRIV-006 |

#### RES

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-RES-01 | API contract | positive | Upload valid PDF, DOCX and TXT → 202, status reaches extracted | PRD-RESUME-001 |
| TC-RES-02 | Security | negative | Reject: .pdf extension with EXE bytes, DOCX with macros, zip bomb, encrypted PDF, 11 pages, 5 MiB + 1 byte, EICAR test file | PRD-RESUME-002 |
| TC-RES-03 | Unit | boundary | Exactly 5 MiB and exactly 10 pages accepted | PRD-RESUME-002 |
| TC-RES-04 | Integration | positive | Status transitions visible via /resumes/{id} and /tasks/{id}; failure reason shown | PRD-RESUME-004 |
| TC-RES-05 | Unit | positive | Golden-set extraction: experience entries, dates, total experience with overlaps | PRD-RESUME-005 |
| TC-RES-06 | Unit | boundary | Date formats: month-year, year only, Present/Current, reversed ranges, future dates rejected | PRD-RESUME-005 |
| TC-RES-07 | Integration | positive | Low-confidence skills flagged and excluded from core skills until confirmed | PRD-RESUME-006 |
| TC-RES-08 | Unit | negative | LLM input has identifiers redacted; LLM output strings not found in source text are dropped | PRD-RESUME-007 |
| TC-RES-09 | API contract | boundary | Resume count limit per plan; primary uniqueness; delete primary picks none | PRD-RESUME-008 |
| TC-RES-10 | Integration | positive | New resume shows diff; confirmed facts unchanged until accepted | PRD-RESUME-009 |
| TC-RES-11 | Evaluation | positive | Golden-set metrics meet RESUME_INTELLIGENCE §8 targets | PRD-RESUME-010 |

#### PRO

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-PRO-01 | API contract | positive | GET /profile returns all sections with provenance | PRD-PROFILE-001 |
| TC-PRO-02 | Unit | positive | Provenance transitions: extracted → confirmed → edited (user_entered) | PRD-PROFILE-002 |
| TC-PRO-03 | API contract | positive | CRUD on skills/experience/education/certifications/projects | PRD-PROFILE-003 |
| TC-PRO-04 | Integration | negative | Removed skill not re-added after re-extraction | PRD-PROFILE-003 |
| TC-PRO-05 | Integration | positive | Confirm profile increments version and enqueues one rescore (debounced) | PRD-PROFILE-004 |
| TC-PRO-06 | API contract | concurrency | Two edits with the same If-Match: second gets 409 stale_revision | PRD-PROFILE-005 |
| TC-PRO-07 | E2E | positive | Create a profile from an uploaded resume entirely in the web app; accept one suggested change and reject another from a second resume; version history shows both; YAML export and re-import round-trip | PRD-PROFILE-007 |

#### ROLE

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-ROLE-01 | Unit | positive | Taxonomy seed loads; parent/child integrity; no duplicate normalized titles per family | PRD-ROLE-001 |
| TC-ROLE-02 | Unit | positive | Inference suggests multiple families for a backend+AI profile with reasons | PRD-ROLE-002 |
| TC-ROLE-03 | Unit | negative | Engineering Manager not auto-suggested without leadership evidence; caution text present | PRD-ROLE-002 |
| TC-ROLE-04 | API contract | negative | Onboarding cannot complete with zero approved families | PRD-ROLE-003 |
| TC-ROLE-05 | Integration | positive | Custom and excluded titles affect classification-based candidate selection for that user only | PRD-ROLE-004 |
| TC-ROLE-06 | Unit | positive | Classifier labelled set: precision/recall meet ROLE_TAXONOMY §5 targets | PRD-ROLE-005 |
| TC-ROLE-07 | Unit | negative | 'Sales Engineer', 'Support Engineer' never map to backend_engineering | PRD-ROLE-005 |
| TC-ROLE-08 | API contract | positive | Search strategy lists titles, synonyms, skills, exclusions per approved family | PRD-ROLE-006 |

#### PREF

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-PREF-01 | API contract | positive | PUT locations stores priorities/arrangements/relocation; invalid country → 422; > 30 items → 422 | PRD-PREF-001 |
| TC-PREF-02 | API contract | positive | Remote mode and excluded locations persisted and applied to eligibility | PRD-PREF-002 |
| TC-PREF-03 | API contract | boundary | Salary floor 0, negative (422), unknown currency (422), period variants | PRD-PREF-003 |
| TC-PREF-04 | API contract | positive | Employment types and freshness applied | PRD-PREF-004 |
| TC-PREF-05 | Integration | positive | Excluded employer's jobs absent from feed, digest and alerts | PRD-PREF-005 |

#### GEO

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-GEO-01 | Unit | positive | Remote scope extraction table (≥ 60 strings): worldwide, country, region, timezone, unknown | PRD-GEO-001 |
| TC-GEO-02 | Unit | negative | Restriction beats worldwide wording when both present | PRD-GEO-001 |
| TC-GEO-03 | Integration | negative | Remote with unknown scope never appears under 'Worldwide' filter | PRD-GEO-002 |
| TC-GEO-04 | Unit | positive | Location normalization: multi-location split, aliases (Bengaluru/Bangalore), ambiguous city → country null | PRD-GEO-003 |
| TC-GEO-05 | Unit | positive | geo_eligibility matrix per user country (IN, DE, US) incl. relocation | PRD-GEO-004 |
| TC-GEO-06 | Unit | positive | Sponsorship/relocation extraction offered / not offered / unknown | PRD-PROFILE-006, PRD-GEO-005 |
| TC-GEO-07 | Integration | positive | New user defaults: residence country enabled; priority-1 list pre-listed disabled; BD/PK not present by default but addable | PRD-GEO-006 |

#### EMP

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-EMP-01 | Integration | positive | Employer record stores provenance for each fact | PRD-EMP-001 |
| TC-EMP-02 | Integration | positive | Signal → candidate → identity validation → active only after review | PRD-EMP-002 |
| TC-EMP-03 | Unit | negative | Similar names without a shared key → merge candidate, not merge | PRD-EMP-003 |
| TC-EMP-04 | API contract | positive | Employer list/search/detail with counts and freshness | PRD-EMP-004 |
| TC-EMP-05 | API contract | boundary | 11th suggestion in a day → 429; unverified user → 403 | PRD-EMP-005 |
| TC-EMP-06 | Integration | positive | Manual-only employer labelled on its page | PRD-EMP-006 |
| TC-EMP-07 | E2E | positive | Follow, block, explore and add a company with a careers URL from the Companies screen; blocked company jobs disappear from Jobs; added company appears as validated (self-hosted) or as a pending suggestion (SaaS) | PRD-EMP-007 |

#### SRC

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-SRC-01 | Integration | positive | Register source: config validated by adapter schema; status under_review | PRD-SOURCE-001 |
| TC-SRC-02 | Integration | negative | Source with permission unknown/prohibited/manual_only (or needs_legal_review in saas mode) is never scheduled | PRD-SOURCE-002, PRD-COMP-001 |
| TC-SRC-03 | Integration | boundary | Permission review expiry pauses the source; warning 30 days before | PRD-SOURCE-002 |
| TC-SRC-04 | Unit | positive | ATS detection from URLs and embeds for each supported and unsupported provider | PRD-SOURCE-003 |
| TC-SRC-05 | Integration | positive | Board 404 twice → rediscovery; new ATS source proposed; old jobs not closed | PRD-SOURCE-004 |
| TC-SRC-06 | Unit | positive | Adapter fixture parse golden tests (each provider, incl. pagination) | PRD-SOURCE-005 |
| TC-SRC-07 | Unit | negative | parse never raises on fuzzed payloads (property test) | PRD-SOURCE-005 |
| TC-SRC-08 | Integration | positive | Scheduler respects refresh intervals and provider minimum spacing across 3 workers | PRD-SOURCE-006 |
| TC-SRC-09 | Integration | failure | Timeout, 500, 403, 429, malformed JSON, empty-suspect: no job leaves an open state | PRD-SOURCE-007 |
| TC-SRC-10 | Integration | failure | Error classification and backoff; blocked → paused immediately | PRD-SOURCE-008 |
| TC-SRC-11 | API contract | positive | Job detail lists sources, adapter versions and attribution text | PRD-SOURCE-010, PRD-COMP-002 |
| TC-SRC-12 | Integration | positive | Provider kill switch stops collection within one tick | PRD-SOURCE-011 |
| TC-SRC-13 | Unit | positive | robots.txt disallow blocks HTML fetch; allow does not change permission status | PRD-COMP-001 |

#### ING

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-ING-01 | Integration | positive | End-to-end pipeline from fixture payload to classified canonical job | PRD-JOB-001 |
| TC-ING-02 | Unit | negative | Records without title/employer/valid URL rejected with reasons | PRD-JOB-002 |
| TC-ING-03 | Integration | positive | Two users matching the same job → one job row, two job_match rows | PRD-JOB-003 |
| TC-ING-04 | Integration | positive | Unchanged re-sighting updates timestamps only; no match task enqueued | PRD-JOB-010 |

#### DEDUP

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-DEDUP-01 | Unit | positive | Same job via Greenhouse and aggregator with same apply URL → merged | PRD-JOB-005 |
| TC-DEDUP-02 | Unit | positive | Same requisition id on two sources of one employer → merged | PRD-JOB-005 |
| TC-DEDUP-03 | Unit | negative | Same title, different cities/requisitions → distinct | PRD-JOB-006 |
| TC-DEDUP-04 | Unit | negative | Seniority conflict or different employers → never candidate | PRD-JOB-006 |
| TC-DEDUP-05 | Integration | positive | Merge moves user saves/applications; split restores | PRD-JOB-007 |
| TC-DEDUP-06 | E2E | positive | Merged job shows 'Also posted 2 more times'; expanding lists each posting with source, link, location, first seen and last verified; each link opens | PRD-JOB-012 |
| TC-DEDUP-07 | Integration | negative | Same title in a different city is never labelled a duplicate; an unconfirmed fuzzy match is labelled 'Possible duplicate' with its reason and appears under Needs verification | PRD-JOB-012 |
| TC-DEDUP-08 | Integration | positive | v1 → v2 upgrade on a fixture with v1 title groups: no group becomes a merge; jobs in different cities stay separate jobs with their own locations | PRD-JOB-012 |

#### LIFE

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-LIFE-01 | Unit | positive | Timestamps set correctly (first seen once, verified only on official source) | PRD-JOB-004 |
| TC-LIFE-02 | Unit | positive | State machine transitions incl. reopened events | PRD-JOB-008 |
| TC-LIFE-03 | Unit | failure | Absence counted only from succeeded runs ≥ 12 h apart (property test over random run sequences) | PRD-SOURCE-007 |
| TC-LIFE-04 | Unit | positive | Expired by valid_through; closed by 404 single-job check | PRD-JOB-008 |

#### JOB

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-JOB-01 | Integration | positive | Job report → admin confirm → canonical job updated, reporter notified | PRD-JOB-009 |
| TC-JOB-02 | Unit | positive | apply_url_kind classification | PRD-JOB-011 |

#### MATCH

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-MATCH-01 | Integration | positive | Candidate selection returns only users with matching approved family + location/remote + not excluded | PRD-MATCH-001 |
| TC-MATCH-02 | Unit | positive | Eligibility rule table incl. unknowns | PRD-MATCH-002 |
| TC-MATCH-03 | Unit | positive | Relevance computation over known components with coverage | PRD-MATCH-003 |
| TC-MATCH-04 | Unit | boundary | All components unknown → relevance null, coverage 0, band weak, low evidence | PRD-MATCH-003 |
| TC-MATCH-05 | Unit | negative | Missing data never yields ineligible | PRD-MATCH-004 |
| TC-MATCH-06 | Integration | positive | Versions stored; history row appended only on change | PRD-MATCH-005 |
| TC-MATCH-07 | Unit | positive | Explanation lists matched, missing, uncertain, location and salary verdicts | PRD-MATCH-006 |
| TC-MATCH-08 | Integration | positive | Profile confirm → matches rescored within SLO in test harness | PRD-PROFILE-004 |
| TC-MATCH-09 | Integration | positive | Preference change recomputes eligibility/fit without relevance recompute | PRD-PREF-006 |
| TC-MATCH-16 | Unit | positive | Explanation separates missing requirements from unverified ones; band is the primary label and the number is rendered as secondary text | PRD-MATCH-006, PRD-MATCH-012 |
| TC-MATCH-17 | E2E | positive | A Strong match with an experience-requirement eligibility issue shows Match: Strong and Eligibility: issue with reason as two indicators on card, detail header and Telegram card | PRD-MATCH-012, PRD-UX-016 |
| TC-MATCH-10 | API contract | boundary | Weight override outside ±50 % → 422 | PRD-PREF-007 |
| TC-MATCH-11 | Unit | negative | Every explanation string resolves from template placeholders (no free text) | PRD-MATCH-007 |
| TC-MATCH-12 | Static | negative | Copy scan of UI strings, bot templates and API docs for probability wording | PRD-MATCH-008 |
| TC-MATCH-13 | API contract | positive | Score history endpoint | PRD-MATCH-009 |
| TC-MATCH-14 | Evaluation | positive | Golden set: ρ ≥ 0.6; strong recall ≥ 80 %; weak-as-strong ≤ 5 % | PRD-MATCH-010 |
| TC-MATCH-15 | Integration | negative | Ineligible jobs absent from feed/digest/alerts by default | PRD-MATCH-011 |

#### SAL

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-SAL-01 | Unit | positive | Parsing table ≥ 80 strings, 12 currencies, components, periods | PRD-SALARY-001 |
| TC-SAL-02 | Unit | positive | USD conversion uses the latest rate on/before first-seen date; stores rate/date/source | PRD-SALARY-002 |
| TC-SAL-03 | Unit | boundary | Peg currencies; missing FX → not_comparable with original shown | PRD-SALARY-002 |
| TC-SAL-04 | Unit | negative | Base and equity never summed; OTE stays total_cash | PRD-SALARY-003 |
| TC-SAL-05 | Integration | positive | Undisclosed salary → not_disclosed group, visible by default | PRD-SALARY-004 |
| TC-SAL-06 | Integration | negative | Estimated/inferred values hidden when flag off | PRD-SALARY-005 |
| TC-SAL-07 | API contract | positive | Salary band filter + group + sort | PRD-SALARY-006 |
| TC-SAL-08 | Integration | failure | FX fetch failure keeps last rates and raises stale-FX health event after 5 working days | PRD-SALARY-007 |
| TC-SAL-09 | Unit | positive | salary_status per floor currency/component | PRD-SALARY-008 |
| TC-SAL-10 | Unit | positive | Formatter table: range, fixed, min-only, max-only, each period, pay period unknown, currency not disclosed, not disclosed, negotiable, commission-based; source shown first, conversion labelled approximate; output identical for web and Telegram renderers | PRD-SALARY-009 |
| TC-SAL-11 | Unit | negative | Unknown period is never annualized for display; a converted value never appears without its conversion label; the original currency is always present | PRD-SALARY-009 |
| TC-SAL-12 | Unit | negative | '$150k' on a US-located job with no currency code → currency unknown, 'Currency not disclosed', no conversion; 'US$150k' and structured currency USD → USD; €, £, ₹ mapped | PRD-SALARY-010 |
| TC-SAL-13 | API contract | positive | Band, filter, sort and Telegram card use the same conversion (rate and date-time returned); each result carries basis=source\|converted; unknown currency never converted | PRD-SALARY-006 |
| TC-SAL-14 | Unit | negative | Unknown pay period or currency → not_comparable, labelled distinctly from below expectation; never fails eligibility; excluded from band comparisons and floor checks; still visible | PRD-SALARY-008 |

#### FEED

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-FEED-01 | API contract | positive | Sections follow approved family priority with counts | PRD-DISC-001 |
| TC-FEED-02 | Integration | positive | Multi-family job appears once in 'All' and once per section view | PRD-DISC-002 |
| TC-FEED-03 | API contract | positive | Two-level grouping country → salary band with independent cursors | PRD-DISC-003 |
| TC-FEED-04 | API contract | positive | Reverse view country → role | PRD-DISC-004 |
| TC-FEED-05 | Integration | positive | Facet AND/OR semantics and counts | PRD-DISC-005 |
| TC-FEED-06 | E2E | positive | Save/unsave/dismiss/undo from web and Telegram reflect in both | PRD-DISC-007 |
| TC-FEED-07 | E2E | positive | Job detail shows all required fields | PRD-DISC-008 |
| TC-FEED-08 | Integration | positive | Stale sources produce freshness notice and stale labels | PRD-DISC-009, PRD-OPS-004 |
| TC-FEED-09 | Integration | positive | Typo-tolerant search on titles/employers | PRD-DISC-010 |
| TC-FEED-10 | API contract | boundary | Bulk seen ≤ 200 ids; 201 → 422 | PRD-DISC-011 |

#### SCH

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-SCH-01 | Integration | positive | Default refresh intervals per provider kind | PRD-SOURCE-006 |
| TC-SCH-02 | Integration | boundary | Run-discovery quota per plan; second concurrent request → 409; priority refreshes coalesced per source | PRD-SCHED-004 |
| TC-SCH-03 | Unit | boundary | Digest next_run across DST changes in Europe/Berlin and America/New_York | PRD-SCHED-005 |
| TC-SCH-04 | API contract | positive | Schedule CRUD, pause/resume | PRD-SCHED-005 |
| TC-SCH-05 | API contract | positive | Saved search CRUD; duplicate name → 409 | PRD-SCHED-006 |

#### WRK

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-WRK-01 | Integration | positive | Task retries with backoff then dead-letter after max attempts | PRD-SCHED-001 |
| TC-WRK-02 | Integration | positive | Idempotency key prevents duplicate enqueue of non-terminal tasks | PRD-SCHED-001 |
| TC-WRK-03 | Integration | concurrency | Two schedulers/workers racing on the same source → one source_run (partial unique index) | PRD-SCHED-002 |
| TC-WRK-04 | Integration | concurrency | Concurrent digests for the same user/period → one notification | PRD-SCHED-002 |
| TC-WRK-05 | Integration | failure | Kill worker mid-task; lease expiry; task completes once; no duplicate side effects | PRD-SCHED-003 |
| TC-WRK-06 | Integration | concurrency | Per-host spacing enforced across processes | PRD-SCHED-007 |

#### NOT

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-NOT-01 | Integration | positive | Instant alert, daily digest, reminder created per preferences | PRD-NOTIF-001 |
| TC-NOT-02 | Integration | negative | Job alerted instantly is not repeated in the digest or next runs | PRD-NOTIF-002 |
| TC-NOT-03 | Integration | failure | Retry after timeout does not create a second notification row | PRD-NOTIF-003 |
| TC-NOT-04 | Unit | boundary | Quiet hours crossing midnight; cap reached → deferred to digest | PRD-NOTIF-004 |
| TC-NOT-05 | Integration | positive | Pause/resume; account messages bypass pause | PRD-NOTIF-004 |
| TC-NOT-06 | Integration | failure | Telegram 403 → suppressed + delivery=blocked + web banner | PRD-NOTIF-005 |
| TC-NOT-07 | API contract | positive | Inbox list and mark read | PRD-NOTIF-006 |
| TC-NOT-08 | Integration | positive | Email has List-Unsubscribe and text part; unsubscribe disables kind | PRD-NOTIF-007 |

#### TG

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-TG-01 | Security | negative | Bot token absent from DB rows, logs, API responses in SaaS mode | PRD-TELEGRAM-001 |
| TC-TG-02 | Integration | positive | Link flow end to end with fake Bot API | PRD-TELEGRAM-002 |
| TC-TG-03 | Integration | negative | Expired, reused, unknown, other-user-claimed tokens rejected generically; rate limit | PRD-TELEGRAM-002 |
| TC-TG-04 | Integration | positive | Relink replaces old link and notifies old chat; one active link per Telegram user | PRD-TELEGRAM-003 |
| TC-TG-05 | Integration | negative | Webhook without/with wrong secret → 401; duplicate update_id processed once | PRD-TELEGRAM-004 |
| TC-TG-06 | Integration | positive | Each v2 command happy path | PRD-TELEGRAM-005 |
| TC-TG-07 | Integration | negative | Each command with bad args returns usage help, no stack traces | PRD-TELEGRAM-005 |
| TC-TG-08 | Unit | positive | Job card renders all fields, escapes HTML, shows 'Not disclosed' and remote scope | PRD-TELEGRAM-007 |
| TC-TG-09 | Unit | boundary | Message ≤ 4,096 chars; digest pagination; rate limiter honours retry_after | PRD-TELEGRAM-008 |
| TC-TG-10 | Integration | concurrency | Double-tap callbacks change state once | PRD-TELEGRAM-009 |
| TC-TG-11 | Integration | negative | Group chat refused; stranger gets no data | PRD-TELEGRAM-010 |
| TC-TG-12 | Unit | positive | Parity registry: every capability has web + API + Telegram or documented exception | PRD-TELEGRAM-006 |
| TC-TG-13 | API contract | positive | Status, test message, pause, disconnect | PRD-TELEGRAM-011 |

#### APP

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-APP-01 | API contract | positive | Create application saved/applied with resume id | PRD-APP-001 |
| TC-APP-02 | Unit | positive | Stage/outcome transition rules | PRD-APP-002 |
| TC-APP-03 | Integration | positive | Every change writes an event with idempotency key | PRD-APP-002 |
| TC-APP-04 | API contract | positive | Notes, dates, cover letter ref, salary expectation (private) | PRD-APP-003 |
| TC-APP-05 | Integration | positive | Follow-up reminder fires once at due time in user's timezone | PRD-APP-004 |
| TC-APP-06 | E2E | positive | Board and table views; Telegram /apps and /stage | PRD-APP-005 |
| TC-APP-07 | Static | negative | No submit automation code paths reachable in SaaS mode | PRD-APP-006 |
| TC-APP-08 | Integration | positive | Application survives job closure and merge | PRD-APP-007 |

#### SEC

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-SEC-01 | Static | negative | Secret scanning (gitleaks) on repo and CI logs | PRD-SEC-002 |
| TC-SEC-02 | Integration | negative | Settings endpoint and errors never echo secrets | PRD-SEC-002 |
| TC-SEC-03 | Security | negative | CSRF: missing/mismatched token or foreign Origin → 403 | PRD-AUTH-005 |
| TC-SEC-04 | Unit | negative | SSRF: private IPs, DNS rebinding, redirects to metadata IP blocked (extends test_safe_fetch) | PRD-SEC-003 |
| TC-SEC-05 | Security | negative | XSS payloads in job title/description/employer render inert in web and Telegram | PRD-SEC-004 |
| TC-SEC-06 | Security | negative | SQLi payloads in all query params and filter fields (automated fuzz) | PRD-SEC-005 |
| TC-SEC-07 | API contract | positive | Security headers present | PRD-SEC-006 |
| TC-SEC-08 | Security | boundary | Rate limits per class including distributed attempts across IPs | PRD-AUTH-004, PRD-SEC-007 |
| TC-SEC-09 | Static | positive | pip-audit, npm audit, ruff S rules, Semgrep in CI | PRD-SEC-008 |
| TC-SEC-10 | Security | negative | Malicious documents (polyglot, XXE in DOCX, PDF JS) neutralized | PRD-RESUME-002 |
| TC-SEC-11 | Integration | positive | Resume object encrypted; plaintext never written to disk outside the scan sandbox | PRD-RESUME-003 |
| TC-SEC-12 | Security | negative | Bot token rotation procedure works without downtime | PRD-TELEGRAM-001 |
| TC-SEC-13 | Security | negative | Forged Telegram update with valid shape but wrong secret ignored | PRD-TELEGRAM-004 |
| TC-SEC-14 | Manual | negative | External penetration test report: no open critical/high | PRD-SEC-009 |
| TC-SEC-15 | Manual | positive | Auth security review report exists for the v1 auth code; all high/critical findings closed before registration endpoints merge | PRD-SEC-010 |

#### BILL

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-BILL-01 | Unit | positive | Plan limits table loads; self_hosted unlimited | PRD-BILL-001 |
| TC-BILL-02 | Integration | boundary | Usage counter increments only on success; limit → 429 quota_exceeded with reset time | PRD-SCHED-007, PRD-BILL-002, PRD-UX-009 |
| TC-BILL-03 | Static | negative | Import-linter: core modules do not import billing/plan names | PRD-BILL-003 |
| TC-BILL-04 | Integration | positive | Hosted checkout webhook updates subscription (later) | PRD-BILL-004 |
| TC-BILL-05 | Integration | positive | Free plan can export, delete, change password, receive account emails | PRD-BILL-005 |
| TC-BILL-06 | Integration | positive | Beta mode: all users on the beta plan, no checkout routes, limits identical for every user and visible in UI and bot | PRD-BILL-006 |

#### ADM

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-ADM-01 | E2E | positive | Admin employer create/edit/merge/suggestion review | PRD-ADMIN-001 |
| TC-ADM-02 | E2E | positive | Admin source register → permission review → active | PRD-ADMIN-002 |
| TC-ADM-03 | API contract | positive | Dead task retry/cancel | PRD-ADMIN-003 |
| TC-ADM-04 | API contract | positive | Job report and dedupe queues | PRD-ADMIN-004 |
| TC-ADM-05 | Security | negative | Non-admin → 403; admin write without re-auth → 403 reauth_required; audit rows | PRD-ADMIN-005 |

#### OPS

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-OPS-01 | Integration | positive | Source failure appears in admin health within one minute and raises an alert after threshold | PRD-SOURCE-009 |
| TC-OPS-02 | Integration | positive | Logs JSON with request/task ids; metrics endpoint exposes documented series | PRD-OPS-001 |
| TC-OPS-03 | Manual | positive | SLO dashboards and alert rules reviewed; synthetic probe running | PRD-OPS-002, PRD-NFR-001 |
| TC-OPS-04 | Integration | positive | Backup + restore drill to a fresh instance; data checksum matches; RTO measured | PRD-OPS-003, PRD-NFR-005 |
| TC-OPS-05 | Integration | positive | Freshness SLI computed from job and source tables | PRD-NFR-004 |
| TC-OPS-06 | Integration | positive | Monthly cost report sums cost_entry and metered usage per category; alerts at 50/80/100 % of the configured ceiling | PRD-OPS-006 |
| TC-OPS-07 | Integration | boundary | When the AI or email monthly limit is reached, further calls are queued or skipped with a visible notice instead of spending past the limit | PRD-OPS-006 |

#### REL

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-REL-01 | Manual | positive | Counsel sign-off recorded for privacy policy, terms, DPAs | PRD-PRIV-005 |
| TC-REL-02 | Manual | positive | Provider permission reviews for SaaS redistribution recorded and unexpired | PRD-COMP-003 |
| TC-REL-03 | Manual | positive | Incident runbook tabletop exercise completed | PRD-OPS-005 |
| TC-REL-04 | Static | positive | Coverage gate and traceability check (tools/validate_docs.py) pass | PRD-NFR-006 |

#### UX

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-UX-01 | E2E | positive | Landing page renders, links to sign-up/sign-in/pricing; no auth required; Lighthouse performance ≥ 90 | PRD-UX-001 |
| TC-UX-02 | Manual | positive | Moderated usability test with 5 job seekers: onboarding median < 10 min, no blocker | PRD-UX-002 |
| TC-UX-03 | E2E | positive | Navigation items and keyboard shortcuts | PRD-UX-003 |
| TC-UX-04 | E2E | positive | Each screen's loading, empty, error and partial states (mocked API) | PRD-UX-004 |
| TC-UX-05 | Accessibility | positive | axe 0 violations both themes; keyboard-only flows | PRD-UX-005 |
| TC-UX-06 | E2E | positive | Responsive screenshots at 360/768/1024/1440 | PRD-UX-006 |
| TC-UX-07 | E2E | positive | prefers-reduced-motion disables transitions | PRD-UX-007 |
| TC-UX-08 | E2E | positive | Help pages and report-a-problem include request id | PRD-UX-008 |
| TC-UX-09 | E2E | positive | First visit renders the dark theme by default; light theme selectable; axe 0 violations in both | PRD-UX-010 |
| TC-UX-10 | Unit | negative | Copy lint over UI strings and bot texts: no hard-coded country names in eligibility labels, no internal terms (pipeline, Terminal, kept), and the labels for search, check-for-new-jobs and alerts are distinct | PRD-UX-011 |
| TC-UX-11 | E2E | positive | Capability placement check: every route and action of the current app maps to a primary section, Advanced/System (self-hosted) or admin (SaaS); job-seeker navigation shows no operational items | PRD-UX-003, PRD-UX-012 |
| TC-UX-12 | E2E | positive | Home shows new jobs, strong/good matches, applications needing attention, review items, sync problems and upcoming schedules; each item navigates to its target; no analytics charts | PRD-UX-013 |
| TC-UX-13 | E2E | positive | Review queue groups items into the four categories; a routine notification (digest sent) never appears in it | PRD-UX-014 |
| TC-UX-14 | E2E | negative | Changing the digest time in Settings → Notifications leaves Operations → Schedules unchanged and vice versa; Home lists new alerts; no screen or bot command edits both | PRD-UX-015 |
| TC-UX-15 | E2E | positive | Job detail header (title, company, location, salary, band and eligibility, Apply/Save/Track) stays visible while switching tabs and scrolling at 360 and 1440 px; Job details shows each requirement with its match status and the match explanation | PRD-UX-016 |

#### PERF

| ID | Level | Kind | Scenario | Requirements |
|---|---|---|---|---|
| TC-PERF-01 | Performance | boundary | k6 load at 50 req/s with 10k users/300k jobs: feed/search p95 ≤ 800 ms | PRD-DISC-006, PRD-NFR-002 |
| TC-PERF-02 | Performance | boundary | Process 20k new jobs within 60 min on one worker | PRD-JOB-001 |
| TC-PERF-03 | Performance | boundary | Match latency p95 ≤ 30 min and alert p95 ≤ 15 min under modelled load | PRD-MATCH-001, PRD-NFR-003 |

<!-- GENERATED:CATALOG:END -->

## Execution schedule

| Suite | Trigger | Budget |
|---|---|---|
| Unit + static + contract | Every PR | ≤ 5 min |
| Integration (both modes) + migration fast path | Every PR | ≤ 15 min |
| E2E smoke (Journeys A, B, E) | Every PR | ≤ 10 min |
| E2E full, chaos workers (AT-29, AT-30), golden-set evaluations | Nightly | ≤ 60 min |
| Load (TC-PERF-*), ZAP baseline | Weekly on staging + before Gates 5 and 6 | — |
| Manual (pentest, usability, counsel, tabletop) | Per gate | — |
