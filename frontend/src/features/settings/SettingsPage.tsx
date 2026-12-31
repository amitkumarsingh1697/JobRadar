import { DeliverySettings } from "./Delivery";
import { OfficialTelegramPanel } from "./OfficialTelegram";
import { PlanSettings } from "./Plan";
import { RoundUpSettings } from "./RoundUp";
import { SavedSearches } from "./SavedSearches";
import { Monitor, Moon, Sun } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, Navigate, NavLink, useParams } from "react-router";
import { Panel } from "@/components/ui/panel";
import { Segmented } from "@/components/ui/segmented";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/cn";
import { applyTheme, themeChoice, writeLocal, type ThemeChoice } from "@/lib/local";
import { visible } from "@/lib/capabilities";
import { useCapabilities, useMatchSource } from "@/lib/queries";
import { AccountSettings } from "./Account";
import { AiSettings } from "./Ai";
import { GmailPanel } from "./Gmail";
import { BoolPref, NumberPref, pick, usePrefs, type Prefs } from "./prefs";
import { TelegramPanel } from "./Telegram";

interface SectionDef {
  key: string;
  label: string;
  capability?: string;
  anyOf?: string[];
}

const SECTIONS = [
  { key: "preferences", label: "Search preferences" },
  { key: "matching", label: "Match score" },
  { key: "notifications", label: "Notifications" },
  { key: "integrations", label: "Integrations", anyOf: ["own_telegram_bot", "official_bot", "gmail_sync"] },
  { key: "apply", label: "Apply assist", capability: "apply_assist" },
  { key: "ai", label: "AI", capability: "ai_provider" },
  { key: "appearance", label: "Appearance" },
  { key: "plan", label: "Plan and usage", capability: "plan" },
  { key: "account", label: "Account" },
] as const satisfies readonly SectionDef[];
type Section = (typeof SECTIONS)[number]["key"];

function Rows({ children }: { children: React.ReactNode }) {
  return <div className="divide-y divide-border">{children}</div>;
}

function Preferences({ prefs }: { prefs: Prefs | undefined }) {
  return (
    <div className="space-y-5">
      <Panel title="Compensation" bodyClassName="flex flex-wrap items-center justify-between gap-3 p-4 text-sm">
        <p className="text-muted">Your minimum and preferred salary, currency, pay period and flexibility are set in one place: Profile → Expected salary.</p>
        <Link to="/profile#expected-salary" className="font-medium text-accent hover:underline">
          Open Expected salary
        </Link>
      </Panel>
      <Panel title="Experience">
        <Rows>
          <NumberPref prefs={prefs} path="experience.target_years" label="Your experience" hint="Must sit between the lowest and highest below." min={0} max={50} step={0.5} suffix="years" />
          <NumberPref prefs={prefs} path="experience.lower_bound" label="Lowest requirement to consider" hint="Jobs whose range tops out below this score lower." min={0} max={50} step={0.5} suffix="years" />
          <NumberPref prefs={prefs} path="experience.upper_bound" label="Highest requirement to consider" hint="Jobs asking for more than this are filtered out." min={0} max={50} step={0.5} suffix="years" />
        </Rows>
      </Panel>
      <Panel title="Freshness">
        <Rows>
          <NumberPref prefs={prefs} path="freshness.prefer_hours" label="Fresh for" hint="Jobs posted within this window get the full freshness score." min={1} max={720} suffix="hours" />
          <NumberPref prefs={prefs} path="freshness.flag_days" label="Flag as old after" min={1} max={365} suffix="days" />
          <NumberPref prefs={prefs} path="freshness.exclude_days" label="Hide after" hint="Older jobs are filtered out, unless you keep stale jobs below." min={1} max={365} suffix="days" />
          <BoolPref prefs={prefs} path="freshness.allow_stale" label="Keep stale jobs" hint="Keep jobs older than the hide limit instead of filtering them out." />
        </Rows>
      </Panel>
      <Panel title="Evidence">
        <Rows>
          <NumberPref
            prefs={prefs}
            path="low_evidence_coverage"
            label="Low-evidence warning below"
            hint="When less than this share of a job's score could be checked, the job is marked as low evidence."
            min={0}
            max={100}
            unit={0.01}
            suffix="%"
          />
        </Rows>
      </Panel>
      <p className="text-xs text-faint">
        Target roles, locations and skills are edited from the Mac's terminal: <span className="font-mono">uv run jobradar prefs export</span> then{" "}
        <span className="font-mono">uv run jobradar prefs import</span>.
      </p>
    </div>
  );
}

