// JobRadar owner page. Plain DOM APIs only: every value from the server is set with
// textContent (never innerHTML), so job text can never run as code.
"use strict";

const API = "/api/v1";
const STATUSES = ["shortlisted", "applied", "assessment", "interview", "offer", "rejected", "skipped", "withdrawn"];
const $ = (id) => document.getElementById(id);

function csrf() {
  const m = document.cookie.match(/(?:^|;\s*)jr_csrf=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

async function call(method, path, body) {
  const opts = { method, headers: { Accept: "application/json" }, credentials: "same-origin" };
  if (method !== "GET") {
    opts.headers["Content-Type"] = "application/json";
    opts.headers["X-CSRF-Token"] = csrf();
    opts.body = body === undefined ? undefined : JSON.stringify(body);
  }
  const res = await fetch(API + path, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error((data.error && data.error.message) || "Request failed.");
    err.status = res.status;
    throw err;
  }
  return data;
}

function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v);
  }
  for (const c of children) {
    if (c === null || c === undefined) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

function safeUrl(url) {
  try {
    const u = new URL(url);
    return u.protocol === "https:" || u.protocol === "http:" ? u.href : null;
  } catch { return null; }
}

const fmtDate = (s) => (s ? new Date(s).toLocaleString() : "—");
const pill = (text) => el("span", { class: "pill " + text }, text);

// ------------------------------------------------------------------ sign-in

async function boot() {
  const info = await call("GET", "/auth/csrf");
  try {
    await call("GET", "/auth/me");
    showDash();
  } catch {
    showLogin(info.owner_configured);
  }
}

function showLogin(configured) {
  $("dash").hidden = true;
  $("nav").hidden = true;
  $("login").hidden = false;
  if (!configured) {
    $("login-hint").textContent = "No password yet. On this Mac run: uv run jobradar auth set-password";
  }
}

$("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  $("login-error").textContent = "";
  try {
    await call("POST", "/auth/session", { username: f.get("username"), password: f.get("password") });
    e.target.reset();
    showDash();
  } catch (err) {
    $("login-error").textContent = err.message;
  }
});

$("signout").addEventListener("click", async () => {
  await call("DELETE", "/auth/session").catch(() => {});
  location.reload();
});

// ---------------------------------------------------------------- dashboard

async function showDash() {
  $("login").hidden = true;
  $("dash").hidden = false;
  $("nav").hidden = false;
  const s = await call("GET", "/dashboard/summary");
  const apps = s.applications_by_status || {};
  const active = ["applied", "assessment", "interview", "follow_up_due"].reduce((n, k) => n + (apps[k] || 0), 0);
  const stats = [
    ["Best priority", (s.top_jobs || []).length ? Math.round(s.top_jobs[0].priority) : "—"],
    ["Shortlisted", apps.shortlisted || 0],
    ["Active applications", active],
    ["Approved companies", (s.companies_by_status || {}).approved || 0],
    ["Last run", s.last_run ? fmtDate(s.last_run.finished_at || s.last_run.created_at) : "never"],
  ];
  $("stats").replaceChildren(...stats.map(([k, v]) => el("div", { class: "stat" }, el("b", {}, v), el("span", {}, k))));
  loadJobs();
}

let jobsTimer = null;
async function loadJobs() {
  const elig = $("elig").value.split(",");
  const params = new URLSearchParams({ sort: $("sort").value, limit: "100" });
  elig.forEach((e) => params.append("eligibility", e));
  const q = $("q").value.trim();
  if (q) params.set("q", q);
  const data = await call("GET", "/jobs?" + params);
  $("jobs-body").replaceChildren(
    ...data.items.map((j) =>
      el("tr", { onclick: () => openJob(j.id), tabindex: "0", onkeydown: (e) => e.key === "Enter" && openJob(j.id) },
        el("td", { class: "score" }, j.priority === null ? "—" : Math.round(j.priority)),
        el("td", {}, j.title, j.is_fixture ? " (fixture)" : "",
          (j.similar_ids || []).length ? ` (+${j.similar_ids.length} similar)` : ""),
        el("td", {}, j.company),
        el("td", {}, pill(j.india_eligibility)),
        el("td", {}, j.location_tier ?? "—"))));
}
$("q").addEventListener("input", () => { clearTimeout(jobsTimer); jobsTimer = setTimeout(loadJobs, 250); });
$("elig").addEventListener("change", loadJobs);
$("sort").addEventListener("change", loadJobs);

