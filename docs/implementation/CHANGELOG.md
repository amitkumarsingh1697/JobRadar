# Changelog

Changes per milestone of the v2 implementation. Earlier history: the v1 phase reports in [docs/](../) and merged PRs #1–#35.





## Searches and sleep, boards that are gone (1 Jan 2027)

### Fixed
- `verify-v2` no longer reports a problem when a board was paused or retired by hand.
- A search is no longer marked failed because the computer slept. The 30 minutes without a sign of life now count only time the computer was awake.
- Long steps of a job search (storing, reading, saving and checking jobs) now show that they are working at least once a minute.
- A search's queue time uses the same clock as its other times. The database in Docker can run minutes behind after the Mac slept.

### Changed
- A company board that answers "not found" for a day or longer, at least three searches in a row, is paused, so it no longer makes every search "partial". It isn't paused while no other board of the same system answers. A company search that finds the board again brings it back.

## Section B, step 8 — Add your own sources (31 Dec 2026)

### Added
- Operations, Sources: paste a link to a careers page or a job feed, and JobRadar says whether it works fully, partly, by hand only, or can't be read, with a sample of what it found. Nothing is added until you press Add.
- Company boards on Greenhouse, Lever, Ashby and Workable are followed in full, also when the link is only the company's own careers page.
- Any public RSS or Atom job feed can be read with every job search, at most about once an hour. Pause or remove it at any time; its jobs stay.
- Add one job by link, or by pasting its text for sites that don't let apps read them. This was only possible on the command line and Telegram before.
- `/addsource` and `/feeds` on Telegram, `jobradar feeds` on the command line.

### Unchanged
- Only public pages are read, only where robots.txt allows it. No logins and no scraping of job lists. LinkedIn, Naukri, Hirist, Wellfound and similar sites are refused with the way that does work: alert emails or single jobs.

## Section B, step 7 — Choose the AI (31 Dec 2026)

### Added
- Settings, AI: use Claude, OpenAI, Gemini, Kimi, or any service with an OpenAI-style address, with your own key. The local model stays the default. Models come from the provider's own list, so nothing is hard-coded.
- Before a provider is used, a test must pass (one fixed sentence, nothing about you) and you agree to a plain list of what is sent. Your name, phone, email, pay and notice period are never sent.
- A monthly token limit per provider (200,000 to start with), and the usage against it. At the limit your approved wording is used.
- `/ai` on Telegram and `jobradar ai status | use` show and switch the AI. Keys are entered on the web page only. The health check reports the AI in use.

### Changed
- A generated document says who worded it, and why the AI didn't help when it didn't. It no longer always says "local model".

### Unchanged
- One provider is in use at a time. JobRadar never moves to another provider by itself, and every sentence still has to pass the check against your approved profile.

## Section B, step 6, and Section C, part 2 — More Gmail accounts, applications by email (31 Dec 2026)

### Added
- Up to five Gmail accounts. Each one syncs on its own, so an account with an expired sign-in or a bad connection never stops the others. Settings, `/gmail`, `jobradar gmail status` and the health check show every account; filters and Disconnect work per account.
- When a posting without a supported form asks for applications by email, the review page shows that email: the address the posting gives (with its own words around it, and a warning when it isn't on the company's website domain), the subject, the message and the resume to attach. The message is your reviewed cover letter, or two plain sentences without one. You can change the wording.
- "Approve and save as a Gmail draft" puts it in your Drafts with the resume attached. This needs `jobradar gmail connect --drafts` once. Without it, copy the email and download the resume. `/assist` on Telegram does the same.

### Changed
- `gmail connect` with a new address adds an account; it used to replace the only one.
- After you record an application, the job stays open instead of moving to the next one in the list.

### Unchanged
- JobRadar has no code that sends email, picks only addresses the posting itself gives, and never marks a job as applied because a draft was saved.

## Section C, part 1 — Saved answers, application review and tracking (31 Dec 2026)

### Added
- Saved answers under Profile: notice period, current and expected pay, relocation, permission to work and sponsorship (per country), total experience, how you heard about the job, and any question in its exact words. What your profile already says is offered to check and save; nothing is used before that.
- A review page for every job under Application & resume. It shows each document, field and answer with where it comes from, and lists every question that stays blank and why. Greenhouse forms publish their questions, so those are shown before anything opens. You can change an answer for one job.
- "Approve and open on my Mac" fills in exactly what you approved. If a document, answer or detail changes afterwards, it has to be approved again. On Telegram, `/assist` shows the same review with an Approve button.
- When the form window closes, JobRadar asks whether you submitted it. Date, how, and confirmation number can be recorded and corrected (`/submitted` on Telegram), and the employer's confirmation email shows next to them.

### Unchanged
- JobRadar never presses Submit, never passes a CAPTCHA or sign-in, never answers personal questions or declarations, and never marks a job as applied because a form was opened or filled.

## Section B, step 4 — The job round-up (31 Dec 2026)

