# Release Gates

Status: **Proposed**. A gate passes only when **every** criterion below is met and the evidence is linked in the gate record (a markdown file under `docs/product-v2/gates/` created at gate time, or the PR that closes the phase). Severity rules for failing scenarios are in [ACCEPTANCE_CRITERIA](ACCEPTANCE_CRITERIA.md): any failing **S1** scenario fails the gate; **S2** needs the product owner's written waiver. Releases and their gates are listed in [PRD](../01-product/PRD.md) §32.

| Gate | Name | Required for | Phase(s) |
|---|---|---|---|
| Gate 1 | Foundation and isolation | R0 self-hosted v2 foundation | V2-1 |
| Gate 2 | Candidate intelligence quality | R1 private alpha | V2-3 |
| Gate 3 | Automation and delivery reliability | R2 private beta | V2-5 |
| Gate 4 | Source compliance and job data quality | R1 (partial: G4-1..G4-6), R2 (full) | V2-2 |
| Gate 5 | Security and privacy baseline | R2 private beta | V2-5 |
| Gate 6 | Public beta readiness | R3 public beta | V2-6 |

## Gate 1 — Foundation and isolation

| # | Criterion (pass/fail) | Evidence |
|---|---|---|
| G1-1 | All existing tests pass in both `JR_MODE=self_hosted` and `JR_MODE=saas` | CI run link |
| G1-2 | Migrations 0011–0014 upgrade and downgrade on the realistic self-hosted fixture with identical row counts and spot values (`db verify-v2` exit 0) | AT-27, TC-MIG-01..05 output |
| G1-3 | Amit's instance upgraded after a verified backup; `doctor` all OK; web login, Telegram bot (polling) and scheduled runs work unchanged for 48 h | AT-31 checklist, doctor output, Telegram run summaries |
| G1-4 | Cross-tenant suite: 0 failures with two synthetic users across every user-owned endpoint | AT-25, TC-ISO-01..03 |
| G1-5 | RLS enabled on every user-owned table that exists at this phase; app role has `NOBYPASSRLS` (checked by test querying `pg_class.relrowsecurity`) | TC-ISO-05 |
| G1-6 | No secrets or personal profile data in the repository (secret scan clean) | CI secret-scan job |
| G1-7 | Auth security review of the v1 auth code completed before SaaS registration endpoints merge; all high/critical findings closed (DEC-02) | TC-SEC-15, review report |
| G1-8 | Edition boundary holds: in `saas` mode Gmail, apply assist and materials are absent; in `self_hosted` mode they still work (DEC-12, [EDITIONS](../02-architecture/EDITIONS.md)) | TC-MODE-06, existing Gmail/apply-assist tests |

## Gate 2 — Candidate intelligence quality

| # | Criterion | Evidence |
|---|---|---|
| G2-1 | Resume golden set (60 synthetic resumes): skill F1 ≥ 0.85, experience-entry recall ≥ 0.9, total experience within ±6 months for ≥ 90 %, 0 identifiers stored in profile fields | TC-RES-11 report ([RESUME_INTELLIGENCE](../05-intelligence/RESUME_INTELLIGENCE.md) §8) |
| G2-2 | Title classification on 500 labelled titles: precision ≥ 0.92, recall ≥ 0.85 for the top 10 families | [ROLE_TAXONOMY](../05-intelligence/ROLE_TAXONOMY.md) evaluation report |
| G2-3 | Matching golden set (300 pairs): Spearman ρ ≥ 0.6; ≥ 80 % of "strong" pairs in band strong/good; ≤ 5 % of "weak" pairs in band strong | [JOB_MATCHING_ENGINE](../05-intelligence/JOB_MATCHING_ENGINE.md) evaluation report |
| G2-4 | AT-02..AT-08, AT-18, AT-33, AT-35 pass | CI |
| G2-5 | Upload attacks rejected (AT-03 corpus: oversize, encrypted, macro, zip bomb, polyglot, EICAR) with no parser crash | TC-RES-02, TC-SEC-10 |
| G2-6 | Without AI consent, extraction runs deterministically and still meets G2-1 skill F1 ≥ 0.75 | TC-PRIV-01 + golden report |
| G2-7 | Amit's self-hosted results: top 20 jobs reviewed by Amit, ≥ 15 judged relevant (comparable to v1) | Owner review note |

## Gate 3 — Automation and delivery reliability

| # | Criterion | Evidence |
|---|---|---|
| G3-1 | Worker chaos test: killing workers at random during 1,000 tasks leaves 0 lost and 0 duplicated side effects | AT-29, TC-WRK-* |
| G3-2 | Two schedulers and four workers running concurrently for 24 h of simulated schedules: 0 overlapping collections, 0 duplicate digests | AT-30 |
| G3-3 | Across 14 simulated days of runs, no job is delivered twice to the same user (instant + digest combined), except material changes per NOTIFICATION_SYSTEM §3 | AT-21 |
| G3-4 | Telegram webhook: redelivered updates and retried sends produce no duplicate messages in the test harness | AT-24, TC-TG-* |
| G3-5 | Telegram linking: expired, reused and foreign tokens rejected | AT-22, AT-23 |
| G3-6 | Web/Telegram parity registry check passes (every capability has both or a documented web-only reason) | AT-32 |
| G3-7 | Alert latency p95 ≤ 15 min and match latency p95 ≤ 30 min in a staging soak of 72 h | TC-PERF-03, dashboard export |
| G3-8 | Dead tasks during the soak: 0 unexplained | Admin task console export |

