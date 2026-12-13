# Online version: pending work and launch runbook

**Purpose.** This is everything still to do before the online (SaaS) edition of JobRadar can take real users. For each item it gives why it's needed, what it costs, where it happens, who does it and the exact steps. Anyone can pick the work up from this page alone, Amit or a later Claude session, without the chat history.

**Written:** 13 Dec 2026. Prices come from the providers' own pages on 12–13 Dec 2026 (sources in [HOSTING_AND_EMAIL_COMPARISON](../product-v2/02-architecture/HOSTING_AND_EMAIL_COMPARISON.md) and [AI_PROVIDER_COMPARISON](../product-v2/07-integrations/AI_PROVIDER_COMPARISON.md)). **Recheck every price on the day you sign up.** Rupee figures use ₹90 per US$, rounded up, and exclude 18% GST.

**Rules that apply to everything below** (owner decisions, [OWNER_DECISIONS](../product-v2/11-execution/OWNER_DECISIONS.md)):

- The personal edition on the Mac stays exactly as it is ($0, local Ollama, @JobRadarAgenticBot, 127.0.0.1:8765). Nothing here changes it.
- Nothing paid is created without Amit's explicit approval of its monthly cost. The ceiling for development, staging and beta is **₹5,000 a month in total** (DEC-06).
- Claude never creates accounts, enters payment details, handles passwords, or pastes tokens or keys into chat or the repo. Amit does the sign-ups. Secrets go straight into the secret store (§B2).
- Every database migration on the Mac needs Amit's go. Code-only Mac deploys are pre-approved.
- The repository is public until EB-046 is done. Never commit personal data, tokens or keys.

---

## 0. Where things stand (13 Dec 2026)

| Area | State |
|---|---|
| Code | `main` at 354cf1e; database schema head **0026**. Milestones M0–M5 are built: accounts and isolation (RLS), discovery engine, resume reading and per-user matching, new Jobs, Applications, Companies and Profile screens, notifications and digests, admin console, export and deletion, beta plan limits, and official bot linking and alerts |
| Mac (personal edition) | On 354cf1e, schema 0026. Last backup before migration: `jobradar-20261213T135204Z.jrbk` (verified). `db verify-v2` passes 15 of 15; `doctor` all good. Profile confirmed by Amit on 13 Dec |
| Online edition | **Not deployed anywhere.** No server, domain, email, bot or AI provider exists yet. `jobradar config check` still refuses `JR_MODE=saas` on purpose (§C1) |
| Reports for the picks | [HOSTING_AND_EMAIL_COMPARISON](../product-v2/02-architecture/HOSTING_AND_EMAIL_COMPARISON.md) (hosting, email, domain, bot), [AI_PROVIDER_COMPARISON](../product-v2/07-integrations/AI_PROVIDER_COMPARISON.md) (AI) |

## 1. All open items at a glance