### Added
- One Telegram message with your best new matches every six hours, never between 22:00 and 08:00, and only when there is something to say. Each job shows title (a link), company, place, match, pay, age and why it matches, with Apply, Save, Applied and Dismiss buttons.
- Each job is announced once. Listings of the same title at one company count as one job. A job you haven't touched is brought up once more after three days if it is still open, at most three per message.
- Settings → Notifications: hours between messages, lowest match, quiet times, reminders and a preview. In Telegram: `/roundup`, `/roundup now`, `/roundup every 12`, `/roundup min 80`, `/roundup off`.

### Changed
- While the round-up is on, a finished search no longer sends one message per job. Turn it off to get those back. "Send job alerts" off stops both.

## Section B, step 3 — Search profiles and "Worth a look" (31 Dec 2026)

### Added
- A saved search can have its own kinds of roles, its own idea of a good match (skills, kind of role, level and years, leadership, and pay, place and work mode can count more, less or not at all) and its own alert score. Its list is scored that way; every other list keeps the normal match score.
- Run now, edit, duplicate, pause and delete for each saved search, on the Jobs screen and under Settings → Notifications. A copy starts without alerts, and resuming a paused search does not send the backlog.
- "Worth a look" on the Jobs screen: strong matches (80 or more) that state pay up to 30% under your minimum, when the company is large or mid-size, you follow it, or the role is a step up. Each job says why. Both limits are under Profile → Expected salary. Company size says how big a company is, never how good.

### Fixed
- Gmail stopped syncing for good after one lost connection. The hourly sync now tries again by itself, and after a gap of more than two days it reads further back so no job email is missed.

## Section B, step 2 — Full filters, designation and experience search (31 Dec 2026)

### Added
- Search by designation. "Senior Java Engineer" also finds similar titles in the same kind of role at a close level; "Only these exact words" turns that off.
- Search by years of experience. A job counts when its range overlaps yours. Jobs that don't state experience stay, unless you hide them.
- Pay, country, city, skill, level, employment type, company size, industry, "can you apply", application status and source filters on the Jobs screen. Company size means size only, never quality.
- Every filter that is on shows as a chip you can remove; "Reset filters" clears them all.
- Saved views: name a set of filters and open it again. They are the same saved searches that can send alerts.
- The Jobs list shows the real number of matching jobs and "Show more jobs" instead of stopping at 200.

### Changed
- A filter you set yourself wins over the quick view's own rule (for example "Applied" inside Top matches).

## Section B, step 1 — One match score everywhere (31 Dec 2026)

### Changed
- Every job now has one match score. Home, the Jobs list, job details, Telegram, alerts, exports, run reports and draft batches all show and rank by the matching's score. Until now they showed the old evaluator's number while "can I apply" already came from the matching.
- Numbers and order change: the two scores are on different scales. The words (Strong, Good, Fair, Weak) come from the matching too.
- New jobs get their score during the search itself, so alerts and the automatic export use it. A job that is not scored yet shows "–" and sorts last, instead of borrowing the old number.
- A job's Analysis tab, `/why` in Telegram and `jobradar jobs explain` explain this score: what fits, what to watch out for, and how the number adds up.
- Settings → Match score explains the score and points to Profile. The old weights there no longer changed anything you see.
- Way back: `JR_MATCH_SOURCE=v1` still brings the old scores, their weights and their explanation back.

## Fix — "Backup restore test failed" alerts on good backups (31 Dec 2026)

### Fixed
- A backup taken while a search or mail sync was saving rows was reported as broken. The row counts were read after the database dump finished, so they included rows the dump did not hold. The dump, the counts and the schema revision now come from one database snapshot.
- A real mismatch now names the table and both numbers in the alert.
- Backups no longer include cached source pages (`raw_payload`, kept 30 days and fetched again by later searches). They made up most of a 1.4 GB backup that was growing towards the 2 GiB encryption limit, where backups would have stopped working.

## Section A complete (19 Dec 2026)

### Documentation
- Phase 1 report for Section A: [SECTION_A_REPORT.md](SECTION_A_REPORT.md). All six issues (JR-P1-01 … 06) are resolved and running on the Mac.

## Fix — searches cut off by sleep no longer block the next one (15 Dec 2026)

### Fixed
- A Job Search or Company Search whose process stopped (a closed terminal, a Mac that slept through a network drop) used to stay "running" until the server restarted, blocking every later Company Search. The server now notices a run with no progress for 30 minutes and marks it failed; live searches report progress at least once a minute, including long Wikidata and website stages.
- The India company query in the directory refresh is split in three, because one query timed out on Wikidata.

## Section A, part 4 — Company directory and bulk decisions (13 Dec 2026)

