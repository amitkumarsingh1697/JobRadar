# Resume Intelligence

> Requirements: PRD-RESUME-*, PRD-PROFILE-*. Data: DATA_MODEL §3. API: API-RES-*, API-PRO-*. Today JobRadar has **no resume parsing**; the profile is a hand-written YAML claim file (CURRENT_ARCHITECTURE §6). The claim model stays for tailored materials in self-hosted mode; resume extraction is new.

## 1. Pipeline

```mermaid
flowchart TD
    U[Upload] --> V[Validate: size, magic bytes, zip/macro guards, page count]
    V -->|reject| X[status=rejected + reason]
    V --> S[Malware scan]
    S -->|infected| X
    S --> E[Encrypt + store original]
    E --> T[Text extraction]
    T -->|no text| X2[status=failed: no_text, suggest DOCX or text]
    T --> SEC[Section detection]
    SEC --> D[Deterministic extractors: dates, emails stripped, skills dictionary, education patterns]
    D --> L{LLM assist enabled?}
    L -- yes --> LL[LLM structured extraction to ResumeExtractionV1 schema]
    L -- no --> M
    LL --> VAL[Schema + consistency validation]
    VAL --> M[Merge: deterministic wins on dates and skills dictionary; LLM fills titles, achievements]
    M --> C[Confidence scoring per field]
    C --> P[Draft candidate profile, provenance=resume_extracted]
    P --> R[Role-family inference]
    R --> UI[User review and correction]
    UI --> CF[Confirmed profile v+1 → match.user_rescore]
```

## 2. Validation and limits

| Check | Rule | Error |
|---|---|---|
| Size | ≤ 5 MiB | `file_too_large` |
| Type | Magic bytes PDF / DOCX / UTF-8 text; declared MIME and extension ignored | `unsupported_media_type` |
| DOCX safety | Zip entries ≤ 1,000, uncompressed ≤ 50 MiB, compression ratio ≤ 100, no `vbaProject.bin`, no external relationships fetched | `resume_rejected: unsafe_document` |
| PDF safety | Not encrypted; ≤ 10 pages; JavaScript/embedded files ignored (never executed); parsed with a pure-Python/limited parser in a subprocess with 30 s CPU limit and 512 MiB memory limit | `encrypted_pdf`, `too_many_pages`, `parse_timeout` |
| Malware | ClamAV signature scan (SaaS); self-hosted optional | `malware` |
| Text yield | ≥ 300 characters of text; scanned image-only PDFs are rejected at launch (OCR is a later option) | `no_text` |
| Per user | ≤ 5 stored resumes (Free 1, see PRD §25), 10 uploads/day | `quota_exceeded` |

Recommended libraries (evaluate licences before use): `pypdf` (BSD) or `pdfminer.six` (MIT) for PDF text; `python-docx` (already a dependency) for DOCX. PyMuPDF is faster but AGPL — avoid in the SaaS unless licensed.

## 3. Section detection

Heading classifier over lines: a line is a heading candidate if short (≤ 5 words), title-cased or upper-cased, followed by a break; mapped through a synonym table to `summary, experience, education, skills, certifications, projects, achievements, publications, other`. Content between headings belongs to the section. If no headings are found, the whole text is `other` and confidence of every extracted field is capped at 0.6.

## 4. Field extraction

