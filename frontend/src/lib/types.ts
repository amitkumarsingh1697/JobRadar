// Shapes returned by the JobRadar API (backend/src/jobradar/application/*View).

export type Eligibility = "eligible" | "uncertain" | "rejected" | "unevaluated";
export type IndiaEligibility = "confirmed" | "likely" | "unknown" | "excluded";
export type RemoteType = "remote" | "hybrid" | "onsite" | "unknown";
export type AppStatus =
  | "new" | "shortlisted" | "applied" | "assessment" | "interview" | "offer" | "rejected"
  | "skipped" | "withdrawn" | "closed" | "follow_up_due" | "no_response";

export interface Salary {
  raw?: string | null;
  min?: string | number | null;
  max?: string | number | null;
  currency?: string | null;
  period?: string | null;
  kind?: string | null;
}

export interface Job {
  id: string;
  title: string;
  company: string;
  locations: string[];
  remote_type: RemoteType;
  posted_at: string | null;
  posted_at_kind: string;
  first_seen_at: string;
  sources: string[];
  url: string;
  apply_url: string | null;
  salary: Salary;
  is_fixture: boolean;
  eligibility: Eligibility;
  priority: number | null;
  india_eligibility: IndiaEligibility;
  location_tier: number | null;
  verification_state: string;
  /** CANONICAL §3: discovered, open_unverified, open_verified, stale, removed_from_source, closed, expired … */
  lifecycle_status?: string;
  /** Retired with the v1 grouping (M4.5); always empty. */
  similar_ids: string[];
  application_status: AppStatus | null;
  experience_min: number | null;
  experience_max: number | null;
  seniority: string;
  employment_type: string | null;
  /** Interim (DEC-10.10): other stored postings with the same company and title. */
  /** Retired with the v1 grouping (M4.5); always empty. */
  other_postings: OtherPosting[];
  other_postings_total: number;
  /** EB-074: more postings merged into this job (another site or link). */
  also_posted: number;
  /** JR-P1-01: who decided `eligibility`: your own verdict, the matching, or the old evaluator. */
  eligibility_source?: "you" | "matching" | "v1";
  /** JR-P1-06: how the pay compares with your expected salary (matching only). */
  salary_status?: string | null;
  /** Why the job is in "Worth a look"; empty in other views. */
  worth_reasons?: string[];
  /** How well the job fits the profile (matching only). */
  band?: MatchBand | null;
}

export type MatchBand = "strong" | "good" | "partial" | "weak";

/** What the match score means, on GET /jobs/{id}; null when the old evaluator is in use. */
export interface MatchExplanation {
  rank_score: number;
  band: MatchBand;
  confidence: "high" | "medium" | "low";
  relevance: number | null;
  coverage: number;
  reasons: { text: string; tone: "good" | "concern" | "blocker" | "info" }[];
  score_parts: {
    role_fit: number;
    role_fit_share: number;
    preferences: number;
    preferences_share: number;
    components: { key: string; weight: number; score: number | null }[];
  };
}

/** GET /api/v2/jobs/{id}/eligibility (JR-P1-01). */
export interface EligibilityReview {
  job_id: string;
  eligibility: Eligibility;
  decided_by: "you" | "matching" | "v1";
  matching: {
    eligibility: "eligible" | "likely_eligible" | "unknown" | "ineligible";
    confidence: "high" | "medium" | "low";
    rules: Record<string, "pass" | "unknown" | "fail">;
    explanation: string[];
    computed_with: string;
  } | null;
  failed: string[];
  missing: string[];
  evidence: { against: string[]; for: string[] };
  confidence: "high" | "medium" | "low";
  recommended_action: string;
  your_verdict: { verdict: "eligible" | "ineligible"; note: string | null; updated_at: string } | null;
}

/**
 * Interim (DEC-10.10): another posting with the same company and title. Grouping is by
 * company + title only, so it may be a separate opening; it keeps its own id and links.
 * EB-074 (V2-4) replaces this.
 */
