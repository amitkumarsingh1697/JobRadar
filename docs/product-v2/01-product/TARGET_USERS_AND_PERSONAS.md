# Target Users and Personas

Status: **Draft**. Personas are composites for design decisions, not research findings; validate them in alpha interviews (≥ 8 users) before Gate 6. No real person's data is used, except that Amit is the actual self-hosting owner.

## 1. Segments

Decided 6 Dec 2026 (DEC-04, Confirmed): the first audience is **Indian tech professionals** looking for jobs in India, global remote roles and international roles. The product is global by design: countries, currencies, time zones and remote scopes are per-user data, and nothing is hard-coded around Indian candidates or employers.

| Segment | Priority | Why |
|---|---|---|
| India-based tech professionals targeting India, global remote and international roles: Java/backend, full stack, senior/staff/principal engineers | Primary (initial audience) | Founder network; INR/USD comparison and remote-scope truth ("does remote include India?") matter most |
| AI/ML and agentic AI engineers (including engineers moving into LLM work) | Primary | Fast-growing, title-unstable roles where skills-based matching helps most |
| Tech leads and engineering managers | Primary | Same sources; need leadership-aware matching (IC vs manager tracks) |
| Experienced engineers outside India searching across countries or for global remote roles | Secondary (supported from the start) | Same matching; international support is not an afterthought |
| Other tech roles (data, cloud/DevOps, QA, product) | Later | Add taxonomy families after alpha feedback |
| Early-career engineers | Later | Different defaults and volume; risk of noise |
| Self-hosting technical users | Supported | Self-hosted edition; zero cost |
| Recruiters, employers, non-tech roles | Not targeted | Different product |

## 2. Personas

### Arjun — senior backend engineer, Bengaluru
- 9 years Java, Spring Boot, Kafka, AWS. Open to hybrid in Bengaluru/Pune or remote roles that accept India; would relocate to the EU with sponsorship.
- **Goals:** see backend, platform and tech-lead roles without writing ten keyword alerts; know whether "remote" includes India; compare INR and USD offers.
- **Frustrations:** US-only remote roles in alerts; duplicate listings; stale jobs.
- **Uses:** Telegram daily digest at 08:30 IST; web on weekends to plan applications.
- **Success:** 5–10 genuinely relevant new jobs a week, each with clear remote scope.

### Priya — agentic AI engineer, Hyderabad
- 5 years backend (Python, Go) and 2 years building LLM and agent systems. Wants global remote roles and senior roles in India.
- **Goals:** JobRadar recognises new titles ("AI engineer", "agent engineer", "applied AI") and matches on skills, not exact titles; remote roles that accept India are clearly marked.
- **Frustrations:** the same role appears under five different titles; many "remote" AI roles are US-only.
- **Uses:** Telegram instant alerts for strong matches; web to compare offers in INR and USD.

### Lena — staff engineer, Berlin
- 12 years, distributed systems. Considering Germany, the Netherlands and Switzerland. Strict salary floor (EUR).
- **Goals:** group by country then salary; hide jobs without disclosed salary unless the employer is a favourite.
- **Frustrations:** salary ranges in mixed currencies and periods.
- **Uses:** web feed with grouping; email digest weekly.

### Maya — ML engineer moving into LLM work, Toronto
- 6 years ML, recent LLM projects. Mixed profile; unsure which titles fit.
- **Goals:** JobRadar suggests role families (ML engineer, applied AI, MLOps) with honest gaps; transferable skills recognised.
- **Frustrations:** keyword alerts either flood or miss.
- **Success:** approves 3 families, sees a separate section for each.

### Rahul — engineering manager, Gurugram
- 14 years, manages 12 engineers. Wants EM/Director roles only, India or remote.
- **Goals:** no IC roles; exclusions for some employers.
- **Uses:** Telegram instant alerts for strong matches only.

### Amit — self-hosting owner (real user)
- Runs JobRadar on a MacBook with local PostgreSQL, Ollama and his own Telegram bot at zero cost.
- **Goals:** nothing breaks on upgrade; keep Gmail sync, apply assist and tailored materials; a clearer UI.
- **Constraints:** no paid services; data stays on his machine; repository is public, so no personal data in it.

### Operator / admin (future team member)
- Curates employers, reviews source permissions, handles job reports and failed tasks.
- **Goals:** see failing sources fast; never break a provider's terms.

## 3. Jobs to be done

1. "When I start looking, help me turn my resume into the right set of target roles and places."
2. "Every morning, show me only the new jobs worth my time, grouped the way I think."
3. "Tell me honestly whether I can work there (remote scope, sponsorship) and what it pays in a currency I understand."
4. "Keep track of where I applied and remind me to follow up."
5. "Let me act from my phone without opening a laptop."

## 4. Design implications

| Insight | Implication |
|---|---|
| Users think in roles and places, not keywords | Role-family sections + country/salary grouping as the default feed |
| Trust breaks on one bad alert | Precision over recall in instant alerts (band ≥ strong by default) |
| Phone-first daily use | Telegram parity for review, save, dismiss, track |
| Resumes are sensitive | Consent before AI processing, visible privacy controls during upload |
| Mixed-profile users | Role suggestions with evidence and gaps, user approval required |