| Field | Method | Confidence basis |
|---|---|---|
| Experience entries | Pattern for date ranges (`Mar 2019 – Present`, `2019-03 to 2021-11`, `03/2019 - 11/2021`, `2019 – 2021`) anchoring blocks; title/employer from the 1–2 lines around the range; LLM assist resolves ambiguous order | Exact month dates 0.9, year-only 0.7, inferred end ("Present") 0.8 |
| Total experience | Union of non-overlapping ranges (overlaps counted once); internships and education excluded; gaps reported | 0.9 if all ranges month-precise, else 0.7 |
| Relevant experience | Months in entries whose title maps to an approved role family or whose skills overlap ≥ 50 % with the family's core skills | Derived |
| Skills | Dictionary match (`skill_alias`) over skills section (tier hint: listed first → primary) and experience bullets (years = span of entries mentioning the skill; last used = latest entry) | 0.9 in skills section + experience, 0.75 one place, 0.6 fuzzy/spelling-corrected |
| Primary vs secondary | Primary if used in ≥ 2 entries or ≥ 3 years or in the last 2 years with ≥ 1 year; else secondary | Rule-based |
| Cloud, frameworks, architecture | Skill `category` from the dictionary; architecture keywords (`microservices`, `event-driven`, `distributed systems`, `system design`, `DDD`) | |
| Domain | Domain keyword dictionary (payments, banking, healthcare, e-commerce, telecom, adtech, …) applied to employer descriptions and bullets | 0.6–0.8 |
| Leadership / management | Phrases: "led a team of N", "managed N engineers", "hiring", "performance reviews", "mentored" → `leadership_level`; N → `team_size_managed_max` | 0.7; never above `tech_lead` without explicit "managed"/"reports" |
| Education | Degree patterns (B.Tech, BSc, MSc, MBA, PhD…), institution line, years | 0.85 |
| Certifications | Dictionary of common certs (AWS, GCP, Azure, CKA, PMP, …) + "Certified …" pattern | 0.85 |
| Projects, achievements | Bullets with metrics (`\d+%`, `\$\d`, `x faster`, latency/throughput units) | 0.7 |
| Personal data | Email, phone, address, photo, date of birth, gender, nationality are **detected and discarded** (not stored in the profile); the original file still contains them (encrypted) | — |

## 5. LLM assist (optional)

- Off in self-hosted unless Ollama is reachable (existing setting `JR_LLM_ENABLED`); in SaaS it uses the provider chosen under ADR-V2-011.
- Input: section texts with personal identifiers removed (regex redaction of email, phone, URLs other than portfolio links). Output: JSON matching `ResumeExtractionV1` (strict schema, `extra=forbid`), temperature 0.
- Validation: every extracted title/employer string must appear in the source text (substring after normalization); otherwise it is dropped. Dates must parse and lie between 1970 and today + 1 month. This is the same "no unsupported claims" principle the materials validator already enforces.
- Cache key: `sha256(extractor_version + model + redacted_text)` scoped to the user.
- Cost control: one call per upload (≈ 3k–8k tokens); re-extraction only on extractor version change or explicit request (counted against quota).

## 6. Confidence and uncertainty display

- Field-level confidence < 0.7 → shown with an "Check this" marker and excluded from `core_skills` until confirmed.
- Profile cannot be confirmed until: at least one experience entry or total experience is set, and at least 3 skills are confirmed.
- Matching uses unconfirmed facts only with confidence ≥ 0.7 and labels them in explanations (CANONICAL §11).

## 7. Correction workflow

1. Review screen shows sections side by side: extracted value, evidence snippet, confidence.
2. Bulk actions: "Confirm all high-confidence skills", "Reject".
3. Edits set `provenance=user_entered`; confirmations set `user_confirmed`.
4. Rejected skills set `removed_by_user=true` (sticky across re-extraction).
5. Confirm → `candidate_profile.version += 1`, `status=confirmed` → role inference → rescore (debounced).
6. Uploading a new resume creates a new extraction and a **diff** ("3 new skills, 1 new role"), never silently overwriting confirmed facts.

## 8. Quality measurement

Golden set: 60 synthetic resumes (no real personal data) covering formats (single/two-column PDF, DOCX, plain text), seniorities, regions (India, EU, US conventions), and edge cases (overlapping dates, gaps, career change, missing dates). Targets for launch (to be validated): skill extraction F1 ≥ 0.85, experience entries recall ≥ 0.9, total experience within ±6 months for ≥ 90 % of resumes, zero personal identifiers stored in profile fields. Tracked by `TC-RES-*`.

## 9. Self-hosted mode

Identical pipeline. Amit's existing YAML claim profile remains the source for tailored materials; the resume-derived candidate profile is the source for matching. Migration 0018 seeds `candidate_skill` from `preferences.profile.skills/core_skills` (provenance `user_entered`) so matching results do not change on upgrade.
