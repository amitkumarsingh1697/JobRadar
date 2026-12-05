# Product Vision

Status: **Draft for owner review** (5 Dec 2026).

## 1. Vision statement

> **JobRadar — your personal global career intelligence platform.**
> Upload your resume once. JobRadar understands your professional profile, discovers relevant employers worldwide, continuously monitors their career opportunities, identifies roles that match your skills and career goals, and delivers organized opportunities with verified application links.

## 2. Where we start

JobRadar already works for one person. On Amit's Mac it collects jobs from permitted ATS boards and remote feeds, scores them with explainable, coverage-aware scoring, tracks applications, writes claim-cited tailored resumes, syncs job emails from Gmail and is fully usable from a Telegram bot — at zero cost ([CURRENT_ARCHITECTURE](../02-architecture/CURRENT_ARCHITECTURE.md)). That stays true: **self-hosted single-user mode is a supported product mode, not a legacy one.**

## 3. Where we are going

| Today (self-hosted) | v2 (self-hosted + SaaS) |
|---|---|
| One owner, profile from a YAML claim file | Anyone can sign up; resume upload → reviewed profile |
| Java-centric role families hard-coded for the owner | Global role taxonomy; each user approves their own role families |
| India-first location tiers and INR floor in code | Per-user countries, cities, remote scope, sponsorship, salary floor in any currency |
| Owner's own bot via polling | Official JobRadar bot (SaaS) via webhook; owner's bot unchanged (self-hosted) |
| ~40 employer boards found for the owner | Curated, shared global employer registry with permission-reviewed sources |
| Single feed sorted by score | Feed sectioned by role family, groupable by country, salary, remote, employer |

## 4. Principles

1. **Trust over volume.** Fewer, verified, explained jobs beat a flood. Unknown stays unknown (remote scope, salary).
2. **Shared ingestion, personal matching.** Collect every job once; match it to each user cheaply and deterministically.
3. **The user is in control.** They confirm the profile, approve role families, set where and for how much they will work, and choose channels.
4. **Honest wording.** "Relevance" and "fit", never "chance of getting hired".
5. **Respect sources.** Use documented APIs and feeds with recorded permission; never bypass controls; robots.txt is obeyed but is not a licence.
6. **Private by default.** No selling data, no ads, no recruiter access, full export and deletion.
7. **Two first-class interfaces.** Web for setup and depth, Telegram for daily use; same capabilities where it makes sense.
8. **Small team operable.** One database, one image, no infrastructure we cannot run.

## 5. What success looks like (12 months after public beta) *(hypothesis)*

- Users find relevant jobs within 10 minutes of sign-up and keep using alerts weekly.
- "Strong" matches are opened or saved most of the time; wrong-role dismissals are rare.
- No job is ever closed because a source failed; freshness is visible.
- Amit's own self-hosted instance runs every release without manual fixes.
- The Free tier costs a small, measured amount per user; paid tiers cover infrastructure.

## 6. What JobRadar is not

Not an auto-apply bot, not a recruiter marketplace, not a scraper of protected sites, not a predictor of hiring outcomes. See PRD §7.
