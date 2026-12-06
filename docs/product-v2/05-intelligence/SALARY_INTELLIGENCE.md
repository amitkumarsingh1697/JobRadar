# Salary Intelligence

> Vocabulary: CANONICAL_DEFINITIONS §6. Data: `job_compensation`, `fx_rate`. ADR-V2-014. Requirements: PRD-SALARY-*.
> Today: `normalize_pay()` annualizes and converts to **INR** with owner-entered rates; `job.salary` is a JSON blob. v2 normalizes to rows with full provenance and a USD base.

## 1. Principles

1. The original amount, currency, period and evidence are always kept and shown.
2. Components (base, total cash, total comp, equity, hourly, contract) are never summed without a stated formula.
3. Converted values always carry rate, date and source.
4. Missing salary is `not_disclosed`, shown in its own group, never zero, never hidden by default.
5. Launch shows **employer-disclosed** salary only. `third_party_estimated` and `inferred` are modelled but hidden behind a later feature flag with explicit labels.

## 2. Extraction sources (in priority order)

| Source | Example | disclosure_type | confidence |
|---|---|---|---|
| Structured ATS compensation | Ashby job-board API with compensation included; Lever `salaryRange`; Greenhouse pay-transparency metadata where the employer publishes it | employer_disclosed | high |
| schema.org `baseSalary` on the employer's page (permitted sources only) | `MonetaryAmount` | employer_disclosed | high |
| Posting text pattern | "Base salary range: $150,000 – $190,000", "€70–85k", "₹40–55 LPA", "CHF 120'000" | employer_disclosed | medium |
| Aggregator field | Himalayas/Remotive salary fields | employer_disclosed if the aggregator states it comes from the employer, else `inferred` | medium/low |
| Ambiguous text | "competitive", "up to 30% bonus" | not_disclosed (bonus noted as text) | — |

Field-specific facts verified for each adapter in its fixture tests before relying on them; the table above lists what to check, not a guarantee of availability.

## 3. Parsing rules

- Currency (PRD-SALARY-010, DEC-10.9): only an explicit code from the source (structured field, or text such as "USD", "EUR", "INR") or a symbol whose meaning is unambiguous in the source context (€, £, ₹, "US$", "CA$", "A$", "S$"). A bare `$`, `¥`, `kr` or similar without such context → `currency=NULL`, displayed "Currency not disclosed", `salary_status=not_comparable`, never converted. **The job's location is never used to assign a currency** (remote roles, international employers and cross-border pay make it unreliable). Words: ("lakh", "LPA" → INR; "k" → ×1,000; "L"/"lakh" → ×100,000; "Cr" → ×10,000,000).
- Period: explicit ("per year/annum/yr", "/hour", "monthly", "per day"); `LPA` → year; numbers < 1,000 with "hour" context → hour; else `period=unknown` → never guessed, never annualized, shown as "pay period not stated" (PRD-SALARY-009).
- Amount kind: "X – Y", "X to Y" → `range`; one amount → `fixed`; "from X" → `min_only`; "up to Y" → `max_only` (min null); "negotiable", "DOE" → `negotiable`; "commission", "OTE with commission" → component `commission`; pay mentioned without an amount → `unspecified`.
- Component: words "base", "OTE" (→ total_cash), "total compensation/TC" (→ total_comp), "equity/RSU/options" (→ equity, amount or text only), "day rate"/"hourly rate" for contracts.
- Multiple ranges per location ("NYC: $X–Y; Remote US: $A–B") → one row per range with `country_code`/note.
- Sanity bounds after annualization in USD: base < $3,000 or > $2,000,000 → flagged `confidence=low`, not displayed as disclosed until reviewed.

## 4. Normalization

```text
annual = amount × factor(period)        factor: year 1, month 12, week 52, day 260, hour 2080
usd    = annual / rate(quote=currency, as_of ≤ job.first_seen_at date, latest)   # rate = quote units per USD
```

- The FX rate used is the **latest snapshot on or before the date the salary was first observed**, so the USD figure for a job is stable; the UI can additionally show "at today's rate" when the difference is > 5 %.
- Contract day/hour rates are annualized for filtering with an explicit label "annualized at 260 days/2,080 hours", and excluded from the "base salary" filter unless the user includes contract roles.

## 5. FX snapshots

