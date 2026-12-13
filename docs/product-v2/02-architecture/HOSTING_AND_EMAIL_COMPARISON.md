# Hosting, email and domain comparison (EB-045, EB-051, EB-053)

**Status:** report for Amit's decision (DEC-03, DEC-05.4–05.5, DEC-06). Prepared 13 Dec 2026 from the providers' own pricing pages (sources at the end). Nothing has been signed up for or provisioned. Prices change: recheck on the day of sign-up.

**Scope.** Stage A only (DEPLOYMENT_ARCHITECTURE §4): staging, the R1 alpha (10 users) and the early R2 beta (up to 200 users), inside the ₹5,000-a-month ceiling (DEC-06, ADR-V2-022) together with the AI provider (AI_PROVIDER_COMPARISON.md). Stage B is a later decision. The personal edition on the Mac is unchanged and stays at $0.

## 1. What Stage A has to run

| Need | Size | Why |
|---|---|---|
| App | One process with api, scheduler and worker (the self-hosted layout), 2 GB RAM | `JR_MODE=saas`; roles split only when SCALABILITY_AND_RELIABILITY §5 says so |
| PostgreSQL 16 | 2 GB RAM, 10–20 GB disk, extensions `pg_trgm`, extra roles, SECURITY DEFINER functions | Shared job index (~15k open jobs, like the Mac) plus one `job_match` row per user and job; the app must connect as a role that owns no tables (RLS, doctor "Data isolation") |
| Backups | Daily, encrypted, off the server | `jobradar backup` already writes encrypted dumps; managed backups are a bonus |
| Object storage | A few GB | Resumes, exports, backups |
| Region | India preferred | First users are in India (DEC-04); resumes are personal data (DPDP Act); same region as the AI choice |

Exchange rates used: ₹90 per US$ and ₹105 per € (both rounded up for safety). Prices exclude GST.

## 2. Hosting candidates

| | A. AWS Lightsail, Mumbai | B. DigitalOcean, Bangalore | C. Supabase Mumbai (database) + Lightsail Mumbai (app) | D. Render (all managed) | E. Hetzner Cloud, Singapore |
|---|---|---|---|---|---|
| App server | 2 GB / 2 vCPU, $12; or 4 GB, $24 if PostgreSQL runs on the same server | Droplet 2 GB, about $12 (droplet page, to confirm) | Lightsail 2 GB, $12 | 1 CPU / 2 GB service, $25 | CPX22, €26.49 (+ IPv4) |
| Managed PostgreSQL | 2 GB, encrypted, 80 GB, $30 (1 GB bundle is $15 but **not encrypted**, so ruled out) | 1 GB single node $15; 2 GB from $30 | Pro plan $25 with 1 GB Micro compute and 8 GB disk; 2 GB Small is $15 instead of $10 | 1 GB, $19, plus $0.30/GB storage | None (run it yourself) |
| Backups / PITR | Managed daily backups; PITR to confirm for the bundle | Managed backups; PITR "varies by engine" on the page, to confirm | Daily, kept 7 days; PITR is a $100/month add-on | PITR 3 days (Hobby) or 7 days (Pro, $25/month workspace) | Our own `jobradar backup` only |
| Object storage | Bucket 5 GB $1, 100 GB $3 | Spaces, about $5 (to confirm) | Lightsail bucket $1–3 | Disk $0.25/GB | Object storage extra |
| Data in India | Yes (ap-south-1) | Yes (BLR1) | Yes (both in Mumbai) | No India region shown on the pricing page | No (Singapore) |
| Lean monthly total | **≈ $27 (₹2,430)** with PostgreSQL on a 4 GB server; **≈ $45 (₹4,050)** with the managed 2 GB database | **≈ $32 (₹2,900)** with a 1 GB database; ≈ $47 (₹4,200) with 2 GB | ≈ $43 (₹3,900) | ≈ $45–50 (₹4,000–4,500) | ≈ €30 (₹3,150), no managed database |
| Same account as the AI pick | Yes, if Bedrock India is chosen (one bill, one budget alert) | No | Partly | No | No |
| Notes | Mumbai bundles include half the data transfer of other regions (still ≥ 1 TB) | New Standard-edition clusters can't add standby nodes after 30 Nov 2026 | Free plan (500 MB, pauses after a week) is too small | Workers billed like services | Prices rose in 2026 (15 June); no India region |

All five can run the current image; none needs a code change. Only A and B keep everything in India with a managed database option inside the ceiling.

## 3. Hosting recommendation

**A. AWS Lightsail in Mumbai, in two steps.**

1. **Staging and alpha (≈ ₹2,430 a month):** one 4 GB Lightsail server running the app and PostgreSQL 16 together, exactly the layout the Mac already runs, with nightly encrypted `jobradar backup` copied to a Lightsail bucket. The restore drill (G6) runs against this setup before the alpha opens.
2. **Beta, when it passes about 50 users or the database needs more than the server can give (≈ ₹4,050 a month):** move PostgreSQL to the 2 GB encrypted managed database and drop the app server to 2 GB. This is a dump and restore, not a migration of the code.

Why A: data stays in India; it is the same AWS account as the recommended AI option (Bedrock India) and the recommended email option below, so Amit creates one account, sets one budget alert and gets one bill; and step 1 is the cheapest option that keeps everything in India.