export interface OtherPosting {
  id: string;
  place: string;
  locations: string[];
  remote_type: RemoteType;
  sources: string[];
  url: string;
  apply_url: string | null;
  eligibility: Eligibility;
  application_status: AppStatus | null;
  priority: number | null;
}

export interface Posting {
  description: string;
  tags: string[];
  department: string | null;
  employment_type: string | null;
  seniority: string;
  experience_min: number | null;
  experience_max: number | null;
  experience_evidence: string | null;
  last_seen_at: string | null;
  closed_at: string | null;
}

export interface FitnessComponent {
  name: string;
  score: number | null;
  weight: number;
  evidence: string[];
}

export interface PriorityPart {
  score: number;
  weight: number;
  why: string;
}

export interface Explanation {
  job_id: string;
  eligibility: Eligibility;
  reasons: string[];
  uncertainties: string[];
  flags: string[];
  india_eligibility: IndiaEligibility;
  india_evidence: { quote: string; source: string }[];
  location_tier: number | null;
  seniority: string;
  experience: { min: number | null; max: number | null; evidence: string | null; ambiguous: boolean };
  fitness: number | null;
  fitness_coverage: number;
  low_evidence: boolean;
  fitness_components: FitnessComponent[];
  priority: number;
  priority_parts: Record<string, PriorityPart>;
  confidence: string;
  confidence_value: number;
  confidence_missing: string[];
  gaps: string[];
  computed_at: string;
  notes: string[];
}

export interface StatusEvent {
  at: string;
  from_status: AppStatus | null;
  to_status: AppStatus;
  actor: string;
  note: string | null;
}

export interface Application {
  job_id: string;
  title: string;
  company: string;
  status: AppStatus;
  status_changed_at: string;
  applied_at: string | null;
  follow_up_at: string | null;
  apply_url: string | null;
  history: StatusEvent[];
  applied_via: AppliedVia | null;
  applied_reference: string | null;
  acknowledgement: { subject: string; received_at: string; sender: string } | null;
}

export type MaterialKind = "resume_in" | "resume_us" | "cover_letter";

export interface Material {
  id: string;
  job_id: string;
  job_title: string;
  company: string;
  kind: MaterialKind;
  mode: string;
  model: string | null;
  status: string;
  page_count: number | null;
  page_limit: number;
  render_checked: boolean;
  path: string | null;
  validation: Record<string, unknown>;
  keyword_coverage: { covered?: string[]; in_profile_not_used?: string[]; not_in_profile?: string[] };
  created_at: string | null;
  reviewed_at: string | null;
}

export type AssistStatus = "queued" | "running" | "ready" | "needs_you" | "closed" | "failed";

export interface Assist {
  id: string;
  job_id: string;
  job_title: string;
  company: string;
  ats: "greenhouse" | "lever" | "ashby";
  form_url: string;
  status: AssistStatus;
  filled: string[];
  left_for_you: string[];
  note: string | null;
  final_url: string | null;
  has_screenshot: boolean;
  resume_material_id: string | null;
  cover_letter_material_id: string | null;
  created_at: string | null;
  ready_at: string | null;
  finished_at: string | null;
}

export interface ReviewDocument {
  id: string;
  name: string;
  kind: MaterialKind;
}

export interface ReviewItem {
  key: string;
  question: string;
  value: string | null;
  source: string | null;
  required: boolean;
  options: string[];
  note: string | null;
  yours: boolean;
  editable: boolean;
}

/** The application email for a posting that asks for one (JR-P3-01 part 2). */
export interface EmailDraft {
  to: string;
  addresses: { email: string; why: string; context: string | null; warning: string | null }[];
  subject: string;
  body: string;
  edited: boolean;
  attachment: string | null;
  accounts: string[];
  draft_in: string | null;
  draft_saved_at: string | null;
  draft_current: boolean;
}