## Gate 4 — Source compliance and job data quality

| # | Criterion | Evidence |
|---|---|---|
| G4-1 | Every active source has a recorded permission review (`approved` or `restricted`) that is unexpired; no source collects without one | TC-SRC-02, SQL check |
| G4-2 | No adapter bypasses authentication, CAPTCHA or anti-bot controls; robots.txt is obeyed and never recorded as the permission basis | Code review checklist, TC-SRC-13 |
| G4-3 | Source-failure safety: simulated failures, partial pages and timeouts close 0 jobs | AT-12, TC-LIFE-* |
| G4-4 | Dedupe: AT-13 and AT-14 pass; false-merge rate 0 on the labelled duplicate set | TC-DEDUP-* |
| G4-5 | Salary: AT-15, AT-16 pass; 100 % of converted values show original amount, currency and FX date | TC-SAL-* |
| G4-6 | Geography: AT-17 passes; "remote" with unknown scope is never shown as worldwide | TC-GEO-* |
| G4-7 | **Full pass only:** every provider used for users other than the owner has a review that covers redistribution to third-party users, with counsel input recorded | TC-REL-02 |
| G4-8 | Admin source-health view shows failing sources within 15 min | AT-28 |

## Gate 5 — Security and privacy baseline

| # | Criterion | Evidence |
|---|---|---|
| G5-1 | AT-25 (isolation), AT-26 (deletion), AT-34 (export), AT-36 (abuse limits) pass | CI |
| G5-2 | Static analysis, dependency audit and container scan: 0 critical, 0 high unresolved | CI reports |
| G5-3 | Log redaction test passes; a sample of 10,000 staging log lines contains no emails, tokens or resume text (automated scan) | TC-PRIV-06 |
| G5-4 | No LLM request contains data from more than one user (instrumented test) | TC-PRIV-04 |
| G5-5 | Admin controls: TOTP enforced, re-auth for writes, audit for break-glass | TC-ADM-05 |
| G5-6 | Threat model reviewed for every entry point added since Gate 1; all H-impact threats have implemented mitigations | [THREAT_MODEL](../08-security/THREAT_MODEL.md) review record |
| G5-7 | Alpha terms and privacy notice accepted by every invited user (consent records) | `user_consent` query |

## Gate 6 — Public beta readiness

| # | Criterion | Evidence |
|---|---|---|
| G6-1 | External penetration test: 0 open critical/high findings | Report summary |
| G6-2 | Counsel sign-off on terms, privacy policy, DPAs, source permissions | TC-REL-01, TC-REL-02 |
| G6-3 | Load test at the modelled load meets PRD-NFR-002 | TC-PERF-01 report |
| G6-4 | SLO dashboards and alerts live for 14 days in beta with no unacknowledged SEV-2 | [OBSERVABILITY](../10-operations/OBSERVABILITY.md) export |
| G6-5 | Restore drill meets the RTO/RPO of the hosting stage in use ([INCIDENT_RESPONSE_AND_RECOVERY](../10-operations/INCIDENT_RESPONSE_AND_RECOVERY.md) §4: Stage B ≤ 4 h / ≤ 15 min; Stage A ≤ 8 h / ≤ 24 h, which Amit must accept for public beta); deletions re-applied after restore | Drill record |
| G6-6 | Incident process tabletop completed; status page live | TC-REL-03 |
| G6-7 | Free beta plan and fair-use limits enforced for every user, with no checkout routes (DEC-07); quota exhaustion returns `quota_exceeded` and is visible in UI and bot | TC-BILL-*, TC-BILL-06 |
| G6-8 | Accessibility (PRD-UX-005, PRD-UX-010): dark theme is the default; axe reports 0 violations on all SCR screens in dark and light themes; keyboard-only paths for onboarding, feed, job detail and tracker | TC-UX-* |
| G6-9 | Monthly cost by category tracked for 4 weeks and within ₹5,000/month, or a higher amount Amit approved in writing (DEC-06); cost per weekly active user reported | TC-OPS-06, TC-OPS-07, cost report |
| G6-12 | Every Approval Required item this release depends on (OWNER_DECISIONS §2: hosting, domain and bot username, AI provider if used, repository visibility, counsel, pen test spend) is recorded as approved by Amit | [OWNER_DECISIONS](../11-execution/OWNER_DECISIONS.md) change log |
| G6-10 | All S1 scenarios AT-01..AT-36 pass; traceability check passes (every MVP and Beta requirement has passing tests) | CI + `tools/validate_docs.py` |
| G6-11 | Self-hosted mode: AT-31 passes on the release candidate | CI + owner check |

## Gate record template

```text
Gate: <n> — <name>        Release: <R#>        Date: <yyyy-mm-dd>
Commit/image: <sha>
Criteria: G<n>-1 PASS <link> ... G<n>-k PASS <link>
Waivers (S2 only): <scenario> — reason — owner approval link
Decision: PASS | FAIL     Approved by: <product owner>
```