### Added
- Directory: real companies from Wikidata (free, open data) with their official websites and a size tier (Tier 1 large, Tier 2 mid-size, Tier 3 smaller or unknown). Hover a tier to see the facts behind it. Add any company to your lists from there.
- Your companies are recognised in the directory automatically: they get their official website (only when they had none) and their tier.
- Tier 1 and 2 companies you never decided about are added to your Watchlist automatically, as a recorded decision you can change. Turn it off with the preference `discovery.registry_auto_watch_tiers: []`.
- Select several companies and approve, watch, make priority or reject them at once. You confirm first, see which ones failed and can retry just those.
- Search, size filter and pages on Watchlist, Suggestions and Rejected, done on the server.
- Telegram: /approve, /watch, /priority, /block and /reject take several ids.

## Section A, part 3 — Email updates sorted automatically (13 Dec 2026)

### Changed
- When an employer's email clearly belongs to one job and moves it forward (received, test, interview, rejection, closed), the tracker updates itself and tells you, with Undo. Offers, backwards steps and anything unclear still wait for you.
- An acknowledgement for a job you applied to outside JobRadar now finds that job and starts tracking it, when the title clearly matches.
- Newsletters and marketing are no longer shown.

### Added
- Email updates has three views: Needs your action, Needs review, Processed. Mark done, Undo and Change category on every email; your category sticks.
- New categories: asks for details, position closed, promotional.
- Telegram: /emails action, /email <id> undo|done|kind.

## Section A, part 2 — Needs Review you can act on (13 Dec 2026)

### Changed
- "Needs review" now uses the new matching, like the rest of Jobs. Jobs the matching already ruled out no longer wait for you there.
- Remote jobs that don't say where they hire are read more closely: US-only benefits and paperwork count against them, and India, IST, rupee pay or APAC hiring count for them.

### Added
- On every job: why it needs review, what's missing, the signals found, the confidence and what to do next.
- "I can apply" and "Not for me" buttons with an optional note, and Undo. Your decision stays through every re-match and is logged.
- Telegram: /review, /canapply, /notforme, /undecide.

## Section A, part 1 — Expected salary and profile details (13 Dec 2026)

### Added
- Profile → Job search → Expected salary: minimum, preferred, currency, period, base or total pay, flexibility and "negotiable". The minimum is the same floor matching already used; it just has a screen now.
- Jobs can now show "Meets your preferred salary" and "Near your minimum" as well as meets/below minimum.
- Profile → Personal and professional: full name, phone, city, country, current CTC (private, never shared or put into forms), notice period. Name, phone and city are filled once from your approved profile.
- Profile → Application documents: a saved cover letter (type it or upload a PDF/DOCX).
- A completeness bar at the top of Profile.

### Changed
- Settings → Compensation now points to Profile → Expected salary.

## Profile: edit every section (13 Dec 2026)

### Added
- Profile → Experience, Education, Certifications and Projects now each have an Add button and an edit (pencil) button on every entry, as well as remove. Months can be typed as 2020-03, 03/2020 or Mar 2020. What you add or edit is marked "You entered".

## Decision reports and held-out resume check (13 Dec 2026)

### Added
- Report comparing hosting, email and domain options with current prices, for Amit's pick (docs/product-v2/02-architecture/HOSTING_AND_EMAIL_COMPARISON.md).
- `jobradar resume eval --set heldout`: 40 more synthetic resumes written apart from the reader, so an AI model's gain can actually be measured.

## M5.5b — Alerts and /top through the official bot (13 Dec 2026)

### Added
- Online version: once Telegram is connected, alerts arrive in that chat, and /top and /saved answer there. If you block the bot, Settings → Integrations says so.

## M3.4d — Jobs ranked by the new matching (13 Dec 2026)

### Changed
- Jobs lists, filters and match bands now use the new per-user matching. Saved, seen and dismissed jobs stay as they were. The old scoring can be brought back with one setting.

## M3.4h — Fairer match bands (13 Dec 2026)

### Changed
- New matching (still in test): a job is only called a strong match when there is enough evidence. Jobs where most requirements are unknown, such as non-engineering roles, now show as partial at best.

## M5.5a — Connect Telegram to an online account (13 Dec 2026)

### Added
- Online version: Settings → Integrations → Telegram. Press Connect, open the link in Telegram and press Confirm there. The link works once, for 10 minutes. Disconnect from the web page or with /disconnect in the bot. (Not live until the official bot exists.)

### Changed
- The personal edition's polling bot never starts in the online edition.

## M5.6 — Plan and usage (13 Dec 2026)

### Added
- Settings → Plan and usage. Online accounts are on the free beta with a few fair-use limits (3 stored resumes, 5 saved searches, 20 new-job alerts on Telegram a day). The Mac app shows that it has no limits.

### Changed
- Going over the saved-search limit now answers "quota exceeded" (429) instead of a validation error.

## M5.4c — Review duplicates (13 Dec 2026)

### Added
- Operations → Review: settle "possible duplicate" jobs. Merge keeps one job (the one seen first, unless you pick the other), moves its postings, saved state and applications across, and hides the other. A merge can be undone. Employers that may be the same company can be merged or kept apart there too.

