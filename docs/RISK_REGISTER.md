# JobRadar — Risk Register and Feasibility Matrix

Scale: Likelihood (L) and Impact (I) each 1–3; Score = L×I. Owner: who acts (D = development, O = owner).

| ID | Risk | Category | L | I | Score | Mitigation | Owner | Status |
|---|---|---|---|---|---|---|---|---|
| R-01 | Few tier-1 jobs (remote USD + India allowed) exist in the reachable sources | Product | 3 | 3 | 9 | No minimum volume; measure the real yield in Phase 1; company discovery adds boards; Gmail alerts in Phase 6 | D/O | Open |
| R-02 | Remote eligibility is ambiguous in most postings ("Remote" without countries) | Data | 3 | 2 | 6 | Evidence ladder; `unknown` label; needs-review queue; Himalayas structured restrictions | D | Designed |
| R-03 | Lever public endpoint unverified (official doc unreadable today, probe failed from the doc tool) | Source | 2 | 2 | 4 | GO-VERIFY gate in Phase 1 | D | Open |
| R-04 | Source terms change or access gets blocked (Remotive blocks >2 req/min; RemoteOK suspends without link-back) | Source/legal | 2 | 2 | 4 | Attribution built in, conservative rate limits, `terms_checked_at`, 90-day re-check warning, health alerts | D | Designed |
| R-05 | Indian employers on Workday / Naukri / LinkedIn are not reachable directly | Coverage | 3 | 2 | 6 | Stated limitation; Gmail alerts; manual intake; careers link shown for manual check | O | Accepted |
| R-06 | Gmail in Testing mode expires every 7 days | Integration | 2 | 2 | 4 | Personal (or Internal) user type, verified; warn if fallback is used | O | Designed |
| R-07 | LLM hallucinated claims in resumes or cover letters | Trust | 2 | 3 | 6 | Claim-ID provenance, exact number/date/employer validation, invalid materials blocked, human review | D | Designed |
| R-08 | Prompt injection via JD or email | Security | 2 | 2 | 4 | No tools or actions for the LLM, schema-only outputs, delimiting, test corpus | D | Designed |
| R-09 | SSRF through manual intake or company website checks | Security | 2 | 3 | 6 | `safe_fetch` policy with IP pinning, redirect re-validation, size and type limits, tests | D | Designed |
| R-10 | Telegram bot token leakage via logs (httpx logs URLs that contain the token), API responses or DB dumps | Security | 2 | 3 | 6 | Write-only API field, AES-GCM at rest with key outside DB, only the bot process decrypts, logger levels, redaction processor, contract and redaction tests, UI rotation | D | Designed |
| R-11 | Unauthorized Telegram access | Security | 1 | 3 | 3 | Numeric ID only, pairing code + authenticated confirmation, rate limits, tests | D | Designed |
| R-12 | Duplicate jobs or duplicate status changes | Data | 2 | 2 | 4 | Unique constraints, idempotency keys, fuzzy-merge review | D | Designed |
| R-13 | Wrong closure marking hides an open job | Data | 2 | 2 | 4 | Conservative verification states; never close on a single 4xx/5xx | D | Designed |
| R-14 | LLM cost overrun | Cost | 1 | 2 | 2 | Run and month caps, pre-call estimate, cache, deterministic-first, 80% alert | D | Designed |
| R-15 | LLM model names or prices change (models get retired) | Ops | 3 | 1 | 3 | Models and prices in DB config, not code; price-confirmed date; fallback chain | D/O | Designed |
| R-16 | Scheduler duplicates or misses runs (restart, DST) | Reliability | 2 | 2 | 4 | Advisory-lock leader, partial unique index, misfire policy, tests | D | Designed |
| R-17 | Worker crash mid-run leaves a stuck "running" state | Reliability | 2 | 2 | 4 | Heartbeat + reaper, `acks_late`, PG-authoritative state | D | Designed |
| R-18 | Backup exists but cannot be restored | Ops | 2 | 3 | 6 | Automated monthly restore test, status shown honestly | D/O | Designed |
| R-19 | Host exposed publicly by misconfiguration | Security | 1 | 3 | 3 | api bound to 127.0.0.1, PG/Redis internal network, Tailscale Serve (not Funnel), `doctor` checks | D/O | Designed |
| R-20 | TypeScript 7 is incompatible with typescript-eslint (peer <6.1) | Dependency | 3 | 1 | 3 | Pin TS 5.9.3 (or 6.0.x) | D | Mitigated |
| R-21 | python-telegram-bot pins httpx <0.29 while httpx 0.29 is out | Dependency | 3 | 1 | 3 | Pin httpx 0.28.x project-wide; re-check on PTB upgrades | D | Mitigated |
| R-22 | TanStack Table v9 vs shadcn recipes (v8) | Dependency | 2 | 1 | 2 | Start on v8.21.3; evaluate v9 in Phase 5 | D | Mitigated |
| R-23 | Python 3.12 is security-only | Dependency | 1 | 1 | 1 | Plan an upgrade to 3.13 after MVP | D | Accepted |
| R-24 | Redis 8 licence (AGPLv3 option) concern | Legal | 1 | 1 | 1 | Private use; Valkey drop-in available | O | Accepted |
| R-25 | Company discovery creates noisy or wrong merges | Data | 2 | 2 | 4 | Deterministic keys, review queue, thresholds, suppression | D | Designed |
| R-26 | Common Crawl terms not yet read; index heavily rate-limited | Source/legal | 2 | 1 | 2 | Deferred until the terms are read; single-threaded with sleeps | D | Open |
| R-27 | Scope creep: spec plus discovery engine is large for one maintainer | Delivery | 3 | 2 | 6 | Strict MVP (PLAN.md), phase gates, deferred list | O/D | Open |
| R-28 | Seed profile details unconfirmed (notice, CTC; some skill claims lack evidence, e.g. Kubernetes) | Trust | 2 | 2 | 4 | Profile starts as draft; owner approves claims; validator warnings | O | Open |
| R-29 | Workday/SmartRecruiters companies detected but not fetchable, which can frustrate | UX | 3 | 1 | 3 | Clear "unsupported for fetching" status plus careers link | D | Designed |
| R-30 | Doc-tool fetches (Remotive robots refusal, Lever client error) may not reflect real server access | Verification | 2 | 1 | 2 | Phase 1 live probes from the owner's host, reported with timestamps | D | Open |