/** Everything an application form would get for one job, before anything opens (JR-P3-01). */
export interface ApplicationReview {
  job_id: string;
  title: string;
  company: string;
  route: "form" | "email" | "manual";
  route_note: string | null;
  ats: Assist["ats"] | null;
  form_url: string | null;
  posting_url: string | null;
  emails: string[];
  resumes: ReviewDocument[];
  cover_letters: ReviewDocument[];
  resume_id: string | null;
  cover_letter_id: string | null;
  fields: ReviewItem[];
  questions: ReviewItem[];
  questions_known: boolean;
  if_asked: ReviewItem[];
  not_stated: string[];
  gaps: string[];
  blockers: string[];
  fingerprint: string;
  approved: boolean;
  approved_at: string | null;
  email: EmailDraft | null;
}

export interface SavedAnswer {
  id: string;
  topic: string | null;
  question: string;
  answer: string;
  country_code: string | null;
  updated_at: string;
}

export interface AnswersOverview {
  answers: SavedAnswer[];
  topics: { key: string; label: string; example: string; by_country: boolean }[];
  suggestions: { topic: string; label: string; answer: string; source: string; country_code: string | null }[];
}

export type AppliedVia = "form" | "email" | "company_site" | "job_board" | "referral" | "other";

export interface AssistReadiness {
  enabled: boolean;
  allowed: boolean;
  reason: string | null;
  ats: Assist["ats"] | null;
  form_url: string | null;
  resumes: string[];
  cover_letters: string[];
  active: Assist | null;
}

export interface JobDetail {
  job: Job;
  posting: Posting;
  explanation: Explanation;
  match?: MatchExplanation | null;
  application: Application | null;
  materials: Material[];
}

export interface JobCounts {
  top: number;
  new: number;
  review: number;
  saved: number;
  all: number;
  /** "Worth a look": strong matches a little under your minimum pay. */
  worth: number;
}

export interface RunSource {
  source_key: string;
  status: string;
  fetched: number;
  normalized: number;
  rejected: number;
  deduplicated: number;
  retained: number;
  duration_ms: number;
  requests: number;
  error_kind: string | null;
  error_detail: string | null;
  skip_reason: string | null;
}

export interface Run {
  id: string;
  status: string;
  trigger: string;
  is_fixture: boolean;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  totals: Record<string, number | undefined>;
  error_summary: string | null;
  stages: [string, string, Record<string, unknown>][];
  sources: RunSource[];
  kind: string;
  schedule_id: string | null;
}

export interface Task {
  id: string;
  kind: string;
  status: "queued" | "running" | "succeeded" | "failed";
  created_at: string;
  finished_at: string | null;
  result: Record<string, unknown> | null;
  error: string | null;
}

export interface Session {
  id: string;
  username?: string;
  created_at?: string;
  expires_at?: string;
  /** The signed-in user's id (v2 identity, migration 0011). */
  user_id?: string | null;
}

/** Product brand from JR_BRAND_* (PRD-MODE-006). Public: shown before sign-in too. */
export interface Brand {
  name: string;
  url: string;
  support_email: string;
  bot_username: string;
  has_logo: boolean;
}

export type CapabilityLayer = "everyday" | "operations" | "advanced";

/** GET /auth/me: the session plus what this edition offers (EDITIONS.md). */
/** GET /auth/csrf: public, so pages before sign-in know the edition. */
export interface PublicAuth {
  csrf_token: string;
  mode: "self_hosted" | "saas";
  owner_configured?: boolean;
  terms_version?: string;
  privacy_version?: string;
}

/** GET /me: the signed-in user's own account. */
export interface Account {
  id: string;
  email: string;
  email_verified: boolean;
  status: string;
  display_name: string | null;
  timezone: string;
  country_code: string | null;
  locale: string;
  created_at: string;
  /** Set while a deletion is pending (SaaS); it can still be cancelled. */
  deletion_requested_at?: string | null;
}

