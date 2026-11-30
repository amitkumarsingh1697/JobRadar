# JobRadar — Low-fidelity Wireframes (ASCII)

These are layout sketches for structure and hierarchy. They are not visual designs and do not use the real colours or typography (see DESIGN_SYSTEM.md). Desktop is 1440 px wide unless marked; mobile is 390 px.

## W0. App shell (desktop ≥1024)
```
┌──────────────┬──────────────────────────────────────────────────────────────────────────┐
│ ◉ JobRadar   │ [⌕ Search jobs, companies…  Ctrl+K]   ● Run #a1f3 running 6/14  [+ Add job] [▶ Run now] (A▾) │
│──────────────│──────────────────────────────────────────────────────────────────────────│
│ ▣ Dashboard  │                                                                          │
│ ☰ Jobs       │                      <page content>                                      │
│ ▤ Tracker    │                                                                          │
│ ↻ Runs       │                                                                          │
│ ⏱ Schedules  │                                                                          │
│ ─ Workspace  │                                                                          │
│ ✎ Resume     │                                                                          │
│ 🏢 Companies  │                                                                          │
│ ⚙ Preferences│                                                                          │
│ ─ System     │                                                                          │
│ ⛭ Settings   │                                                                          │
│              │                                                                          │
│ v0.1.0 · IST │                                                                          │
└──────────────┴──────────────────────────────────────────────────────────────────────────┘
```

## W1. Dashboard
```
Today                                   Last run 30 Nov 18:00 IST (succeeded) · Next 1 Dec 09:00 IST   [▶ Run now]
┌ ⚠ Remotive failed in the last 2 runs (HTTP 429) · View run ┐   ┌ ⚠ LLM budget 82% of US$10 used this month ┐
┌─────────────┐┌──────────────────┐┌──────────────┐┌──────────────────┐┌──────────────────────┐
│ New today   ││ Priority matches ││ Needs review ││ Follow-ups due   ││ Companies to review  │
│   18        ││   7              ││   5          ││   2 (1 overdue)  ││   9                  │
└─────────────┘└──────────────────┘└──────────────┘└──────────────────┘└──────────────────────┘
┌ Priority matches ─────────────────────────────────────────────────┐┌ Application funnel ───────┐
│ Lead Java Engineer · Acme      T1 ▮▮▮▮▮▮▮▯ 86  Fit 81 ✓India  2d  ││ New          ████████ 212 │
│   [Shortlist] [Skip] [↗]                                          ││ Shortlisted  ██ 14        │
│ Staff Engineer, Platform · Bolt T2 ▮▮▮▮▮▮▯▯ 78 Fit 74 ?India  1d  ││ Applied      █ 6          │
│ …                                              [View all →]       ││ Interview    ▏1           │
└───────────────────────────────────────────────────────────────────┘│ (chart after 10 apps)     │
┌ Source health ──────────────────┐┌ Recent activity ──────────────┐└───────────────────────────┘
│ ● Greenhouse  ok  18:02  +12    ││ 18:05 Applied · Acme (telegram)│
│ ● Ashby       ok  18:02  +3     ││ 17:40 Shortlisted · Bolt (web) │
│ ● Himalayas   ok  18:03  +9     ││ 17:12 Prefs rev 4 saved        │
│ ▲ Remotive    429 (2 runs)      ││ …                              │
└─────────────────────────────────┘└────────────────────────────────┘
```