| # | Item | Who | Waits on | Monthly cost | Backlog |
|---|---|---|---|---|---|
| A1 | Pick hosting | Amit | nothing | ₹2,430 → ₹4,050 | EB-045 |
| A2 | Pick email provider | Amit | nothing | ₹10 → ₹90 | EB-053 |
| A3 | Pick domain name | Amit | nothing | ≈ ₹80 (₹950/year) | EB-051 |
| A4 | Pick the online bot's username | Amit | nothing | free | EB-051 |
| A5 | Pick AI provider | Amit | nothing | ₹80 → ₹800 | EB-033 |
| B1 | Create the AWS account, MFA, budget alert | Amit | A1 | free | EB-045 |
| B2 | Create the secret store entries | Amit | B1 | free | EB-045 |
| B3 | Buy the domain, set up DNS | Amit | A3 | see A3 | EB-051 |
| B4 | Create the bot in @BotFather | Amit | A4 | free | EB-051 |
| B5 | Verify the domain in SES, ask for production access | Amit | B1, B3 | see A2 | EB-053 |
| B6 | Turn on Bedrock model access | Amit | B1 | see A5 | EB-033 |
| B7 | Create the Lightsail server and bucket | Amit | B1 | see A1 | EB-045 |
| C1 | Allow SaaS mode, close SaaS-only known issues | Claude | nothing | — | KI-9, KI-14 |
| C2 | Email adapter (SES) with bounce handling | Claude | A2 | — | EB-053 |
| C3 | AI adapter (Bedrock), held-out check, switch-on | Claude | A5, B6 | — | EB-033 |
| C4 | Server packaging and setup scripts | Claude | A1 | — | EB-045 |
| C5 | Malware scan for uploads (ClamAV) | Claude | nothing | — | KI-15 |
| C6 | Online bot go-live | Claude + Mac session | B4, C4 | — | EB-050 |
| C7 | Staging deploy and restore drill | Claude + Mac session | B2–B7, C1–C6 | — | EB-045 |
| D1 | Make the repository private | Amit approves | before C4 lands | ₹0 (or ≈ ₹360 for GitHub Pro) | EB-046 |
| D2 | Legal: counsel, privacy policy, terms | Amit | before inviting anyone | quote needed | EB-037, EB-063 |
| D3 | Sources allowed for other users | Amit, after D2 | D2 | — | EB-056 |
| D4 | Invite the alpha (10 people) | Amit approves | C7, D2 | — | roadmap R1 |
| D5 | Beta (200), Stage B sizing, pen test, payments | Amit approves each | D4 | see §D | EB-061, EB-062, EB-064 |
| D6 | Generated-document filters (R2) | Amit decides | nothing | — | EB-076 |

---

## Part A. Amit's five picks

Answer each with the recommended option, another option from the reports, or "go with your recommendations" for all five. Nothing is bought by picking; picking only lets the sign-ups in Part B start.

### A1. Hosting (EB-045)

- **Why:** the online version needs a server and a database on the internet. The Mac can't serve other people: it sleeps, it sits on a home connection, and it holds your private data.
- **Recommended:** AWS Lightsail in **Mumbai (ap-south-1)**, in two steps.
  - **Step 1, staging and alpha:** one Linux server, 4 GB RAM, 2 vCPU, 80 GB SSD, **$24/month (≈ ₹2,160)**, running the app and PostgreSQL 16 together (the same layout as the Mac). Plus a Lightsail object storage bucket for encrypted nightly backups: 5 GB for $1 or 100 GB for $3. **Total ≈ ₹2,430/month.**
  - **Step 2, beta:** when there are more than about 50 users, or the database needs more memory, move PostgreSQL to a Lightsail managed database (2 GB, encrypted, 80 GB, **$30**) and shrink the server to 2 GB (**$12**). **Total ≈ ₹4,050/month.**
- **Why this one:** data stays in India, which matters for resumes under India's data protection law. It is the same AWS account as the recommended email (A2) and AI (A5), so there's one account, one bill and one budget alert. Step 1 is the cheapest option that keeps everything in India.
- **Alternatives:**
  - DigitalOcean Bangalore: about ₹2,900 with a managed database from day one.
  - Supabase Mumbai plus Lightsail: about ₹3,900.
  - Render: about ₹4,000–4,500, but no India region.
  - Hetzner Singapore: about ₹3,150, no managed database and not in India.
- **Note on billing:** AWS accounts with an Indian address are usually billed by Amazon Web Services India (AISPL) in rupees, with 18% GST added. Check this at sign-up.

### A2. Email provider (EB-053)

- **Why:** the online version must send sign-up verification, password reset and security notices, plus the daily digests people choose. Without a provider these only land in a local folder (KI-11), so nobody can sign up.
- **Recommended:** **Amazon SES in Mumbai** at $0.10 per 1,000 emails. That is about 300 emails and under ₹10 a month in the alpha, and about 10,000 emails (**≈ ₹90**) at 200 beta users.
- **Alternatives:**
  - Resend: free for 3,000 a month, but capped at 100 a day, so it fits the alpha only.
  - Postmark: $15 for 10,000 (≈ ₹1,350).
  - Zoho ZeptoMail: 10,000 emails per credit; check the price.