## M5.4b — Suggest employers and report jobs (13 Dec 2026)

### Added
- Online version: suggest an employer from Companies, and report a job whose details are wrong from the job's ··· menu. You hear the outcome in your messages.
- Operations → Review: operators add, match or reject suggested employers and confirm or reject job reports.

### Fixed
- Resetting the owner's password from the command line no longer signs other people out.

## M5.4a — Operations → Health (13 Dec 2026)

### Added
- Operations → Health: queue numbers, the last run of each daily upkeep job, failed background tasks with Retry, and the recent audit log. In the online version, operators can also suspend or reinstate accounts.

## M5.3 — Alerts from saved searches (13 Dec 2026)

### Added
- Settings → Notifications → Saved searches and alerts: save a search by keywords and match level, and choose to hear about new jobs within the hour, daily or weekly. Each job is announced once, even if it fits several searches.

## M5.2 — Messages under the bell, and quiet hours for Telegram (13 Dec 2026)

### Added
- The bell now lists your messages (new matches, search runs, email updates) with unread dots and "Mark all read".
- Settings → Notifications → Telegram delivery: choose which kinds Telegram sends, cap new-job alerts per day, and set quiet hours. Messages in quiet hours are sent when they end.

## M5.1 — Export your data, delete your account (13 Dec 2026)

### Added
- Settings → Account → Your data: download a ZIP of everything you stored, including your resumes. Passwords, sign-in tokens and encrypted secrets are left out. Each export downloads once, within 7 days.
- Online accounts (not the Mac app): delete your account with your password. It is erased after 14 days, and you can keep it until then.

## M4.6b — Links on your profile (12 Dec 2026)

### Added
- Add your portfolio, GitHub, LinkedIn or other pages to your profile. Only web addresses are accepted.

## M4.6a — Follow or hide a company (12 Dec 2026)

### Added
- On a company's page, Follow it or Hide it from your matches. Your choice only affects you.

## M4.5c — Home shows what needs you (12 Dec 2026)

### Added
- A review queue at the top of Home with four kinds of item: needs my decision, needs verification, system issue, and awaiting a reply. Each one links straight to where you deal with it.

## M4.5b — Simpler navigation and a Profile page (12 Dec 2026)

### Changed
- The menu is now Home, Jobs, Applications, Companies and Profile. Runs, schedules and sources are under Operations, kept apart at the bottom; Settings is there and in your account menu.
- Resume Studio is now "Tailored documents", reached from Profile.

### Added
- Profile: upload a resume, fill your profile from it, then edit your headline, level, years and summary, add or remove skills and remove entries. Anything read from a resume is marked "not confirmed" until you confirm.

### Fixed
- Uploading a resume on a server without an encryption key now says how to fix it instead of "Something went wrong".

## M4.5a — Each job on its own (12 Dec 2026)

### Changed
- Jobs with the same company and title are no longer folded together: each opening shows on its own, on the web and in Telegram.
- A job found on several sites says "Also posted N more times", with every site, link and place. Look-alikes show as "Possible duplicate" with the reason, never merged.
- The job header shows pay as posted, with any conversion marked approximate.
- Telegram: `/listings <id>` replaces `/others` (the old name still works).

## M4.4 — One job page and clear salaries (12 Dec 2026)

### Added
- One job view: the header stays fixed, with the description, every pay component, the skills it asks for, your application and why it matched.
- Salaries read the same everywhere: "₹40–60 lakh a year", "Currency not disclosed" or "pay period not stated" instead of a guess, and any conversion is labelled approximate with its rate and date.

## M4.3 — Where a job is posted (12 Dec 2026)

### Added
- A job found on several sites shows once, with "Also posted N more times" and every posting's site, link and place.
- Jobs that only look alike (same company and title) are marked "Possible duplicate" with the reason, and are never merged.
- Telegram: `/listings <id>`.

## M4.2 — The feed behind the new Jobs page (12 Dec 2026)

### Added
- Your matched jobs by role section, grouped by country, remote, pay band, employer or any two of these, with counts for every filter value. The screens come in M4.5.

## M4.1 — Job search and saved searches (12 Dec 2026)

### Added
- A new search over every open job: words anywhere in the title or description, forgiving small title typos, with filters for country, city, remote, seniority, employer, skills, pay and match band.
- Save a job, hide a job (and undo), and keep named searches with alert settings. The new web screens that use these come in M4.5.

## M3.5b — Privacy choices in Settings (12 Dec 2026)

### Added
- Settings → Account → Privacy shows which AI service would read your resume, where and how long it is kept. In the SaaS edition each user can turn AI help and product news on or off; every change is logged.

## M3.5a — Groundwork for optional AI resume reading (12 Dec 2026)

### Added
- `jobradar resume eval` scores the resume reader on 60 synthetic resumes, alone and with your local Ollama model (`--provider ollama`). Your own resume is never used.
- A comparison of four hosted AI providers for the SaaS edition, with a recommendation and cost. Nothing is switched on.

