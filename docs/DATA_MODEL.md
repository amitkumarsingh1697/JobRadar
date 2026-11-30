# JobRadar — Data Model and Migration Design

PostgreSQL 16 is authoritative. All timestamps `timestamptz` in UTC; display converts to the owner's timezone (default Asia/Kolkata). Primary keys are UUIDv7 (time-ordered, generated in Python) except where noted. Money stored as `numeric(14,2)` plus ISO currency; never float.

## 1. ERD (initial)

```mermaid
erDiagram
  OWNER ||--o{ SESSION : has
  OWNER ||--o| TELEGRAM_LINK : has
  OWNER ||--o| TELEGRAM_INTEGRATION : configures
  OWNER ||--o{ PAIRING_CODE : issues
  OWNER ||--o{ AUDIT_EVENT : performs

  PREFERENCE_REVISION ||--o{ JOB_SCORE : "scored under"
  SCHEDULE ||--o{ RUN : triggers
  RUN ||--o{ RUN_STAGE : has
  RUN ||--o{ RUN_SOURCE : has
  RUN ||--o{ RUN_JOB : includes
  RUN ||--o{ LLM_CALL : spends
  SOURCE ||--o{ RUN_SOURCE : reported_in
  SOURCE ||--o{ RAW_PAYLOAD : produced
  SOURCE ||--o{ SOURCE_OBSERVATION : produced
  COMPANY ||--o{ COMPANY_BOARD : "has ATS boards"
  COMPANY_BOARD }o--|| SOURCE : "read by"
  COMPANY ||--o{ JOB : posts
  JOB ||--o{ SOURCE_OBSERVATION : "observed as"
  JOB ||--o{ RUN_JOB : "appears in"
  JOB ||--o{ JOB_SCORE : has
  JOB ||--o{ VERIFICATION_CHECK : has
  JOB ||--o{ APPLICATION_EVENT : "status history"
  JOB ||--o| APPLICATION : tracked_as
  JOB ||--o{ NOTE : has
  JOB ||--o{ MATERIAL : has
  JOB ||--o{ DEDUPE_CANDIDATE : "possible duplicate"
  PROFILE_REVISION ||--o{ CLAIM : contains
  MATERIAL }o--|| PROFILE_REVISION : "built from"
  MATERIAL ||--o{ MATERIAL_CLAIM_REF : cites
  CLAIM ||--o{ MATERIAL_CLAIM_REF : "cited by"
  MATERIAL ||--o| ARTIFACT : "stored as"
  EXPORT ||--o| ARTIFACT : "stored as"
  NOTIFICATION }o--|| RUN : about
  EMAIL_MESSAGE }o--o| JOB : "matched to (Phase 6)"
  COMPANY_SUGGESTION }o--|| COMPANY : "approved into"
```

## 2. Tables

Legend: **PK**, **UQ** unique, **IX** index, **FK**. `jsonb` columns are validated by Pydantic models before write.

### Identity & security
| Table | Key columns | Constraints / indexes | Retention |
|---|---|---|---|
| `owner` | id, username, password_hash (argon2id), totp_secret_enc (nullable), totp_enabled, timezone, created_at, password_changed_at | single row enforced by `CHECK (id = '00000000-0000-0000-0000-000000000001')` | permanent |
| `session` | id (random 256-bit, stored as sha256 hash), owner_id, created_at, last_seen_at, expires_at, ip_prefix, user_agent_hash, revoked_at | IX(expires_at) | purge 30 d after expiry |
| `login_attempt` | id, at, ip_prefix, success | IX(at) | 30 d |
| `telegram_link` | id, owner_id, bot_id (bigint, the bot this link was made with), telegram_user_id (bigint), telegram_chat_id (bigint), display_name_snapshot, linked_at, unlinked_at, last_seen_at | **UQ partial (owner_id) WHERE unlinked_at IS NULL** (one active link); IX(telegram_user_id) | history kept |
| `telegram_integration` | id (single row), token_ciphertext (bytea, AES-256-GCM), token_nonce, key_id, token_fingerprint (HMAC prefix), bot_id (bigint), bot_username, bot_first_name, status (`not_configured/connecting/connected/invalid_token/unreachable/conflict/disconnected`), config_version (int), connected_at, last_heartbeat_at, last_error_code, updated_at | single row by CHECK; no plaintext column exists; ciphertext deleted on disconnect | while configured |
| `pairing_code` | id, code_hash (sha256 of 128-bit secret), created_at, expires_at (≤10 min), consumed_at, claimed_by_tg_user_id, claimed_at, confirmed_at, status (`issued/claimed/confirmed/expired/revoked`), created_via (web/cli) | UQ(code_hash); IX(expires_at) | 7 d |
| `pairing_attempt` | id, at, tg_user_id, outcome | IX(tg_user_id, at) | 30 d |
| `audit_event` | id, at, actor_kind (web/telegram/cli/system/scheduler), actor_ref, action, target_type, target_id, details (jsonb, redacted), request_id | IX(at), IX(target_type,target_id) | 1 y |