const PRIORITY = [
  ["fitness", "Fit with your profile"],
  ["location", "Location"],
  ["compensation", "Pay"],
  ["freshness", "Freshness"],
  ["eligibility", "Can apply from India"],
  ["company", "Company"],
] as const;
const FITNESS = [
  ["skills", "Skills"],
  ["experience", "Experience"],
  ["role", "Role and title"],
  ["domain", "Domain"],
  ["projects", "Projects"],
  ["leadership", "Leadership"],
  ["education", "Education"],
] as const;
const TIERS = [
  ["1", "Remote, India OK, paid in USD"],
  ["2", "Remote, India OK"],
  ["3", "Noida"],
  ["4", "Gurugram"],
  ["5", "Delhi NCR"],
  ["6", "Elsewhere in India"],
  ["7", "Abroad, on-site"],
  ["unknown", "Unclear location"],
] as const;

function share(prefs: Prefs | undefined, group: string, key: string, all: readonly (readonly [string, string])[]): string {
  const total = all.reduce((n, [k]) => n + (Number(pick(prefs, `${group}.${k}`)) || 0), 0);
  const v = Number(pick(prefs, `${group}.${key}`)) || 0;
  return total > 0 ? `${Math.round((100 * v) / total)}% of the score` : "";
}

/** How the matching builds the score. Its weights are fixed; what you choose is on Profile. */
function MatchScoreInfo() {
  return (
    <div className="space-y-5">
      <Panel title="How your match score is built">
        <div className="space-y-3 px-4 py-4 text-sm text-muted">
          <p>
            Every job gets one score from 0 to 100, used on Home, in Jobs, in exports and in Telegram. Three quarters of it is how well the job fits
            your profile: skills, role, level, technical depth and leadership. The rest is how well it fits your preferences: location, work mode, pay
            and employers you follow.
          </p>
          <p>Anything the posting doesn't say counts as average, not as a mismatch. Whether you can apply is checked separately, so a high score never overrides it.</p>
          <p>Open a job and choose Analysis to see each part of its score.</p>
        </div>
      </Panel>
      <p className="text-sm text-muted">
        To change your scores, update your skills, target roles, locations and salary on{" "}
        <Link to="/profile" className="text-fg hover:underline">
          Profile
        </Link>
        . Jobs are scored again within a couple of minutes.
      </p>
    </div>
  );
}

function Matching({ prefs }: { prefs: Prefs | undefined }) {
  const matching = useMatchSource();
  if (matching === "new") return <MatchScoreInfo />;
  return (
    <div className="space-y-5">
      <p className="text-sm text-muted">
        Weights are relative: each part counts for its weight divided by the total. Saving re-scores every open job right away.
      </p>
      <Panel title="Match score">
        <Rows>
          {PRIORITY.map(([k, label]) => (
            <NumberPref key={k} prefs={prefs} path={`priority_weights.${k}`} label={label} hint={share(prefs, "priority_weights", k, PRIORITY)} min={0} max={100} />
          ))}
        </Rows>
      </Panel>
      <Panel title="Fit with your profile">
        <Rows>
          {FITNESS.map(([k, label]) => (
            <NumberPref key={k} prefs={prefs} path={`fitness_weights.${k}`} label={label} hint={share(prefs, "fitness_weights", k, FITNESS)} min={0} max={100} />
          ))}
        </Rows>
      </Panel>
      <Panel title="Location scores">
        <Rows>
          {TIERS.map(([k, label]) => (
            <NumberPref key={k} prefs={prefs} path={`locations.tier_scores.${k}`} label={label} min={0} max={100} suffix="/ 100" />
          ))}
        </Rows>
      </Panel>
    </div>
  );
}

function Notifications({ prefs }: { prefs: Prefs | undefined }) {
  return (
    <div className="space-y-5">
      <Panel title="Telegram alerts">
        <Rows>
          <BoolPref prefs={prefs} path="alerts.enabled" label="Send job alerts" hint="The switch for all job messages, the round-up included. With the round-up off, new jobs above the threshold are sent after each search." />
          <NumberPref prefs={prefs} path="alerts.min_priority" label="Alert when match is at least" min={0} max={100} suffix="/ 100" />
          <NumberPref prefs={prefs} path="alerts.max_per_run" label="Most alerts per search" min={0} max={50} suffix="jobs" />
          <BoolPref prefs={prefs} path="alerts.run_summaries" label="Search summaries" hint="A short message when each search or company discovery finishes." />
        </Rows>
      </Panel>
      <p className="text-xs text-muted">
        Alerts go to the Telegram account linked in{" "}
        <Link to="/settings/integrations" className="text-fg hover:underline">
          Integrations
        </Link>
        .
      </p>
    </div>
  );
}

