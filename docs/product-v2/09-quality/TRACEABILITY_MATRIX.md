# Requirement Traceability Matrix

> Generated from the requirement catalogue (the same source as PRD §9) and checked by [`tools/validate_docs.py`](../../../tools/validate_docs.py): every requirement has at least one test; every referenced test, story, endpoint, entity and screen exists in its defining document.
>
> Columns: **Screens** = `SCR-*` ids in [INFORMATION_ARCHITECTURE](../01-product/INFORMATION_ARCHITECTURE.md) §3 · **Backend modules** = target modules in [MODULE_DESIGN](../02-architecture/MODULE_DESIGN.md) · **Entities** = tables in [DATA_MODEL](../03-data/DATA_MODEL.md) (`all U tables` = every user-owned table) · **API endpoints** = ids in [API_SPECIFICATION](../04-api/API_SPECIFICATION.md) · **Workflow** = `WF-*` in [BACKGROUND_WORKFLOWS](../02-architecture/BACKGROUND_WORKFLOWS.md) · **Tests** = `AT-*` in [ACCEPTANCE_CRITERIA](ACCEPTANCE_CRITERIA.md), `TC-*` in [TEST_PLAN](TEST_PLAN.md).

<!-- GENERATED:MATRIX:BEGIN -->
| Requirement | Release | Phase | User stories | Screens | Backend modules | Entities | API endpoints | Workflow | Tests |
|---|---|---|---|---|---|---|---|---|---|
| PRD-MODE-001 | MVP | V2-1 | US-001 | all | bootstrap, identity | app_user | all | all | AT-31, TC-MODE-01, TC-MODE-02 |
| PRD-MODE-002 | MVP | V2-1 | US-001 | all | bootstrap | - | API-AUTH-11 | - | TC-MODE-03 |
| PRD-MODE-003 | MVP | V2-1 | US-002 | - | migrations | all | - | - | AT-27, AT-31, TC-MIG-01, TC-MIG-02, TC-MIG-03, TC-MIG-04, TC-MIG-05, TC-MIG-06, TC-MIG-07 |
| PRD-MODE-004 | MVP | V2-1 | US-003 | SCR-20, SCR-21 | gmail, apply_assist, materials | gmail_account, apply_assist_run, material | v1 endpoints | WF-USER | TC-MODE-04 |
| PRD-MODE-005 | MVP | V2-1 | US-004 | SCR-03, SCR-20 | bootstrap, capabilities, config | - | API-AUTH-11 | - | TC-MODE-06 |
| PRD-MODE-006 | MVP | V2-1 | US-004 | all | config, frontend | - | API-AUTH-11 | - | TC-MODE-07 |
| PRD-AUTH-001 | MVP | V2-1 | US-010 | SCR-02 | identity | app_user, user_identity, user_consent | API-AUTH-02 | WF-USER | AT-01, TC-AUTH-01, TC-AUTH-02 |
| PRD-AUTH-002 | MVP | V2-1 | US-010 | SCR-02 | identity | email_token | API-AUTH-03, API-AUTH-04 | WF-USER | AT-01, TC-AUTH-03 |
| PRD-AUTH-003 | MVP | V2-1 | US-010 | SCR-02 | identity | app_user | API-AUTH-02, API-AUTH-08 | - | TC-AUTH-04 |
| PRD-AUTH-004 | MVP | V2-1 | US-011 | SCR-02 | identity | user_session | API-AUTH-05 | - | TC-AUTH-05, TC-SEC-08 |
| PRD-AUTH-005 | MVP | V2-1 | US-011 | - | identity | user_session | API-AUTH-05, API-AUTH-06, API-AUTH-07, API-AUTH-01 | - | TC-AUTH-06, TC-SEC-03 |
| PRD-AUTH-006 | MVP | V2-1 | US-012 | SCR-02 | identity | email_token | API-AUTH-08, API-AUTH-09 | WF-USER | TC-AUTH-07 |
| PRD-AUTH-007 | MVP | V2-1 | US-013 | SCR-22 | identity | user_session | API-AUTH-10, API-AUTH-13, API-AUTH-14 | - | TC-AUTH-08 |
| PRD-AUTH-008 | MVP | V2-1 | US-013 | SCR-22 | identity | app_user | API-AUTH-11, API-AUTH-12 | - | TC-AUTH-09 |
| PRD-AUTH-009 | Beta | V2-6 | US-014 | SCR-22 | identity | user_identity | API-AUTH-05 | - | TC-AUTH-10 |
| PRD-ACCT-001 | MVP | V2-1 | US-015 | all | all repositories | all U tables | all | all | AT-25, TC-ISO-01, TC-ISO-02, TC-ISO-03 |
| PRD-ACCT-002 | MVP | V2-5 | US-016 | SCR-22 | accounts | data_export_request | API-AUTH-17, API-AUTH-18, API-AUTH-19 | WF-USER | AT-34, TC-ACCT-01 |
| PRD-ACCT-003 | MVP | V2-5 | US-017 | SCR-22 | accounts | account_deletion_request, all U tables | API-AUTH-20, API-AUTH-21 | WF-USER | AT-26, TC-ACCT-02, TC-ACCT-03 |
| PRD-ACCT-004 | MVP | V2-1 | US-018 | - | audit | audit_event | all audited endpoints | - | TC-AUD-01, TC-AUD-02 |
| PRD-ACCT-005 | MVP | V2-1 | US-019 | SCR-22 | accounts | user_consent | API-AUTH-15, API-AUTH-16 | - | TC-PRIV-01 |
| PRD-RESUME-001 | MVP | V2-3 | US-020 | SCR-04, SCR-21 | resume | resume | API-RES-01 | WF-USER | AT-02, TC-RES-01 |
| PRD-RESUME-002 | MVP | V2-3 | US-020 | SCR-04 | resume | resume | API-RES-01 | WF-USER | AT-03, TC-RES-02, TC-RES-03, TC-SEC-10 |
| PRD-RESUME-003 | MVP | V2-3 | US-021 | SCR-21 | resume, storage | resume | API-RES-08 | - | TC-SEC-11, TC-ISO-04 |
| PRD-RESUME-004 | MVP | V2-3 | US-020 | SCR-04, SCR-05 | resume | resume, resume_extraction | API-RES-03, API-RES-07, API-AUTH-24 | WF-USER | TC-RES-04 |
| PRD-RESUME-005 | MVP | V2-3 | US-021 | SCR-05 | resume | resume_extraction, candidate_* | API-RES-07 | WF-USER | AT-04, TC-RES-05, TC-RES-06 |
| PRD-RESUME-006 | MVP | V2-3 | US-022 | SCR-05 | resume, matching | candidate_skill | API-PRO-04, API-PRO-08 | - | TC-RES-07 |
| PRD-RESUME-007 | MVP | V2-3 | US-023 | - | resume | candidate_profile | - | WF-USER | TC-PRIV-02, TC-RES-08 |
| PRD-RESUME-008 | MVP | V2-3 | US-024 | SCR-21 | resume | resume | API-RES-02, API-RES-04, API-RES-05, API-RES-06 | WF-USER | TC-RES-09 |
| PRD-RESUME-009 | MVP | V2-3 | US-024 | SCR-05 | profile | candidate_* | API-RES-07, API-PRO-03 | - | TC-RES-10 |
| PRD-RESUME-010 | MVP | V2-3 | US-021 | - | resume | - | - | - | TC-RES-11 |
| PRD-PROFILE-001 | MVP | V2-3 | US-025 | SCR-05 | profile | candidate_profile, candidate_* | API-PRO-01 | - | AT-04, TC-PRO-01 |
| PRD-PROFILE-002 | MVP | V2-3 | US-025 | SCR-05 | profile | candidate_profile.field_provenance | API-PRO-01 | - | TC-PRO-02 |
| PRD-PROFILE-003 | MVP | V2-3 | US-026 | SCR-05 | profile | candidate_* | API-PRO-02, API-PRO-05, API-PRO-06, API-PRO-07, API-PRO-08, API-PRO-09, API-PRO-10, API-PRO-11 | - | AT-06, TC-PRO-03, TC-PRO-04 |
| PRD-PROFILE-004 | MVP | V2-3 | US-026 | SCR-05 | profile, matching | candidate_profile, job_match | API-PRO-03 | WF-MATCH | TC-PRO-05, TC-MATCH-08 |
| PRD-PROFILE-005 | MVP | V2-3 | US-026 | SCR-05 | profile | candidate_profile | API-PRO-02 | - | TC-PRO-06 |
| PRD-PROFILE-006 | MVP | V2-3 | US-033 | SCR-07 | preferences | user_location_preference | API-PREF-02 | - | TC-GEO-06, TC-PRIV-03 |
| PRD-PROFILE-007 | MVP | V2-3 | US-026 | SCR-05, SCR-21 | profile | candidate_profile, candidate_* | API-PRO-01, API-PRO-02 | - | AT-06, TC-PRO-07 |
| PRD-ROLE-001 | MVP | V2-3 | US-027 | SCR-06 | roles | role_category, role_family, role_title, role_family_skill, role_family_exclusion | API-ROLE-01 | - | TC-ROLE-01 |
| PRD-ROLE-002 | MVP | V2-3 | US-027 | SCR-06 | roles | candidate_role | API-ROLE-02, API-ROLE-03 | WF-USER | AT-05, TC-ROLE-02, TC-ROLE-03 |
| PRD-ROLE-003 | MVP | V2-3 | US-028 | SCR-06 | roles | candidate_role | API-ROLE-04, API-ROLE-05 | - | TC-ROLE-04 |
| PRD-ROLE-004 | MVP | V2-3 | US-028 | SCR-06 | roles | candidate_role | API-ROLE-05 | - | TC-ROLE-05 |
| PRD-ROLE-005 | MVP | V2-2 | US-029 | - | jobs.classify | job_role_mapping | - | WF-PROCESS | AT-19, TC-ROLE-06, TC-ROLE-07 |
| PRD-ROLE-006 | MVP | V2-3 | US-030 | SCR-06, SCR-17 | roles | candidate_role, role_title | API-ROLE-06 | - | TC-ROLE-08 |
| PRD-PREF-001 | MVP | V2-3 | US-031 | SCR-07 | preferences | user_location_preference | API-PREF-02, API-PREF-10 | WF-MATCH | AT-07, TC-PREF-01 |
| PRD-PREF-002 | MVP | V2-3 | US-031 | SCR-07 | preferences | user_search_preference | API-PREF-03 | WF-MATCH | TC-PREF-02 |
| PRD-PREF-003 | MVP | V2-3 | US-032 | SCR-08 | preferences | user_search_preference | API-PREF-03 | WF-MATCH | AT-08, TC-PREF-03 |
| PRD-PREF-004 | MVP | V2-3 | US-031 | SCR-07 | preferences | user_search_preference | API-PREF-03 | WF-MATCH | TC-PREF-04 |
| PRD-PREF-005 | MVP | V2-4 | US-034 | SCR-14 | preferences | user_employer_preference | API-PREF-06, API-PREF-07, API-PREF-08 | WF-MATCH | TC-PREF-05 |
| PRD-PREF-006 | MVP | V2-3 | US-035 | SCR-07, SCR-08 | matching | job_match | API-PREF-02, API-PREF-03 | WF-MATCH | TC-MATCH-09 |
| PRD-PREF-007 | Later | V2-4 | US-036 | SCR-22 | preferences, matching | preference_revision | API-PREF-09 | WF-MATCH | TC-MATCH-10 |
| PRD-GEO-001 | MVP | V2-2 | US-037 | SCR-13 | jobs.normalize | job, job_remote_eligibility | API-JOB-05 | WF-PROCESS | AT-17, TC-GEO-01, TC-GEO-02 |
| PRD-GEO-002 | MVP | V2-2 | US-037 | SCR-10, SCR-13 | jobs.normalize, feed | job | API-JOB-02 | - | AT-17, TC-GEO-03 |
| PRD-GEO-003 | MVP | V2-2 | US-037 | SCR-13 | jobs.normalize | job_location | - | WF-PROCESS | TC-GEO-04 |
| PRD-GEO-004 | MVP | V2-3 | US-038 | SCR-13 | matching.geo | job_match | API-MATCH-01 | WF-MATCH | AT-17, AT-18, TC-GEO-05 |
| PRD-GEO-005 | MVP | V2-2 | US-038 | SCR-13 | jobs.normalize | job | API-JOB-05 | WF-PROCESS | TC-GEO-06 |
| PRD-GEO-006 | MVP | V2-3 | US-031 | SCR-07 | preferences | country | API-PREF-10 | - | TC-GEO-07 |
| PRD-EMP-001 | MVP | V2-2 | US-040 | SCR-14 | employers | employer, employer_alias, employer_domain, employer_fact, employer_country_presence | API-EMP-01, API-EMP-02 | WF-DISCOVERY | AT-09, TC-EMP-01 |
| PRD-EMP-002 | MVP | V2-2 | US-041 | SCR-26 | employers | employer, employer_suggestion | API-ADM-01, API-ADM-02, API-ADM-03 | WF-DISCOVERY | AT-09, TC-EMP-02 |
| PRD-EMP-003 | MVP | V2-2 | US-041 | SCR-26 | employers | employer_merge_candidate | API-ADM-05 | WF-DISCOVERY | TC-EMP-03 |
| PRD-EMP-004 | MVP | V2-4 | US-042 | SCR-14 | employers | employer, employer_source | API-EMP-01, API-EMP-02, API-EMP-03, API-EMP-04 | - | TC-EMP-04 |
| PRD-EMP-005 | MVP | V2-4 | US-043 | SCR-14 | employers | employer_suggestion | API-EMP-05, API-EMP-06 | WF-DISCOVERY | TC-EMP-05 |
| PRD-EMP-006 | MVP | V2-4 | US-042 | SCR-14 | employers | employer_source | API-EMP-03 | - | TC-EMP-06 |
| PRD-EMP-007 | MVP | V2-4 | US-167 | SCR-29, SCR-14 | employers | employer, employer_suggestion | API-EMP-01, API-EMP-02, API-EMP-05, API-PREF-07, API-PREF-08 | WF-DISCOVERY | TC-EMP-07 |
| PRD-SOURCE-001 | MVP | V2-2 | US-044 | SCR-27 | sources | employer_source, source_provider | API-ADM-06, API-ADM-07, API-ADM-08 | WF-COLLECT | AT-10, TC-SRC-01 |
| PRD-SOURCE-002 | MVP | V2-2 | US-045 | SCR-27 | sources | source_permission_review | API-ADM-09 | WF-COLLECT | AT-10, TC-SRC-02, TC-SRC-03 |
| PRD-SOURCE-003 | MVP | V2-2 | US-046 | SCR-27 | discovery | employer_source, employer | - | WF-DISCOVERY | AT-10, TC-SRC-04 |
| PRD-SOURCE-004 | MVP | V2-2 | US-046 | - | discovery | employer_source | - | WF-DISCOVERY | TC-SRC-05 |
| PRD-SOURCE-005 | MVP | V2-2 | US-044 | - | sources.adapters | source_provider | - | WF-COLLECT | AT-11, TC-SRC-06, TC-SRC-07 |
| PRD-SOURCE-006 | MVP | V2-2 | US-044 | - | scheduler, sources | employer_source | - | WF-COLLECT | TC-SRC-08, TC-SCH-01 |
| PRD-SOURCE-007 | MVP | V2-2 | US-047 | - | sources, jobs.lifecycle | source_run, job | - | WF-COLLECT | AT-12, TC-SRC-09, TC-LIFE-03 |
| PRD-SOURCE-008 | MVP | V2-2 | US-047 | SCR-27 | sources | source_run, source_health_event | - | WF-COLLECT | AT-28, TC-SRC-10 |
| PRD-SOURCE-009 | MVP | V2-5 | US-048 | SCR-27 | admin, ops | source_health_event | API-OPS-03, API-OPS-04, API-OPS-05 | WF-COLLECT | AT-28, TC-OPS-01 |
| PRD-SOURCE-010 | MVP | V2-2 | US-049 | SCR-13 | jobs | job_source_record | API-JOB-05 | WF-PROCESS | TC-SRC-11 |
| PRD-SOURCE-011 | MVP | V2-5 | US-048 | SCR-27 | sources, admin | source_provider | API-ADM-08 | WF-COLLECT | TC-SRC-12 |
| PRD-JOB-001 | MVP | V2-2 | US-050 | - | ingestion | job, job_* | - | WF-COLLECT, WF-PROCESS | TC-ING-01, TC-PERF-02 |
| PRD-JOB-002 | MVP | V2-2 | US-050 | - | ingestion | source_run | - | WF-PROCESS | TC-ING-02 |
| PRD-JOB-003 | MVP | V2-2 | US-050 | - | ingestion | job, job_match | - | WF-PROCESS | TC-ING-03 |
| PRD-JOB-004 | MVP | V2-2 | US-051 | SCR-13 | jobs | job | API-JOB-05 | WF-PROCESS | TC-LIFE-01 |
| PRD-JOB-005 | MVP | V2-2 | US-052 | - | dedupe | job_source_identity, job | - | WF-PROCESS | AT-13, TC-DEDUP-01, TC-DEDUP-02 |
| PRD-JOB-006 | MVP | V2-2 | US-052 | SCR-28 | dedupe | dedupe_candidate | API-OPS-13, API-OPS-14 | WF-PROCESS | AT-14, TC-DEDUP-03, TC-DEDUP-04 |
| PRD-JOB-007 | MVP | V2-2 | US-052 | SCR-28 | dedupe | job_event, job_match, application | API-OPS-14 | - | TC-DEDUP-05 |
| PRD-JOB-008 | MVP | V2-2 | US-051 | SCR-13 | jobs.lifecycle | job, job_event | API-JOB-05 | WF-PROCESS | TC-LIFE-02, TC-LIFE-04 |
| PRD-JOB-009 | MVP | V2-4 | US-053 | SCR-13, SCR-28 | jobs, admin | job_report | API-JOB-12, API-OPS-11, API-OPS-12 | - | TC-JOB-01 |
| PRD-JOB-010 | MVP | V2-2 | US-050 | - | ingestion | job | - | WF-PROCESS | TC-ING-04 |
| PRD-JOB-011 | MVP | V2-2 | US-054 | SCR-13 | jobs | job | API-JOB-05 | WF-PROCESS | TC-JOB-02 |
| PRD-JOB-012 | MVP | V2-4 | US-052 | SCR-10, SCR-13, SCR-30 | dedupe, feed, migrations | job_source_record, dedupe_candidate | API-JOB-05 | - | AT-37, TC-DEDUP-06, TC-DEDUP-07, TC-DEDUP-08 |
| PRD-MATCH-001 | MVP | V2-3 | US-060 | - | matching | job_match, candidate_role, user_location_preference | - | WF-MATCH | AT-18, TC-MATCH-01, TC-PERF-03 |
| PRD-MATCH-002 | MVP | V2-3 | US-061 | SCR-13 | matching | job_match | API-MATCH-01 | WF-MATCH | AT-18, TC-MATCH-02 |
| PRD-MATCH-003 | MVP | V2-3 | US-062 | SCR-13 | matching | job_match, scoring_config | API-MATCH-01 | WF-MATCH | TC-MATCH-03, TC-MATCH-04 |
| PRD-MATCH-004 | MVP | V2-3 | US-062 | SCR-13 | matching | job_match | API-MATCH-01 | WF-MATCH | TC-MATCH-05 |
| PRD-MATCH-005 | MVP | V2-3 | US-062 | - | matching | job_match, job_match_score | API-MATCH-01, API-MATCH-02 | WF-MATCH | TC-MATCH-06 |
| PRD-MATCH-006 | MVP | V2-3 | US-063 | SCR-13 | matching.explain | job_match_score | API-MATCH-01 | - | TC-MATCH-07, TC-MATCH-16 |
| PRD-MATCH-007 | MVP | V2-3 | US-063 | SCR-13 | matching.explain | - | API-MATCH-01 | - | TC-MATCH-11 |
| PRD-MATCH-008 | MVP | V2-3 | US-063 | SCR-10, SCR-13 | matching, frontend, telegram | - | API-MATCH-01 | - | AT-35, TC-MATCH-12 |
| PRD-MATCH-009 | Later | V2-4 | US-064 | SCR-13 | matching | job_match_score | API-MATCH-02 | - | TC-MATCH-13 |
| PRD-MATCH-010 | MVP | V2-3 | US-065 | - | matching | scoring_config | - | WF-MATCH | TC-MATCH-14 |
| PRD-MATCH-011 | MVP | V2-3 | US-060 | SCR-10 | matching, feed, notifications | job_match | API-JOB-02 | WF-MATCH, WF-NOTIFY | AT-18, TC-MATCH-15 |
| PRD-MATCH-012 | MVP | V2-4 | US-063 | SCR-10, SCR-13 | matching.explain, frontend | job_match_score | API-MATCH-01 | - | TC-MATCH-16, TC-MATCH-17, AT-35 |
| PRD-SALARY-001 | MVP | V2-2 | US-070 | SCR-13 | salary | job_compensation | API-JOB-05 | WF-PROCESS | AT-15, TC-SAL-01 |
| PRD-SALARY-002 | MVP | V2-2 | US-070 | SCR-13 | salary | job_compensation, fx_rate | API-JOB-05 | WF-PROCESS, WF-FX | AT-15, TC-SAL-02, TC-SAL-03 |
| PRD-SALARY-003 | MVP | V2-2 | US-070 | SCR-13 | salary | job_compensation | API-JOB-05 | - | TC-SAL-04 |
| PRD-SALARY-004 | MVP | V2-2 | US-071 | SCR-10, SCR-12 | salary, feed | job_compensation, job_match | API-JOB-02 | - | AT-16, TC-SAL-05 |
| PRD-SALARY-005 | MVP | V2-2 | US-071 | SCR-13 | salary | job_compensation | API-JOB-05 | - | TC-SAL-06 |
| PRD-SALARY-006 | MVP | V2-4 | US-072 | SCR-10, SCR-12 | feed | job_match, job_compensation | API-JOB-02, API-JOB-03 | - | AT-20, AT-38, TC-SAL-07, TC-SAL-13 |
| PRD-SALARY-007 | MVP | V2-2 | US-070 | - | salary.fx | fx_rate | - | WF-FX | TC-SAL-08 |
| PRD-SALARY-008 | MVP | V2-3 | US-072 | SCR-10 | matching.salary | job_match | API-JOB-02 | WF-MATCH | AT-38, TC-SAL-09, TC-SAL-14 |
| PRD-SALARY-009 | MVP | V2-4 | US-072 | SCR-10, SCR-13 | salary, feed, telegram | job_compensation | API-JOB-02, API-JOB-05 | - | TC-SAL-10, TC-SAL-11 |
| PRD-SALARY-010 | MVP | V2-2 | US-070 | SCR-10, SCR-13 | salary | job_compensation | API-JOB-05 | WF-PROCESS | AT-15, TC-SAL-12 |
| PRD-DISC-001 | MVP | V2-4 | US-080 | SCR-10, SCR-11 | feed | job_match, candidate_role | API-JOB-01, API-JOB-02 | - | AT-19, TC-FEED-01 |
| PRD-DISC-002 | MVP | V2-4 | US-080 | SCR-11 | feed | job_match | API-JOB-02 | - | AT-19, TC-FEED-02 |
| PRD-DISC-003 | MVP | V2-4 | US-081 | SCR-12 | feed | job_match | API-JOB-02, API-JOB-03 | - | AT-20, TC-FEED-03 |
| PRD-DISC-004 | MVP | V2-4 | US-081 | SCR-12 | feed | job_match | API-JOB-02 | - | TC-FEED-04 |
| PRD-DISC-005 | MVP | V2-4 | US-082 | SCR-10 | feed | job_match | API-JOB-02, API-JOB-03 | - | AT-20, TC-FEED-05 |
| PRD-DISC-006 | MVP | V2-4 | US-082 | SCR-10 | feed | job_match | API-JOB-02, API-JOB-04 | - | TC-PERF-01 |
| PRD-DISC-007 | MVP | V2-4 | US-083 | SCR-10, SCR-15 | feed | job_match | API-JOB-06, API-JOB-07, API-JOB-08, API-JOB-09, API-JOB-11 | - | TC-FEED-06 |
| PRD-DISC-008 | MVP | V2-4 | US-084 | SCR-13 | feed | job, job_* | API-JOB-05, API-MATCH-01 | - | TC-FEED-07 |
| PRD-DISC-009 | MVP | V2-4 | US-085 | SCR-10, SCR-13 | feed | employer_source, job | API-JOB-02, API-JOB-05 | - | TC-FEED-08 |
| PRD-DISC-010 | MVP | V2-4 | US-086 | SCR-10 | search | job | API-JOB-04 | - | TC-FEED-09 |
| PRD-DISC-011 | MVP | V2-4 | US-083 | SCR-09, SCR-10 | feed | job_match | API-JOB-10 | - | TC-FEED-10 |
| PRD-SCHED-001 | MVP | V2-5 | US-090 | - | tasks, worker | task | - | all | AT-29, AT-30, TC-WRK-01, TC-WRK-02 |
| PRD-SCHED-002 | MVP | V2-5 | US-090 | - | tasks, scheduler | source_run, task, notification | - | WF-COLLECT, WF-DIGEST | AT-30, TC-WRK-03, TC-WRK-04 |
| PRD-SCHED-003 | MVP | V2-5 | US-090 | - | tasks, worker | task | - | all | AT-29, TC-WRK-05 |
| PRD-SCHED-004 | MVP | V2-4 | US-091 | SCR-09, SCR-10 | search | task | API-SRCH-06, API-AUTH-24 | WF-MATCH | AT-33, TC-SCH-02 |
| PRD-SCHED-005 | MVP | V2-5 | US-092 | SCR-18 | schedules | search_schedule | API-SRCH-07, API-SRCH-08, API-SRCH-09, API-SRCH-10, API-SRCH-11, API-SRCH-12 | WF-DIGEST | TC-SCH-03, TC-SCH-04 |
| PRD-SCHED-006 | MVP | V2-4 | US-093 | SCR-17 | search | saved_search | API-SRCH-01, API-SRCH-02, API-SRCH-03, API-SRCH-04, API-SRCH-05 | - | TC-SCH-05 |
| PRD-SCHED-007 | MVP | V2-5 | US-090 | - | sources, entitlements | usage_counter | - | WF-COLLECT | TC-WRK-06, TC-BILL-02 |
| PRD-NOTIF-001 | MVP | V2-5 | US-094 | SCR-20 | notifications | notification, notification_preference | API-PREF-04, API-PREF-05 | WF-NOTIFY, WF-DIGEST | TC-NOT-01 |
| PRD-NOTIF-002 | MVP | V2-5 | US-094 | - | notifications | notification, notification_item | - | WF-NOTIFY, WF-DIGEST | AT-21, TC-NOT-02 |
| PRD-NOTIF-003 | MVP | V2-5 | US-094 | - | notifications | notification | - | WF-NOTIFY | AT-24, TC-NOT-03 |
| PRD-NOTIF-004 | MVP | V2-5 | US-095 | SCR-20 | notifications | notification_preference, telegram_account | API-SRCH-13, API-SRCH-14, API-PREF-05 | WF-NOTIFY | TC-NOT-04, TC-NOT-05 |
| PRD-NOTIF-005 | MVP | V2-5 | US-095 | SCR-19, SCR-20 | notifications | notification, telegram_account | API-TG-02 | WF-NOTIFY | TC-NOT-06 |
| PRD-NOTIF-006 | MVP | V2-5 | US-094 | SCR-09 | notifications | notification | API-NOTIF-01, API-NOTIF-02 | - | TC-NOT-07 |
| PRD-NOTIF-007 | Beta | V2-6 | US-094 | - | notifications.email | notification_preference | - | WF-NOTIFY | TC-NOT-08 |
| PRD-TELEGRAM-001 | MVP | V2-5 | US-100 | SCR-19 | telegram | telegram_bot | - | - | TC-TG-01, TC-SEC-12 |
| PRD-TELEGRAM-002 | MVP | V2-5 | US-101 | SCR-19 | telegram | telegram_link_token, telegram_account | API-TG-01, API-TG-06 | - | AT-22, AT-23, TC-TG-02, TC-TG-03 |
| PRD-TELEGRAM-003 | MVP | V2-5 | US-101 | SCR-19 | telegram | telegram_account | API-TG-01, API-TG-06 | - | TC-TG-04 |
| PRD-TELEGRAM-004 | MVP | V2-5 | US-100 | - | telegram | telegram_update | API-TG-06 | - | TC-TG-05, TC-SEC-13 |
| PRD-TELEGRAM-005 | MVP | V2-5 | US-102 | - | telegram | - | API-TG-06 | - | TC-TG-06, TC-TG-07 |
| PRD-TELEGRAM-006 | MVP | V2-5 | US-102 | - | telegram, capabilities | - | - | - | AT-32, TC-TG-12 |
| PRD-TELEGRAM-007 | MVP | V2-5 | US-103 | - | telegram | - | - | WF-NOTIFY | TC-TG-08 |
| PRD-TELEGRAM-008 | MVP | V2-5 | US-103 | - | telegram, notifications | notification | - | WF-NOTIFY | TC-TG-09 |
| PRD-TELEGRAM-009 | MVP | V2-5 | US-104 | - | telegram | - | API-TG-06 | - | TC-TG-10 |
| PRD-TELEGRAM-010 | MVP | V2-5 | US-100 | - | telegram | - | API-TG-06 | - | TC-TG-11 |
| PRD-TELEGRAM-011 | MVP | V2-5 | US-101 | SCR-19 | telegram | telegram_account | API-TG-02, API-TG-03, API-TG-04, API-TG-05 | - | TC-TG-13 |
| PRD-APP-001 | MVP | V2-4 | US-110 | SCR-15, SCR-16 | applications | application | API-APP-02 | - | TC-APP-01 |
| PRD-APP-002 | MVP | V2-4 | US-111 | SCR-16 | applications | application, application_event | API-APP-05, API-APP-07 | - | TC-APP-02, TC-APP-03 |
| PRD-APP-003 | MVP | V2-4 | US-112 | SCR-16 | applications | application, application_event | API-APP-04, API-APP-06 | - | TC-APP-04 |
| PRD-APP-004 | MVP | V2-5 | US-112 | SCR-16 | applications, notifications | notification | - | WF-NOTIFY | TC-APP-05 |
| PRD-APP-005 | MVP | V2-4 | US-113 | SCR-16 | applications | application | API-APP-01, API-APP-03 | - | TC-APP-06 |
| PRD-APP-006 | MVP | V2-4 | US-114 | SCR-13 | applications | - | - | - | TC-APP-07 |
| PRD-APP-007 | MVP | V2-4 | US-111 | SCR-16 | applications | application | - | - | TC-APP-08 |
| PRD-SEC-001 | MVP | V2-1 | US-015 | - | db | all U tables | - | - | AT-25, TC-ISO-05 |
| PRD-SEC-002 | MVP | V2-1 | US-120 | - | config | - | - | - | TC-SEC-01, TC-SEC-02 |
| PRD-SEC-003 | MVP | V2-2 | US-120 | - | net | - | - | WF-COLLECT | TC-SEC-04 |
| PRD-SEC-004 | MVP | V2-4 | US-120 | SCR-13 | frontend, telegram | - | - | - | TC-SEC-05 |
| PRD-SEC-005 | MVP | V2-1 | US-120 | - | all | - | all | - | TC-SEC-06 |
| PRD-SEC-006 | MVP | V2-1 | US-120 | - | api | - | all | - | TC-SEC-07 |
| PRD-SEC-007 | MVP | V2-1 | US-120 | - | api | - | all | - | AT-36, TC-SEC-08 |
| PRD-SEC-008 | MVP | V2-1 | US-120 | - | ci | - | - | - | TC-SEC-09 |
| PRD-SEC-009 | Beta | V2-6 | US-120 | - | all | - | all | - | TC-SEC-14 |
| PRD-SEC-010 | MVP | V2-1 | US-120 | - | identity | - | - | - | TC-SEC-15 |
| PRD-PRIV-001 | MVP | V2-3 | US-019 | SCR-04 | resume, accounts | user_consent | API-AUTH-16 | WF-USER | TC-PRIV-01 |
| PRD-PRIV-002 | MVP | V2-3 | US-023 | - | llm | llm_cache | - | WF-USER | TC-PRIV-04 |
| PRD-PRIV-003 | MVP | V2-5 | US-121 | - | retention | all | - | WF-RETENTION | TC-PRIV-05 |
| PRD-PRIV-004 | MVP | V2-1 | US-121 | - | observability | - | - | - | TC-PRIV-06 |
| PRD-PRIV-005 | Beta | V2-6 | US-122 | SCR-01 | legal | - | - | - | TC-REL-01 |
| PRD-PRIV-006 | MVP | V2-3 | US-121 | - | llm, config | llm_call | - | - | TC-PRIV-07 |
| PRD-COMP-001 | MVP | V2-2 | US-045 | SCR-27 | sources | source_permission_review | API-ADM-09 | WF-COLLECT | AT-10, TC-SRC-02, TC-SRC-13 |
| PRD-COMP-002 | MVP | V2-4 | US-049 | SCR-13 | feed | source_provider | API-JOB-05 | - | TC-SRC-11 |
| PRD-COMP-003 | Beta | V2-6 | US-045 | SCR-27 | sources | source_permission_review | API-ADM-09 | - | TC-REL-02 |
| PRD-BILL-001 | Beta | V2-6 | US-130 | SCR-23 | entitlements | plan, subscription | API-AUTH-23, API-AUTH-22 | - | TC-BILL-01 |
| PRD-BILL-002 | Beta | V2-6 | US-131 | SCR-23 | entitlements | usage_record, usage_counter | API-AUTH-22 | - | TC-BILL-02 |
| PRD-BILL-003 | Beta | V2-6 | US-130 | - | entitlements | - | - | - | TC-BILL-03 |
| PRD-BILL-004 | Later | Later | US-132 | SCR-23 | billing | subscription | - | - | TC-BILL-04 |
| PRD-BILL-005 | Beta | V2-6 | US-130 | SCR-23 | entitlements | - | - | - | TC-BILL-05 |
| PRD-BILL-006 | MVP | V2-5 | US-133 | SCR-23 | entitlements | plan, subscription | API-AUTH-22, API-AUTH-23 | - | TC-BILL-06 |
| PRD-ADMIN-001 | MVP | V2-5 | US-140 | SCR-26 | admin | employer, employer_suggestion | API-ADM-01, API-ADM-02, API-ADM-03, API-ADM-04, API-ADM-05 | - | TC-ADM-01 |
| PRD-ADMIN-002 | MVP | V2-5 | US-141 | SCR-27 | admin | employer_source, source_permission_review | API-ADM-06, API-ADM-07, API-ADM-08, API-ADM-09, API-ADM-10 | WF-COLLECT | TC-ADM-02 |
| PRD-ADMIN-003 | MVP | V2-5 | US-142 | SCR-28 | admin, tasks | task | API-OPS-06, API-OPS-07, API-OPS-08 | - | TC-ADM-03 |
| PRD-ADMIN-004 | MVP | V2-5 | US-143 | SCR-28 | admin | job_report, dedupe_candidate | API-OPS-11, API-OPS-12, API-OPS-13, API-OPS-14 | - | TC-ADM-04 |
| PRD-ADMIN-005 | MVP | V2-5 | US-144 | SCR-28 | admin, audit | audit_event | API-OPS-09, API-OPS-10, API-OPS-15 | - | TC-ADM-05, TC-ISO-06 |
| PRD-OPS-001 | MVP | V2-5 | US-150 | - | observability | - | API-OPS-01, API-OPS-02 | - | TC-OPS-02 |
| PRD-OPS-002 | Beta | V2-6 | US-150 | - | observability | - | - | - | TC-OPS-03 |
| PRD-OPS-003 | MVP | V2-6 | US-151 | - | backups | - | - | WF-BACKUP | TC-OPS-04 |
| PRD-OPS-004 | MVP | V2-4 | US-085 | SCR-10, SCR-13, SCR-14 | feed | employer_source | API-JOB-02, API-EMP-03 | - | TC-FEED-08 |
| PRD-OPS-005 | Beta | V2-6 | US-152 | - | ops | - | - | - | TC-REL-03 |
| PRD-OPS-006 | MVP | V2-4 | US-153 | SCR-25 | observability, entitlements | cost_entry, usage_record | API-OPS-06 | - | TC-OPS-06, TC-OPS-07 |
| PRD-UX-001 | Beta | V2-6 | US-160 | SCR-01 | frontend.landing | - | API-AUTH-23 | - | TC-UX-01 |
| PRD-UX-002 | MVP | V2-4 | US-161 | SCR-03..SCR-08 | frontend.onboarding | app_user | API-AUTH-11 | - | AT-01, TC-UX-02 |
| PRD-UX-003 | MVP | V2-4 | US-162 | all | frontend.shell | - | - | - | TC-UX-03, TC-UX-11 |
| PRD-UX-004 | MVP | V2-4 | US-162 | all | frontend | - | - | - | TC-UX-04 |
| PRD-UX-005 | MVP | V2-4 | US-163 | all | frontend | - | - | - | TC-UX-05 |
| PRD-UX-006 | MVP | V2-4 | US-163 | all | frontend | - | - | - | TC-UX-06 |
| PRD-UX-007 | MVP | V2-4 | US-162 | all | frontend | - | - | - | TC-UX-07 |
| PRD-UX-008 | Beta | V2-6 | US-164 | SCR-24 | frontend, support | - | - | - | TC-UX-08 |
| PRD-UX-009 | Beta | V2-6 | US-131 | SCR-23 | frontend | usage_counter | API-AUTH-22 | - | TC-BILL-02 |
| PRD-UX-010 | MVP | V2-4 | US-162 | all | frontend | - | - | - | TC-UX-09 |
| PRD-UX-011 | MVP | V2-4 | US-162 | all | frontend | - | - | - | TC-UX-10 |
| PRD-UX-012 | MVP | V2-4 | US-162 | all | frontend.shell | - | - | - | TC-UX-11 |
| PRD-UX-013 | MVP | V2-4 | US-165 | SCR-09 | frontend | - | API-JOB-01, API-JOB-10, API-NOTIF-01 | - | TC-UX-12 |
| PRD-UX-014 | MVP | V2-4 | US-166 | SCR-30 | frontend | - | API-NOTIF-01 | - | TC-UX-13 |
| PRD-UX-015 | MVP | V2-4 | US-162 | SCR-09, SCR-18, SCR-20 | frontend, notifications, search | notification_preference, saved_search | API-SRCH-07..14, API-PREF-04 | WF-NOTIFY | TC-UX-14 |
| PRD-UX-016 | MVP | V2-4 | US-084 | SCR-13 | frontend | - | API-JOB-05, API-MATCH-01 | - | TC-UX-15, TC-MATCH-17 |
| PRD-NFR-001 | Beta | V2-6 | US-150 | - | ops | - | API-OPS-02 | - | TC-OPS-03 |
| PRD-NFR-002 | Beta | V2-6 | US-150 | - | api | - | API-JOB-02, API-JOB-04, API-JOB-05 | - | TC-PERF-01 |
| PRD-NFR-003 | MVP | V2-5 | US-094 | - | matching, notifications | job_match, notification | - | WF-MATCH, WF-NOTIFY | TC-PERF-03 |
| PRD-NFR-004 | Beta | V2-6 | US-085 | - | sources | job, employer_source | - | WF-COLLECT | TC-OPS-05 |
| PRD-NFR-005 | Beta | V2-6 | US-151 | - | ops | - | - | WF-BACKUP | TC-OPS-04 |
| PRD-NFR-006 | MVP | V2-1 | US-170 | - | qa | - | - | - | TC-REL-04 |
| PRD-NFR-007 | MVP | V2-1 | US-001 | - | all | - | - | - | TC-MODE-05 |
<!-- GENERATED:MATRIX:END -->

## Coverage summary

- Every `PRD-*` requirement maps to ≥ 1 test; every `S1` acceptance scenario maps to ≥ 1 MVP requirement.
- Release gates (RELEASE_GATES) reference requirement groups; Gate checks run the subset of tests mapped to the gate's requirements.