### Preferences, profile, companies
| Table | Key columns | Constraints | Notes |
|---|---|---|---|
| `preference_revision` | id, revision (int), created_at, created_by, body (jsonb: roles, synonyms, keywords, location tiers, comp floors, exp bounds, freshness, weights, source enablement, notification prefs), is_current | UQ(revision); UQ partial(is_current) WHERE is_current | Append-only; YAML import/export produce/consume `body`. |
| `profile_revision` | id, revision, created_at, status (`draft/approved`), summary_options (jsonb) | UQ(revision) | Owner approves; only approved revisions feed materials. |
| `claim` | id (stable slug e.g. `exp.cloudsufi.ai_review_agent`), profile_revision_id, kind (experience/project/skill/education/cert/award/metric), employer, title, start_date, end_date, text_canonical, approved_wording[], evidence_source, tags[], numbers (jsonb: value+unit+context) | PK(profile_revision_id, id) | Seeded from spec §13; numbers like "60–70%" stored exactly with context. |
| `company` | id, name, normalized_name, domain, status (`approved/watch/blocked/priority/suggested`), notes, created_at | UQ(normalized_name); IX gin_trgm(normalized_name) | CLOUDSUFI seeded as `blocked`. |
| `company_board` | id, company_id, ats (`greenhouse/ashby/lever/workable/…`), board_token, verified_at, verification_status, last_error | UQ(ats, board_token) | Verified by probe before use. |
| `company_suggestion` | id, detected_from_url, ats, board_token, proposed_name, status (`pending/approved/rejected`), decided_at | UQ(ats, board_token) WHERE status='pending' | Never auto-applied. |

### Sources, runs, scheduling
| Table | Key columns | Constraints | Notes |
|---|---|---|---|
| `source` | key (PK text e.g. `greenhouse`), display_name, enabled, adapter_version, capability (jsonb), terms_checked_at, attribution_text, rate_policy (jsonb), last_success_at, health (`ok/degraded/failing/disabled`) | | Seeded from SOURCE_FEASIBILITY GO list. |
| `schedule` | id, name, cron, timezone, params (jsonb), enabled, next_run_at, last_run_id, created_at | IX(enabled, next_run_at) | |
| `schedule_event` | id, schedule_id, at, kind (`fired/skipped_overlap/missed/paused/resumed`), run_id | IX(schedule_id, at) | 90 d |
| `run` | id, trigger (`manual_web/manual_telegram/cli/schedule/recheck`), schedule_id, params (jsonb), prefs_revision_id, is_fixture (bool), status, cancel_requested, created_at, started_at, finished_at, heartbeat_at, error_summary, totals (jsonb), llm_cost_usd numeric | **UQ partial ux_runs_active_per_schedule (schedule_id) WHERE status IN ('queued','running','cancelling')**; **UQ partial ux_single_active_pipeline ((1)) WHERE status IN ('queued','running','cancelling') AND kind='pipeline'** (configurable; default one pipeline at a time) | Fixture runs visibly labelled everywhere. |
| `run_stage` | run_id, stage, status, started_at, finished_at, counts (jsonb), error (redacted text) | PK(run_id, stage) | |
| `run_source` | run_id, source_key, status (`attempted/succeeded/empty/failed/skipped`), fetched, normalized, rejected, deduplicated, retained, duration_ms, error_kind, error_detail, rate_limited bool | PK(run_id, source_key) | Spec §4 status reporting. |
| `raw_payload` | id, source_key, fetched_at, sha256, content_type, body (bytea, gzip), size | UQ(source_key, sha256); IX(fetched_at) | **TTL 30 d** (configurable 0–90); manual-intake HTML 7 d. |