export interface InboxItem {
  id: string;
  category: NotifyKind;
  title: string;
  body: string | null;
  job_id: string | null;
  created_at: string;
  read_at: string | null;
  channel: string;
  delivery: "pending" | "sent" | "failed" | "expired" | "suppressed";
}

export type NotifyKind = "instant_alert" | "daily_digest" | "weekly_digest" | "application_reminder" | "source_issue" | "account";

export interface RoundUpSetting {
  enabled: boolean;
  every_hours: number;
  min_score: number;
  quiet_start: string | null;
  quiet_end: string | null;
  reminders: boolean;
  last_run_at: string | null;
}

export interface DeliverySetting {
  channel: "telegram";
  kind: NotifyKind;
  label: string;
  enabled: boolean;
  max_per_day: number | null;
  quiet_start: string | null;
  quiet_end: string | null;
}

export interface SavedSearch {
  id: string;
  name: string;
  filters: Record<string, unknown>;
  alert_mode: "none" | "instant" | "daily" | "weekly";
  min_band: "strong" | "good" | "partial" | "weak" | null;
  channels: ("web" | "telegram" | "email")[];
  is_default: boolean;
  /** No alerts until resumed. */
  paused: boolean;
  /** Role families this search is limited to; empty is any role. */
  role_focus: string[];
  /** How much each part of the match counts here; a missing part counts as usual. */
  weights: Partial<Record<SearchPart, SearchWeight>>;
  /** Alerts only for jobs scoring at least this. */
  min_score: number | null;
  last_run_at: string | null;
  created_at: string;
}

export type SearchPart = "skills" | "role" | "experience" | "leadership" | "preferences";
export type SearchWeight = "off" | "less" | "normal" | "more";

export interface SearchRun {
  saved_search: SavedSearch;
  total: number;
  new: number;
  since: string;
  jobs: Job[];
}

export interface DataExport {
  id: string;
  status: "ready" | "downloaded" | "expired" | "failed";
  created_at: string;
  expires_at: string;
  downloaded_at: string | null;
  size_bytes: number | null;
  tables: number | null;
}

export interface ConsentState {
  kind: "terms" | "privacy" | "ai_processing" | "marketing";
  granted: boolean;
  version: string | null;
  at: string | null;
}

export interface AiNotice {
  available: boolean;
  provider: string | null;
  label: string;
  where: string;
  retention: string;
}

/** One outside AI provider (JR-P2-05). The key itself is never returned. */
export interface AiProvider {
  provider: string;
  name: string;
  company: string;
  caution: string | null;
  keys_url: string | null;
  base_url: string | null;
  has_key: boolean;
  model: string | null;
  monthly_token_limit: number;
  active: boolean;
  consented: boolean;
  tested_at: string | null;
  last_error: string | null;
  used: { calls: number; failed: number; tokens: number };
}

export interface AiChoice {
  active: string | null; // "local", a provider, or null when no AI is available
  label: string;
  local_model: string | null;
  sent: string;
  not_sent: string;
  providers: AiProvider[];
}

export interface DeviceSession {
  id: string;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  user_agent: string | null;
  current: boolean;
}

export interface Me {
  session: Session;
  mode: "self_hosted" | "saas";
  brand: Brand;
  /** "new": the per-user matching scores jobs; "v1": the old evaluator does. */
  match_source?: "new" | "v1";
  capabilities: { key: string; layer: CapabilityLayer }[];
}

export interface DashboardSummary {
  last_run: Run | null;
  top_jobs: Job[];
  applications_by_status: Partial<Record<AppStatus, number>>;
  companies_by_status: Record<string, number>;
}

export interface Source {
  key: string;
  display_name: string;
  enabled: boolean;
  feasibility: string;
  health: string;
  last_success_at: string | null;
}