### A3. Domain (EB-051)

- **Why:** the online version needs an https address of its own. Telegram's webhook only calls https addresses, browsers need it for secure cookies, and email needs a domain to send from and prove it's genuine (DKIM, SPF, DMARC).
- **Recommended:** a short `.com` bought from an **at-cost registrar such as Cloudflare Registrar**, about **$10.46 a year (≈ ₹950)**. Cloudflare's free DNS plan is included. A `.in` name is an alternative; price it at an Indian registrar on the day.
- **What Amit chooses:** the name itself. Suggested pattern: the product name plus "app" or "hq" if the plain `.com` is taken. Check the name is free at the registrar.
- **Addresses we'll use:**
  - `app.<domain>`: the web app.
  - `<domain>`: a simple landing page later.
  - `mail.<domain>`: SES custom MAIL FROM.
  - `support@<domain>`: forwarded to Amit's personal mail with Cloudflare Email Routing, which is free.

### A4. Online bot username (EB-051)

- **Why:** online users link Telegram to their own account and get alerts there.
- **Recommended:** a **new bot**. Don't reuse @JobRadarAgenticBot. Telegram stops delivering updates by polling once a webhook is set on a bot, so one bot can't serve both the Mac (polling) and the online version (webhook): your Mac bot would go silent. A separate bot also keeps your personal data and owner-only commands apart from other users.
- **What Amit chooses:** a username that ends in `bot`, 5–32 characters, for example `<ProductName>Bot` or `<ProductName>AlertsBot`. @BotFather says at once whether it's free.
- **Cost:** free.

### A5. AI provider (EB-033)

- **Why:** optional help reading resumes in the online version, used only after the user agrees (consent screen built in M3.5b). The deterministic reader always works on its own. AI is switched on only if it measurably helps (§C3).
- **Recommended:** **Amazon Bedrock in India (Mumbai/Hyderabad in-country inference), Claude Haiku 4.5, with zero data retention** (`data_retention_mode: none`). About ₹1.34 a resume read: **≈ ₹80/month in the alpha, ≈ ₹800/month at 200 users.**
- **Why this one:** resumes stay in India, the model provider never receives the content, and zero retention is a setting we control. It is the same AWS account as A1 and A2.
- **Cheaper fallback:** the Anthropic API with Claude Haiku 5.5, about ₹73/month at beta. It's a newer model but processed outside India, and data is kept up to 30 days unless zero retention is agreed with sales.
- **Guards built in either way:**
  - one redacted resume per request, with name, email, phone, address and links removed
  - 12,000 tokens per request at most
  - an in-app monthly cap of ₹1,500, after which the deterministic reader is used alone
  - an AWS budget alert

### Monthly total with the recommendations

| Item | Alpha (10 users) | Beta (200 users) |
|---|---|---|
| Hosting (A1) | ₹2,430 | ₹4,050 |
| AI (A5) | ₹80 | ₹800 |
| Email (A2) | ₹10 | ₹90 |
| Domain (A3) | ₹80 | ₹80 |
| **Total** | **≈ ₹2,600** | **≈ ₹5,020** |

The beta lands right at the ₹5,000 ceiling. To stay under it: use the Anthropic API fallback for AI (saves about ₹730), or keep the single 4 GB server longer (saves about ₹1,600). Going over ₹5,000 needs Amit's approval.

---

## Part B. Amit's sign-ups (Claude can't do these)

Do them in this order. Each says where, what to click and what to send Claude afterwards. **Never paste a password, token or key into chat**: they go into the secret store in B2.

### B1. AWS account, MFA and budget alert

**Where:** https://aws.amazon.com → "Create an AWS account". **Time:** about 15 minutes, plus card verification.