## Feasibility matrix (component level)

| Component | Feasibility | Confidence | Key dependency / caveat |
|---|---|---|---|
| ATS ingestion (Greenhouse, Ashby) | Feasible | High | Documented public GETs, live-checked |
| ATS ingestion (Lever, Workable public) | Probably feasible | Medium | Phase gates |
| Remote boards (Himalayas, RemoteOK, Remotive, WWR) | Feasible | High | Attribution and rate rules |
| Aggregators (Adzuna) | Conditional | Medium | Key; India unconfirmed |
| Aggregators (JSearch, SerpApi) | Feasible, paid | Medium | Approval, terms read |
| Careerjet, Workday, Working Nomads, restricted sites | Not feasible | High | Terms or no API |
| Gmail alerts | Feasible | Medium-high | Personal user type; parsers need real samples |
| Deterministic scoring & eligibility | Feasible | High | Quality depends on taxonomy tuning |
| LLM enrichment / materials with provenance | Feasible | Medium | Validator strictness vs usefulness needs tuning on real JDs |
| Telegram bot + secure pairing | Feasible | High | Standard Bot API |
| PG scheduler | Feasible | High | Owned code, well-understood |
| Web UI per specs | Feasible | High | Effort is the main cost |
| Company discovery v1 (signals, ATS, Wikidata) | Feasible | Medium | Coverage bounded by public ATS usage |
| Docker Compose + Tailscale + backups | Feasible | High | Owner host |
