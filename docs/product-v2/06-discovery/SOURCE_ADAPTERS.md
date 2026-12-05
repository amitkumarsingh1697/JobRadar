# Source Adapters

> Builds on the implemented adapter protocol (`infrastructure/sources/base.py`: `fetch` via SafeFetcher + pure `parse`, `Capability`, `RatePolicy`, fixture tests). Requirements: PRD-SOURCE-*. Governance: [SOURCE_GOVERNANCE](SOURCE_GOVERNANCE.md). No provider below is "approved" by this document; permission status comes only from recorded reviews.

## 1. Interface (v2)

```python
class SourceAdapter(Protocol):
    key: ClassVar[str]                       # "greenhouse"
    display_name: ClassVar[str]
    version: ClassVar[str]                   # parser version, bumps on parse changes
    kind: ClassVar[SourceKind]               # ats | board | feed
    capability: ClassVar[Capability]         # structured remote/regions/salary, posted_at meaning, description
    rate_policy: ClassVar[RatePolicy]        # min interval, max pages, per-24h caps
    attribution: ClassVar[str]
    hosts: ClassVar[tuple[str, ...]]         # SafeFetcher host allowlist for this adapter
    config_model: ClassVar[type[BaseModel]]  # NEW: validates employer_source.config
    supports_single_job_check: ClassVar[bool]  # NEW: can confirm closure via a single-job endpoint

    async def fetch(self, fetcher: SafeFetcher, target: CollectTarget) -> FetchResult: ...
    def parse(self, payload: RawPayload) -> ParseResult: ...                 # pure, deterministic
    async def check_job(self, fetcher: SafeFetcher, target: CollectTarget, source_job_id: str) -> JobCheck: ...  # optional

@dataclass(frozen=True)
class FetchResult:
    payloads: list[RawPayload]
    complete: bool                           # True only if every page was fetched successfully
    pages: int
    requests: int
    http_status_last: int | None
    error_kind: ErrorKind | None             # CANONICAL_DEFINITIONS §13
```

Changes from v1: per-target fetch (one `employer_source`), explicit `complete` flag (absence evidence requires it), config schema, optional single-job check.

## 2. Common behaviour (all adapters)

| Concern | Rule |
|---|---|
| Network | SafeFetcher only (import-linter contract kept): public IPs, pinned connection, ≤ 5 redirects re-validated, byte cap 20 MiB, content-type allowlist |
| Identification | `User-Agent: JobRadar/<version> (+https://<public-domain>/bot)` with a page describing the bot and a contact address for employers (SaaS); self-hosted keeps today's configurable UA |
| Timeouts | Connect 10 s, read 30 s, total per page 60 s (existing `fetch_timeout_s`) |
| Retries | 3 attempts on timeout/429/5xx with full-jitter exponential backoff (base 2 s, cap 60 s); `Retry-After` honoured up to 10 min (beyond that → `rate_limited`, rescheduled) |
| Rate limits | Per-host minimum spacing (`RatePolicy.min_interval_s`) enforced across all workers via a PG advisory lock per host + `last_request_at` table; provider daily caps enforced per provider |
| Pagination | Adapter-specific; `max_pages` guard; any page failure → `complete=False` |
| Parsing | Pure; unknown fields ignored; missing required fields → `RejectedRecord`; never raises for one bad record |
| Parser versioning | `version` stored on `source_run` and `job_source_record`; a bump triggers reprocessing of retained raw payloads (≤ 30 days) |
| Error classification | Map to CANONICAL §13 |
| Last-good snapshot | `employer_source.last_good_run_id` points to the last `succeeded` run; its job set defines "currently listed" until a newer complete run exists |
| Health | Updated after each run (OBSERVABILITY §4) |
| Fixtures | Every adapter has recorded fixture payloads (sanitized) + golden parse output; live tests are marked `live` and never run in CI (existing) |

## 3. Provider matrix

Status column: **Implemented** = adapter exists in the repo; **Planned** = design only. Permission column describes what must be reviewed; it is not a decision.

