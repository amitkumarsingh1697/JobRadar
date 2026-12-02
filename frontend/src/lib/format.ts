import type { Salary } from "./types";

const DAY = 86_400_000;

export function relativeTime(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "—";
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return "—";
  const diff = now - t;
  const future = diff < 0;
  const abs = Math.abs(diff);
  const mins = Math.round(abs / 60_000);
  let text: string;
  if (mins < 1) return "just now";
  if (mins < 60) text = `${mins}m`;
  else if (mins < 60 * 24) text = `${Math.round(mins / 60)}h`;
  else if (abs < 30 * DAY) text = `${Math.round(abs / DAY)}d`;
  else if (abs < 365 * DAY) text = `${Math.round(abs / (30 * DAY))}mo`;
  else text = `${Math.round(abs / (365 * DAY))}y`;
  return future ? `in ${text}` : `${text} ago`;
}

/** Short age for dense rows: "2d", "5h". */
export function age(iso: string | null | undefined, now = Date.now()): string {
  const r = relativeTime(iso, now);
  return r.replace(" ago", "");
}

export function shortDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  const sameYear = d.getFullYear() === new Date().getFullYear();
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short", ...(sameYear ? {} : { year: "numeric" }) });
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function duration(startIso: string | null | undefined, endIso: string | null | undefined): string {
  if (!startIso || !endIso) return "—";
  const ms = new Date(endIso).getTime() - new Date(startIso).getTime();
  if (ms < 0 || Number.isNaN(ms)) return "—";
  const s = Math.round(ms / 1000);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  return m < 60 ? `${m}m ${s % 60}s` : `${Math.floor(m / 60)}h ${m % 60}m`;
}

export function experience(min: number | null | undefined, max: number | null | undefined): string | null {
  if (min == null && max == null) return null;
  if (min != null && max != null && max !== min) return `${min}–${max} yrs`;
  return `${min ?? max}+ yrs`;
}

function num(v: string | number | null | undefined): number | null {
  if (v === null || v === undefined || v === "") return null;
  const n = typeof v === "number" ? v : Number(v);
  return Number.isFinite(n) ? n : null;
}

function compact(n: number, currency: string): string {
  if (currency === "INR") {
    if (n >= 1e7) return `${+(n / 1e7).toFixed(2)}Cr`;
    if (n >= 1e5) return `${+(n / 1e5).toFixed(1)}L`;
    return n.toLocaleString("en-IN");
  }
  if (n >= 1e6) return `${+(n / 1e6).toFixed(1)}M`;
  if (n >= 1e3) return `${Math.round(n / 1e3)}k`;
  return String(n);
}

const SYMBOL: Record<string, string> = { INR: "₹", USD: "$", EUR: "€", GBP: "£" };
const PERIOD: Record<string, string> = { year: "", month: "/mo", week: "/wk", day: "/day", hour: "/hr" };

/** "₹90L–1.2Cr", "$180k–220k", or the source's own text; null when unknown. */
export function salary(s: Salary | null | undefined): string | null {
  if (!s) return null;
  const min = num(s.min);
  const max = num(s.max);
  const cur = (s.currency ?? "").toUpperCase();
  if (min === null && max === null) return s.raw ? s.raw.slice(0, 40) : null;
  const sym = SYMBOL[cur] ?? (cur ? `${cur} ` : "");
  const period = PERIOD[s.period ?? "year"] ?? "";
  if (min !== null && max !== null && max !== min) return `${sym}${compact(min, cur)}–${compact(max, cur)}${period}`;
  return `${sym}${compact((min ?? max) as number, cur)}${period}`;
}

export function pct(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : `${Math.round(value * 100)}%`;
}

export function initials(name: string): string {
  const parts = name.replace(/[^\p{L}\p{N} ]/gu, " ").trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  return parts.length === 1 ? (parts[0] as string).slice(0, 1).toUpperCase() : ((parts[0] as string)[0]! + (parts[1] as string)[0]!).toUpperCase();
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n.toLocaleString()} ${n === 1 ? one : many}`;
}