**Close second:** B. DigitalOcean Bangalore, about ₹2,900 with a managed database from day one. Pick B if a separate account from AWS is preferred or if managed backups matter more than one bill.

## 4. Email candidates (verification, password reset, digests)

Volume at 200 beta users: about 200 a day if everyone takes a daily digest, plus sign-up and reset mail, so about 7,000–10,000 a month. Alpha: a few hundred.

| | Amazon SES, Mumbai | Resend | Postmark | Zoho ZeptoMail |
|---|---|---|---|---|
| Price | $0.10 per 1,000 (à la carte) | Free: 3,000 a month, **100 a day**; Pro $20 for 50,000 | Free: 100 a month; Basic $15 for 10,000 | 1 credit = 10,000 emails, valid 6 months; first credit free; price per credit not shown on the page |
| Beta month (≈ 10,000) | **≈ $1 (₹90)** | Free tier too small (100/day); Pro ₹1,800 | ₹1,350 | One credit (price to check) |
| Data region | Sends from Mumbai when set up there | Region selectable; India not named | Not stated | India data center mentioned (dedicated IPs) |
| Retention of message data | Ours to configure (event logging off by default) | 30 days | 45 days (Basic) | To check |
| Setup work for Amit | New accounts start in the SES sandbox: one request for production access, plus DNS records for the domain | Sign-up, DNS records | Sign-up, DNS records, account review | Sign-up, DNS records, domain review |

**Recommendation: Amazon SES in Mumbai** (≈ ₹90 a month at beta), in the same AWS account. The app already sends through an outbox, so the provider is one adapter (EB-053). Until production access is granted, the alpha can use invite links and Telegram, as DEPLOYMENT_ARCHITECTURE §4 allows.

**Free fallback for the alpha only:** Resend's free tier (3,000 a month, 100 a day) is enough for 10 alpha users but not for daily digests at 200 users.

## 5. Domain and the official bot

| Item | Cost | Notes |
|---|---|---|
| `.com` domain | About $10.46 a year (≈ ₹80 a month) through an at-cost registrar such as Cloudflare (third-party price listing; check on the day) | A `.in` domain is an alternative; price it at an Indian registrar on the day |
| Official bot username | Free | Amit creates it in @BotFather (Claude never creates bots, owner rule 2026-12-01) |

**Should the online version reuse @JobRadarAgenticBot?** Recommended **no: create a second bot** for the online version.

- The personal bot on the Mac reads its messages by polling. The online version receives them by webhook. Telegram does not deliver updates by polling while a webhook is set on the same bot, so one bot cannot serve both: the Mac bot would go silent.
- The personal bot has the owner's private data and owner-only commands behind it; the online bot answers any linked user. Keeping them apart keeps that boundary clear.

## 6. Monthly total at 200 beta users

| Item | Step 1 (alpha) | Step 2 (beta) |
|---|---|---|
| Hosting (A) | ₹2,430 | ₹4,050 |
| AI: Bedrock India, Haiku 4.5 (or ₹73 with the Anthropic API fallback) | ₹80 (alpha volume) | ₹800 |
| Email: SES | ₹10 | ₹90 |
| Domain | ₹80 | ₹80 |
| **Total** | **≈ ₹2,600** | **≈ ₹5,020** |

Step 2 lands right at the ₹5,000 ceiling. Ways to stay under it if needed: the Anthropic API fallback for AI (saves about ₹730), or keep the 4 GB single server longer (saves about ₹1,600). Going over ₹5,000 needs Amit's approval (DEC-06).

## 7. What Amit has to do (Claude cannot create accounts or enter payment details)

1. Create the AWS account, or use an existing one. The same account serves hosting, email and (if chosen) the AI provider.
2. Set an AWS budget alert at ₹5,000 a month for the whole account.
3. Buy the domain and create the online bot in @BotFather. Send Claude only the bot's username; put its token straight into the secret store, never in chat.
4. In SES (Mumbai), verify the domain and request production access.
5. Tell Claude when that is done. Claude then writes the Lightsail setup steps and DNS records, runs the restore drill and reports before anyone is invited.

## Sources

- [Amazon Lightsail pricing](https://aws.amazon.com/lightsail/pricing)
- [DigitalOcean managed PostgreSQL pricing](https://docs.digitalocean.com/products/databases/postgresql/details/pricing/)
- [DigitalOcean Droplet pricing](https://www.digitalocean.com/pricing/droplets)
- [Supabase pricing](https://supabase.com/pricing)
- [Render pricing](https://render.com/pricing)
- [Hetzner price adjustment 2026](https://docs.hetzner.com/general/infrastructure-and-availability/price-adjustment/)
- [Amazon SES pricing](https://aws.amazon.com/ses/pricing/)
- [Resend pricing](https://resend.com/pricing)
- [Postmark pricing](https://postmarkapp.com/pricing)
- [Zoho ZeptoMail pricing](https://www.zoho.com/zeptomail/pricing.html)
- [Cloudflare Registrar](https://www.cloudflare.com/products/registrar/) and a [third-party listing of its .com price](https://www.whtop.com/plans/cloudflare.com/135912)
