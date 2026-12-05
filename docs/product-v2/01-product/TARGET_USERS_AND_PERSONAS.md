# Target Users and Personas

Status: **Draft**. Personas are composites for design decisions, not research findings; validate them in alpha interviews (≥ 8 users) before Gate 6. No real person's data is used, except that Amit is the actual self-hosting owner.

## 1. Segments

| Segment | Priority | Why |
|---|---|---|
| Experienced engineers (5–15 years) in software, data/AI, cloud, searching across countries or for global remote roles | Primary | Highest pain with keyword search and remote-scope ambiguity; JobRadar's ATS coverage is strongest for tech employers |
| Candidates in India targeting global remote, relocation or multinational roles in India | Primary (initial community) | Founder network; INR/USD comparison and remote-scope truth matter most |
| Engineering managers and leads | Secondary | Same sources; need leadership-aware matching |
| Early-career engineers | Later | Different defaults and volume; risk of noise |
| Self-hosting technical users | Supported | Open-source mode; zero cost |
| Recruiters, employers, non-tech roles | Not targeted | Different product |

## 2. Personas

### Arjun — senior backend engineer, Bengaluru
- 9 years Java, Spring Boot, Kafka, AWS. Open to hybrid in Bengaluru/Pune or remote roles that accept India; would relocate to the EU with sponsorship.
- **Goals:** see backend, platform and tech-lead roles without writing ten keyword alerts; know whether "remote" includes India; compare INR and USD offers.
- **Frustrations:** US-only remote roles in alerts; duplicate listings; stale jobs.
- **Uses:** Telegram daily digest at 08:30 IST; web on weekends to plan applications.
- **Success:** 5–10 genuinely relevant new jobs a week, each with clear remote scope.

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