### Jobs
| Table | Key columns | Constraints / indexes |
|---|---|---|
| `job` | id, company_id, title, normalized_title, seniority, canonical_url, canonical_url_hash, apply_url, remote_type (`onsite/hybrid/remote/unknown`), allowed_regions (text[]), india_eligibility (`confirmed/likely/unknown/excluded`), eligibility_evidence (jsonb: quote, source_key, field), locations (jsonb), location_tier (1–7 or null), posted_at, posted_at_kind (`original/last_published/last_updated/unknown`), first_seen_at, last_seen_at, closed_at, salary (jsonb: raw, min, max, currency, period, kind base/total/hourly…, fx_rate, fx_date, normalized_inr_annual, normalized_usd_annual), experience_min, experience_max, experience_evidence, skills[], requirements[], nice_to_haves[], domain, ai_relevance, visa_info, red_flags (jsonb), description_text, description_sha256, verification_state, verification_checked_at, review_state (`unreviewed/reviewed/needs_review`), eligibility (`eligible/rejected/uncertain`), eligibility_reasons (jsonb), current_score_id | UQ(canonical_url_hash) WHERE canonical_url_hash IS NOT NULL; IX(company_id); IX(eligibility, verification_state); IX(first_seen_at DESC); GIN trgm(normalized_title); GIN(skills) |
| `source_observation` | id, job_id, source_key, source_job_id, observed_at, run_id, url, payload_sha256, fields (jsonb: the normalized view from this source), content_hash | **UQ(source_key, source_job_id, content_hash)**; IX(job_id, observed_at) ; UQ(source_key, source_job_id) via `source_job_identity` table mapping to job_id |
| `source_job_identity` | source_key, source_job_id, job_id | PK(source_key, source_job_id) — the dedupe anchor |
| `dedupe_candidate` | id, job_a, job_b, similarity, signals (jsonb), status (`pending/merged/distinct`) | UQ(least(job_a,job_b), greatest(job_a,job_b)) |
| `job_score` | id, job_id, prefs_revision_id, scoring_version, fitness, fitness_coverage, priority, confidence, components (jsonb: each {score, weight, evidence[], known}), gaps (jsonb), computed_at | UQ(job_id, prefs_revision_id, scoring_version) |
| `verification_check` | id, job_id, at, method (`ats_api/board_api/http_page/manual`), http_status, result_state, evidence (text ≤2 KB) | IX(job_id, at DESC) |
| `run_job` | run_id, job_id, is_new, eligibility_at_run, priority_at_run | PK(run_id, job_id) |

### Tracking
| Table | Key columns | Constraints |
|---|---|---|
| `application` | job_id (PK), status (enum of 12 spec statuses), status_changed_at, follow_up_at, next_event_at, next_event_kind | IX(status), IX(follow_up_at) |
| `application_event` | id, job_id, from_status, to_status, at, actor_kind, actor_ref, idempotency_key, note | **UQ(idempotency_key)** — Telegram callback/query ID or HTTP `Idempotency-Key` header |
| `note` | id, job_id, body, created_at, updated_at | |

### Materials & files
| Table | Key columns | Constraints |
|---|---|---|
| `material` | id, job_id, kind (`resume_in/resume_us/resume_eu/cover_letter`), profile_revision_id, template_version, prompt_version, model, cache_key, status (`generating/valid/invalid/failed`), validation_report (jsonb), keyword_coverage (jsonb), page_count, render_checked bool, created_at | UQ(cache_key) |
| `material_claim_ref` | material_id, claim_id, profile_revision_id, span_ref | PK(material_id, claim_id, span_ref) |
| `artifact` | id, kind (`docx/pdf/xlsx/csv`), rel_path (server-generated, never user-supplied), sha256, size, created_at, expires_at, deleted_at | UQ(rel_path) |
| `export` | id, run_id (nullable), format, filters (jsonb), artifact_id, created_at | |
| `notification` | id, run_id, channel (`telegram`), kind, dedupe_key, status (`pending/sent/failed`), attempts, last_error, sent_at | UQ(dedupe_key) |