1. Sign up with an email address you control (personal Gmail is fine) and an account name such as "JobRadar". Choose a **Personal** account and enter your Indian address and a card. AWS charges a small refundable verification amount.
2. Sign in as the **root user**, then turn on MFA for root: top-right menu → Security credentials → Assign MFA device → Authenticator app.
3. Create an everyday admin login so the root user isn't used again: IAM Identity Center → Enable → Users → Add user (you) → Permission sets → AdministratorAccess → assign to the account. Bookmark the access portal URL it shows.
4. Set the default region to **Asia Pacific (Mumbai) ap-south-1**, using the region menu at the top right.
5. **Budget alert:**
   1. Billing and Cost Management → Budgets → Create budget → Use a template → **Monthly cost budget**.
   2. Amount: **$55** (≈ ₹5,000), or ₹5,000 if the account bills in INR.
   3. Email recipients: your email.
   4. Add alerts at 50%, 80% and 100% of actual cost, and 100% of forecast cost.
6. **Tell Claude:** "AWS account ready". No IDs or keys are needed in chat.

### B2. Secret store (where every secret lives)

**Where:** AWS Systems Manager → **Parameter Store**, in ap-south-1. Standard parameters are free.

**Why:** the server reads its secrets from here at start-up. Nobody types them into chat, the repo or a config file. The server gets read-only access to these entries through an IAM role (set up in §C4).

Create each as **Type: SecureString** with the default AWS-managed key. Names are fixed so the setup script can find them.

| Parameter name | Value | Who creates it, when |
|---|---|---|
| `/jobradar/staging/data_key` | 32 random bytes, base64. Generate it on the Mac with `openssl rand -base64 32` and paste it directly into the console | Amit, now |
| `/jobradar/staging/db_password` | `openssl rand -base64 24` | Amit, now |
| `/jobradar/staging/official_bot_token` | Token from @BotFather (B4) | Amit, after B4 |
| `/jobradar/staging/telegram_webhook_path` | `openssl rand -hex 24` (48 characters) | Amit, now |
| `/jobradar/staging/telegram_webhook_secret` | `openssl rand -hex 24` | Amit, now |

Keep a copy of `data_key` offline, for example in your password manager. **Without it, encrypted backups can't be restored.**

### B3. Domain and DNS

**Where:** https://dash.cloudflare.com → create a free account → Domain Registration → Register Domains. **Time:** about 10 minutes.

1. Search for the name chosen in A3, buy it for 1 year with auto-renew on, and turn on WHOIS privacy (free at Cloudflare).
2. The domain then uses Cloudflare DNS automatically. Leave DNS records empty: Claude writes the exact records after B5 and B7 (§C4 lists them).
3. Optional, free: Email → Email Routing → route `support@<domain>` to your personal mail.
4. **Tell Claude** the domain name.

### B4. The online bot

**Where:** Telegram → @BotFather. **Time:** 2 minutes.

1. Send `/newbot`. Give a display name (for example "JobRadar") and then the username chosen in A4, which must end in `bot`.
2. BotFather replies with a **token**. Don't paste it into chat. Put it straight into Parameter Store as `/jobradar/staging/official_bot_token` (B2).
3. Optional: `/setdescription` and `/setuserpic`. The command list is set by the app.
4. **Tell Claude** the bot's username, for example "@JobRadarAlertsBot".

### B5. Email sending with SES

**Where:** AWS console → Amazon SES, region **ap-south-1**. **Needs:** B1 and B3. **Time:** 15 minutes, plus up to a day for AWS's review.

1. SES → Configuration → Identities → Create identity → **Domain** → enter `<domain>`. Tick **Easy DKIM** (RSA 2048) and **Use a custom MAIL FROM domain** = `mail.<domain>`.
2. SES shows three DKIM CNAME records plus an MX and a TXT record for MAIL FROM. Add each one in Cloudflare DNS, set to **DNS only** (grey cloud). Claude can produce the exact list if you paste what SES shows, since those values are not secret.
3. Add a DMARC record in Cloudflare: TXT `_dmarc.<domain>` = `v=DMARC1; p=none; rua=mailto:support@<domain>`.
4. Wait until the identity shows **Verified** (usually under an hour).
5. **Request production access:** SES → Account dashboard → Request production access. Answer as follows:
   - **Mail type:** Transactional.
   - **Website URL:** `https://app.<domain>`.
   - **Use case:** "Account verification, password reset and security notices for users who sign up, plus job-alert digests that users opt in to. Expected volume about 300 emails/month in the alpha and up to 10,000/month in the beta."
   - **Bounces and complaints:** "Bounces and complaints are received through SES notifications. The address is suppressed and the user is told in the app. Every digest has a one-click unsubscribe."
