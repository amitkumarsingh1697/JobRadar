# Phase 3 report: career materials

Status: built, tested in CI, and evaluated twice on the owner's Mac on 2026-12-01 with the local model (Ollama `llama3.1:8b`). Each evaluation produced an India resume, a US resume and a cover letter for the top 10 eligible jobs, one job per company. That is 30 documents per run. The owner's real profile is stored only on the Mac and never in Git.

## What was built

| Area | What it does | Where |
|---|---|---|
| Claim profile | A YAML profile of numbered claims (summary, experience, projects, skills, certifications, education, cover-letter paragraphs), each with approved wording. Importing it creates a draft; the owner approves a revision, and only the approved revision is used. | `domain/claims.py`, `profile import / approve / show` |
| Fact checker | Every generated sentence must cite claims. Any number, employer, client or technology in it must appear in a cited claim (technologies may also come from the skills). It may not contain a link, e-mail address or phone number. Most of its words must come from the cited claims. Approved wording must match exactly. | `domain/provenance.py` |
| Templates | The India resume is A4 with up to 2 pages. The US resume is Letter, 1 page, using the shorter approved wordings. The cover letter is 1 page. Bullets and projects are ranked by how well they fit the job; skills are only reordered, never added. Skill groups marked `keep: true` always appear. On a layout with fewer summary slots than sentences, a sentence that repeats a bullet gives up its slot. | `domain/materials.py` |
| Local-model tailoring | A local Ollama model is sent only the job description, marked as untrusted, and the relevant claims, never contact details. It returns JSON that must match a schema. Each sentence is fact-checked, and a rejected one falls back to the approved wording. Answers are cached for 90 days, keyed by the job, profile revision, prompt and model, and every call is recorded. Only local hosts are allowed. | `application/materials.py`, `infrastructure/llm/` |
| Documents | DOCX files saved with mode 0600, each with a SHA-256 and a link from every sentence to its claims. Page count is checked when LibreOffice is installed, otherwise reported as "not checked". | `infrastructure/docs/` |
| Keyword report | Lists which of the job's technologies the material covers, which are in the profile but not used, and which are not in the profile at all. It is a diagnostic only and never adds terms. | `keyword_coverage` |

## Live evaluation on the Mac

| | Run 1 (PR #8/#9) | Run 2 (PR #10) |
|---|---|---|
| Documents valid | 30 / 30 | 30 / 30 |
| Model sentences kept / rejected | 300 / 18 | 307 / 10 |
| Cover-letter model paragraphs kept / rejected | 17 / 13 | 22 / 8 |
| "unknown bullet claim" (model returned a position, not an id) | 4 | 0 |
| Model failures | 0 | 0 |
| Wall time | 8 min 10 s | 8 min 12 s |

Every rejection was a sentence the checker refused, and each one fell back to the owner's own wording. The rejection reasons were:

- **Ungrounded:** most of the words did not come from the cited claims.
- **Contact details:** the model tried to add contact details twice in run 1 and once in run 2. The checker blocked them each time.
- **Too long:** one paragraph in run 2.

Fixes made between runs:

- **PR #10:**
  - Prompt v2 for both tasks.
  - Linking words now count as grounded.
  - Positional ids are matched to the one claim the text restates, and only when the match is clear.
  - Keyword aliases: `postgres` counts as `postgresql`, and `k8s` as `kubernetes`.
  - The keyword report reads the whole profile.
  - Skill groups can be marked `keep`.
  - Summary sentences that repeat a bullet are dropped.
  - Cover-letter headings sit on their own line.
  - AI-trainer contract roles are excluded.
- **PR #11:** new built-in excluded role groups now reach stored preferences, which got the AI-trainer job rejected on the Mac.
- **PR #12:**
  - A cover letter keeps at most 1 model paragraph, and the owner's own evidence paragraphs fill the other slots.
  - For manager, lead and head titles, claims tagged leadership, hiring or mentoring rank like a matching technology.
  - The model no longer receives summary claims for a cover letter, so it can't repeat the opening's "7+ years".- **PR #13:**
  - On the Mac, the model wrote its citations into a paragraph ("…, claims [exp.capgemini.deals]") and repeated the owner's own Morgan Stanley paragraph. The checker now rejects claim ids and citation markers in generated text.
  - Cover letters now use the owner's own paragraphs, ranked for the job, by default. Model paragraphs are optional (`JR_LLM_COVER_LETTERS=true`). Across three runs they added repetition and stretched links more often than they added value. Resume tailoring stays on.

## Known limits

- **Page counts are not checked on the Mac.** LibreOffice is not installed there. It is free (`brew install --cask libreoffice`). In the container, every layout fits its page limit.
- **The checker catches invented facts, not weak writing.** An 8B model can still write a bland or stretched sentence, such as tying connector work to "AI-enabled developer tooling", as long as every fact in it is backed. The owner should read each letter before sending it. JobRadar never sends an application on its own.
- **Some job descriptions name no technologies.** The Airbnb posting is 5,100 characters with no technologies in it, so its keyword report is empty, which is correct. Its "Headquarters: Remote, USA" line is not used as a region restriction yet. It will be reviewed with the eligibility rules in Phase 4.
- **Duplicate listings.** The same title from one company can appear twice in the ranking, for example Wrike "Staff Software Engineer". Materials pick one job per company. The listing view will group these in Phase 4.
