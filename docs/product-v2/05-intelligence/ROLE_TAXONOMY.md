# Role Taxonomy, Role Inference and Search Strategy

> Canonical levels: CANONICAL_DEFINITIONS §10. Data: DATA_MODEL §5. Requirements: PRD-ROLE-*.
> Today: `RoleTargets.families` in `domain/preferences.py` hard-codes seven Java-centric families with title phrases, plus an `off_target` list. v2 moves this into data and generalizes it.

## 1. Structure

```text
role_category  (Engineering, Data & AI, Infrastructure & Cloud, Architecture, Engineering Management, Product, ...)
  └─ role_family (Backend Engineering)          leadership_expected, related skills, exclusions
       ├─ child role_family (Java Backend)      inherits parent's titles and skills
       └─ role_title rows                       canonical | synonym | excluded, with seniority hints
```

A job maps to **many** families (`job_role_mapping`), a candidate approves **many** families (`candidate_role`). Parent/child: a job mapped to `java_backend` also counts for `backend_engineering`; a candidate who approves the parent sees child-family jobs.

## 2. Initial taxonomy (launch seed, version 1)

| Category | Family (slug) | Parent | Canonical titles (examples) | Core skills (required/common) | Leadership |
|---|---|---|---|---|---|
| Engineering | Backend Engineering (`backend_engineering`) | — | Backend Engineer, Software Engineer (Backend), Server Engineer | one backend language; REST/gRPC; SQL; testing | none |
| Engineering | Java Backend (`java_backend`) | backend_engineering | Java Developer, Java Engineer, Senior Java Engineer | java, spring/spring_boot, jpa/hibernate | none |
| Engineering | Full Stack Engineering (`full_stack`) | — | Full Stack Engineer, Full-Stack Developer | backend language + javascript/typescript + a web framework | none |
| Engineering | Frontend Engineering (`frontend`) | — | Frontend Engineer, UI Engineer | javascript/typescript, react/angular/vue, css | none |
| Engineering | Product Engineering (`product_engineering`) | full_stack | Product Engineer | full-stack skills + product analytics | none |
| Engineering | Technical Lead (`tech_lead`) | — | Tech Lead, Technical Lead, Lead Engineer, Java Lead | family core skills + design + mentoring | optional |
| Engineering | Staff / Principal Engineering (`staff_principal`) | — | Staff Engineer, Principal Engineer, Senior Staff Engineer | system design, cross-team scope | optional |
| Engineering | Mobile Engineering (`mobile`) | — | iOS Engineer, Android Engineer | swift/kotlin | none |
| Engineering Management | Engineering Manager (`engineering_manager`) | — | Engineering Manager, Software Development Manager | people management, hiring, delivery | required |
| Engineering Management | Director of Engineering (`eng_director`) | — | Director of Engineering, Head of Engineering | manager of managers | required |
| Data & AI | AI Engineering (`ai_engineering`) | — | AI Engineer, Applied AI Engineer, GenAI Engineer | python, llm apis, rag, evaluation | none |
| Data & AI | LLM Engineering (`llm_engineering`) | ai_engineering | LLM Engineer, Prompt/LLM Application Engineer | llm, embeddings, vector db | none |
| Data & AI | AI Platform Engineering (`ai_platform`) | ai_engineering | AI Platform Engineer, ML Platform Engineer | kubernetes, ml serving, mlops | none |
| Data & AI | Machine Learning Engineering (`ml_engineering`) | — | Machine Learning Engineer, ML Engineer | python, pytorch/tensorflow, ml fundamentals | none |
| Data & AI | Data Engineering (`data_engineering`) | — | Data Engineer, Analytics Engineer | sql, spark/airflow/dbt | none |
| Data & AI | Data Science (`data_science`) | — | Data Scientist | statistics, python/r | none |
| Infrastructure & Cloud | Cloud Engineering (`cloud_engineering`) | — | Cloud Engineer, Cloud Infrastructure Engineer | aws/gcp/azure, iac | none |
| Infrastructure & Cloud | DevOps / SRE (`devops_sre`) | — | DevOps Engineer, Site Reliability Engineer, Platform Engineer | kubernetes, ci/cd, observability | none |
| Architecture | Solutions Architecture (`solutions_architect`) | — | Solutions Architect, Cloud Solutions Architect | cloud + client-facing design | optional |
| Architecture | Software Architecture (`software_architect`) | — | Software Architect, Enterprise Architect | system design, architecture | optional |
| Quality | QA / SDET (`qa_sdet`) | — | QA Engineer, SDET, Test Automation Engineer | test automation | none |
| Security | Security Engineering (`security_engineering`) | — | Security Engineer, AppSec Engineer | security domain | none |