6. Until access is granted, SES is in its **sandbox**: it can only send to verified addresses, 200 a day. Staging works in the sandbox if you verify your own address (Identities → Create identity → Email address).
7. **Tell Claude** when it shows "Production access granted".

### B6. Bedrock model access (only if A5 = Bedrock)

**Where:** AWS console → Amazon Bedrock, region **ap-south-1**. **Time:** 10 minutes.

1. Bedrock → Model access → Modify model access → tick **Anthropic Claude Haiku 4.5** → fill in Anthropic's short use-case form:
   - **Company:** personal project.
   - **Use:** "extracting skills and job history from resumes users upload, with their consent".
2. Check that the model is available with **in-country (India) inference**: the model list shows an India inference profile.
3. **Tell Claude** when access shows "Access granted". Claude then:
   - sets account-wide `data_retention_mode: none` (zero retention), after checking the model's allowed modes
   - writes the IAM policy that allows `bedrock:InvokeModel` on that one model only
   - runs the held-out check (§C3)

### B7. The Lightsail server and backup bucket

**Where:** AWS console → Lightsail, region **Mumbai (ap-south-1), zone ap-south-1a**. **Time:** 10 minutes.

1. Lightsail → Create instance:
   - **Platform:** Linux/Unix. **Blueprint:** OS Only → **Ubuntu 24.04 LTS**.
   - **SSH key:** use the default key, or upload your Mac's public key (`~/.ssh/id_ed25519.pub`; create one with `ssh-keygen -t ed25519` if it's missing).
   - **Plan:** the **$24** plan (4 GB RAM, 2 vCPU, 80 GB SSD).
   - **Name:** `jobradar-staging`.
2. Networking → Create static IP → attach it to `jobradar-staging` (free while attached).
3. Networking → IPv4 firewall: keep SSH 22, add HTTPS 443 and HTTP 80 (HTTP is only used to get the TLS certificate). Restrict SSH to your home IP if you like.
4. Lightsail → Storage → Create bucket → Mumbai → the **$1** plan (5 GB) → name `jobradar-staging-backups-<random>`. Keep it private.
5. **Tell Claude** the static IP address and the bucket name. These are not secret. The setup itself then runs from your Mac through the Remote Control session, using your SSH key (§C4). Claude never holds the key.

---

## Part C. Engineering work Claude does

Claude does these in the cloud thread, one PR each, merged when CI is green, as usual. Order: C1 and C5 can start now; the rest follow the picks.

### C1. Allow SaaS mode and close the SaaS-only known issues

- **Why:** `jobradar config check` still refuses `JR_MODE=saas` with "SaaS mode is not available yet", which was a deliberate safety stop from M1. A few known issues only matter once there are several users.
- **Work:**
  - Replace that stop with the real readiness checks.
  - **KI-9:** run system jobs (retention, outbox, scheduler) per user, or through SECURITY DEFINER functions.
  - **KI-14:** add a role check to the Telegram operations commands.
  - **KI-11:** closes with C2.
  - Make `config check` list each missing staging setting by name.
- **Done when:** `JR_MODE=saas JR_ENV=staging jobradar config check` passes with a complete staging configuration and fails clearly without one.

### C2. Email adapter: Amazon SES