## W2. Job Discovery (desktop)
```
Jobs  214 · 37 eligible new                                            [Export view ▾] [+ Add job]
[Priority] [New] [Needs review] [All] [My: Remote USD ✕]  [+ Save view]
Filters: (Tier 1,2 ✕) (Eligible ✕) (Posted ≤7d ✕) (Salary ≥ $70k incl. undisclosed ✕)  [⚙ Filters (4)] [Clear all]
┌──┬───────────────────────────────┬────┬────────┬──────────┬──────┬──────────┬──────────────┬────────┬──────────┬────────────┬────────────┐
│☐ │ Title · Company               │Tier│Priority│Fitness   │Conf. │India     │Salary        │Posted  │Source(s) │Verification│Status      │
├──┼───────────────────────────────┼────┼────────┼──────────┼──────┼──────────┼──────────────┼────────┼──────────┼────────────┼────────────┤
│☐ │ Lead Java Engineer · Acme     │ T1 │ 86     │▮▮▮▮▯ 81  │ High │✓Confirmed│$120–150k/yr  │2d orig.│GH        │● Open      │ New        │
│☐ │ Staff Eng, Platform · Bolt    │ T1 │ 78     │▮▮▮▯▯ 74░ │ Med  │?Unknown  │Not disclosed │1d upd. │Himalayas │◐ Likely    │ New        │
│☐ │ Sr Java FS Eng · Nimbus (Noida)│ T3 │ 72     │▮▮▮▮▯ 79  │ High │✓India    │₹55–70 L      │Date ?  │Ashby     │● Open      │ Shortlisted│
└──┴───────────────────────────────┴────┴────────┴──────────┴──────┴──────────┴──────────────┴────────┴──────────┴────────────┴────────────┘
 ░ = low evidence coverage                                                       [Load more]  Showing 50 of 214
Bulk (3 selected): [Set status ▾] [Shortlist] [Skip] [Export] [Re-verify]
```

## W2m. Job Discovery (mobile 390)
```
┌───────────────────────────────┐
│ Jobs 214        [⚙ 4] [+]     │
│ [Priority][New][Review][All]  │
├───────────────────────────────┤
│ Lead Java Engineer            │
│ Acme · Remote (India ✓) · T1  │
│ Priority 86 · Fit 81 · High   │
│ $120–150k/yr · 2d · Open      │
│ [Shortlist] [Skip]      [↗]   │
├───────────────────────────────┤
│ Staff Eng, Platform           │
│ Bolt · Remote (India ?) · T1  │
│ …                             │
├───────────────────────────────┤
│ ▣ Dash  ☰ Jobs  ▤ Track ↻ Runs ⋯ │
└───────────────────────────────┘
```

## W3. Job Detail (drawer, 560 px)
```
┌──────────────────────────────────────────────────────────┐
│ Lead Java Engineer                               [✕]     │
│ Acme · Remote · T1           Status [New ▾]              │
│ [↗ Open original posting]  [Shortlist] [Skip]  [⋯]       │
├──────────────────────────────────────────────────────────┤
│ SUMMARY                                                  │
│ India eligibility  ✓ Confirmed                           │
│   "Open to candidates in India, APAC time zones" — GH JD │
│ Salary  "$120,000 – $150,000 USD" (base, annual)         │
│         ≈ ₹1.01–1.27 Cr · FX 30 Nov 2026 (ECB)           │
│ Experience  8+ yrs ("8+ years of Java…")                 │
│ Posted  28 Nov 2026 (original, Greenhouse first_published)│
│ Verification  ● Verified open · ATS API · 2h ago         │
├──────────────────────────────────────────────────────────┤
│ MATCH  Fitness 81 (coverage 92%) · Priority 86 · Conf High│
│ Component         Score Weight  Evidence                 │
│ Skills            88    30%     Java 17, Spring Boot [c12]│
│ Experience        90    15%     7.7 yrs vs 8+ (near)      │
│ Role/seniority    85    15%     "Lead" ↔ ATL @Nagarro     │
│ Domain            60    10%     fintech (partial)         │
│ Projects          80    15%     AI review agent [c07]     │
│ Leadership        90    10%     10 reports [c09]          │
│ Education/cert    unknown 5%    not required → excluded   │
│ Gaps: Kafka (no evidence) · Kubernetes in prod (weak)     │
│ Red flags: none found                                    │
├──────────────────────────────────────────────────────────┤
│ [Description] [Sources & history] [Application] [Materials]│
└──────────────────────────────────────────────────────────┘
```