async function loadApps() {
  const data = await call("GET", "/applications");
  $("apps-body").replaceChildren(...data.items.map((a) =>
    el("tr", { onclick: () => openJob(a.job_id) },
      el("td", {}, pill(a.status)), el("td", {}, a.title), el("td", {}, a.company), el("td", {}, fmtDate(a.status_changed_at)))));
}

async function loadRuns() {
  const data = await call("GET", "/runs");
  $("runs-body").replaceChildren(...data.items.map((r) =>
    el("tr", {},
      el("td", {}, fmtDate(r.started_at || r.created_at)), el("td", {}, pill(r.status)),
      el("td", {}, r.trigger + (r.is_fixture ? " (fixture)" : "")), el("td", {}, (r.totals || {}).retained ?? "—"))));
}

document.querySelectorAll("nav [data-view]").forEach((b) =>
  b.addEventListener("click", () => {
    document.querySelectorAll("nav [data-view]").forEach((x) => x.removeAttribute("aria-current"));
    b.setAttribute("aria-current", "page");
    for (const v of ["jobs", "applications", "runs"]) $("view-" + v).hidden = v !== b.dataset.view;
    if (b.dataset.view === "applications") loadApps();
    if (b.dataset.view === "runs") loadRuns();
    if (b.dataset.view === "jobs") loadJobs();
  }));

// ------------------------------------------------------------------- detail

async function openJob(id) {
  const d = await call("GET", "/jobs/" + encodeURIComponent(id));
  const j = d.job, x = d.explanation, a = d.application;
  const link = safeUrl(j.apply_url || j.url);
  const current = a ? a.status : "new";
  const list = (items) => (items.length ? el("ul", {}, ...items.map((t) => el("li", {}, t))) : el("p", { class: "muted" }, "None."));

  const actions = el("div", { class: "actions" }, ...STATUSES.map((s) =>
    el("button", { class: s === current ? "on" : "", onclick: () => setStatus(id, s) }, s)));

  const mats = (d.materials || []).map((m) =>
    el("li", {}, el("a", { href: API + "/materials/" + encodeURIComponent(m.id) + "/download" }, m.kind.replace("_", " ")),
      " · ", m.status, " · ", fmtDate(m.created_at)));

  const parts = [
    el("h2", {}, j.title),
    el("p", { class: "muted" }, j.company, " · ", (j.locations || []).join(", ") || j.remote_type),
    el("p", {}, pill(x.eligibility), " ", pill(x.india_eligibility), " Priority ",
      el("span", { class: "score" }, Math.round(x.priority)), " · Fitness ", x.fitness === null ? "unknown" : Math.round(x.fitness)),
    link ? el("p", {}, el("a", { href: link, target: "_blank", rel: "noopener noreferrer" }, "Open the posting ↗")) : null,
    el("h3", {}, "Your status: " + current), actions,
    el("h3", {}, "Why"), list([...x.reasons.map((r) => "Rejected: " + r), ...x.uncertainties.map((u) => "Uncertain: " + u), ...x.flags]),
    el("h3", {}, "India evidence"), list(x.india_evidence.map((e) => `${e.source}: “${e.quote}”`)),
    el("h3", {}, "Gaps"), list(x.gaps.slice(0, 8)),
    el("h3", {}, "Resumes and cover letters"),
    mats.length ? el("ul", {}, ...mats) : el("p", { class: "muted" }, "None yet. On the Mac: uv run jobradar materials generate " + id),
  ];
  $("detail-body").replaceChildren(...parts.filter(Boolean));
  $("detail").hidden = false;
}

async function setStatus(id, status) {
  try {
    await call("POST", "/jobs/" + encodeURIComponent(id) + "/status", { status });
    openJob(id);
  } catch (err) {
    $("detail-body").prepend(el("p", { class: "error", role: "alert" }, err.message));
  }
}

$("detail-close").addEventListener("click", () => { $("detail").hidden = true; });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") $("detail").hidden = true; });

boot().catch((err) => { document.body.append(el("p", { class: "error" }, err.message)); });