## M3.4g — Fixes from your review (12 Dec 2026)

### Fixed
- A remote job whose title names one country ("USA | Remote", "(Chile)", "Remote @ Florida") is limited to that country, even when the description says "from anywhere".
- Business development manager roles are no longer treated as engineering management.
- Re-reading your resume replaces the old reading instead of adding duplicate jobs. Anything you edited stays.

## M3.4f — Compare the two top lists (12 Dec 2026)

### Added
- `jobradar match review` lists the top jobs by the new matching and by today's scores side by side, with the reasons, so you can judge which is better before switching.

## M3.2c — Resume reader fixes (12 Dec 2026)

### Fixed
- When a resume lists two titles under one company (a promotion), both jobs keep the company name.
- A city in brackets after a job title, or run into a company name, is no longer read as part of it.

## M3.4e — Matching calibration and a steadier server (12 Dec 2026)

### Fixed
- Remote jobs listed "Anywhere in the World" are no longer read as US-only because the company's headquarters is in the US.
- Remote labels such as "US - Remote Zone 1", "Remote - California" and "Republic of Ireland (Remote" now resolve to a country.
- A remote job with an office in one of your places counts as being in your location.
- The new matching reads your seniority from your years of experience when your profile states no level; on upgrade, your profile takes the years from your preferences if it has none.
- The server no longer runs out of open files after a while (which broke Telegram, Gmail and searches until a restart). `jobradar doctor` shows the headroom.

## M3.4c — Matches follow your changes (8 Dec 2026)

### Added
- The new matches update themselves: a minute after you change your profile, role families or search preferences, and after each job search. Still kept beside today's scores; nothing you see changes yet.

## M3.4b — New matches beside today's scores (8 Dec 2026)

### Added
- `jobradar match run` matches your profile and preferences against every open job and stores the result; `match show <job>` explains one job; `match compare` shows how the new matching differs from today's scores. What you see in the app and Telegram doesn't change yet.
- On upgrade, your role targets become approved role families, so the new matching knows what you are looking for.

## M3.4a — Matching engine (8 Dec 2026)

### Added
- The rules for per-user matching, not yet used: whether you can apply (location, remote scope, sponsorship, seniority, job type, your exclusions, open and recent), how well the requirements meet your profile, how well the job fits what you want, and the reasons behind each, kept apart. Nothing you see changes yet.

## M3.3c — Where and how you search (8 Dec 2026)

### Added
- Your preferred countries and cities, each with a priority and whether remote, hybrid or on-site work suits you there. `jobradar prefs where` shows them; `prefs location IN --city Pune --priority 2` adds or changes one.
- Search settings of your own: remote mode, a salary floor in any currency, job types, minimum relevance and maximum job age (`prefs search min_relevance 60`).
- Follow or exclude an employer for your own search (`prefs employer "Acme" follow`).
- The same through the web API (`/api/v1/preferences/locations`, `/search`, `/employers`, `/countries`).
- On upgrade, these are copied once from your current preferences, so nothing changes for matching.

## M3.3b — Role families for your profile (8 Dec 2026)

### Added
- `jobradar career roles --suggest` suggests up to six role families from your profile, each with the facts behind it (skills, titles, years) and any cautions. For example, it says when a manager role asks for people management that your profile doesn't show.
- Approve, reject or add a family, and set its order, seniority range and extra or excluded titles (`career role`).
- `jobradar career strategy` shows which titles, skills and exclusions define a job for each approved family.

## M3.3a — Career profile (8 Dec 2026)

### Added
- A career profile per user: headline, experience, seniority, leadership, skills, jobs, education, certifications and projects. Each fact shows where it came from (your resume, or you) and how sure JobRadar is.
- `jobradar career from-resume` fills it from your main resume. It never overwrites what you entered and never brings back what you removed. `career show`, `add-skill`, `remove`, `confirm-skills`, `confirm` and `history` manage it.
- On upgrade, the skills in your preferences are put on your career profile, so nothing changes for matching.

## M3.2b — Storing resumes (8 Dec 2026)

### Added
- `jobradar resume add <file>` stores a resume, encrypted with your data key, and reads it at once. `resume list`, `resume show`, `resume primary`, `resume reread` and `resume delete` manage them. The first resume is your main one.
- The same through the web API under `/api/v1/resumes` (the screens come with the career profile).
- Backups now include stored resumes.

## M3.2a — Reading resumes (8 Dec 2026)

### Added
- `jobradar resume check <file>` reads a PDF, Word or text resume and shows what JobRadar understands from it: jobs and dates, total experience and gaps, primary and other skills, leadership, education and certifications. It runs on your machine and stores nothing.
- Personal details (email, phone, address, date of birth and similar) are recognised and left out of everything extracted.

## M3.1b — Better role families (8 Dec 2026)