Families listed for coverage (mobile, QA, security, data science) exist so jobs can be classified and **excluded** precisely; a candidate only sees them if approved. Today's `off_target` list becomes these families plus `role_family_exclusion` rows.

Taxonomy changes are versioned (`taxonomy_version`); a change triggers re-classification of open jobs (DATA_NORMALIZATION §4).

## 3. Seniority

| Level | Typical title tokens | Typical years (hint only) |
|---|---|---|
| intern | intern, trainee | 0 |
| junior | junior, associate, graduate, I | 0–2 |
| mid | (none), II | 2–5 |
| senior | senior, sr, III | 5–9 |
| staff | staff | 8–14 |
| principal | principal, distinguished | 12+ |
| lead | lead, tech lead | 6+ (orthogonal to staff/principal; a lead can be senior or staff) |
| manager | manager, EM | 7+ |
| senior_manager | senior manager | 10+ |
| director | director, head of | 12+ |
| executive | VP, CTO | 15+ |

Year bands are hints for inference only; they never reject a job by themselves (missing or conflicting data never rejects — v1 rule kept).

## 4. Role-family inference (candidate)

For each family `f`:

```python
def suggest(profile, f) -> Suggestion:
    core = f.skills(importance="required") | f.skills(importance="common")
    skill_fit = weighted_overlap(profile.confirmed_or_confident_skills, core,
                                 equivalence=skill_equivalence)            # 0..1
    title_fit = max(title_similarity(e.title, f.titles) for e in profile.experience_recent(5y))  # 0..1
    years_fit = band_fit(profile.relevant_months(f) / 12, f.typical_years)                      # 0..1
    lead_fit  = leadership_fit(profile.leadership_level, f.leadership_expected)                 # 0..1 or None
    parts = [(skill_fit, .45), (title_fit, .30), (years_fit, .15)] + ([(lead_fit, .10)] if lead_fit is not None else [])
    score = 100 * sum(s*w for s, w in parts) / sum(w for _, w in parts)
    cautions = gaps(profile, f)      # e.g. leadership required but not evidenced
    return Suggestion(score, reasons=evidence(...), cautions=cautions)
```

- Suggest families with score ≥ 55, at most 6, plus parent/child pairs collapsed to the most specific family with score ≥ 70.
- `leadership_expected=required` and no leadership evidence → never suggested automatically (user may add it manually; explanation says why it was not suggested).
- Reasons and cautions are factual lists (skills, titles, years), not generated prose.
- Users approve, reject, set priority (section order) and seniority range; rejected families are not suggested again unless the profile changes materially (new resume or ≥ 5 new confirmed skills).

## 5. Job classification

```python
def classify(job) -> list[Mapping]:
    t = normalize_title(job.title)
    hits = []
    for title in role_title_index.match(t):          # exact canonical/synonym first, then trigram ≥ 0.85
        if title.kind == "excluded": return []        # e.g. "sales engineer" never maps to backend
        hits.append(Mapping(title.family, conf=0.95 if exact else 0.8, method="title_*"))
    if not hits:
        for f in families:                            # skill-based fallback
            overlap = jaccard(job.required_skills, f.core_skills)
            if overlap >= 0.5: hits.append(Mapping(f, conf=0.6, method="skills"))
    apply_exclusions(hits, job)                       # role_family_exclusion patterns
    add_parents(hits)                                 # child implies parent with same confidence
    return hits
```

Accuracy target on a labelled set of 500 real-world titles (collected from fixtures and public postings, labels reviewed): precision ≥ 0.92, recall ≥ 0.85 for the top 10 families (launch hypothesis).

## 6. Search strategy generation (PRD-ROLE-006)

For each approved family the system derives a **strategy** used by matching pre-filters, the saved-search defaults, and the "why am I seeing this" explanation:

| Part | Derivation |
|---|---|
| Primary titles | Canonical titles of the family at the user's seniority range |
| Alternative titles | Synonyms + child-family titles + user `custom_titles` |
| Skill keywords | Candidate primary skills ∩ family core skills (must-have for "strong" band) |
| Framework keywords | Candidate framework skills in the family |
| Domain keywords | Candidate domains (boost only, never required) |
| Seniority variants | Title tokens for each level in range |
| Excluded titles | Family exclusions + user `excluded_titles` + other families the user rejected |
| Industry restriction | Optional user setting (e.g. exclude consulting_it_services) |

Strategies are not used to query sources (collection is global); they define which canonical jobs are candidates for a user (JOB_MATCHING_ENGINE §3) and are displayed read-only on the Role Families screen so users understand and adjust them.

## 7. Governance

- Admins edit taxonomy via a migration-like seed file (`taxonomy/v{n}.yaml`) reviewed in PRs, not via a live UI at launch.
- User feedback (dismiss reason "wrong role", custom titles added by many users) is aggregated weekly into a report for taxonomy updates; no automatic taxonomy changes.