- **Why:** KI-11. Without it nobody can verify an email address.
- **Work:**
  - A `SesMailer` behind the existing `Mailer` port (`application/mail.py`), using the SES v2 API with the server's IAM role, so no keys are stored.
  - Settings: `JR_MAIL_PROVIDER=ses`, `JR_MAIL_FROM=no-reply@<domain>`, `JR_MAIL_REGION=ap-south-1`.
  - Bounce and complaint notifications through SNS to a signed webhook. The address is suppressed and the user is told in the app.
  - One-click unsubscribe headers on digests.
  - Retries go through the existing outbox.
  - Tests with a fake SES.
- **Done when:** staging sends a verification email to a verified address in the sandbox, and to anyone once production access is granted.

### C3. AI adapter: Bedrock, then the switch-on check

- **Why:** EB-033. AI is offered only if it measurably helps.
- **Work:**
  - A `BedrockProvider` behind the existing `LlmProvider` port (`application/resume_assist.py`), using the Converse API with a JSON tool schema and the India inference profile.
  - Settings: `JR_LLM_PROVIDER=bedrock`, `JR_LLM_MODEL=<model id>`, `JR_LLM_REGION=ap-south-1`, `JR_LLM_MONTHLY_CAP_INR=1500`.
  - Cost entries for each call.
  - The consent screen names the provider.
  - Lift the "no AI provider is approved" config error for this provider only.
- **Switch-on rule:** run `jobradar resume eval --provider bedrock --set heldout` (about 40 × 7,500 tokens, under $1) and the golden set. Switch on only if skill F1 rises by at least **0.03** over the reader alone and job recall doesn't drop.
  - Reader alone today: held-out F1 **0.879**, jobs found **0.434**; golden F1 1.000.
- **Done when:** the result is reported to Amit and he agrees to switch on.

### C4. Server packaging and setup (Stage A, step 1)

- **Why:** EB-045. A repeatable way to build the server and redeploy.
- **Work, in the repo under `deploy/staging/`:**
  - `setup.sh`, run once over SSH from the Mac. It installs:
    - PostgreSQL 16 (local only, with a password from Parameter Store)
    - Python 3.12 and `uv`
    - **Caddy** as the https front with automatic Let's Encrypt certificates (free)
    - ClamAV (C5)
    - systemd units for the app (`jobradar api`, which also runs the worker and scheduler threads, as on the Mac)
    - a nightly `jobradar backup create` copied to the Lightsail bucket, keeping 14 days there
    - `unattended-upgrades` for security patches, and `ufw` with only 22, 80 and 443 open
  - `deploy.sh`: `git pull` of a tagged commit, `uv sync`, `jobradar db upgrade` (see below), then restart and health checks.
  - **Server credentials.** Lightsail servers can't take an IAM role, so the server uses one narrowly scoped IAM user:
    1. Claude writes the policy JSON into `deploy/staging/iam-policy.json`. It allows only:
       - reading `/jobradar/staging/*` in Parameter Store
       - `ses:SendEmail` from `<domain>`
       - `bedrock:InvokeModel` on the one model
       - writing to the backup bucket
    2. Amit creates IAM → Users → `jobradar-staging-server`, attaches that policy, and creates an access key.
    3. Amit pastes the key **in his own SSH terminal** into `/etc/jobradar/aws-credentials` (owner root, mode 0600), never into chat.
    4. The key is rotated every 90 days with the same steps.
  - `deploy.sh` runs `jobradar db upgrade` on staging without a decision card, because staging holds no real users. This is a proposal: Amit confirms it once, and production migrations always need his go.