### Changed
- Sales, audit, recruiting and HR jobs no longer get engineering role families from words in their descriptions.
- "Tech lead", "Staff/Principal", "Architect" and "Engineering manager" come only from the job title, never from a skills list. A job classified from its skills gets at most two families.

## M3.1 — Role families and skills of jobs (8 Dec 2026)

### Added
- Every job now records the role families it belongs to (for example Java backend, engineering manager or AI engineering) and the skills it asks for, each marked required, preferred or mentioned with the line it came from. The list of families and skills is a reviewed data file, `domain/taxonomy_v1.yaml`.
- `jobradar roles classify "<title>"` shows how a title is classified; `jobradar roles stats` counts jobs per family.
- `jobradar db upgrade` classifies existing jobs, and `jobradar db verify-v2` checks that every job was classified.

### Not changed
- Scores and eligibility still use the current rules until the new matching is shown to agree (M3.4).

## M2.5c — Shadow comparison of open jobs (8 Dec 2026)

### Added
- `jobradar db shadow-compare` checks that the old and new job states agree on which jobs are open, with examples of any that don't. The server records one comparison a day (`--history` lists them) for the week before the Gate 2 review.

## M2.5b — Source health in the app, lifecycle badge, daily FX (8 Dec 2026)

### Added
- Automation → Sources: every company board with its health ("Healthy", "Degraded", "Failing") and freshness ("Fresh", "Stale"), when it was last fetched in full, and Refresh now, Pause and Resume.
- A job that may no longer be open says so on its page: "Not recently confirmed", "Removed from the board", "Closed" or "Expired".
- SaaS fetches the ECB exchange rates every working day and flags rates older than four days. The personal edition keeps `jobradar fx refresh` on demand; set `JR_FX_DAILY=true` to fetch daily.

## M2.5a — Source administration APIs (8 Dec 2026)

### Added
- `/api/v1/admin/employer-sources`, `/source-runs` and `/source-health`: every employer source with its health and freshness, its runs (new, updated, unchanged and absent jobs) and health events.
- Pause, resume or retire a source, change how often it is collected, or refresh it now (at most once every 10 minutes, never while it is being collected). Every change is audited.

### Security
- SaaS: operations (runs, schedules, sources, integrations) are for administrators only. Other users get 403, and the app no longer offers them those screens.

## Hotfix — job searches failing since M2.3b (8 Dec 2026)

### Fixed
- Every job search failed after the M2.3b deploy with "no unique or exclusion constraint matching the ON CONFLICT specification" on `source_run`. Once PostgreSQL used a generic plan for the prepared insert, a parameterised `WHERE status IN (…)` could not match the partial unique index. The `source_run` and `task` conflict targets now use literal predicates. `tests/integration/test_generic_plans.py` forces generic plans and fails without the fix. No migration.

## M2.3d — Collection as queue tasks (9 Dec 2026)

### Added
- SaaS collects each employer source on its own refresh interval as a durable collect task, then processes what it fetched as a separate task. A crash never loses the hand-off, and a source is never collected twice at once.
- Each source run now records how many jobs were new, updated and unchanged, in both editions.

### Unchanged
- Self-hosted still collects with pipeline runs on its schedules. No migration.

## M2.4b — Locations and remote scope (9 Dec 2026)

### Database
- Migration 0017b: countries and regions, every place a job names, the evidence for a remote job's scope, and visa and relocation on each job. New tables and columns only. Reversible. `jobradar db upgrade` reads every existing job after migrating.

### Added
- Each posting location is resolved to a country when the text names one ("Bengaluru, India", "Austin, TX", "Remote (US)"); a city name used in several countries is left without one.
- A remote job's scope (countries, region, time-zone band, worldwide) is kept with its evidence. With no stated scope it is "unknown", never worldwide, and a stated restriction beats "work from anywhere".
- Visa sponsorship and relocation are read as offered, not offered or unknown.
- `jobradar db verify-v2` checks that every job was read.

## M2.4a — Pay per job and exchange rates (9 Dec 2026)

### Database
- Migration 0017a: a pay record per job and a table of exchange rates. New tables only. Reversible. `jobradar db upgrade` reads every existing job's pay after migrating.

### Added
- Each job's pay is read from the employer's structured field or, failing that, a clearly stated range in the posting ("₹30-40 LPA", "US$120k–150k annually"). The period and currency are never guessed: a bare "$" is "currency not disclosed", and location is never used.
- `jobradar fx set INR 84.2` stores your own rate; `jobradar fx refresh` fetches the ECB's free daily reference rates; `jobradar fx list` shows them. USD equivalents are kept with the rate, date and source used.
- `jobradar db verify-v2` checks that every job's pay was read.

## M2.3c — Collection writes job lifecycle (8 Dec 2026)

### Database
- Migration 0016e: the lifecycle trigger steps aside when collection writes lifecycle itself, and lifecycle events record the source run. Trigger functions only. Reversible.

