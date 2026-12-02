# Phase 8 report: apply assist

**Status:** built and tested. Off by default. The owner turns it on in Settings and starts each
assist by hand.

The spec allows apply assist only with these limits, and each one is enforced in code and covered
by tests: it is disabled by default, opens an application page only when the owner asks, uses
generated documents only after the owner reviews them, stops before submission, shows the result
and waits for the owner, never bypasses CAPTCHA, MFA, bot checks or access controls, never creates
accounts or submits applications, and never touches sites whose terms prohibit automation.

## Decisions taken

Phase 8 started on the recommended answer to each open question. Each can be changed later.

| Question | Choice |
|---|---|
| Who presses Submit? | **The owner, always.** JobRadar has no code that presses a submit control. It leaves the filled form open in a window and says which button to press. |
| Which sites? | **Company application forms on Greenhouse, Lever and Ashby only.** LinkedIn, Naukri, Indeed, Instahyre, Glassdoor, Wellfound, foundit, Monster, hirist, iimjobs, Cutshort and Workday are refused by name with the reason. Any other host is refused as unsupported. |
| What is filled? | **Identity, links and documents only:** name, email, phone, location, LinkedIn, GitHub, website, the resume and the cover letter. Screening questions (notice period, pay, work authorization, relocation) are left for the owner. |

## What was built

| Area | What it does | Where |
|---|---|---|
| Rules | Which URL becomes which form (Lever `/apply`, Ashby `/application`, Greenhouse job page), the refusal reasons, the fill plan per ATS, and the checks that stop the assist (a visible CAPTCHA, "verify you are human", "sign in to apply"). An invisible CAPTCHA that is checked only when Submit is pressed does not stop it, because pressing Submit is the owner's step. | `domain/apply_assist.py` |
| Reviewed documents | A document can be marked reviewed once it passed validation (web: **Mark reviewed**; Telegram: `/reviewed <id>`). Apply assist uploads only reviewed documents. A regenerated document starts unreviewed. Uploads are copies named like `Asha-Example-Resume.docx`. | `application/materials.py`, `material.reviewed_at` |
| Browser window | A visible Chrome window (the owner's installed Chrome, or Playwright's Chromium) with its own profile folder, separate from the owner's browser. Navigation away from the three application hosts is blocked. A field that already has a value is left alone. After filling it takes a full-page screenshot and waits until the owner closes the window, stops the assist, or the hold time (60 minutes by default) runs out. | `infrastructure/browser/apply_browser.py` |
| Service | Checks that apply assist is on, the actor is the owner, the site is allowed, the resume is reviewed and the profile is approved. Runs one window at a time on its own thread, records every assist (status, what was filled, what is left, note, screenshot) and audits start and stop. A restart closes open records. | `application/apply_assist.py`, table `apply_assist_run` |
| Web app | **Settings → Apply assist** (on/off, hold time, what it does and never does). On a job's *Application & resume* tab: choose the resume and whether to attach the cover letter, **Open and fill on my Mac**, live status, filled and left-for-you fields, the screenshot, **Close the window** and **I submitted it: mark as applied**. | `frontend/src/features/jobs/ApplyAssist.tsx` |
| Telegram | `/assist <id>` and `/assist <id> stop`, `/reviewed <id>`. When the form is ready, or needs the owner, a message and the screenshot arrive in Telegram. | `interfaces/telegram/handlers.py` |
| API | `GET/POST /jobs/{id}/apply-assist`, `GET /apply-assist`, `GET /apply-assist/{id}`, `POST /apply-assist/{id}/stop`, `GET /apply-assist/{id}/screenshot`, `POST /materials/{id}/review`. All need the session; writes need the CSRF token. | `interfaces/api/app.py` |

## Tests

- 35 unit tests for the rules: allowed forms and their URLs, refusals with reasons (prohibited sites, look-alike hosts, http, credentials in URLs, odd ports, non-job pages, manual jobs), fill plans, CAPTCHA and sign-in detection.
- 11 integration tests on PostgreSQL: off by default, owner only, reviewed documents only, refused sites, one window at a time, stop, failure reporting, restart recovery, audit records. Three of them drive a real headless Chromium against fixture pages served by the test (no network): a Lever form is filled and **never submitted** (the test fails if any POST is made), a CAPTCHA page stops the assist with nothing filled, and a Greenhouse form keeps a value already in a field.
- API and Telegram tests for the new endpoints and commands, including CSRF and session guards.
- Full backend suite: 1,103 passed. axe-core: no violations on any screen, including the new ones, in both themes.

## Accessibility (loose end from the redesign)

axe-core now reports no violations on the sign-in page and all app screens in dark and light
themes (PR #25). Text and status colours meet 4.5:1, primary buttons use a darker fill, and job
rows no longer nest a button inside a list option.

## Sources (loose end)

Live probes on the owner's Mac on 2 December 2026:

- **Lever** was already on (palantir board: 302 jobs).
- **Hacker News** passed: 54 jobs parsed from the latest "Who is hiring?" thread. The other 54 records the probe counted as rejected are comments that are not job posts (replies and posts without the "Company | Role | Location" first line). That is the parser working, not the filters rejecting jobs.
- **Workable** passed on a real board (huggingface: 9 jobs). It is useful once Workable company boards are on the watchlist.

## Owner steps

1. Turn apply assist on in **Settings → Apply assist** when you want to use it.
2. If Google Chrome isn't installed on the Mac, run `uv run playwright install chromium` once in the backend folder.
3. The first window may ask macOS for permission to open; allow it.