| Provider | Kind | Endpoint (as documented by provider; re-verify at review) | Auth | Pagination | Structured remote / salary | Default refresh | Status |
|---|---|---|---|---|---|---|---|
| Greenhouse | ATS | Job Board API `GET boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true` | None | Single response | Location string; pay data only if published | 6 h | Implemented |
| Lever | ATS | Postings API `GET api.lever.co/v0/postings/{site}?mode=json` | None | `skip`/`limit` | `workplaceType`; `salaryRange` when published | 6 h | Implemented |
| Ashby | ATS | Job board API `GET api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=true` | None | Single response | `isRemote`; compensation when included | 6 h | Implemented |
| Workable | ATS | Public widget/accounts endpoint used by the existing adapter | None | Adapter-defined | Location fields | 6 h | Implemented (probe passed 2 Dec) |
| SmartRecruiters | ATS | Public Posting API `GET api.smartrecruiters.com/v1/companies/{id}/postings` | None for public postings | `offset`/`limit` | Location + remote flag | 6 h | Planned — terms review required |
| Workday | ATS | No documented public listing API identified | — | — | — | — | Not planned at launch (manual_only / employer feed) |
| Recruitee, Teamtailor, Personio | ATS | Public career-site JSON/XML feeds where documented by provider | Varies | Varies | Varies | 12 h | Planned (research) |
| Employer XML/JSON feed | Feed | Employer-provided URL | Optional token | Feed-defined | Varies | 6–12 h | Planned (generic adapter with field mapping config) |
| schema.org JobPosting on permitted employer pages | Custom | Employer page HTML, JSON-LD only | None | Sitemap-driven, capped | `jobLocationType`, `applicantLocationRequirements`, `baseSalary` | 24 h | Planned; only with `permitted_by_employer` |
| Himalayas, Remotive, RemoteOK, We Work Remotely | Board | Existing adapters | None | Existing | Varies | Provider caps (Remotive ≤ 4/day) | Implemented — aggregator; listings are `open_unverified` |
| Hacker News "Who is hiring" | Board | HN Firebase/Algolia API (existing) | None | Thread | Free text | 24 h | Implemented |

## 4. Failure scenarios (required behaviour)

| Scenario | Detection | Behaviour |
|---|---|---|
| Portal changes structure | Parse reject rate > 20 % or required field missing in > 50 % of records | `source_run.status=partial`, health event `schema_change_suspected`, admin alert; jobs from this run update only fields that parsed; **no absence evidence** recorded |
| API changes (new version, field renamed) | Same as above, or HTTP 410/404 on API path for all boards of a provider | Provider-level health `failing`; all its sources paused automatically after 3 runs; adapter fix + version bump |
| Endpoint unavailable | Timeouts/5xx after retries | `failed`; `consecutive_failures++`; backoff doubles the interval up to 24 h; jobs stay in their state (→ `stale` after 2× refresh interval) |
| Source blocks automated requests | 401/403, challenge page detected (HTML where JSON expected, known challenge markers) | `blocked`; source paused immediately (no retry storm); admin review — do not attempt to bypass |
| Company changes ATS | Board 404 twice + careers page shows a new ATS | Rediscovery (EMPLOYER_DISCOVERY §4, step 10) |
| Unexpected empty results | J-2 rule | `suspect_empty`; treated as failed for lifecycle; second consecutive empty after 12 h with a 200 from the board **and** the careers page also showing no jobs → accepted as complete |
| Job disappears from one source | Absent from a complete run | Record absence on that `job_source_record`; job lifecycle changes only per CANONICAL §3 (other sources still listing it keep it open) |
| Malformed/incomplete data | Validation | Record-level reject with reason; counts on `source_run` |

## 5. Adding a new adapter (definition of done)

1. Provider terms reviewed and recorded (`source_permission_review`, scope provider).
2. Adapter implements the protocol + `config_model`; hosts allowlisted.
3. ≥ 3 sanitized fixture payloads incl. pagination and an error payload; golden parse tests; property test that `parse` never raises.
4. Live probe command passes on ≥ 3 real boards (manual, recorded in the PR).
5. Capability metadata documented here.
6. Default refresh interval ≥ provider guidance.