### Changed
- A job missing from two complete board fetches 12 hours apart is now "removed from source" with the evidence kept, rather than "closed".
- Jobs of a board that has failed to collect for twice its refresh interval are marked stale; they return to open as soon as the board lists them again.
- A removed job that is listed again reopens and its reopen count goes up.
- Screens still read the earlier verification columns, so nothing visible changes yet.

## M2.3b — Source runs and board health (8 Dec 2026)

### Database
- Migration 0016d: a record of every company-board collection, source health events, and health columns on each board. New tables and columns only. Reversible.

### Changed
- Each run records, per company board, whether the fetch was complete, how many jobs it held and why it failed (rate limited, blocked, board gone, server error, timeout).
- A board whose job count suddenly collapses (for example 10 → 1, or 5 or more → 0) is marked "suspect empty", and its missing jobs are not counted as closed. Partial or unparseable fetches never close jobs either.
- Boards carry a health (ok, degraded, failing) with an event when it changes.
- Source runs are purged after 180 days (each board's last good one is kept), health events after a year.

## M2.3a — Durable task queue (8 Dec 2026)

### Database
- Migration 0016c: a task queue and a shared per-host request clock. New tables only. Reversible.

### Changed
- Generating a document, discovering companies and syncing Gmail from the web page or Telegram are saved as tasks. A request survives a server restart and finishes afterwards; one that crashes no longer holds up the next.
- Requests to a job board are spaced per host across every JobRadar process, not just within one.
- Finished background tasks are purged after 7 days, failed ones after 30.

## Fix — Gmail reconnect without the client file (7 Dec 2026)

### Fixed
- `jobradar gmail connect` reuses the Google client saved (encrypted) at the last connect when `data/secrets/gmail_client.json` is gone. The connect message already said the file could be deleted, so after an expired "Testing" sign-in the reconnect needed a fresh download from Google Cloud, which now only offers the secret once, at creation.

## M2.2b — Job lifecycle and per-user matches (8 Dec 2026)

### Database
- Migration 0016b: each job has a lifecycle status (open, stale, restricted, closed…) with a history of changes and a count of reopenings, and each user has their own match record for a job. Existing jobs and the owner's evaluations are carried over. Reversible.

### Added
- The lifecycle rules (only a successful, complete fetch can close a job; a suspiciously empty fetch counts as failed) as a tested module, used by collection from M2.3.
- `jobradar db verify-v2` checks matches and lifecycle.

## M2.2a — Applications per user (8 Dec 2026)

### Database
- Migration 0016a: each user has their own application for a job (new `id` key, unique per user and job), and request keys are unique per user. Every existing application and its history is kept. Reversible while no two users track the same job.

### Fixed
- KI-10: a second user tracking a job someone else tracks no longer fails, and no longer learns that someone else tracks it.

### Changed
- `jobradar db verify-v2` checks applications: every one has an owner and there is one per user and job.

## M2.1 — Source governance (8 Dec 2026)

### Database
- Migration 0015: every source records whether it may be collected and why. Every existing provider is flagged for legal review before any SaaS use, with a record. Reversible.

### Added
- `jobradar sources review` and `sources reviews` record and show permission decisions; `sources list` and the sources API show each provider's permission.

### Unchanged
- The personal edition collects exactly the same sources and boards as before.

## M1.5c — Sign-up and account screens (7 Dec 2026)

### Added
- SaaS: pages to sign up, confirm the email, and reset a forgotten password; sign-in by email.
- Settings → Account: profile, password change (SaaS), and a list of signed-in devices where any other device can be signed out (both editions).

### Unchanged
- The personal edition's sign-in page and terminal commands.

## M1.5b — SaaS accounts (7 Dec 2026)

### Added (SaaS edition only)
- Sign up with email and password, confirm the email by link, sign in by email, reset a forgotten password, change the password.
- The answers never reveal whether an email has an account.
- Emails go to a private local outbox until an email provider is approved.

### Added (both editions)
- `GET/PATCH /api/v1/me` (name, timezone, country, locale) and `GET/DELETE /api/v1/me/sessions` to see and end signed-in devices.

### Unchanged
- Self-hosted sign-in, cookies and every existing route.

## M1.5a — SaaS sign-in hardening (7 Dec 2026)

### Security (SaaS edition only)
- Failed sign-ins are counted in the database per account and network, shared by every process, with no global lockout (migration 0014a).
- The client address is read from `X-Forwarded-For` only behind configured proxies (`JR_TRUSTED_PROXIES`).
- New passwords are checked against a bundled list of leaked passwords (no network call).
- Cookies are `__Host-` prefixed and always Secure.

### Unchanged
- Self-hosted sign-in, cookie names and limits.

## M1.4b — Target vocabulary and upgrade check (7 Dec 2026)

### Database
- Migration 0014 renames tables to the target vocabulary (employers, sources, Telegram account, user sessions) with their constraints and indexes. The linked Telegram account now names its owner. Reversible.

### Added
- `jobradar db verify-v2`: after an upgrade, proves no rows were lost (against the pre-upgrade backup), every personal row has an owner, the Telegram link is kept and the owner's password is unchanged.

### Unchanged
- Every screen, command, bot reply and API response.

## M1.4a — Per-user isolation (7 Dec 2026)

### Database
- Migration 0013: every user-owned row must name its user (required, foreign key, index); revision numbers, the current preferences, the approved profile and company scores are per user; row-level security on the 15 user-owned tables. Reversible.

### Added
- Every database transaction knows its user: the signed-in user for web requests, otherwise the owner (self-hosted). New rows are stamped with it.
- `jobradar doctor` reports "Data isolation" (skipped in the single-user edition).

### Unchanged
- Self-hosted behaviour. The Mac connects as the database superuser, where row-level security does not apply.

## M1.3 — Identity foundation (7 Dec 2026)

### Database
- Migration 0011: `app_user`, `user_identity`, `email_token`, `user_consent`, `api_idempotency`; `web_session` gains `user_id` and `ip_prefix`. The owner becomes user 1 with the same password hash; every existing session is attached to that user.
- Migration 0012: nullable `user_id` on every existing user-owned table, backfilled with the owner; `audit_event` gains subject user, acting user, IP prefix and request id.
- Both are expand-only and reversible: `alembic downgrade 0010` restores the exact previous data (tested).

### Changed
- `jobradar db upgrade` refuses to take an existing database past 0011 without a backup made and verified in the last 24 hours (`--i-have-a-backup` overrides).
- Signing in, changing the password and the hash upgrade keep the owner's user and identity in step; sessions now record the user, and `/auth/me` includes `session.user_id`.

### Unchanged
- Sign-in uses the same username and password. Self-hosted behaviour is otherwise the same.

## M1.2 — Brand settings and capability-based navigation (6 Dec 2026)

### Added
- `JR_BRAND_NAME`, `JR_BRAND_URL`, `JR_BRAND_SUPPORT_EMAIL`, `JR_BRAND_BOT_USERNAME`, `JR_BRAND_LOGO_PATH`: the product name and logo in the web app (sign-in page, sidebar, tab title), bot replies, Telegram alerts and run reports come from configuration.
- Public `GET /api/v1/brand` and `GET /api/v1/brand/logo`; `/auth/me` also returns `brand`.
- `jobradar config check` checks brand values (warning when self-hosted, error in SaaS); a bad value falls back to the default, never reaching a page.
- The web app's navigation, settings sections, Email updates tab, Resume Studio, tailored documents and apply assist are shown only when `/auth/me` offers their capability.

### Changed
- A few messages no longer name the product where it added nothing (for example "it will not be used" instead of "JobRadar will not use it"). Meaning unchanged.

### Unchanged
- No migration. With no `JR_BRAND_*` set, everything reads "JobRadar" exactly as before, and the personal edition shows every page it showed before.

## M1.1 — Auth review and edition boundary (6 Dec 2026)

### Security
- Reviewed the existing sign-in and session code ([AUTH_SECURITY_REVIEW](../product-v2/08-security/AUTH_SECURITY_REVIEW.md)); no critical or high findings.
- Password hashing cost raised to scrypt N=2^17 (OWASP minimum); older hashes still work and are upgraded at the next sign-in.
- Signing in again revokes the session the browser already held; signing out issues a new CSRF token.

### Added
- Identity port (`IdentityProvider`) with the single-owner implementation.
- Capability registry: every feature's edition, layer, API routes and bot commands.
- SaaS edition: personal-only API routes answer `404 not_available_in_mode`; the bot's menu, help, commands and buttons follow the edition.
- `/auth/me` returns `mode` and the offered capabilities.

### Unchanged
- No migration; self-hosted behaviour unchanged apart from the security fixes above.

## M0 — Repository readiness (6 Dec 2026)

### Added
- `JR_MODE` (`self_hosted` default, `saas`) and `JR_ENV` (`development`, `test`, `staging`, `production` default) settings.
- `jobradar config check` and start-up validation: `jobradar api` refuses to start on configuration errors; `saas` mode is refused until accounts and isolation exist (V2-1); SaaS production rules are checked now. Self-hosted problems are warnings only.
- `jobradar doctor` shows a "Config" line.
- `/readyz` also checks that the database schema is at the code's migration head (503 `dependency_unavailable` otherwise) and lists its checks.
- Synthetic personal-install builder for migration rehearsals (EB-002), `tests/fixtures/synthetic_instance.py`.
- CI: the whole backend suite also runs with `JR_MODE=saas`; docs validation; migration round trip; configuration check; `npm audit`; secret scanning.
- `backend/.env.example`, the developer guide and the implementation tracking documents in `docs/implementation/`.

### Changed
- The integration suite refuses a test database whose name does not contain `test` (it empties every table).
- JSON logs carry `mode` and `env`.

### Unchanged
- No database migration, no `/api/v1` change, no change to the self-hosted defaults or behaviour.