function ApplyAssistSettings({ prefs }: { prefs: Prefs | undefined }) {
  return (
    <div className="space-y-5">
      <Panel title="Apply assist">
        <Rows>
          <BoolPref
            prefs={prefs}
            path="apply_assist.enabled"
            label="Turn on apply assist"
            hint="Lets you open a job's application form in a browser window on this Mac, filled with your details and reviewed documents. Off until you turn it on."
          />
          <NumberPref prefs={prefs} path="apply_assist.hold_minutes" label="Keep the window open for" hint="Then the window closes by itself." min={5} max={240} suffix="minutes" />
        </Rows>
      </Panel>
      <Panel title="What it does and never does" bodyClassName="space-y-2 p-4 text-sm text-muted">
        <p>
          <span className="text-fg">It fills</span> your name, email, phone, location, LinkedIn, GitHub and website from your approved profile, uploads the resume and cover letter you marked as reviewed, and answers questions with the answers you saved and approved.
        </p>
        <p>
          <span className="text-fg">You do</span> any question it left blank, check every field, and press Submit.
        </p>
        <p>
          <span className="text-fg">It never</span> submits a form, creates an account, signs in, or gets past a CAPTCHA or other check. It stops and tells you instead.
        </p>
        <p>
          <span className="text-fg">Sites:</span> only company application forms on Greenhouse, Lever and Ashby. LinkedIn, Naukri, Indeed, Instahyre and other sites whose terms forbid automation are never opened.
        </p>
        <p>
          <span className="text-fg">Start it</span> from a job's Application & resume tab, or with <span className="font-mono">/assist</span> in Telegram. The window uses its own browser profile, separate from yours.
        </p>
      </Panel>
    </div>
  );
}

function Appearance() {
  const [theme, setTheme] = useState<ThemeChoice>(themeChoice());
  return (
    <Panel title="Theme" bodyClassName="p-4">
      <Segmented<ThemeChoice>
        label="Theme"
        value={theme}
        onChange={(v) => {
          setTheme(v);
          writeLocal("theme", v);
          applyTheme(v);
        }}
        options={[
          { value: "dark", label: "Dark", icon: <Moon /> },
          { value: "light", label: "Light", icon: <Sun /> },
          { value: "system", label: "Match system", icon: <Monitor /> },
        ]}
        className="w-fit"
      />
      <p className="mt-3 text-xs text-faint">Saved in this browser only.</p>
    </Panel>
  );
}

export function SettingsPage() {
  const { section } = useParams();
  const prefs = usePrefs();
  const caps = useCapabilities();
  const sections = visible<SectionDef>(SECTIONS, caps);
  const navRef = useRef<HTMLElement>(null);
  useEffect(() => {
    navRef.current?.querySelector('[aria-current="page"]')?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [section]);
  if (!section) return <Navigate to="/settings/preferences" replace />;
  if (!sections.some((s) => s.key === section)) return <Navigate to="/settings/preferences" replace />;
  const current = section as Section;
  const needsPrefs = current === "preferences" || current === "matching" || current === "notifications" || current === "apply";
  const p = prefs.data?.preferences;

  return (
    <div className="mx-auto flex max-w-[1100px] flex-col gap-6 p-4 md:flex-row md:p-6">
      <nav ref={navRef} aria-label="Settings sections" className="-mx-4 shrink-0 overflow-x-auto px-4 md:mx-0 md:w-52 md:px-0">
        <h1 className="mb-3 hidden text-xl font-semibold md:block">Settings</h1>
        <ul className="flex gap-1 md:flex-col">
          {sections.map((s) => (
            <li key={s.key}>
              <NavLink
                to={`/settings/${s.key}`}
                className={({ isActive }) =>
                  cn(
                    "block rounded-sm px-3 py-1.5 text-sm whitespace-nowrap transition-colors",
                    isActive ? "bg-surface-2 font-medium text-fg" : "text-muted hover:bg-surface-2 hover:text-fg",
                  )
                }
              >
                {s.label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <div className="min-w-0 flex-1">
        <h2 className="mb-4 text-lg font-semibold">{SECTIONS.find((s) => s.key === current)?.label}</h2>
        {needsPrefs && prefs.isPending ? (
          <Skeleton className="h-80" />
        ) : needsPrefs && prefs.isError ? (
          <p className="text-sm text-danger">Couldn't load your preferences.</p>
        ) : current === "preferences" ? (
          <Preferences prefs={p} />
        ) : current === "matching" ? (
          <Matching prefs={p} />
        ) : current === "notifications" ? (
          <div className="space-y-5">
            {caps.has("notifications") && <RoundUpSettings />}
            <Notifications prefs={p} />
            {caps.has("job_search") && <SavedSearches telegram={caps.has("own_telegram_bot")} />}
            {caps.has("notifications") && <DeliverySettings />}
          </div>
        ) : current === "integrations" ? (
          <div className="space-y-5">
            {caps.has("own_telegram_bot") && <TelegramPanel />}
            {caps.has("official_bot") && <OfficialTelegramPanel />}
            {caps.has("gmail_sync") && <GmailPanel />}
          </div>
        ) : current === "apply" ? (
          <ApplyAssistSettings prefs={p} />
        ) : current === "ai" ? (
          <AiSettings />
        ) : current === "appearance" ? (
          <Appearance />
        ) : current === "plan" ? (
          <PlanSettings />
        ) : (
          <AccountSettings revision={prefs.data?.revision} savedAt={prefs.data?.created_at} />
        )}
      </div>
    </div>
  );
}
