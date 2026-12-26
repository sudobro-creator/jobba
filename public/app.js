"use strict";
const SOURCES = {
  himalayas: "Himalayas",
  jobicy: "Jobicy",
  arbeitnow: "Arbeitnow",
  jsearch: "LinkedIn, Indeed and others",
};
const PAGE_SIZE = 40;
const HOUR = 60 * 60 * 1000;

const $ = (id) => document.getElementById(id);
const form = $("form");
let jobs = [], shown = PAGE_SIZE, run = 0, timer = null, status = {}, current = new URLSearchParams();

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

/* Jobs this browser has already shown, so later searches can mark new ones */
let seen = new Set();
try { seen = new Set(JSON.parse(localStorage.getItem("jobba-seen") || "[]")); } catch { /* storage is off */ }
function saveSeen() {
  try { localStorage.setItem("jobba-seen", JSON.stringify([...seen].slice(-3000))); } catch { /* storage is off */ }
}
const idOf = (job) => job.url || `${job.title}|${job.company}`;

function readForm() {
  const data = new FormData(form), params = new URLSearchParams();
  for (const name of ["q", "location", "days"]) {
    const value = data.get(name).trim();
    if (value) params.set(name, value);
  }
  const modes = data.getAll("mode");
  if (modes.length) params.set("mode", modes.join(","));
  return params;
}

function fillForm(params) {
  for (const name of ["q", "location", "days"]) form.elements[name].value = params.get(name) || "";
  const modes = (params.get("mode") || "").split(",");
  form.querySelectorAll("[name=mode]").forEach((box) => { box.checked = modes.includes(box.value); });
}

async function search(params) {
  const id = ++run, firstVisit = seen.size === 0;
  current = params;
  jobs = [];
  shown = PAGE_SIZE;
  status = Object.fromEntries(Object.keys(SOURCES).map((s) => [s, { state: "searching" }]));
  draw();

  await Promise.all(Object.keys(SOURCES).map(async (source) => {
    let result = { state: "failed", jobs: [] };
    try {
      const query = new URLSearchParams(params);
      query.set("source", source);
      const response = await fetch(`/api/search?${query}`);
      if (response.ok) result = await response.json();
    } catch { /* shown as "couldn't reach" */ }
    if (id !== run) return;  // a newer search has started
    status[source] = { state: result.state, count: result.jobs.length };
    add(result.jobs, firstVisit);
    draw();
  }));

  if (id !== run) return;
  jobs.forEach((job) => { seen.delete(idOf(job)); seen.add(idOf(job)); });
  saveSeen();
  schedule();
}

function add(found, firstVisit) {
  const same = (j) => [j.title, j.company, j.location].join("|").toLowerCase();
  const have = new Set(jobs.map(same));
  for (const job of found) {
    if (have.has(same(job))) continue;
    have.add(same(job));
    job.isNew = !firstVisit && !seen.has(idOf(job));
    jobs.push(job);
  }
  jobs.sort((a, b) => (Date.parse(b.posted) || 0) - (Date.parse(a.posted) || 0));
}

function ago(iso) {
  const minutes = Math.max(0, Math.floor((Date.now() - Date.parse(iso)) / 60000));
  for (const [size, unit] of [[1440, "day"], [60, "hour"], [1, "minute"]]) {
    if (minutes >= size) {
      const n = Math.floor(minutes / size);
      return `${n} ${unit}${n === 1 ? "" : "s"} ago`;
    }
  }
  return "Just now";
}
const exact = (iso) => new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });

function drawSources() {
  const words = {
    searching: () => "searching",
    ok: (s) => `${s.count} found`,
    off: () => "not connected yet",
    needs_title: () => "add a job title to include these",
    busy: () => "at its limit, try later",
    failed: () => "couldn't be reached",
  };
  $("sources").replaceChildren(...Object.entries(SOURCES).map(([key, name]) => {
    const item = el("li", "", status[key].state === "searching" ? "searching" : "");
    item.append(el("b", name), " " + (words[status[key].state] || words.failed)(status[key]));
    return item;
  }));
}

function drawJob(job) {
  const row = el("li"), main = el("div"), title = el("h3");
  if (/^https?:\/\//.test(job.url)) {
    const link = el("a", job.title);
    link.href = job.url;
    link.target = "_blank";
    link.rel = "noopener";
    title.append(link);
  } else {
    title.textContent = job.title;
  }
  if (job.isNew) title.append(el("span", "New", "new"));
  main.append(title, el("small", `${job.company || "Company not stated"}, via ${job.source}`));

  const mode = el("div", job.remote ? "Remote" : "Not remote");
  mode.append(el("small", job.types.join(", ") || "Hours not stated"));
  const posted = el("div", job.posted ? ago(job.posted) : "Date not stated");
  if (job.posted) posted.append(el("small", exact(job.posted)));
  row.append(main, el("div", job.location || "Location not stated"), mode, posted);
  return row;
}

function draw() {
  drawSources();
  const states = Object.values(status).map((s) => s.state);
  const searching = states.includes("searching");
  const fresh = jobs.filter((job) => job.isNew).length;
  $("count").textContent = !jobs.length ? (searching ? "Searching" : "No jobs found")
    : `${jobs.length} job${jobs.length === 1 ? "" : "s"}${fresh && fresh < jobs.length ? `, ${fresh} new` : ""}`;
  $("jobs").replaceChildren(...jobs.slice(0, shown).map(drawJob));
  $("more").hidden = jobs.length <= shown;
  $("download").hidden = !jobs.length;
  const empty = !jobs.length && !searching;
  $("empty").hidden = !empty;
  if (empty) {
    $("empty").textContent = !states.some((s) => s === "ok")
      ? "None of the job sites answered. Wait a minute, then search again."
      : "Try a shorter job title, a wider location such as a country, or fewer work modes.";
  }
}

function schedule() {
  clearTimeout(timer);
  // a little over an hour, so the saved results on the server have expired
  if ($("watch").checked) timer = setTimeout(() => search(current), HOUR + 60000);
}

function download() {
  const cell = (value) => {
    let text = String(value || "");
    if (/^[=+\-@]/.test(text)) text = "'" + text;  // stops Excel running it as a formula
    return `"${text.replaceAll('"', '""')}"`;
  };
  const rows = [["Job title", "Company", "Location", "Work mode", "Job type", "Posted", "Source", "Link"]];
  for (const j of jobs) {
    rows.push([j.title, j.company, j.location, j.remote ? "Remote" : "Not remote", j.types.join(", "),
      j.posted ? exact(j.posted) : "", j.source, j.url]);
  }
  const link = el("a");
  link.href = URL.createObjectURL(new Blob(["\ufeff" + rows.map((r) => r.map(cell).join(",")).join("\r\n")], { type: "text/csv" }));
  link.download = "jobba-jobs.csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const params = readForm();
  history.pushState(null, "", params.size ? `/?${params}` : "/");  // so a search can be bookmarked or shared
  search(params);
});
addEventListener("popstate", () => { const p = new URLSearchParams(location.search); fillForm(p); search(readForm()); });
$("more").addEventListener("click", () => { shown += PAGE_SIZE; draw(); });
$("download").addEventListener("click", download);
$("watch").addEventListener("change", schedule);

fillForm(new URLSearchParams(location.search));
search(readForm());