## W4. Tracker (board view)
```
Tracker   [Table | Board]   Filters: (Follow-up overdue) (Has interview)
┌ Shortlisted 14 ┐┌ Applied 6 ──────┐┌ Assessment 1 ┐┌ Interview 1 ─────┐┌ Offer 0 ┐┌ Closed/Rej… ┐
│ Bolt · Staff   ││ Acme · Lead     ││ Zeta · Sr    ││ Nimbus · Sr FS   ││         ││ …           │
│ P78 [Status ▾] ││ Applied 25 Nov  ││ Due 3 Dec    ││ 4 Dec 15:00 IST  ││ (empty) ││             │
│                ││ ⚠ Follow-up due ││ [Status ▾]   ││ [Status ▾]       ││         ││             │
└────────────────┘└─────────────────┘└──────────────┘└──────────────────┘└─────────┘└─────────────┘
 (Drag is optional; every card has a Status menu)
```

## W5. Run detail
```
Run #a1f3 · Manual (web) · started 18:00 IST · 2m 41s · ● Running            [Cancel run] [Re-run…]
Stages: ✓create ✓fetch ✓raw ✓normalize ✓dedupe ✓eligibility ◐enrich(12/30) ○score ○verify ○persist ○materials ○export ○notify ○complete
┌ Sources ─────────────────────────────────────────────────────────────────────────────────┐
│ Source      Status     Fetched Norm Rej Dedup Kept  Time   Note                           │
│ Greenhouse  ✓ ok        412    410   2   380   30   41s                                   │
│ Ashby       ✓ ok         88     88   0    80    8   12s                                   │
│ Remotive    ✕ failed      0      0   0     0    0    2s   HTTP 429 rate limited (retry 3×) │
│ Himalayas   ✓ ok        200    200   0   170   30   18s                                   │
└───────────────────────────────────────────────────────────────────────────────────────────┘
┌ Cost ───────────────────────┐┌ Logs (redacted) [level ▾] ───────────────────────────────┐
│ LLM calls 12 · cache hits 5  ││ 18:00:03 INFO fetch.start source=greenhouse boards=18     │
│ US$0.004 of run cap $0.50    ││ 18:00:44 WARN fetch.rate_limited source=remotive …        │
└──────────────────────────────┘└───────────────────────────────────────────────────────────┘
```

## W6. Schedule editor (sheet)
```
┌ New schedule ─────────────────────────────────┐
│ Name      [Weekday morning sweep        ]     │
│ When      (•) Weekdays at [09:00]             │
│           ( ) Every [6] hours                 │
│           ( ) Custom cron [0 9 * * 1-5]       │
│ Timezone  [Asia/Kolkata ▾]                    │
│ Next runs Mon 1 Dec 09:00 IST                 │
│           Tue 2 Dec 09:00 IST  …(5)           │
│ Params    (•) Saved preferences  ( ) Override │
│           Max materials per run [2]           │
│           Notify on Telegram [on]             │
│ ⓘ If a run from this schedule is still active,│
│   the next fire is skipped and logged.        │
│                         [Cancel] [Save]       │
└───────────────────────────────────────────────┘
```

## W7. Resume Studio
```
Resume Studio   Profile rev 3 (approved) · Draft rev 4 (2 changes)        [Validate] [Approve rev 4]
┌ Claims ─────────────────────────────┐┌ Claim exp.cloudsufi.ai_review_agent ──────────────────────┐
│ ▾ Experience                        ││ Employer  CLOUDSUFI (client: Google)   Oct 2024 – present │
│   CLOUDSUFI · Sr SWE (3)            ││ Text  AI code-review agent: Java/Spring Boot service…     │
│   Nagarro · ATL / SSE (4)           ││ Numbers  "60–70%" turnaround cut (context: team-wide…)    │
│   Capgemini (3)  P8Sense (2)        ││ Approved wordings (2)  [+ add]                            │
│ ▸ Projects (5)                      ││ Tags  java, spring-boot, llm, code-review                 │
│ ▸ Skills (8 groups)                 ││ Source  seed spec §13 · reviewed 30 Nov                   │
│ ▸ Education · Certs · Awards        │└───────────────────────────────────────────────────────────┘
│ ⚠ Notice period: Not set — confirm  │┌ Validation ───────────────────────────────────────────────┐
│ ⚠ Current CTC: Not set — confirm    ││ ⚠ Skill "Kubernetes" has no experience/project evidence    │
└─────────────────────────────────────┘└───────────────────────────────────────────────────────────┘
```

