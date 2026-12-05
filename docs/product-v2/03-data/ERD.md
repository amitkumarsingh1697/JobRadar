# Entity-Relationship Diagrams (v2 target)

Columns are abbreviated to keys and the fields that explain the relationship. Full definitions: [DATA_MODEL](DATA_MODEL.md). Split into four diagrams so each stays readable.

## 1. Identity, candidate and preferences (user-owned)

```mermaid
erDiagram
    app_user ||--o{ user_identity : "signs in with"
    app_user ||--o{ user_session : has
    app_user ||--o{ user_consent : records
    app_user ||--o{ resume : uploads
    resume ||--o{ resume_extraction : "parsed into"
    app_user ||--|| candidate_profile : owns
    app_user ||--o{ candidate_skill : has
    app_user ||--o{ candidate_experience : has
    app_user ||--o{ candidate_education : has
    app_user ||--o{ candidate_certification : has
    app_user ||--o{ candidate_role : targets
    app_user ||--o{ preference_revision : versions
    app_user ||--o{ user_location_preference : sets
    app_user ||--|| user_search_preference : sets
    app_user ||--o{ user_employer_preference : sets
    candidate_skill }o--o| skill : "maps to"
    candidate_role }o--|| role_family : selects
    user_location_preference }o--|| country : "refers to"

    app_user {
        uuid id PK
        citext email UK
        text status
        char country_code
    }
    resume {
        uuid id PK
        uuid user_id FK
        text status
        bool is_primary
    }
    candidate_profile {
        uuid user_id PK
        int version
        text status
    }
    candidate_role {
        uuid id PK
        uuid user_id FK
        uuid role_family_id FK
        text state
    }
```

## 2. Employers, sources and collection (global)

```mermaid
erDiagram
    employer ||--o{ employer_alias : "known as"
    employer ||--o{ employer_domain : owns
    employer ||--o{ employer_fact : "described by"
    employer ||--o{ employer_country_presence : "operates in"
    employer ||--o{ employer_source : "publishes jobs via"
    source_provider ||--o{ employer_source : "adapter for"
    employer_source ||--o{ source_run : "collected by"
    employer_source ||--o{ source_health_event : reports
    employer_source ||--o{ source_permission_review : "reviewed in"
    source_provider ||--o{ source_permission_review : "reviewed in"
    source_run }o--|| task : "executed as"
    employer ||--o{ employer_suggestion : "suggested as"

    employer {
        uuid id PK
        text normalized_name UK
        text registry_status
        text category
    }
    employer_source {
        uuid id PK
        uuid employer_id FK
        varchar provider_key FK
        varchar board_token
        text status
        text permission_status
        timestamptz next_due_at
    }
    source_run {
        uuid id PK
        uuid employer_source_id FK
        text status
        text error_kind
    }
    source_provider {
        varchar key PK
        text kind
        text permission_status
    }
```

## 3. Jobs (global) and matching (user-owned)

```mermaid
erDiagram
    employer ||--o{ job : posts
    job ||--o{ job_source_record : "seen as"
    job ||--o{ job_source_identity : "identified by"
    job ||--o{ job_location : "located in"
    job ||--o{ job_remote_eligibility : "open to"
    job ||--o{ job_compensation : pays
    job ||--o{ job_skill : requires
    job ||--o{ job_role_mapping : "classified as"
    job ||--o{ job_event : history
    job_skill }o--|| skill : "refers to"
    job_role_mapping }o--|| role_family : "refers to"
    role_family }o--|| role_category : "belongs to"
    role_family ||--o{ role_title : "titled"
    role_family ||--o{ role_family_skill : expects
    job_compensation }o--o| fx_rate : "converted with"
    app_user ||--o{ job_match : receives
    job ||--o{ job_match : "matched to"
    job_match ||--o{ job_match_score : "history"

    job {
        uuid id PK
        uuid employer_id FK
        text lifecycle_status
        text work_arrangement
        text remote_scope
        tsvector search_tsv
    }
    job_match {
        uuid user_id PK
        uuid job_id PK
        text eligibility
        numeric relevance
        numeric rank_score
        text user_state
    }
    job_compensation {
        uuid id PK
        uuid job_id FK
        text component
        text disclosure_type
        char currency
        numeric usd_annual_max
    }
```

## 4. Engagement: applications, notifications, Telegram, billing

```mermaid
erDiagram
    app_user ||--o{ application : tracks
    job ||--o{ application : "applied to"
    application ||--o{ application_event : history
    application }o--o| resume : "used"
    app_user ||--o{ saved_search : saves
    app_user ||--o{ search_schedule : schedules
    app_user ||--o{ notification_preference : configures
    app_user ||--o{ notification : receives
    notification ||--o{ notification_item : contains
    notification_item }o--|| job : about
    app_user ||--o| telegram_account : links
    app_user ||--o{ telegram_link_token : issues
    app_user ||--o| subscription : "subscribes to"
    subscription }o--|| plan : "on"
    app_user ||--o{ usage_counter : meters
    app_user ||--o{ data_export_request : requests
    app_user ||--o{ account_deletion_request : requests
    app_user ||--o{ audit_event : "subject of"

    application {
        uuid id PK
        uuid user_id FK
        uuid job_id FK
        text stage
        text outcome
    }
    notification {
        uuid id PK
        uuid user_id FK
        text channel
        text status
        varchar dedupe_key UK
    }
    telegram_account {
        uuid id PK
        uuid user_id FK
        bigint telegram_user_id
        bigint chat_id
    }
```