- Daily `maintenance.fx_fetch` task after the ECB publishes reference rates (working days). ECB rates are EUR-based; USD-base rates are derived as `rate(quote per USD) = rate(quote per EUR) / rate(USD per EUR)`.
- Legally pegged currencies (e.g. AED 3.6725 per USD, SAR 3.75 per USD) use `source='peg'` rows maintained in a reviewed seed file.
- Missing or unknown currency → never converted, no USD value, `salary_status='not_comparable'`, original amount shown with "Currency not disclosed".
- Stale FX (> 5 working days old) → health event; conversions still use the latest rate and display its date.
- Self-hosted: the owner's FX table (`preferences.compensation.fx`) remains as an override with `source='owner'`, so today's numbers do not change on upgrade unless the owner switches to automatic rates.

## 6. User salary preferences and status

User sets a floor: amount, currency, period, component (default base). Comparison happens in the **job's original currency** when it equals the floor currency, else in USD.

| `salary_status` | Rule |
|---|---|
| `meets_floor` | Max of the comparable component ≥ floor |
| `below_floor` | Max < floor |
| `not_disclosed` | No employer-disclosed comparable component |
| `not_comparable` | Disclosed but currency unknown, period unknown, or only a different component (e.g. only OTE when floor is base) |

Below-floor jobs are not hidden by default; they rank lower (preference fit) and can be filtered out. Undisclosed jobs are included unless `include_undisclosed_salary=false`.

Labels and rules (PRD-SALARY-008, DEC-10.9):

| Status | Label shown | Effect |
|---|---|---|
| `meets_floor` | "Meets your salary expectation" | — |
| `below_floor` | "Below your salary expectation" | Ranks lower; can be filtered out |
| `not_comparable` | "Not comparable" plus the reason: "Pay period unknown", "Currency not disclosed" or "Different pay component" | Stays visible; excluded from salary-band comparisons and salary-floor checks; **never** treated as below expectation or as a failed eligibility condition; a "hide below expectation" filter keeps these jobs |
| `not_disclosed` | "Salary not disclosed" | Same as not comparable; own group |

Salary is a preference, not a hard eligibility rule: unknown information never makes a job ineligible (PRD-MATCH-004).

## 7. Display

- **One shared formatter** (`domain/salary_format.py`, PRD-SALARY-009) produces every salary string for the web app, digests, emails and the Telegram bot; renderers only add markup.
- Order: original amount and currency (marked "source" when a conversion is also shown) → pay period → amount kind → component → conversion, marked "approx. conversion" with rate date. The conversion is never shown alone, never replaces the original, and is never computed for an unknown currency.
- One conversion function serves salary bands, filters, sorting, web cards and the bot; the rate, its date and the conversion date-time are stored with the value. Filter and sort results carry `basis: source | converted` so the UI can say "matched on converted salary" (PRD-SALARY-006).
- Forms:

| Case | Display |
|---|---|
| Range, annual, with conversion | "₹20–25 L / year (source) · ≈ $22,000–27,500 / year (approx. conversion, ECB 1 Feb 2027 06:00 UTC)" (figures illustrative) |
| Range, annual, same currency as the user | "€85k–105k / year base" |
| Fixed | "€90k / year base (fixed)" |
| Minimum only / maximum only | "From €85k / year" · "Up to €105k / year" |
| Monthly or hourly | "₹3.5 L / month" · "$70 / hour" (annualized values are used for filters only, labelled "annualized" where shown) |
| Pay period unknown | "€85k–105k · Pay period unknown" — no annualizing, excluded from bands and floor checks |
| Currency not disclosed | "150k–190k / year · Currency not disclosed" — never converted |
| Not disclosed | "Salary not disclosed" |
| Negotiable | "Salary negotiable" |
| Commission-based | "Commission-based" plus any stated base: "€40k / year base + commission" |
| Unspecified | "Compensation mentioned, amount not stated" |

- Conversion label on hover/tap shows rate, date and source ("ECB rate 1 USD = 0.9239 EUR on 1 Feb 2027").
- Bands for grouping (USD annual, base when available): `<50k`, `50–100k`, `100–150k`, `150–200k`, `200–300k`, `300k+`, `Not disclosed`, `Not comparable`. Bands are configurable per user (custom breakpoints) in a later release.
- India-specific display: INR amounts may be shown in lakhs ("₹45–60 L") when the user's locale is `en-IN`.

## 8. Tests (summary)

`TC-SAL-*`: currency/period parsing tables (≥ 80 strings across 12 currencies), annualization, FX date selection, peg handling, missing FX, component separation, not-disclosed classification (AT-15, AT-16).