- **Settings the server will use:**

  | Setting | Value |
  |---|---|
  | `JR_MODE` | `saas` |
  | `JR_ENV` | `staging` |
  | `JR_DATABASE_URL` | `postgresql+psycopg://jobradar_app:<db_password>@127.0.0.1:5432/jobradar` (the app connects as a role that owns no tables; `doctor` "Data isolation" checks this) |
  | `JR_DATA_DIR` | `/var/lib/jobradar` |
  | `JR_API_PUBLIC_ORIGIN` | `https://app.<domain>` |
  | `JR_TRUSTED_PROXIES` | `127.0.0.1` (Caddy) |
  | `JR_DATA_KEY` | from Parameter Store |
  | `JR_LOG_JSON` | `true` |
  | `JR_LLM_ENABLED` | `false` until C3 is approved |
  | `JR_BRAND_URL` | `https://app.<domain>` |
  | `JR_BRAND_SUPPORT_EMAIL` | `support@<domain>` |
  | `JR_BRAND_BOT_USERNAME` | from B4 |
  | Official bot settings | `JR_OFFICIAL_BOT_TOKEN`, `JR_TELEGRAM_WEBHOOK_PATH`, `JR_TELEGRAM_WEBHOOK_SECRET`, all from Parameter Store |
  | Email settings | from C2 |

- **DNS records Claude will give Amit to add in Cloudflare:**
  - `A app.<domain>` → the static IP, set to DNS only (Caddy handles TLS)
  - the SES records from B5
- **Done when:**
  - `https://app.<domain>/healthz` returns 200
  - `jobradar doctor` is all OK on the server
  - a backup lands in the bucket

### C5. Malware scan for uploaded resumes (KI-15)

- **Why:** other people's uploads must be scanned before the alpha. On the Mac only Amit uploads, so the scan is off there.
- **Work:**
  - Scan through `clamd` (about 1–1.5 GB of RAM, which fits the 4 GB server) before a resume is stored.
  - The `scanning` and `rejected` statuses already exist.
  - If the scanner is down, uploads wait instead of skipping the scan.
  - Tests with the EICAR test file.
- **Done when:** an EICAR upload is rejected and a clean PDF is stored.

### C6. Online bot go-live

- **Why:** EB-050. Linking and alerts are built (M5.5a and M5.5b) but need a live bot and https.
- **Work:**
  - After C4, run `jobradar telegram set-webhook https://app.<domain>` on the server.
  - Check Settings → Integrations → Telegram → Connect → Confirm in Telegram.
  - Check that a test alert arrives and that `/top` and `/saved` answer.
  - The personal bot on the Mac is untouched.
- **Done when:** a staging account links and gets an alert.

### C7. Staging deploy, restore drill and gate reviews

- **Why:** G6-5 and the gate reviews in [RELEASE_GATES](../product-v2/09-quality/RELEASE_GATES.md). We must show that a lost server can be rebuilt from a backup before anyone trusts it with their data.
- **Work:**
  - Restore last night's backup into a throwaway database on the server and compare counts with `db verify-v2`. Target for Stage A: restored within 8 hours, losing at most 24 hours of data. Amit must accept those targets for the beta.
  - Write the Gate 2–5 review notes, as was done for Gate 1 in IMPLEMENTATION_STATUS §8.
  - Two synthetic accounts check that neither can see the other's data on the real server.
- **Done when:** the drill record and the gate reviews are in `docs/implementation/`.

---

## Part D. Later approvals (each needs Amit's explicit yes)

### D1. Make the repository private (EB-046)

