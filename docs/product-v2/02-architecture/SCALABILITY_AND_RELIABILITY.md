# Scalability and Reliability

Status: **Proposed**. Numbers marked *(hypothesis)* are planning assumptions to be replaced by measurements from the private beta.

## 1. Design stance

Scale by keeping per-user work small, not by adding infrastructure. Ingestion cost grows with the number of sources, not users; matching cost grows with (new jobs × candidate users), bounded by role-family and geography pre-filters; user-facing reads are indexed per user.

## 2. Workload model *(hypothesis, public-beta target)*

| Dimension | Value | Basis |
|---|---|---|
| Registered users | 10,000 | Public-beta ceiling used for sizing (PRD-NFR-002) |
| Weekly active users | 3,000 (30 %) | Typical for alerting tools |
| Approved role families per user | 3 average | PRD §25 limits 2/5/8 |
| Employer sources monitored | 5,000 | Curated registry growth from today's ~40 boards |
| Open jobs (global) | 300,000 | ~60 per source |
| New or changed jobs per day | 20,000 | ~7 % daily churn |
| Candidate users per new job | ~150 average (after family + geo filter) | 10k users × 3 families spread across ~200 families |
| Match evaluations per day | ~3 million | 20k × 150; each is a pure function (~50 µs) → < 3 CPU-minutes/day |
| `job_match` rows | ~10 million | 10k users × ~1,000 relevant open jobs |
| Peak API rate | 50 req/s | Morning digest bursts |
| Telegram sends | ~30,000/day | 3k digest users × ~1 digest + instant alerts |
| Telegram webhook updates | ~10/s peak | Buttons after digests |

Self-hosted model (today, measured): 1 user, ~40 sources, a few thousand jobs, runs every 6 h on the Mac — orders of magnitude below any limit below.

## 3. Capacity plan (SaaS, launch)

This is the Stage B plan for public beta at the modelled load. Alpha and early beta run the lean Stage A layout within the ₹5,000/month ceiling (DEPLOYMENT_ARCHITECTURE §4); moving to Stage B needs owner approval (DEC-06).

| Component | Launch size *(hypothesis)* | Headroom trigger |
|---|---|---|
| `api` | 2 containers × 1 vCPU / 1 GB | p95 > 800 ms at < 70 % CPU → investigate queries first; CPU > 70 % → add container |
| `worker` | 2 containers × 1 vCPU / 2 GB (all queues) | Oldest queued task age > 10 min for 15 min → add worker or split queues |
| `scheduler` | 1 active + 1 standby × 0.25 vCPU | — |
| PostgreSQL | Managed, 2 vCPU / 8 GB, 100 GB SSD, PITR, one standby | CPU > 60 % sustained, connection use > 70 %, storage > 70 % |
| Object storage | Pay per use (resumes ≤ 5 MiB × ≤ 5 per user) | — |

Connection budget: PgBouncer-style pooling (managed provider's pooler or SQLAlchemy pool sizing) — api 10 per container, worker 5 per container, scheduler 2.

## 4. Reliability mechanisms

| Risk | Mechanism | Verified by |
|---|---|---|
| Worker crash mid-task | Leases + reclaim; idempotent tasks | AT-29, TC-WRK-* |
| Duplicate schedulers | Advisory-lock leadership; idempotent enqueue keys | AT-30 |
| Source outage closing jobs | Lifecycle invariant J-1: only complete successful runs close jobs; failures mark `stale` | AT-12 |
| Duplicate notifications | Unique dedupe keys, `notification_item` history | AT-21, AT-24 |
| Telegram rate limits | Global send limiter (≤ 25 msg/s), per-chat ≤ 1 msg/s, honour `retry_after` | TC-TG-* |
| Provider rate limits | Per-host spacing across workers, provider daily caps | TC-SRC-* |
| DB failover | Managed standby; app retries on connection errors with backoff; tasks resumable | Restore drill (INCIDENT_RESPONSE_AND_RECOVERY §4) |
| Bad deploy | Expand/contract migrations, image rollback, feature flags | AT-27 |
| Poison payload | Quarantine raw payload, run incomplete (no closures), alert | TC-ING-* |
| LLM unavailable | Resume extraction falls back to deterministic parser; status `extracted` with lower confidence; retry later for AI assist | TC-RES-* |

Graceful degradation order (what we sacrifice first under load): instant alerts are deferred into digests → feed facet counts are approximated → "Run discovery" is queued with an ETA and its priority refreshes are dropped → collection cadence is stretched for low-priority sources. User data writes and auth are never degraded.

## 5. Revisit triggers (when to add infrastructure)

| Addition | Add it when (measured) | Until then |
|---|---|---|
| Redis cache | Feed p95 > 800 ms after query/index tuning, or session lookups > 20 % of DB time | In-process LRU + PG |
| Dedicated queue (Redis/RabbitMQ/SQS) | Sustained > 300 tasks/s claimed, or task-table bloat harms other queries after tuning autovacuum | PG queue |
| Search engine (OpenSearch/Typesense) | FTS p95 > 800 ms at > 1M open jobs, or need for typo-tolerant multilingual search | PG FTS + pg_trgm |
| Read replica | Primary CPU > 60 % with read share > 70 % | Single primary |
| Partitioning `job_match` | > 100M rows or vacuum lag | Plain table with per-user indexes |
| Separate worker deployments per queue | Queue interference observed (collect starving notify) | Per-queue concurrency limits |
| Multi-region | Paying customers require residency or latency demands it | One region (DEC-03: India or EU, chosen in V2-4) |

## 6. Performance budgets

PRD-NFR-002: feed/search ≤ 800 ms p95, job detail ≤ 400 ms p95, writes ≤ 300 ms p95 at the modelled load. PRD-NFR-003: new job → match ≤ 30 min p95, match → instant alert ≤ 15 min p95. Load tests (TC-PERF-01..03) run before Gate 6 with a synthetic dataset at the §2 sizes.