### LLM
| Table | Key columns |
|---|---|
| `llm_provider_config` | id, provider, base_url, enabled, data_use (`no_training/training_allowed`), secret_ref (name of env var, never the value) |
| `llm_model` | id, provider_id, model_name, input_price_per_mtok, output_price_per_mtok, price_confirmed_at, enabled |
| `llm_task_route` | task, ordered model ids, max_tokens, timeout_s |
| `llm_call` | id, run_id, task, model, prompt_version, input_hash, cache_hit, input_tokens, output_tokens, cost_usd, latency_ms, outcome (`ok/invalid/timeout/error/budget_blocked`), at |
| `llm_cache` | key (sha256), task, model, prompt_version, output (jsonb), created_at, expires_at (90 d) |
| `budget_month` | month (date PK), spent_usd, cap_usd |

### Gmail (Phase 6, designed now)
`gmail_account` (encrypted refresh token, scopes, label filter, sender allowlist), `email_message` (provider_message_id UQ, thread_id, received_at, sender, subject_hash, classification, extracted (jsonb), matched_job_id, match_confidence, review_state, body_excerpt ≤4 KB redacted, **body purged after 30 d**).

## 3. Uniqueness rules that prevent duplicates

| Risk | Guard |
|---|---|
| Same posting re-ingested | PK `source_job_identity(source_key, source_job_id)` |
| Same posting via two sources | UQ `job.canonical_url_hash` (URL canonicalized: lowercase host, strip tracking params `utm_*`, `gh_src`, `lever-source`, fragments, trailing slash) |
| Fuzzy duplicates | `dedupe_candidate` with thresholds: auto-merge only if same normalized company AND title similarity ≥ 0.95 AND location overlap AND posted within 14 d; grey band 0.85–0.95 → review queue; never merge different companies |
| Duplicate status change (double-tap) | UQ `application_event.idempotency_key` |
| Duplicate scheduled run | partial UQ on `run(schedule_id)` while active |
| Duplicate notification | UQ `notification.dedupe_key` |
| Duplicate material generation | UQ `material.cache_key` |
| Two active Telegram links | partial UQ on `telegram_link(owner_id)` while active |

## 4. Retention & deletion

| Data | Default retention | Configurable |
|---|---|---|
| raw_payload | 30 d | 0–90 d |
| manual-intake fetched HTML | 7 d | yes |
| job + observations | indefinitely while tracked; jobs never touched by owner and closed/rejected > 180 d are archived (description text dropped, metadata kept) | yes |
| email bodies (Phase 6) | 30 d excerpt, then only extracted fields + IDs | yes |
| llm_cache | 90 d | yes |
| logs (container) | 14 d / 50 MB rotate | yes |
| audit_event | 1 y | yes |
| artifacts (materials/exports) | until owner deletes; exports auto-expire 30 d | yes |

Nightly `retention` task enforces these. "Delete my data" (Settings → Data) exports a ZIP (JSON + artifacts) then can wipe all tables except `owner`, with typed confirmation.

## 5. Migration strategy

- Alembic, one linear history, autogenerate + hand review. Migration files are code-reviewed and tested: CI runs `upgrade head` on an empty PG 16 container, then `downgrade -1`/`upgrade head` for the newest revision, then a schema-drift check (autogenerate must produce no diff).
- Extensions (`pg_trgm`, `citext`) created in the first migration.
- Data seeds (sources, CLOUDSUFI block, default preferences, seed profile claims as **draft**) are separate idempotent seed commands, not migrations, so tests can run with empty seeds.
- Containers run `jobradar db upgrade` as a one-shot `migrate` service before api/worker start (`depends_on: condition: service_completed_successfully`).
- Backward-compatible expand/contract for any rename (single-user means brief downtime is acceptable, but rollback must work).
