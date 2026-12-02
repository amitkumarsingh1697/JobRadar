// Per-browser conveniences only (theme, sidebar, last visit). Never business data.

export function readLocal(key: string): string | null {
  try {
    return window.localStorage.getItem(`jr.${key}`);
  } catch {
    return null;
  }
}

export function writeLocal(key: string, value: string | null): void {
  try {
    if (value === null) window.localStorage.removeItem(`jr.${key}`);
    else window.localStorage.setItem(`jr.${key}`, value);
  } catch {
    /* storage blocked: fine, the default applies */
  }
}

export type ThemeChoice = "dark" | "light" | "system";

export function themeChoice(): ThemeChoice {
  const v = readLocal("theme");
  return v === "light" || v === "system" ? v : "dark";
}

export function applyTheme(choice: ThemeChoice = themeChoice()): void {
  const dark = choice === "dark" || (choice === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.classList.toggle("dark", dark);
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", dark ? "#0d0f14" : "#f6f7f9");
}

const FALLBACK_NEW_HOURS = 48;
const SESSION_GAP_MS = 30 * 60_000;

/**
 * When "New" starts: the previous visit to Discover. Visits less than 30 minutes apart
 * count as one, so reloading the page doesn't empty the New view.
 */
export function discoverSince(): string {
  const now = Date.now();
  const at = Date.parse(readLocal("discover.at") ?? "");
  const since = readLocal("discover.since");
  let result: string;
  if (!Number.isNaN(at) && now - at < SESSION_GAP_MS && since && !Number.isNaN(Date.parse(since))) result = since;
  else if (!Number.isNaN(at)) result = new Date(at).toISOString();
  else result = new Date(now - FALLBACK_NEW_HOURS * 3600_000).toISOString();
  writeLocal("discover.since", result);
  writeLocal("discover.at", new Date(now).toISOString());
  return result;
}

/** For the sidebar badge: jobs first seen after the last time Discover was open. */
export function lastDiscoverVisit(): string {
  const at = readLocal("discover.at");
  if (at && !Number.isNaN(Date.parse(at))) return at;
  return new Date(Date.now() - FALLBACK_NEW_HOURS * 3600_000).toISOString();
}