export type ScheduleKind = "pipeline" | "company_discovery" | "gmail_sync" | "backup";

export interface Schedule {
  id: string;
  name: string;
  kind: ScheduleKind;
  cron: string;
  timezone: string;
  enabled: boolean;
  next_run_at: string | null;
  last_run_id: string | null;
  params: { sources?: string[]; max_probes?: number } & Record<string, unknown>;
}

export interface ScheduleEvent {
  at: string;
  kind: string;
  run_id: string | null;
  detail: string | null;
}

export interface Email {
  id: string;
  received_at: string;
  sender: string;
  sender_domain: string;
  subject: string;
  kind: string;
  confidence: string;
  evidence: string[];
  platform: string | null;
  company_hint: string | null;
  company_id: string | null;
  company_name: string | null;
  job_id: string | null;
  job_title: string | null;
  match_reason: string | null;
  suggested_status: AppStatus | null;
  review_state: string;
  leads: Record<string, unknown>[];
  excerpt: string | null;
  /** JR-P1-02 */
  needs_action?: boolean;
  action_done_at?: string | null;
  auto_status?: AppStatus | null;
  previous_status?: AppStatus | null;
  kind_source?: "rules" | "you";
  view?: "action" | "review" | "processed";
}

export interface GmailStatus {
  id: number | null;
  status: string; // not_configured | connected | invalid_grant | unreachable | disconnected
  can_draft: boolean;
  email: string | null;
  fingerprint: string | null;
  connected_at: string | null;
  last_sync_at: string | null;
  last_sync_count: number | null;
  last_error: string | null;
  filters: { senders?: string[]; label?: string | null; lookback_days?: number } & Record<string, unknown>;
  pending_review: number;
}

export type SourceHealth = "unknown" | "ok" | "degraded" | "failing" | "recovered";
export type Freshness = "fresh" | "stale" | "never";

/** An employer's board on a provider (GET /admin/employer-sources). */
export interface EmployerSource {
  id: string;
  employer: string;
  employer_id: string;
  provider: string;
  board_token: string;
  status: string;
  permission_status: string;
  health: SourceHealth;
  refresh_minutes: number;
  next_due_at: string | null;
  last_attempt_at: string | null;
  last_complete_success_at: string | null;
  consecutive_failures: number;
  last_job_count: number | null;
  fresh: Freshness;
}

export interface ProviderHealth {
  provider: string;
  sources: number;
  health: Partial<Record<SourceHealth, number>>;
  fresh: number;
  stale: number;
  never: number;
  failing: string[];
  last_complete_success_at: string | null;
}

export interface SourceHealthSummary {
  providers: ProviderHealth[];
  runs_last_24h: Record<string, number>;
  generated_at: string;
}

/** GET /api/v2/jobs/{id}/postings (EB-074). */
export interface JobPosting {
  source: string;
  source_name: string;
  url: string;
  location_as_posted: string | null;
  first_seen_at: string | null;
  last_seen_at: string | null;
}

export interface PossibleDuplicate {
  job_id: string;
  title: string;
  employer: { id: string; name: string };
  reason: string;
  similarity: number | null;
}

export interface JobPostings {
  job_id: string;
  postings: JobPosting[];
  also_posted: number;
  possible_duplicates: PossibleDuplicate[];
}

/** One pay component through the shared salary formatter (PRD-SALARY-009/010). */
export interface PayLine {
  label: string | null;
  text: string;
  converted: string | null;
  status: "disclosed" | "no_currency" | "no_period" | "not_disclosed";
}

/** GET /api/v2/jobs/{id} (API-JOB-05): only the parts the SPA reads. */
export interface JobDetailV2 {
  job_id: string;
  also_posted: number;
  possible_duplicates: number;
  pay: PayLine[];
  /** Application emails the posting itself publishes; never guessed. */
  contacts?: { email: string; kind: "hr" | "general" }[];
}