## W8. Companies — Suggested queue
```
Companies  [Suggested 9] [Approved 18] [Priority 5] [Watch 7] [Blocked 1] [Rejected 4] [Discovery]
Sort: Relevance ▾   Filters: (India evidence: confirmed/explicit) (Type: product, saas)
┌──────────────────────────────────────────────────────────────────────────────────────────────┐
│ Nimbus Labs  nimbuslabs.io ✓    SaaS · B2B        ATS Greenhouse ✓ (board nimbuslabs)          │
│ Open 42 · matching 6 (4 senior) · India ✓ confirmed ("Noida, India" on 3 roles)               │
│ Relevance 84 ▮▮▮▮▮▮▮▮▯ coverage 100% · Conf High · via Himalayas signal · trend ↑ (5 pts)     │
│ [Approve as ▾ Approved/Priority/Watch]  [Reject ▾]  [Block]  [Details]                        │
├──────────────────────────────────────────────────────────────────────────────────────────────┤
│ Orbit Pay   orbitpay.com ?      fintech (model-classified)   ATS Workday (unsupported)        │
│ Open — · India ? unknown · Relevance 52 (coverage 55%) · Conf Low     [Details]               │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
```

## W9. Preferences — Scoring tab
```
Scoring weights (Fitness)                     Sum 100%
Skills/technical      ───────●──────  30%
Experience/YOE        ────●─────────  15%
Role/seniority        ────●─────────  15%
Domain                ──●───────────  10%
Projects/achievements ────●─────────  15%
Leadership/ownership  ──●───────────  10%
Education/certs       ─●────────────   5%
┌ Impact preview ───────────────────────────────────────────┐
│ Re-scores 212 jobs. Top-10 changes: +2 new, −2 dropped.   │
│ No eligibility changes (weights affect ranking only).     │
└───────────────────────────────────────────────────────────┘
                                   [Reset to defaults] [Save revision]
```

## W10. Settings → Integrations → Telegram
```
Integrations   [Telegram] [LLM providers] [Gmail]

Telegram bot            Status ○ Not configured
JobRadar connects to the bot you created with @BotFather. It never creates bots.
┌ Connect bot ─────────────────────────────────────────────┐
│ Bot API token  [•••••••••••••••••••••••••••••]  (paste)  │
│ Your password  [••••••••]                                │
│ ⓘ The token is checked with Telegram, stored encrypted,  │
│   and never shown again.                                 │
│                                   [Validate & save]      │
└──────────────────────────────────────────────────────────┘
          ↓ after validation
Telegram bot   ● Connected · polling · heartbeat 4s ago
  @amit_jobradar_bot · bot id 123456789 · token fp 3a9c51e2 · since 1 Dec 00:20 IST
  [Send test notification] [Rotate token] [Reconnect polling] [Disconnect]
Linked account   Not linked                                 [Link my Telegram account]

┌ Link Telegram ───────────────────────────────────────────┐
│ 1. Open this link on your phone and tap Start            │
│    [ t.me/amit_jobradar_bot?start=Qm…X ]  [Copy]          │
│    ███ QR ███                     Expires in 09:12        │
│ 2. Waiting for Telegram…  ◐                               │
└──────────────────────────────────────────────────────────┘
          ↓ after /start
┌ Confirm this account? ───────────────────────────────────┐
│ Name      Amit K                                          │
│ User ID   123456789                                       │
│ Check     amber-falcon-42  (must match your Telegram chat)│
│                               [Reject]  [Confirm & link]  │
└──────────────────────────────────────────────────────────┘
Setup checks  ✓ Token valid ✓ Polling ✓ Linked ✓ Test message ○ /help ○ /status ○ File delivery
Delivery log  (last 50 notifications: time · kind · status)

┌ Rotate token ────────────────────────────────────────────┐
│ 1. In @BotFather: /mybots → your bot → API Token →       │
│    Revoke current token, then copy the new token.        │
│ 2. New token [••••••••••••]  Password [••••••]           │
│ Must belong to @amit_jobradar_bot (same bot id).         │
│                                  [Cancel] [Validate & rotate] │
└──────────────────────────────────────────────────────────┘
```