- **Why:** once the online version has real users, its setup scripts and security details shouldn't be public (ADR-V2-021). The code holds no secrets today, but the deploy layout would show where to look.
- **When:** before C4's `deploy/staging/` lands, or at the latest before the alpha.
- **Cost:** free on GitHub Free. Private repositories get a monthly allowance of GitHub Actions minutes (2,000 on the Free plan; check the current figure). A full CI run here takes about 40–50 runner minutes, so that's roughly 40 PR runs a month. If that runs out, GitHub Pro is about $4/month (≈ ₹360) with more minutes, or CI can run fewer jobs per push.
- **Steps (Amit):**
  1. GitHub → the repository → Settings → General → Danger Zone → Change visibility → Private.
  2. On the Mac, `git pull` then needs a login. Create a fine-grained personal access token limited to this repository with read access to Contents, and let macOS Keychain store it at the next `git pull`. Or add a read-only deploy key (`ssh-keygen -t ed25519 -f ~/.ssh/jobradar_deploy`, then Repository → Settings → Deploy keys → Add, and switch the Mac's remote to the SSH address).
  3. The Claude GitHub App keeps working on a private repository; nothing changes for the cloud thread.
- **Risk:** if the Mac can't pull, deploys stop until step 2 is done. Do steps 1 and 2 together.

### D2. Legal: counsel, privacy policy and terms (EB-037, EB-063, G6-2)

- **Why:** other people's resumes are personal data under India's Digital Personal Data Protection Act. Before anyone else signs up there must be a privacy policy, terms of use and the data processing terms of AWS (and of the AI provider), reviewed by a lawyer.
- **Cost:** a quote from counsel is needed. Claude can't engage a lawyer or estimate their fee reliably. Ask for a fixed-fee quote covering the scope below.
- **Scope to send counsel (DEC-11.2):**
  - Privacy policy and terms for a free job-search tool that stores resumes and job preferences.
  - Consent for optional AI reading, and where data is processed (India).
  - Data retention and deletion (14-day grace is built in).
  - Which job sources may be shown to other users (D3).
  - The DPAs of AWS and Anthropic.
- **Steps:** Amit engages counsel and shares their questions with Claude. Claude drafts from the existing docs ([PRIVACY_AND_CONSENT](../product-v2/08-security/PRIVACY_AND_CONSENT.md)). Counsel signs off, and the versions go into the app (`/auth/csrf` already returns the legal versions).

### D3. Job sources for other users (EB-056)

- **Why:** some job sources allow personal use but not showing their listings to others. Each source keeps its own permission (M2.1 source governance; `jobradar sources review`).
- **Steps:** after D2, Amit approves sources one by one. The online version only shows approved ones. The Mac is unaffected.

### D4. Alpha: 10 invited people (roadmap R1)

- **Needs:** C1–C7 done, D1 done, D2 at least drafted and approved by Amit.
- **Steps:** Amit names up to 10 people. Claude sends nothing to them: Amit shares the invite link himself. Watch for 2 weeks, then run the Gate 5 review.

### D5. Beta and beyond (each a separate approval)

| Item | Why | Cost | Backlog |
|---|---|---|---|
| Beta to 200 users | Wider test | Step 2 of A1 (≈ ₹5,000/month total) | roadmap R2 |
| Stage B sizing (standby database, separate workers) | Only if the load needs it | Likely above ₹5,000/month; estimate first | EB-061 |
| Penetration test | Required before a public beta (G6-1) | Vendor quote needed | EB-062 |
| Payments and paid plans | Not in v2 | — | EB-064 |

### D6. Generated-document filters (EB-076)

Still pending Amit's decision from the UI review (R2 in UI_REVIEW_PREP §10). It is not needed for launch, so don't approve or drop it silently.

---

## Part E. Order of play

1. Amit: the five picks (Part A). Claude meanwhile: C1 and C5.
2. Amit: B1 → B2 → B3 → B4 → B7, then B5 and B6, which run in parallel. Claude meanwhile: C2, C3 (code), C4 (scripts), D1 if approved.
3. Claude with the Mac session: C4 setup on the server → C6 → C7.
4. Amit: D2. Then D4 (alpha).
5. After the alpha: the Gate 5 review, then D5 decisions.

Each step that costs money or touches real users waits for Amit's yes on a decision card. Each one Claude finishes is recorded in IMPLEMENTATION_STATUS, CHANGELOG and TEST_EXECUTION_REPORT, as in M0–M5.

## Part F. The personal edition (the Mac) during all this

- It keeps running exactly as today. The online version shares code, not data. Nothing in Parts A–E touches the Mac's database, bot, Gmail or Ollama.
- Code-only updates are deployed to the Mac as they merge (pre-approved). Any database migration needs Amit's go on a card: a verified backup first, then `db upgrade`, restart, `db verify-v2` and `doctor`.
- How to deploy, roll back and verify: [DEPLOYMENT_RUNBOOK](DEPLOYMENT_RUNBOOK.md) §1.
