// The board page: lanes and cards, the side panel, forms, drag and drop, and the sync with the server.
// Lanes, drag rules and which buttons a card shows come from the server (jobboard/model.py, jobboard/skills.py).
// The model comes from the server with the board (jobboard/model.py, jobboard/skills.py): lanes in order (closed
// lanes marked), drag rules, statuses, and the skills' names. Nothing here repeats it.
let LANES = [], MOVES = [], CLOSED_ORDER = [], PRE_APPLY = [], APP_STATUSES = [], STALE_STATUSES = [], SKILLS = {};
const LABEL = s => (LANES.find(l => l.key === s)?.label) || s.replace("_", " ");
const isClosed = status => CLOSED_ORDER.includes(status);
const API = { headers: Board.HEADERS };

let state = { version: null, apps: [], shortlist: [], eventTypes: [], running: {}, runningAsks: {}, terms: [] };
let openKey = null;   // "a66" or "s375"
let drag = null;      // { kind, id }
const onTouch = matchMedia("(pointer: coarse)").matches;  // cards don't drag there: the panel moves them
const onPhone = !["127.0.0.1", "localhost"].includes(location.hostname);  // reached over Tailscale
let phoneLink = null;  // { key, url }: the practice page last opened for the phone
let busy = false;

const { $, esc } = Board;
const todayStr = () => new Date().toLocaleDateString("en-CA");
const daysBetween = (a, b) => Math.round((new Date(b) - new Date(a)) / 86400000);

function toast(msg, err = false) {
  const t = $("toast");
  t.textContent = msg; t.className = "show" + (err ? " err" : "");
  clearTimeout(toast.h); toast.h = setTimeout(() => t.className = "", err ? 5000 : 2600);
}

$("theme").value = document.documentElement.dataset.theme || "";
$("theme").onchange = e => {
  Board.store.set("theme", e.target.value);
  // Applied from the choice itself, so it still works for this visit if storage is blocked.
  if (e.target.value) document.documentElement.dataset.theme = e.target.value;
  else delete document.documentElement.dataset.theme;
};
addEventListener("storage", () => $("theme").value = document.documentElement.dataset.theme || "");
Finder.onChange(() => render());
// The side panel starts under the header, whose buttons open sessions.
const headRo = new ResizeObserver(() => document.documentElement.style.setProperty("--head-h", document.querySelector("header").offsetHeight + "px"));
headRo.observe(document.querySelector("header"));

// Workspace switcher: shown only when workspaces exist. The server restarts to switch, so wait for it to answer again.
async function initWorkspaces() {
  const { active, all } = await (await fetch("/api/workspaces", { cache: "no-store" })).json();
  const sel = $("workspaceSel");
  if (!all.length) return;
  sel.innerHTML = (active ? "" : '<option value="" selected>Default</option>') +
    all.map(n => `<option value="${n}"${n === active ? " selected" : ""}>${n}</option>`).join("");
  sel.hidden = false;
  sel.onchange = async () => {
    const res = await fetch("/api/workspace", { method: "POST", headers: Board.HEADERS, body: JSON.stringify({ name: sel.value }) });
    if (!res.ok) { alert((await res.json()).error); location.reload(); return; }
    const wait = async () => { try { await fetch("/api/workspaces", { cache: "no-store" }); location.reload(); } catch { setTimeout(wait, 500); } };
    setTimeout(wait, 1500);
  };
}
initWorkspaces();

async function load(flashChanged = false) {
  const res = await fetch("/api/board", { cache: "no-store" });
  const data = await res.json();
  const snap = st => new Map([...st.apps.map(a => ["a" + a.id, JSON.stringify(a)]), ...st.shortlist.map(s => ["s" + s.id, JSON.stringify(s)])]);
  const before = snap(state);
  ({ lanes: LANES, moves: MOVES, closed: CLOSED_ORDER, pre_apply: PRE_APPLY, app_statuses: APP_STATUSES, stale_statuses: STALE_STATUSES, skills: SKILLS } = data);
  state = { version: data.version, apps: data.apps, shortlist: data.shortlist, eventTypes: data.event_types, running: data.running || {}, runningAsks: data.running_asks || {}, terms: data.terms || [], dictation: data.dictation ?? null };
  Sessions.sync(state.terms, data.terminal);
  const after = snap(state);
  const changed = flashChanged ? [...after].filter(([k, v]) => before.get(k) !== v).map(([k]) => k) : [];
  render(changed);
  paintPanel();
  if (openKey && flashChanged) openDetail(openKey, true);
}

// "Acme (AU client) (remote)" -> ["Acme", "AU client · remote"], so cards lead with the name.
function splitName(text) {
  let main = String(text ?? "").trim();
  const extra = [];
  for (let m; (m = /^(.*\S)\s*\(((?:[^()]|\([^()]*\))*)\)$/.exec(main)); ) { main = m[1]; extra.unshift(m[2]); }
  return [main, extra.join(" · ")];
}
// Small line icons so a badge says it in a shape and a word, never in colour alone.
const ICONS = { flag: "M3.5 14V2.5h8l-1.6 3 1.6 3h-8", clock: "M8 2a6 6 0 1 0 0 12A6 6 0 0 0 8 2zM8 4.5V8l2.2 1.5", check: "m3.5 8.5 3 3 6-7", alert: "M8 2 14.5 13h-13zM8 6.5v3M8 11.3v.2" };
const icon = n => `<svg class="i" viewBox="0 0 16 16" aria-hidden="true"><path d="${ICONS[n]}"/></svg>`;
const shortDate = d => new Date(d + "T00:00").toLocaleDateString("en-US", { month: "short", day: "numeric" });
// How urgent a due date is, with the words to show.
function dueInfo(date) {
  if (!date) return null;
  const d = daysBetween(todayStr(), date);
  if (d < 0) return { cls: "over", card: "over-due", text: `${-d}d overdue` };
  const text = d === 0 ? "Due today" : d === 1 ? "Due tomorrow" : d <= 14 ? `Due ${shortDate(date)} · ${d}d` : `Due ${shortDate(date)}`;
  return { cls: d <= 2 ? "soon" : "", card: d <= 2 ? "due-soon" : "", text };
}
const dueBadge = date => { const d = dueInfo(date); return d ? `<span class="chip due ${d.cls}" title="${esc(date)}">${d.cls ? icon(d.cls === "over" ? "flag" : "clock") : ""}${esc(d.text)}</span>` : ""; };

// The country stays visible when a long location is cut short with an ellipsis.
function locChip(x) {
  if (!x.location) return "";
  const full = x.country ? `${x.location} · ${x.country}` : x.location;
  return `<span class="chip loc" title="${esc(full)}"><span class="place">${esc(x.location)}</span>${x.country ? `<span class="ctry"> · ${esc(x.country)}</span>` : ""}</span>`;
}
function fitChip(x) {
  if (x.fit_score == null) return "";
  const cls = x.fit_score >= 9 ? "fit-hi" : x.fit_score >= 7 ? "fit-mid" : "";
  return `<span class="chip ${cls}" title="Fit score">${cls === "fit-hi" ? icon("check") : ""}Fit ${x.fit_score}/12</span>`;
}
// Where the posting is, as plain text for the card's foot line.
function locText(x) {
  if (!x.location) return "";
  const full = x.country ? `${x.location} · ${x.country}` : x.location;
  return `<span class="where" title="${esc(full)}">${esc(full)}</span>`;
}
function ageChip(date, prefix = "") {
  if (!date) return "";
  const d = daysBetween(date, todayStr());
  return `<span class="age" title="${esc(prefix || "Last touch")} ${esc(date)}">${prefix ? prefix + " " : ""}${d <= 0 ? "today" : d + "d ago"}</span>`;
}

// In-flight cards quiet for longer than model.STALE allows: amber when stale, red once likely ghosted.
function staleBadge(a) {
  if (!a.stale) return "";
  const ghost = a.stale.level === "ghost";
  return `<span class="chip stale-${a.stale.level}" title="No update in ${a.stale.days} days${ghost ? ": likely ghosted. Open the card to mark it" : ""}">${icon("alert")}${ghost ? "Ghosted?" : "Stale"} · ${a.stale.days}d</span>`;
}

function appCard(a, flash) {
  const key = "a" + a.id, [co] = splitName(a.company), [role] = splitName(a.role);
  const next = a.next_action ? `<div class="next clamp2" title="${esc(a.next_action)}">${esc(a.next_action)}</div>` : "";
  return `<article role="button" class="card ${dueInfo(a.next_due)?.card || ""} ${openKey === key ? "selected" : ""} ${flash.includes(key) ? "flash" : ""}" draggable="${!onTouch}" tabindex="0" data-key="${key}">
    <div class="top"><span class="co clamp2" title="${esc(a.company)}">${esc(co)}</span><span class="id">#${a.id}</span></div>
    <div class="role clamp2" title="${esc(a.role)}">${esc(role)}</div>
    <div class="signals">${dueBadge(a.next_due)}${fitChip(a)}${runChip(key)}${staleBadge(a)}${asksChip(a, !isClosed(a.status))}${practiceChip(a)}</div>
    ${next}
    <div class="foot">${locText(a)}${ageChip(a.last_touch)}</div>
  </article>`;
}
// Required posting asks still unanswered on a card in play: "asks 3/5". Gone once all are answered.
function asksChip(x, open) {
  if (!open || !x.asks_needed || x.asks_done >= x.asks_needed) return "";
  return `<span class="chip asks" title="Required posting asks answered: open the card to finish them">Asks ${x.asks_done}/${x.asks_needed}</span>`;
}
function practiceChip(a) {
  if (!a.practice) return "";
  const s = a.practice.score, cls = s >= 4 ? "fit-hi" : s >= 3 ? "fit-mid" : "over";
  return `<span class="chip ${cls}" title="Latest practice score, ${esc(a.practice.date)}">Practice ${esc(s)}/5</span>`;
}
function runChip(key) {
  const run = state.running[key];
  // The card's session inside the board, preferring one that waits for an answer.
  const mine = (state.terms || []).filter(t => t.key === key && t.alive);
  const term = mine.find(t => t.state === "waiting") || mine.at(-1);
  if (!run && term?.state !== "waiting") return "";
  const text = term?.state === "waiting" ? "Claude needs you" : term?.state === "idle" ? "Claude: your turn" : `Claude: ${SKILLS[run]?.name || run}`;
  return `<span class="chip running ${term?.state === "waiting" ? "waiting" : ""}" ${term ? `data-term="${term.id}" title="Show this session"` : `title="A Claude window is open for this card"`}>${esc(text)}</span>`;
}
// A session chip anywhere opens its terminal, without also opening the card under it.
document.addEventListener("click", e => {
  const chip = e.target.closest("[data-term]");
  if (chip) { e.stopPropagation(); openSession(chip.dataset.term); }
}, true);
function skillBtn(key, skill, label, title, style = "") {
  if (state.running[key]) return runChip(key);
  return `<button type="button" class="run ${style}" data-run="${skill}" data-key="${key}" title="${esc(title || `Open Claude Code on ${SKILLS[skill]?.name || skill} for this posting`)}">▶ ${label}</button>`;
}
function slCard(s, flash) {
  const key = "s" + s.id, [co] = splitName(s.company), [role] = splitName(s.role);
  const note = (s.note || "").replace(/^\s*(APPLY WITH CAVEATS|APPLY|SKIP)\s*\d*(?:[–-]\d+)?\/12\s*(\([^)]*\))?[.:]?\s*/i, "");
  return `<article role="button" class="card sl ${openKey === key ? "selected" : ""} ${flash.includes(key) ? "flash" : ""}" draggable="${!onTouch}" tabindex="0" data-key="${key}">
    <div class="top"><span class="co clamp2" title="${esc(s.company)}">${esc(co)}</span><span class="id">S${s.id}</span></div>
    <div class="role clamp2" title="${esc(s.role)}">${esc(role)}</div>
    <div class="signals">${s.verdict ? `<span class="chip verdict">${esc(s.verdict.toLowerCase())}</span>` : ""}${fitChip(s)}${runChip(key)}${asksChip(s, s.lane !== "skipped")}</div>
    ${note ? `<div class="next clamp2" title="${esc(note)}">${esc(note)}</div>` : ""}
    <div class="foot">${locText(s)}${ageChip(s.sweep_date, "listed")}</div>
  </article>`;
}

// Each lane's sort, picked with the button in its header and kept in this browser: "" is the lane's own
// order (applications by next due date, shortlist by sweep), "new"/"old" is by last update. An application's
// last update is its last touch; a shortlist card has no update stamp, so its sweep date stands in.
const SORTS = {
  "": { icon: "⇅", title: "Default order", next: "new" },
  new: { icon: "↓", title: "Last update, newest first", next: "old" },
  old: { icon: "↑", title: "Last update, oldest first", next: "" },
};
const laneSort = Board.store.json("laneSort") || {};
const laneFold = Board.store.json("laneFold") || {};  // lanes folded to a rail, kept in this browser
const updatedOn = x => ("lane" in x ? x.sweep_date : x.last_touch) || "";
function byUpdate(order, x, y) {
  if (!order) return 0;
  const a = updatedOn(x), b = updatedOn(y);
  if (!a !== !b) return a ? -1 : 1;  // undated cards go last either way
  return order === "new" ? b.localeCompare(a) : a.localeCompare(b);
}

function render(flash = []) {
  const q = Finder.text();
  const showClosed = Finder.showClosed();
  const lanes = LANES.filter(l => showClosed || !l.closed);
  const hit = vals => !q || vals.some(v => (v || "").toLowerCase().includes(q));
  // Counts in the filter list cover the rows on the board (closed apps only when shown).
  const visibleApps = state.apps.filter(a => showClosed || !isClosed(a.status));
  const apps = visibleApps.filter(a => Finder.pass(a) && hit([a.company, a.role, a.next_action, a.status_detail, a.comp, a.source, a.location, a.country, "#" + a.id]));
  const sls = state.shortlist.filter(s => Finder.pass(s) && hit([s.company, s.role, s.note, s.location, s.country, s.comp, s.sweep, "S" + s.id]));
  const boardEl = $("board");
  const scroll = boardEl.scrollLeft;
  boardEl.innerHTML = lanes.map(l => {
    let cards;
    const order = laneSort[l.key];
    if (l.kind === "s") {
      cards = sls.filter(s => s.lane === l.key)
        .sort((x, y) => byUpdate(order, x, y) || (y.sweep_date || "").localeCompare(x.sweep_date || "") || (y.fit_score ?? -1) - (x.fit_score ?? -1) || y.id - x.id)
        .map(s => slCard(s, flash));
    } else {
      cards = apps.filter(a => a.status === l.key).sort((x, y) => {
        if (order) return byUpdate(order, x, y) || y.id - x.id;
        const a1 = x.next_due || "9999", b1 = y.next_due || "9999";
        return a1 < b1 ? -1 : a1 > b1 ? 1 : (y.last_touch || "").localeCompare(x.last_touch || "");
      }).map(a => appCard(a, flash));
    }
    const sort = SORTS[order || ""];
    const late = l.kind === "a" ? apps.filter(a => a.status === l.key && dueInfo(a.next_due)?.cls === "over").length : 0;
    const folded = !!laneFold[l.key];
    return `<section class="lane ${l.kind === "s" ? "pre-lane" : ""} ${folded ? "collapsed" : ""}" data-lane="${l.key}" data-kind="${l.kind}" aria-label="${esc(l.label)}">
      <button type="button" class="rail" data-fold="${l.key}" aria-label="Expand ${esc(l.label)} (${cards.length})"><span aria-hidden="true">›</span><span>${esc(l.label)}</span><span class="chip">${cards.length}</span></button>
      <div class="lane-head"><div class="titles"><h2>${esc(l.label)}</h2>${l.hint ? `<span class="hint">${esc(l.hint)}</span>` : ""}</div>${late ? `<span class="chip over" title="${late} overdue">${icon("flag")}${late}</span>` : ""}<span class="n">${cards.length}</span><span class="lane-tools"><button type="button" class="lane-btn ${order ? "on" : ""}" data-sort="${l.key}" title="${esc(sort.title)} (click to change)" aria-label="Sort ${esc(l.label)}: ${esc(sort.title)}">${sort.icon}</button><button type="button" class="lane-btn" data-fold="${l.key}" title="Fold this lane" aria-label="Fold ${esc(l.label)}">‹</button></span></div>
      <div class="cards">${cards.join("") || `<div class="empty">Nothing here</div>`}</div>
    </section>`;
  }).join("");
  boardEl.scrollLeft = scroll;
  renderAlerts();
  if (flash.length) setTimeout(() => document.querySelectorAll(".card.flash").forEach(c => c.classList.remove("flash")), 1800);
  Finder.update([...visibleApps, ...state.shortlist], apps.length + sls.length);
  renderSessionButtons();
  const open = state.apps.filter(a => a.is_open).length;
  const pre = state.shortlist.filter(s => s.lane !== "skipped").length;
  $("stats").textContent = `${pre} pre-application · ${open} open applications`;
}

// ---- header: the job search button and the list of sessions ----
// Rewrites an element only when it changes, so focus and hover survive the board's refreshes.
function setHtml(el, html) { if (el.dataset.html !== html) { el.innerHTML = html; el.dataset.html = html; } }
const stateTag = t => `<span class="t-state ${t.state}">${esc(Sessions.LABEL[t.state] || t.state)}</span>`;
const sessionsFor = key => state.terms.filter(t => key[0] === "l" ? t.key[0] === "l" : t.key === key);
// The Library's sessions ("l1", "l2"...) all show on it, whichever pack they belong to.
// A card's session to show first: one waiting for an answer, else the newest running one, else the newest.
const mainSession = list => list.find(t => t.state === "waiting") || list.filter(t => t.alive).at(-1) || list.at(-1);
// The bell: open cards overdue or due within two days. Click a row to open the card.
function renderAlerts() {
  const rows = state.apps.filter(a => !isClosed(a.status) && a.next_due)
    .map(a => ({ a, d: dueInfo(a.next_due) })).filter(r => r.d.cls)
    .sort((x, y) => x.a.next_due.localeCompare(y.a.next_due) || x.a.id - y.a.id);
  const late = rows.filter(r => r.d.cls === "over").length;
  $("alerts").classList.toggle("has-over", late > 0);
  $("alertPip").textContent = rows.length || "";
  $("alerts").querySelector("summary").setAttribute("aria-label", rows.length ? `${rows.length} need attention${late ? `, ${late} overdue` : ""}` : "Nothing needs attention");
  setHtml($("alertList"), `<div class="alert-head">Needs attention</div>` + (rows.map(({ a, d }) =>
    `<button type="button" class="alert-item" data-open="a${a.id}"><span class="ico ${d.cls}">${icon(d.cls === "over" ? "flag" : "clock")}</span><span class="main"><b>${esc(splitName(a.company)[0])}</b><small>${esc(a.next_action || "No action set")}</small></span>${dueBadge(a.next_due)}</button>`).join("")
    || `<div class="alert-none">Nothing is overdue or due in the next two days.</div>`));
}
$("alertList").onclick = e => { const b = e.target.closest("[data-open]"); if (b) { closeMenus(); openCard(b.dataset.open); } };
$("toolsMenu").onclick = e => { if (e.target.closest("button")) closeMenus(); };
function renderSessionButtons() {
  const search = mainSession(sessionsFor("g0").filter(t => t.alive));
  setHtml($("searchBtn"), search
    ? `<button type="button" class="run ${search.state}" data-term="${esc(search.id)}" title="Show the job search session">Job search: ${esc(Sessions.LABEL[search.state] || search.state)}</button>`
    : skillBtn("g0", "job-search", "Job search", "Open Claude Code on /job-search: refresh the links, triage the feed, and add a shortlist to To vet"));
  const btn = $("searchBtn").querySelector("button[data-run]");
  if (btn) btn.onclick = () => runSkill("job-search", "g0", btn);
  const waiting = state.terms.filter(t => t.state === "waiting").length;
  $("sessions").hidden = !state.terms.length;
  if (!state.terms.length) $("sessions").open = false;
  const summary = $("sessions").querySelector("summary");
  summary.className = waiting ? "waiting" : "";
  summary.textContent = `Sessions (${state.terms.length})${waiting ? ` · ${waiting} need${waiting === 1 ? "s" : ""} you` : ""} ▾`;
  setHtml($("sessionList"), state.terms.map(t => `<button type="button" data-term="${esc(t.id)}"><span>${esc(t.title)}</span>${stateTag(t)}</button>`).join(""));
}
const closeMenus = except => document.querySelectorAll("details.drop[open]").forEach(d => { if (d !== except) d.open = false; });
document.addEventListener("pointerdown", e => closeMenus(e.target.closest("details.drop")));
document.addEventListener("keydown", e => {
  const menu = document.querySelector("details.drop[open]");
  if (e.key !== "Escape" || !menu || $("reader").open) return;
  e.preventDefault(); closeMenus(); menu.querySelector("summary").focus();
}, true);

// ---- drag and drop ----
const boardEl = $("board");
const parseKey = k => ({ kind: k[0], id: +k.slice(1) });
boardEl.addEventListener("dragstart", e => {
  const c = e.target.closest(".card"); if (!c) return;
  drag = parseKey(c.dataset.key); c.classList.add("dragging");
  e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", c.dataset.key);
});
boardEl.addEventListener("dragend", e => { drag = null; e.target.closest(".card")?.classList.remove("dragging"); clearOver(); });

// Dragging near the board's left or right edge scrolls it, since the mouse wheel does nothing during a drag.
const EDGE = 120, FASTEST = 22;  // px: width of each scrolling zone, and the most scrolled per frame
let panBy = 0, panSeen = 0, panning = false;
function pan() {
  // dragover repeats while a drag is over the board, so silence means it left or was cancelled
  if (!drag || !panBy || performance.now() - panSeen > 400) { panning = false; return; }
  boardEl.scrollLeft += panBy;
  requestAnimationFrame(pan);
}
boardEl.addEventListener("dragover", e => {
  if (!drag) return;
  const box = boardEl.getBoundingClientRect();
  const left = (box.left + EDGE - e.clientX) / EDGE, right = (e.clientX - box.right + EDGE) / EDGE;
  const depth = Math.min(1, Math.max(left, right, 0));  // 0 outside the zones, 1 at the very edge
  panBy = Math.ceil(depth * FASTEST) * (left > right ? -1 : 1);
  panSeen = performance.now();
  if (panBy && !panning) { panning = true; requestAnimationFrame(pan); }
});
boardEl.addEventListener("dragleave", e => { if (!e.relatedTarget || !boardEl.contains(e.relatedTarget)) panBy = 0; });
boardEl.addEventListener("drop", () => { panBy = 0; });
boardEl.addEventListener("dragover", e => {
  const lane = e.target.closest(".lane"); if (!lane || !drag) return;
  e.preventDefault(); clearOver(); lane.classList.add("over");
});
boardEl.addEventListener("dragleave", e => { if (!e.relatedTarget || !boardEl.contains(e.relatedTarget)) clearOver(); });
boardEl.addEventListener("drop", e => {
  const lane = e.target.closest(".lane"); clearOver(); if (!lane || !drag) return;
  e.preventDefault();
  const d = drag; drag = null;
  const to = LANES.find(l => l.key === lane.dataset.lane); if (!to) return;
  const card = d.kind === "s" ? state.shortlist.find(x => x.id === d.id) : state.apps.find(x => x.id === d.id);
  if (!card) return;
  const from = d.kind === "s" ? card.lane : card.status;
  const rule = MOVES.find(r => r.kind === d.kind && r.unless_from !== from && fromMatches(r.from, from) && laneMatches(r.to, to));
  if (!rule) return;
  const [what, arg] = rule.do.split(":");
  if (what === "skill") return runSkill(arg, d.kind + d.id);
  if (what === "form") return DROP_FORMS[arg](d.id, to.key);
  if (what === "refuse") return toast(rule.say.replace("{id}", d.id).replace("{company}", card.company), true);
  if (to.key === from) return;
  if (d.kind === "s") moveShortlist(card, to.key === "to_vet" ? "to vet" : to.key);
  else moveCard(card, to.key);
});
// MOVES patterns: "from" is a lane key, "*", "pre_apply" or "open" (not closed); "to" is a lane key, "*", or
// "a:*" / "s:*" / "closed:*" (any application, shortlist or closed lane).
function fromMatches(pattern, from) {
  return pattern === "*" || pattern === from || (pattern === "pre_apply" && PRE_APPLY.includes(from)) || (pattern === "open" && !isClosed(from));
}
function laneMatches(pattern, lane) {
  if (pattern === "*" || pattern === lane.key) return true;
  const [group, key] = pattern.split(":");
  const inGroup = group === "a" ? lane.kind === "a" : group === "s" ? lane.kind === "s" : group === "closed" ? !!lane.closed : false;
  return inGroup && (key === "*" || key === lane.key);
}
const DROP_FORMS = { slApply: id => openSlApplyForm(id), skip: id => openSkipForm(id), apply: id => openApplyForm(id),
  close: (id, status) => openCloseForm(id, status) };
function clearOver() { document.querySelectorAll(".lane.over").forEach(l => l.classList.remove("over")); }

function openCard(key) {
  if (key === openKey) { panelView = "job"; paintPanel(); }  // its terminal may be on show
  openDetail(key);
}
boardEl.addEventListener("click", e => {
  const fold = e.target.closest("button[data-fold]");
  if (fold) {
    const k = fold.dataset.fold;
    if (laneFold[k]) delete laneFold[k]; else laneFold[k] = 1;
    Board.store.json("laneFold", laneFold);
    render();
    boardEl.querySelector(`button[data-fold="${k}"]:not([hidden])`)?.focus();
    return;
  }
  const sortBtn = e.target.closest("button[data-sort]");
  if (sortBtn) {
    const lane = sortBtn.dataset.sort, next = SORTS[laneSort[lane] || ""].next;
    if (next) laneSort[lane] = next; else delete laneSort[lane];
    Board.store.json("laneSort", laneSort);
    render();
    boardEl.querySelector(`button[data-sort="${lane}"]`)?.focus();
    return;
  }
  const c = e.target.closest(".card"); if (c) openCard(c.dataset.key);
});
boardEl.addEventListener("keydown", e => { if (e.target.closest("button")) return; const c = e.target.closest(".card"); if (c && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); openCard(c.dataset.key); } });

async function post(path, body) {
  busy = true;
  try {
    const res = await fetch(path, { method: "POST", ...API, body: JSON.stringify(body) });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || res.statusText);
    return data;
  } finally { busy = false; }
}

async function runSkill(skill, key, btn, question) {
  const { kind, id } = parseKey(key);
  if (btn) btn.disabled = true;
  try {
    const where = Sessions.inBoard() ? "board" : "window";
    const res = await post("/api/run", { skill, kind, id, where, question });
    state.running[key] = skill;
    if (skill === "ask-answer") state.runningAsks[key] = +question; else delete state.runningAsks[key];
    if (res.terminal) await load(); else render();
    if (openKey === key) openDetail(key);
    else if (kind === "l" && openKey?.[0] === "l") openDetail(openKey);
    toast(res.message);
  } catch (err) {
    if (btn) btn.disabled = false;
    toast(`Couldn't start /${skill}: ${err.message}`, true);
  }
}

async function moveCard(app, status) {
  const prev = app.status;
  app.status = status; render(["a" + app.id]);  // optimistic
  try {
    await post(`/api/app/${app.id}`, { status });
    toast(isClosed(status)
      ? `#${app.id} closed as ${status}. Materials cleanup: ask Claude to close it out.`
      : `#${app.id} ${app.company}: ${LABEL(prev)} → ${LABEL(status)}`);
    await load();
  } catch (err) {
    app.status = prev; render();
    toast(`Couldn't move #${app.id}: ${err.message}`, true);
  }
}

async function moveShortlist(s, status) {
  const prev = { lane: s.lane, status: s.status };
  s.lane = status === "vetted" || status === "skipped" ? status : "to_vet";
  s.status = status; render(["s" + s.id]);
  try {
    await post(`/api/shortlist/${s.id}`, { status });
    toast(`S${s.id} ${s.company}: ${prev.status} → ${status}`);
    await load();
  } catch (err) {
    toast(`Couldn't update S${s.id}: ${err.message}`, true);
    await load();
  }
}

// ---- detail drawer ----
$("dClose").onclick = closeDetail;
// The panel's left edge drags (or arrow keys nudge) between 480px and most of the screen; the width is kept.
const setDrawerW = w => document.documentElement.style.setProperty("--drawer-w", Math.round(Math.max(480, Math.min(w, innerWidth - 340))) + "px");
if (Board.store.json("drawerW")) setDrawerW(Board.store.json("drawerW"));
const saveDrawerW = () => { Board.store.json("drawerW", parseInt(getComputedStyle($("drawer")).width)); dispatchEvent(new Event("resize")); };
$("dResize").addEventListener("pointerdown", e => {
  const h = $("dResize"), move = ev => setDrawerW(innerWidth - ev.clientX);
  h.setPointerCapture(e.pointerId); h.classList.add("drag");
  h.addEventListener("pointermove", move);
  h.addEventListener("pointerup", () => { h.classList.remove("drag"); h.removeEventListener("pointermove", move); saveDrawerW(); }, { once: true });
});
$("dResize").addEventListener("keydown", e => {
  const step = e.key === "ArrowLeft" ? 24 : e.key === "ArrowRight" ? -24 : 0; if (!step) return;
  e.preventDefault(); setDrawerW(parseInt(getComputedStyle($("drawer")).width) + step); saveDrawerW();
});
// Esc closes the reading window first (the dialog does that itself), then the side panel. In a terminal it goes to Claude.
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && !e.defaultPrevented && openKey && !$("reader").open && !e.target.closest?.("#termBody")) closeDetail();
});
function closeDetail() { openKey = null; $("drawer").classList.remove("open"); Sessions.hide(); markSelected(); }
function markSelected() {
  document.querySelectorAll(".card").forEach(c => c.classList.toggle("selected", c.dataset.key === openKey));
  $("libraryBtn").setAttribute("aria-expanded", openKey?.[0] === "l");
  $("recorderBtn").setAttribute("aria-expanded", openKey?.[0] === "r");
}

// The panel shows a card's details ("job") or one of its Claude sessions. Job search has no card, only sessions.
let panelView = "job";
let goneKey = null;        // a card that has left the board while its session stays
const picked = new Map();  // card key -> the session chosen for it
function paintPanel(focus = false) {
  if (!openKey) return;
  const mine = sessionsFor(openKey), cardless = openKey[0] === "g" || openKey === goneKey;
  if (cardless) panelView = "claude";
  if (panelView === "claude" && !mine.length) {
    if (cardless) return closeDetail();
    panelView = "job";
  }
  const claude = panelView === "claude";
  const session = mine.find(t => t.id === picked.get(openKey)) || mainSession(mine);
  if (session) picked.set(openKey, session.id);  // stays on it while others change state
  $("drawer").classList.toggle("claude", claude);
  $("drawer").setAttribute("aria-label", openKey[0] === "g" ? "Job search" : openKey[0] === "l" ? "Library" : openKey[0] === "r" ? "Recorder" : "Application details");
  $("dViews").hidden = cardless || !mine.length;
  const flag = session && mainSession(mine);
  setHtml($("dViews"), flag ? [["job", "Job"], ["claude", `Claude ${stateTag(flag)}`]].map(([view, label]) =>
    `<button type="button" role="tab" data-view="${view}" aria-selected="${panelView === view}">${label}</button>`).join("") : "");
  $("dTerm").hidden = !claude;
  if (!claude) return Sessions.hide();
  $("termPick").hidden = mine.length < 2;
  setHtml($("termPick"), mine.map(t => `<button type="button" data-pick="${esc(t.id)}" aria-pressed="${t.id === session.id}">${esc(t.title)}${stateTag(t)}</button>`).join(""));
  $("termState").className = "t-state " + session.state;
  $("termState").textContent = Sessions.LABEL[session.state] || session.state;
  $("termEnd").textContent = session.alive ? "End session" : "Remove session";
  $("termEnd").className = session.alive ? "danger" : "";
  $("termEnd").title = session.alive ? "Stops Claude and everything it started. ✕ above only hides the panel." : "Remove this ended session from the board";
  $("termEnd").dataset.session = session.id;
  $("termPhone").textContent = !onTouch || !session.alive ? ""
    : session.phone ? "Answer in the Claude app" : "Type /remote-control to answer in the Claude app";
  Sessions.show(session.id, focus);
}
function openSession(id) {
  const session = state.terms.find(t => t.id === String(id));
  if (!session) return;
  closeMenus();
  picked.set(session.key, session.id);
  panelView = "claude";
  const other = openKey !== session.key;
  if (other) {  // a heading straight away; the card's details follow
    openKey = session.key; panelForm = false; shownKey = null; goneKey = null;
    setHead(session.title, ""); $("dBody").innerHTML = "";
    $("drawer").classList.add("open");
    markSelected();
  }
  paintPanel(true);
  if (other) openDetail(session.key);
}
$("dViews").addEventListener("click", e => {
  const tab = e.target.closest("button[data-view]");
  if (!tab) return;
  panelView = tab.dataset.view;
  paintPanel(true);
  if (panelView === "job") openDetail(openKey, true);  // catch up on what changed while the terminal was on show
});
$("termPick").addEventListener("click", e => {
  const b = e.target.closest("button[data-pick]");
  if (b) { picked.set(openKey, b.dataset.pick); paintPanel(true); }
});
$("termEnd").onclick = async () => {
  const button = $("termEnd"), id = button.dataset.session;
  button.disabled = true;
  try {
    if (!await Sessions.close(id)) return;
    state.terms = state.terms.filter(t => t.id !== id);
    paintPanel();
    await load();
    if (openKey) await openDetail(openKey, true);  // load() alone leaves the card's "Claude is working" showing
  } finally { button.disabled = false; }
};

let panelForm = false;     // a one-off form (apply, skip, close) is showing: board refreshes leave it alone
let detailTab = "details"; // kept while moving between cards and across refreshes
let shownKey = null;       // the card whose content the panel holds, to keep its scroll position
const expanded = new Set(); // history entries opened with "Show more"
function setHead(title, sub, extra = "", pills = "") {
  $("dTitle").textContent = title;
  $("dSub").textContent = sub;
  $("dExtra").textContent = extra;
  $("dMeta").innerHTML = pills;
  setFoot();
}
function setFoot(left = "", right = "") {
  $("dFoot").innerHTML = left || right ? `<div class="left">${left}</div><div class="right">${right}</div>` : "";
}
// Footer layout: Close ▾ on the left; on the right a ⋯ menu, at most one secondary button, one primary.
const footMenu = (label, items, cls = "", title = "") => items
  ? `<details class="drop up ${cls}"><summary title="${esc(title)}">${label}</summary><div class="popover">${items}</div></details>` : "";
$("dFoot").addEventListener("click", e => { const d = e.target.closest(".popover button")?.closest("details"); if (d) d.open = false; });
// A card's buttons come from the server (`actions`, board_model.actions_for): skill buttons start Claude,
// the rest carry data-act="<name>[:<arg>]", handled by the panel that drew them (bindActions).
function actionBtn(key, a) {
  if (a.running) return runChip(key);
  if (a.skill) return skillBtn(key, a.skill, a.label, a.title, a.style);
  return `<button type="button" data-act="${esc(a.act)}"${a.style ? ` class="${esc(a.style)}"` : ""}${a.title ? ` title="${esc(a.title)}"` : ""}${a.ask ? ` data-ask="${esc(a.ask)}"` : ""}>${esc(a.label)}</button>`;
}
// Draws the action bar; returns the "Move to" buttons for the panel body.
function renderActions(key, actions) {
  const btns = list => (list || []).map(a => actionBtn(key, a)).join("");
  const close = footMenu("Close ▾", btns(actions.close), "close", key[0] === "a" ? "Close this application" : "");
  setFoot(close, footMenu("⋯", btns(actions.more), "", "More") + btns(actions.secondary) + btns(actions.primary));
  return btns(actions.panel);
}
function bindActions(handlers) {
  $("drawer").querySelectorAll("button[data-act]").forEach(b => {
    const [name, arg] = b.dataset.act.split(/:(.*)/s);
    if (handlers[name]) b.onclick = () => handlers[name](arg, b);
  });
}
const askForm = key => state.running[key] ? "" : `<form id="askForm"><fieldset><legend>Ask Claude</legend>
  <div class="row"><label for="askQ">Question</label><textarea id="askQ" required placeholder="About this posting, e.g. does it need a US work permit? What does it say about shifts?"></textarea></div>
  <div class="actions"><button type="submit" class="run">▶ Ask</button></div></fieldset></form>`;
const bindAsk = (key, btnRun = runSkill) => { const f = $("askForm"); if (f) f.onsubmit = ev => { ev.preventDefault(); const q = $("askQ").value.trim(); if (q) btnRun("ask", key, f.querySelector("button"), q); }; };
const asksCard = text => text ? `<section class="asks-card"><div class="label">Posting asks</div><p>${linkify(text)}</p></section>` : "";
function showForm(key, title, sub) {
  openKey = key; panelForm = true; shownKey = null; goneKey = null; panelView = "job";
  setHead(title, sub);
  markSelected();
  paintPanel();
}
function segmented(name, label, options, picked) {
  return `<div class="row"><span class="rowlabel">${label}</span><div class="segmented" role="radiogroup" aria-label="${label}">${options.map(([value, text]) =>
    `<label><input type="radio" name="${name}" value="${value}" ${value === picked ? "checked" : ""}>${text}</label>`).join("")}</div></div>`;
}
function postingChip(url) {
  const link = /https?:\/\/[^\s)<\]|,]+/.exec(url || "");
  return link ? `<a class="chip" href="${esc(link[0])}" target="_blank" rel="noopener">Posting ↗</a>` : "";
}

// A reading status saved in the window or in the panel's list: show it on the board and in the panel.
Reader.hooks.saved = async () => { await load(); if (openKey) await openDetail(openKey, true); };
Reader.hooks.failed = message => toast(message, true);

// ---- Interview section of an application's panel ----
const fileUrl = path => "/file/" + path.split("/").map(encodeURIComponent).join("/");
function docList(docs) {
  if (!docs.length) return `<div class="label">Documents</div><div class="empty">No prep doc yet</div>`;
  const done = docs.filter(d => d.reading === "read").length;
  const rows = docs.map(d => `<div class="doc-row"><button type="button" class="doc" data-doc="${esc(d.path)}">${esc(d.title)}</button>${d.reading
    ? `<select class="reading" data-path="${esc(d.path)}" data-status="${d.reading}" aria-label="Reading status of ${esc(d.title)}">${Reader.readingOptions(d.reading)}</select>` : ""}</div>`).join("");
  const count = docs[0].reading ? ` · ${done} of ${docs.length} read` : "";
  const folder = docs[0].path.split("/")[1];
  return `<div class="label">Documents${count}</div><div class="docs">${rows}</div>
    <div class="session"><span class="info"><span>All documents in one file</span></span>
    <span class="links">${pdfLink(folder, "Made fresh from the notes; takes a few seconds")}</span></div>`;
}
// A new tab: it closes itself when the download starts, and shows the reason if the PDF can't be made.
function pdfLink(path, title) {
  return `<a class="take" href="/pdf/${path}" target="_blank" rel="noopener" title="${title}">Download PDF ↓</a>`;
}
function fileList(files) {
  if (!files?.length) return "";  // also absent from a board not restarted since this was added
  const rows = files.map(f => `<button type="button" class="doc" data-doc="${esc(f.path)}" title="${esc(f.name)}"><b>${esc(f.title)}</b><span>${esc(f.name)}</span></button>`).join("");
  return `<section class="files"><h3>Application files</h3><div class="docs">${rows}</div></section>`;
}
function quizRow(q, update = "press Update quiz") {
  if (!q) return "";
  const state = q.total ? `${q.known} of ${q.total} known · ${q.missed} to review · ${q.new} new` : "No usable questions";
  return `<div class="label">Study quiz</div><div class="session quiz">
    <span class="info"><span>${state}</span>${q.problems ? `<span>${q.problems} question(s) need fixing</span>` : ""}${q.requests
      ? `<span>${q.requests} request(s) for more questions: ${update}</span>` : ""}</span>
    <span class="links">${q.total ? pdfLink(encodeURIComponent(q.folder) + "/quiz", "Questions, then the answer key") : ""}<a class="take" href="/quiz/${encodeURIComponent(q.folder)}" target="_blank" rel="noopener">Take the quiz ↗</a></span></div>`;
}
function interviewSection(a, iv) {
  const waiting = onPhone && iv?.unrecorded;
  if (!iv || !(iv.stage || iv.docs.length || iv.sessions.length || waiting)) return "";
  const key = "a" + a.id;
  // Practice on the phone: a link to tap (a tab opened after waiting for the board would be blocked).
  const ready = phoneLink?.key === key
    ? `<div class="session" data-phone-link><span class="info"><span>Practice page ready</span></span>
        <span class="links"><a class="take" href="${esc(phoneLink.url)}" target="_blank" rel="noopener">Open practice page ↗</a></span></div>`
    : waiting
    ? `<div class="session"><span class="info"><span>Questions waiting to be recorded</span></span>
        <span class="acts">${iv.recorder ? actionBtn(key, iv.recorder) : ""}</span></div>`
    : "";
  const docBtn = (path, label) => `<button type="button" class="doc" data-doc="${esc(path)}">${esc(label)}</button>`;
  // The ▶ buttons and which is primary come from the server (board_model.interview_actions).
  const actions = (iv.actions || []).map(a => actionBtn(key, a)).join("");
  const sessions = iv.sessions.map(s => {
    const sum = s.summary || {}, scored = !s.needs_review && sum.content != null;
    const ratings = [sum.voice ? `Voice: ${esc(sum.voice)}` : "", sum.camera ? `Camera: ${esc(sum.camera)}` : ""].filter(Boolean).join(" · ");
    const result = !s.video ? ratings || "Reviewed"
      : s.needs_review ? (s.review ? "Recorded again, not re-reviewed" : s.interrupted ? "Interrupted · not reviewed yet" : "Not reviewed yet")
      : ratings || "Reviewed";
    const when = (s.date ? shortDate(s.date) : s.id) + (s.time ? ", " + s.time : "");
    return `<div class="session"><span class="score">${scored ? `${esc(sum.content)}<small> / 5</small>` : "<small>–</small>"}</span>
      <span class="info"><span>${esc(when)}</span><span>${result}</span></span>
      <span class="links">${s.review ? docBtn(s.review, "Review report") : ""}${s.video
        ? `<a href="${esc(fileUrl(s.video))}" target="_blank" rel="noopener">Recording ↗</a>`
        : `<span class="gone">Recording deleted</span>`}</span>
      <span class="acts">${(s.actions || []).map(a => actionBtn(key, a)).join("")}</span></div>`;
  }).join("");
  return `<section class="iv"><h3>Interview</h3>
    ${actions ? `<div class="card-actions">${actions}</div>` : ""}
    ${ready}
    ${docList(iv.docs)}
    ${quizRow(iv.quiz)}
    ${sessions ? `<div class="label">Practice sessions</div>${sessions}` : ""}
  </section>`;
}

async function practiceAction(action, id, button) {
  if (action === "delete" && !confirm(button.dataset.ask)) return;
  button.disabled = true;
  if (action === "retry") toast("Opening the practice page…");
  try {
    const res = await post(`/api/practice/${encodeURIComponent(id)}/${action}`, {});
    toast(res.message);
    phoneLink = res.remote && res.url ? { key: openKey, url: res.url } : null;
    await load();
    if (openKey) await openDetail(openKey);
    if (phoneLink) $("dBody").querySelector("[data-phone-link]")?.scrollIntoView({ block: "nearest" });
  } catch (err) {
    button.disabled = false;
    toast(`Couldn't ${action}: ${err.message.replace(/^Couldn't \w+: /, "")}`, true);
  }
}

function linkify(text) {
  return esc(text).replace(/https?:\/\/[^\s)<\]|,]+/g, u => `<a href="${u}" target="_blank" rel="noopener">${u}</a>`);
}
const dd = (k, v) => v ? `<dt>${k}</dt><dd>${v}</dd>` : "";

// Details already fetched, so a card opened again shows at once: over a phone connection a fetch can take seconds.
const detailCache = new Map();  // card key -> the response text

// True while a redraw would lose something: an open form, typing, unsaved text or a dictation.
function panelBusy() {
  const typing = $("drawer").contains(document.activeElement) && document.activeElement.matches("input,textarea,select");
  const unsaved = [...$("dBody").querySelectorAll("textarea, input[type=text]")].some(e => e.value !== e.defaultValue);
  return panelForm || typing || unsaved || dictating || transcribing;  // a redraw would orphan a dictation
}

function showDetail(key, text) {
  const data = JSON.parse(text);
  const scroll = shownKey === key ? $("dBody").scrollTop : 0;
  panelForm = false;
  if (parseKey(key).kind === "a") renderAppDetail(data); else renderShortlistDetail(data);
  shownKey = key; goneKey = null;
  $("dBody").scrollTop = scroll;
  $("drawer").classList.add("open");
  markSelected();
  paintPanel();
}

async function openDetail(key, refresh = false) {
  if (refresh && panelBusy()) return;  // a board refresh must not clobber what the user is typing
  if (key !== openKey) panelView = "job";
  openKey = key;
  const { kind, id } = parseKey(key);
  if (kind === "l") return showLibrary(key, refresh);
  if (kind === "r") return Studio.show(key, refresh);
  if (kind === "g") {  // job search: no card, only its session
    panelForm = false; shownKey = key;
    setHead("Job search", "Claude session"); $("dBody").innerHTML = "";
    $("drawer").classList.add("open");
    markSelected();
    return paintPanel();
  }
  const opening = !refresh && shownKey !== key;
  const cached = opening ? detailCache.get(key) : undefined;
  if (cached) showDetail(key, cached);
  else if (opening) showLoading(key);
  let res, text;
  try {
    res = await fetch(`/api/${kind === "a" ? "app" : "shortlist"}/${id}`, { cache: "no-store" });
    if (res.ok) text = await res.text();
  } catch {
    if (openKey === key && !refresh) loadFailed(key);
    return;
  }
  if (!res.ok) {
    detailCache.delete(key);
    if (openKey !== key) return;
    if (panelView !== "claude" || !sessionsFor(key).length) return closeDetail();
    goneKey = key;  // the card is gone but its session isn't: keep showing that
    return paintPanel();
  }
  detailCache.set(key, text);
  if (openKey !== key) return;  // another card was clicked meanwhile
  // The cached copy is on screen: redraw only for a real change, and not over something started on it.
  if (cached && (text === cached || panelBusy())) return;
  showDetail(key, text);
}

// ---- the Library: study packs that belong to no company, in the side panel ----
function libraryPack(p) {
  return `<section class="iv pack"><h3>${esc(p.name)}</h3>
    <div class="card-actions">${(p.actions || []).map(a => actionBtn(p.key, a)).join("")}</div>
    ${quizRow(p.quiz)}
    ${docList(p.docs)}
  </section>`;
}
async function showLibrary(key, refresh) {
  const showing = shownKey?.[0] === "l";
  if (!showing) {
    panelForm = false; shownKey = null; goneKey = null;
    setHead("Library", "Study packs");
    $("dBody").innerHTML = `<p class="loading" role="status">Loading the packs…</p>`;
    $("drawer").classList.add("open");
    markSelected();
    paintPanel();
  }
  let data, problem = "";
  try {
    const res = await fetch("/api/library", { cache: "no-store" });
    if (res.ok) data = await res.json();
    else problem = res.status === 404 ? "Restart the board to use the Library." : "Couldn't load the Library.";
  } catch { problem = "Couldn't load the Library: can't reach the board."; }
  if (openKey !== key) return;
  if (problem) {
    if (refresh && showing) return;
    return $("dBody").innerHTML = `<p class="loading" role="alert">${esc(problem)}</p>`;
  }
  const scroll = showing ? $("dBody").scrollTop : 0;
  panelForm = false; shownKey = key; goneKey = null;
  setHead("Library", "Study packs");
  $("dBody").innerHTML = data.packs.map(libraryPack).join("") || `<div class="empty">No study packs yet</div>`;
  $("dBody").querySelectorAll("button[data-run]").forEach(b => b.onclick = () => runSkill(b.dataset.run, b.dataset.key, b));
  $("dBody").querySelectorAll("button[data-doc]").forEach(b => b.onclick = () => Reader.open(b.dataset.doc));
  $("dBody").querySelectorAll("select.reading").forEach(s => s.onchange = () => Reader.setReading(s));
  $("dBody").scrollTop = scroll;
  $("drawer").classList.add("open");
  markSelected();
  paintPanel();
}
$("profileBtn").onclick = () => location.href = "/profile";
// First run: until the profile setup is done or skipped, the board opens it.
fetch("/api/profile").then(r => r.json()).then(p => { if (!p.meta.onboarded) location.href = "/profile"; }).catch(() => {});
$("libraryBtn").onclick = () => openKey?.[0] === "l" ? closeDetail() : openDetail("l0");
$("recorderBtn").onclick = () => openKey?.[0] === "r" ? closeDetail() : openDetail("r0");

// A card not opened before: the panel opens on the click with what the board already knows about the posting,
// while the rest (history, asks, interview) is fetched.
function showLoading(key) {
  const { kind, id } = parseKey(key);
  const row = (kind === "a" ? state.apps : state.shortlist).find(x => x.id === id);
  if (!row) return;
  shownKey = null; goneKey = null; panelForm = false;
  setHead(splitName(row.company)[0], splitName(row.role)[0]);
  $("dBody").innerHTML = `<p class="loading" role="status">Loading details…</p>
    <dl>
      ${dd("Verdict", kind === "s" ? esc(row.note) : "")}
      ${dd("Next step", kind === "a" && row.next_action ? linkify(row.next_action) : "")}
      ${dd("Status", kind === "a" ? esc(LABEL(row.status)) : esc(row.status))}
      ${dd("Comp", esc(row.comp))}
      ${dd("Location", esc(row.location))}
      ${dd("Posting", row.url ? linkify(row.url) : "")}
    </dl>`;
  $("drawer").classList.add("open");
  markSelected();
  paintPanel();
}
function loadFailed(key) {
  if (shownKey === key) return toast("Couldn't refresh the details: can't reach the board", true);
  const loading = $("dBody").querySelector(".loading");  // what the board already knew stays on screen
  loading.setAttribute("role", "alert");
  loading.innerHTML = `Couldn't load the details: can't reach the board. <button type="button" id="dRetry">Try again</button>`;
  $("dRetry").onclick = () => { shownKey = null; openDetail(key); };
}

function addDays(n) { const d = new Date(); d.setDate(d.getDate() + n); return d.toLocaleDateString("en-CA"); }

function openApplyForm(id) {
  const a = state.apps.find(x => x.id === id); if (!a) return;
  showForm("a" + id, a.company, `#${a.id} · ${a.role}`);
  setFoot("", `<button type="button" id="aCancel">Cancel</button><button type="submit" form="applyForm" class="primary">✓ Mark applied</button>`);
  $("dBody").innerHTML = `
    <div class="next-step">Mark as applied: moves the card from <b>${esc(LABEL(a.status))}</b> to <b>Applied</b>, records the date, logs it in the history, and sets the posting's shortlist row to "applied".</div>
    <form id="applyForm"><fieldset><legend>Mark as applied</legend>
      <div class="row"><label for="aDate">Applied on</label><input type="date" id="aDate" value="${todayStr()}" max="${todayStr()}" required></div>
      <div class="row"><label for="aNext">Next action</label><input type="text" id="aNext" value="Wait for reply; follow up if silent"></div>
      <div class="row"><label for="aDue">Follow up by</label><input type="date" id="aDue" value="${addDays(10)}"></div>
      <div class="row"><label for="aNote">Note</label><textarea id="aNote" placeholder="Optional: where/how you applied, form answers worth keeping"></textarea></div>
    </fieldset></form>`;
  $("drawer").classList.add("open");
  $("aDate").focus();
  $("aCancel").onclick = () => openDetail("a" + id);
  $("applyForm").onsubmit = async ev => {
    ev.preventDefault();
    const body = { status: "applied", applied_on: $("aDate").value, next: $("aNext").value, due: $("aDue").value };
    const note = $("aNote").value.trim();
    if (note) { body.note = note; body.event_type = "note"; }
    const btn = ev.submitter; if (btn) btn.disabled = true;
    try {
      await post(`/api/app/${id}`, body);
      toast(`#${id} ${a.company} marked applied on ${body.applied_on}`);
      await load(); openDetail("a" + id);
    } catch (err) {
      if (btn) btn.disabled = false;
      toast(`Couldn't mark applied: ${err.message}`, true);
    }
  };
}

// Applied straight from To vet / Vetted: the board creates the application (no tailored materials) as Applied.
function openSlApplyForm(id) {
  const s = state.shortlist.find(x => x.id === id); if (!s) return;
  showForm("s" + id, s.company, `S${s.id} · ${s.role || ""}`);
  setFoot("", `<button type="button" id="sCancel">Cancel</button><button type="submit" form="slApplyForm" class="primary">✓ Mark applied</button>`);
  $("dBody").innerHTML = `
    <div class="next-step">Mark as applied: creates the application from this posting and puts it in <b>Applied</b>, records the date, and sets the shortlist row to "applied". No tailored materials are recorded.</div>
    <form id="slApplyForm"><fieldset><legend>Mark as applied</legend>
      <div class="row"><label for="sDate">Applied on</label><input type="date" id="sDate" value="${todayStr()}" max="${todayStr()}" required></div>
      <div class="row"><label for="sNext">Next action</label><input type="text" id="sNext" value="Wait for reply; follow up if silent"></div>
      <div class="row"><label for="sDue">Follow up by</label><input type="date" id="sDue" value="${addDays(10)}"></div>
      <div class="row"><label for="sNote">Note</label><textarea id="sNote" placeholder="Optional: where/how you applied, resume version used"></textarea></div>
    </fieldset></form>`;
  $("drawer").classList.add("open");
  $("sDate").focus();
  $("sCancel").onclick = () => openDetail("s" + id);
  $("slApplyForm").onsubmit = async ev => {
    ev.preventDefault();
    const body = { status: "applied", applied_on: $("sDate").value, next: $("sNext").value, due: $("sDue").value, note: $("sNote").value.trim() };
    const btn = ev.submitter; if (btn) btn.disabled = true;
    try {
      const res = await post(`/api/shortlist/${id}`, body);
      await load();
      const app = /\[(\d+)\]/.exec(res.message || "");
      toast(`S${id} ${s.company} marked applied on ${body.applied_on}` + (app ? ` as #${app[1]}` : ""));
      if (app) openDetail("a" + app[1]); else closeDetail();
    } catch (err) {
      if (btn) btn.disabled = false;
      toast(`Couldn't mark applied: ${err.message}`, true);
    }
  };
}

// Skip a shortlist row with a reason. Tags match the skip-reason tags in 01-target-and-comp.md,
// so a later rule change can reopen exactly the affected rows.
const SKIP_TAGS = ["fit", "comp", "location-only", "stack", "industry", "contract", "blocklist", "posting-closed", "other"];
function openSkipForm(id, tag = "fit", why = "") {
  const s = state.shortlist.find(x => x.id === id); if (!s) return;
  showForm("s" + id, s.company, `S${s.id} · ${s.role || ""}`);
  setFoot("", `<button type="button" id="kCancel">Cancel</button><button type="submit" form="skipForm" class="primary neg">✕ Skip</button>`);
  $("dBody").innerHTML = `
    <div class="next-step neg">Close this posting. It moves from <b>${esc(LABEL(s.lane))}</b> to Skipped, the reason goes in its note, and it's logged as skipped so later sweeps recognise it. Drag it back to undo the move.</div>
    <form id="skipForm"><fieldset><legend>Skip posting</legend>
      <div class="row"><label for="kTag">Reason type</label><select id="kTag">${SKIP_TAGS.map(t => `<option ${t === tag ? "selected" : ""}>${t}</option>`).join("")}</select></div>
      <div class="row"><label for="kReason">Why</label><input type="text" id="kReason" required value="${esc(why)}" placeholder="e.g. hands-on Java required, night shift on-site"></div>
      <div class="row"><label for="kDate">Date</label><input type="date" id="kDate" value="${todayStr()}" max="${todayStr()}" required></div>
      <div class="row"><label for="kNote">Note</label><textarea id="kNote" placeholder="Optional: anything worth keeping, e.g. would reconsider if remote"></textarea></div>
    </fieldset></form>`;
  $("drawer").classList.add("open");
  $("kReason").focus();
  $("kCancel").onclick = () => openDetail("s" + id);
  $("skipForm").onsubmit = async ev => {
    ev.preventDefault();
    const why = $("kReason").value.trim(); if (!why) return;
    const tag = $("kTag").value;
    const prefix = tag === "other" ? "" : tag === "fit" ? (s.fit_score != null ? `fit ${s.fit_score}/12: ` : "fit: ") : `${tag}: `;
    const reason = prefix + why;
    const btn = ev.submitter; if (btn) btn.disabled = true;
    try {
      await post(`/api/shortlist/${id}`, { status: "skipped", reason, date: $("kDate").value, note: $("kNote").value.trim() });
      toast(`S${id} ${s.company} skipped: ${reason}`);
      await load(); openDetail("s" + id);
    } catch (err) {
      if (btn) btn.disabled = false;
      toast(`Couldn't skip S${id}: ${err.message}`, true);
    }
  };
}

function openCloseForm(id, status = "rejected") {
  const a = state.apps.find(x => x.id === id); if (!a) return;
  const hasMaterials = a.materials && !/^deleted/i.test(a.materials);
  showForm("a" + id, a.company, `#${a.id} · ${a.role}`);
  setFoot("", `<button type="button" id="cCancel">Cancel</button><button type="submit" form="closeForm" class="primary neg">✕ Close as <span id="cLabel">${status}</span></button>`);
  $("dBody").innerHTML = `
    <div class="next-step neg">Close this application. It moves out of <b>${esc(LABEL(a.status))}</b>, clears the next action, and logs the close in the history. The history stays, so a repost is still recognised.</div>
    <form id="closeForm"><fieldset><legend>Close application</legend>
      ${segmented("cStatus", "Outcome", CLOSED_ORDER.map(s => [s, s]), status)}
      <div class="row"><label for="cDate">Date</label><input type="date" id="cDate" value="${todayStr()}" max="${todayStr()}" required></div>
      <div class="row"><label for="cDetail">Detail</label><input type="text" id="cDetail" placeholder="e.g. rejection email after round 2"></div>
      <div class="row"><label for="cNote">Note</label><textarea id="cNote" placeholder="Optional: feedback they gave, lessons for next time"></textarea></div>
      ${hasMaterials ? `<label class="toggle check-row"><input type="checkbox" id="cCleanup" checked> Then open Claude to delete the materials and scrub mentions</label>` : ""}
    </fieldset></form>`;
  $("drawer").classList.add("open");
  $("closeForm").onchange = () => $("cLabel").textContent = $("closeForm").elements.cStatus.value;
  $("cCancel").onclick = () => openDetail("a" + id);
  $("closeForm").onsubmit = async ev => {
    ev.preventDefault();
    const st = $("closeForm").elements.cStatus.value;
    const body = { status: st, date: $("cDate").value, detail: $("cDetail").value.trim() || `reported by user ${$("cDate").value}` };
    const note = $("cNote").value.trim();
    if (note) { body.note = note; body.event_type = "note"; }
    const cleanup = $("cCleanup")?.checked;
    const btn = ev.submitter; if (btn) btn.disabled = true;
    try {
      await post(`/api/app/${id}`, body);
      toast(`#${id} ${a.company} closed as ${st}`);
      await load();
      if (cleanup) await runSkill("close-out", "a" + id);
      openDetail("a" + id);
    } catch (err) {
      if (btn) btn.disabled = false;
      toast(`Couldn't close: ${err.message}`, true);
    }
  };
}

// Posting asks: each ask is a field of the kind the posting uses (text, choice, date, link, file, video). Answers
// save as you go. Written answers can be dictated (transcribed on this laptop) or polished by Claude, whose
// version waits beside yours until you use or dismiss it. The section folds; the fold is remembered per card.
const ASK_KINDS = [["text", "Short text"], ["textarea", "Long text"], ["number", "Number"], ["date", "Date"], ["link", "Link"],
  ["radio", "Pick one (radio)"], ["dropdown", "Pick one (dropdown)"], ["checkbox", "Pick several (checkboxes)"], ["file", "File to upload"], ["video", "Video"]];
const ASK_CHOICE = ["radio", "dropdown", "checkbox"], ASK_WRITTEN = ["text", "textarea"];
const hasCheck = v => /\[CHECK/i.test(String(v ?? ""));
const askDone = a => a.kind === "video" ? !!a.done
  : Array.isArray(a.answer) ? a.answer.length > 0 : !!String(a.answer ?? "").trim() && !hasCheck(a.answer);
const wordsOf = v => (String(v ?? "").trim().match(/\S+/g) || []).length;
const markChecks = v => esc(v).replace(/\[CHECK[^\]]*\]/gi, m => `<mark class="chk">${m}</mark>`);
const ASK_UNDO = {};  // ask id -> the answer before the last dictation or suggestion, for Undo
let dictating = null; // { item, recorder, cancelled }: one dictation at a time
let transcribing = 0; // dictations sent and not yet back: the card isn't redrawn under them
const askField = a => {
  const id = `ask${a.id}`, v = a.answer ?? "";
  if (a.kind === "textarea") return `<textarea id="${id}" data-ask="${a.id}">${esc(v)}</textarea>`;
  if (a.kind === "radio") return `<div class="choices" role="radiogroup" aria-labelledby="${id}q">${a.options.map(o =>
    `<label><input type="radio" name="${id}" value="${esc(o)}" data-ask="${a.id}" ${v === o ? "checked" : ""}>${esc(o)}</label>`).join("")}</div>`;
  if (a.kind === "checkbox") return `<div class="choices" role="group" aria-labelledby="${id}q">${a.options.map(o =>
    `<label><input type="checkbox" value="${esc(o)}" data-ask="${a.id}" ${(v || []).includes(o) ? "checked" : ""}>${esc(o)}</label>`).join("")}</div>`;
  if (a.kind === "dropdown") return `<select id="${id}" data-ask="${a.id}"><option value="">Choose…</option>${a.options.map(o =>
    `<option ${v === o ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
  if (a.kind === "file") {
    const files = a.files || [], known = files.some(f => f.path === v);
    if (!files.length) return `<input type="text" id="${id}" data-ask="${a.id}" value="${esc(v)}" placeholder="File name or where you saved it">`;
    return `<select id="${id}" data-ask="${a.id}" data-file><option value="">Choose a file…</option>${files.map(f =>
      `<option value="${esc(f.path)}" ${f.path === v ? "selected" : ""}>${esc(f.name)}</option>`).join("")}<option value="__other" ${v && !known ? "selected" : ""}>Other…</option></select>
      <input type="text" data-other="${a.id}" aria-label="Where the file is" value="${esc(v && !known ? v : "")}" placeholder="Where the file is, or its link" ${v && !known ? "" : "hidden"}>
      ${known ? `<a class="open" href="${esc(fileUrl(v))}" target="_blank" rel="noopener">Open ↗</a>` : ""}`;
  }
  if (a.kind === "video") return "";  // answered by choosing a take (videoBlock)
  const type = { number: "number", date: "date", link: "url" }[a.kind] || "text";
  return `<input type="${type}" id="${id}" data-ask="${a.id}" value="${esc(v)}" ${a.kind === "number" ? 'step="any"' : ""}${a.kind === "link" ? ' placeholder="https://"' : ""}>`;
};
const takeLine = k => `${k.date ? esc(shortDate(k.date)) : ""}${k.time ? " " + esc(k.time) : ""}${k.summary
  ? ` · content ${esc(k.summary.content ?? "n/a")}, voice ${esc(k.summary.voice)}, camera ${esc(k.summary.camera)}` : k.needs_review ? " · not reviewed yet" : ""}`;
const videoBlock = a => { const v = a.video, takes = a.takes || [];
  return `<div class="vid">
    <label for="vs${a.id}" style="font-size:12.5px;color:var(--muted)">Script (the teleprompter scrolls this as you record)</label>
    <textarea id="vs${a.id}" data-script="${a.id}" placeholder="Nothing yet. Write it yourself, or let Claude draft it from your resume and the posting.">${esc(a.script)}</textarea>
    <div class="pace" data-pace="${a.id}"></div>
    <div class="card-actions">
      <button type="button" data-vrun="ask-script" data-vid="${a.id}" title="Open Claude to draft the script from the posting and your master resume">▶ ${a.script ? "Rewrite script" : "Write script"}</button>
      <button type="button" class="primary" data-record="${a.id}" title="Opens the recorder with the script on a teleprompter under your camera">● ${takes.length ? "Record another take" : "Record with teleprompter"}</button>
      ${v?.recorded ? `<button type="button" data-vrun="video-review" data-vid="${a.id}" title="Open Claude to check the quality, delivery and content of the newest recording">▶ ${v.review && !v.needs_review ? "Review again" : "Review video"}</button>` : ""}
    </div>
    ${takes.length ? `<fieldset class="takes"><legend>${takes.length === 1 ? "Your take is the answer" : "The chosen take is the answer"}</legend>${takes.map((k, i) =>
      `<label class="take"><input type="radio" name="take${a.id}" value="${esc(k.file)}" data-take="${a.id}" ${k.file === a.answer ? "checked" : ""}>
        <span><b>Take ${takes.length - i}</b> ${takeLine(k)} · <a href="${esc(fileUrl(k.file))}" target="_blank" rel="noopener">Watch ↗</a>${k.review ? ` · <button type="button" class="doc" data-doc="${esc(k.review)}">Review</button>` : ""}</span></label>`).join("")}
      <div class="pace">Saved on this computer under job-search/. Upload the chosen file to the posting once its review is clean.</div></fieldset>` : ""}
    ${a.answer && !a.done ? `<p class="gone">The chosen recording was deleted. Pick another take, or record again.</p>` : ""}
  </div>`; };
// How Claude's suggestion reads: a checkbox suggestion is a JSON list of the choices.
const sugText = a => { if (a.kind !== "checkbox") return a.suggestion;
  try { const v = JSON.parse(a.suggestion); return Array.isArray(v) ? v.join(", ") : a.suggestion; } catch { return a.suggestion; } };
const suggestionBlock = (a, key) => !a.suggestion || a.kind === "video" ? "" : `<div class="sug">
  <div class="sugh"><span>Claude's version</span>${ASK_WRITTEN.includes(a.kind) ? `<span class="n">${wordsOf(a.suggestion)} words</span>` : ""}</div>
  ${a.stale ? `<p class="stale">Written from an earlier version of your answer; you've changed it since.${ASK_WRITTEN.includes(a.kind) && !state.running[key] ? ` <button type="button" class="link" data-polish="${a.id}">Polish again</button>` : ""}</p>` : ""}
  <div class="sugtext">${markChecks(sugText(a))}</div>
  <div class="card-actions"><button type="button" class="primary" data-use="${a.id}">Use this</button><button type="button" data-use="${a.id}" data-then-edit="1">Use and edit</button><button type="button" data-dismiss="${a.id}">Dismiss</button></div>
</div>`;
const askItem = (a, i, n, key) => {
  // Claude on this card: busy here only when polishing this ask (or writing the answers while this one is open).
  const written = ASK_WRITTEN.includes(a.kind), run = state.running[key];
  const busy = run === "ask-answer" ? state.runningAsks[key] === a.id : run === "asks-write" && a.kind !== "video" && !askDone(a);
  const hasAnswer = !!String(a.answer ?? "").trim();
  const q = ["radio", "checkbox", "video"].includes(a.kind);
  return `<div class="ask" data-id="${a.id}">
  ${q ? `<div class="q" id="ask${a.id}q">` : `<label for="ask${a.id}" id="ask${a.id}q">`}${esc(a.label)}${a.required ? '<span class="req" title="Required">*</span>' : '<span class="opt">optional</span>'}${q ? "</div>" : "</label>"}
  ${a.hint ? `<div class="hint">${linkify(a.hint)}</div>` : ""}
  ${askField(a)}
  ${a.kind === "video" ? videoBlock(a) : ""}
  ${written ? `<div class="tools">
    ${state.dictation ? "" : `<button type="button" class="pill" data-dictate="${a.id}" title="Speak your answer; it is written down on this laptop and added where your cursor is">🎤 Dictate</button>`}
    ${busy ? "" : !hasAnswer ? "" : run ? `<button type="button" class="pill" disabled title="Claude is already working on this card; wait for it, or end that session">✦ Polish with Claude</button>`
      : `<button type="button" class="pill" data-polish="${a.id}" title="Open Claude to suggest a clearer version of your answer, from the posting and your master resume. Your answer stays until you choose to use it.">✦ Polish with Claude</button>`}
  </div>` : ""}
  ${busy ? `<div class="tools"><span class="pill busy">Claude is working…</span></div>` : ""}
  ${suggestionBlock(a, key)}
  <div class="meta"><span class="status" role="status"></span><span class="wc"></span>
    ${ASK_UNDO[a.id] !== undefined ? `<button type="button" data-undo="${a.id}">Undo</button>` : ""}
    <span class="sp"></span>
    <button type="button" data-move="${i}" ${i ? "" : "disabled"} aria-label="Move up" title="Move up">↑</button><button type="button" data-move="${i + 2}" ${i < n - 1 ? "" : "disabled"} aria-label="Move down" title="Move down">↓</button>
    <button type="button" data-edit="${a.id}">Edit</button><button type="button" data-remove="${a.id}" title="Remove this ask">Remove</button></div>
  <p class="checks" hidden></p>
</div>`; };
const asksCount = asks => { const need = asks.filter(a => a.required), done = need.filter(askDone).length;
  return need.length ? [`${done} of ${need.length} required answered`, done === need.length] : [`${asks.filter(askDone).length} of ${asks.length} answered`, asks.every(askDone)]; };
const asksStill = asks => { const open = asks.filter(a => a.required && !askDone(a)).map(a => a.label);
  return !asks.length ? "No asks recorded." : open.length ? `Still open: ${open.join(", ")}` : "All required asks answered."; };
const asksExpanded = (key, asks) => { const saved = Board.store.get("asksOpen." + key);
  return saved === null ? !asks.length || asks.some(a => a.required && !askDone(a)) : saved === "1"; };
// One button writes every ask that has no answer yet (videos aside), each as a suggestion to use or dismiss.
function writeAllBtn(asks, key) {
  const todo = asks.filter(a => a.kind !== "video" && !askDone(a)).length;
  if (state.running[key] === "asks-write") return `<span class="pill busy">Claude is writing…</span>`;
  if (!todo) return "";
  return `<button type="button" class="pill" id="asksWrite" ${state.running[key] ? 'disabled title="Claude is already working on this card"' : `title="Open Claude to suggest answers for the ${todo} unanswered ask${todo === 1 ? "" : "s"} your records cover (master resume, memory, tailored notes). Anything it can't back up stays blank, and nothing is used until you choose."`}>✦ Write with Claude</button>`;
}
function asksPanel(asks, legacy, open, key) {
  if (!open) return legacy ? asksCard(legacy) : "";
  const [txt, all] = asksCount(asks), shown = asksExpanded(key, asks);
  return `<section class="asks-card" id="asksPanel"><h3><button type="button" class="fold" id="asksFold" aria-expanded="${shown}" aria-controls="asksBody"><span class="caret" aria-hidden="true">${shown ? "▾" : "▸"}</span>Posting asks</button>${asks.length ? `<span class="count ${all ? "done" : ""}" id="asksCount">${txt}${all ? " ✓" : ""}</span>` : ""}${writeAllBtn(asks, key)}</h3>
    <p class="still" id="asksStill" ${shown ? "hidden" : ""}>${esc(asksStill(asks))}</p>
    <div id="asksBody" ${shown ? "" : "hidden"}>
    ${legacy ? `<p>${linkify(legacy)}</p><button type="button" class="link" id="asksFromText" data-text="${esc(legacy)}">Make answer fields from this text</button>` : ""}
    ${asks.map((a, i) => askItem(a, i, asks.length, key)).join("")}
    ${state.dictation && asks.some(a => ASK_WRITTEN.includes(a.kind)) ? `<p class="hint">Dictation is off: ${esc(state.dictation)}</p>` : ""}
    <details class="ask-add"><summary>+ Add an ask</summary>
      <div class="row"><label for="nAskLabel">Question</label><input type="text" id="nAskLabel" placeholder="As the posting words it, e.g. Notice period"></div>
      <div class="row"><label for="nAskKind">Answer with</label><select id="nAskKind">${ASK_KINDS.map(([k, l]) => `<option value="${k}">${l}</option>`).join("")}</select></div>
      <div class="row" id="nAskOptRow" hidden><label for="nAskOpts">Choices</label><textarea id="nAskOpts" placeholder="One choice per line"></textarea></div>
      <div class="row" id="nAskSecRow" hidden><label for="nAskSec">Time limit</label><input type="number" id="nAskSec" min="10" step="5" placeholder="Seconds, if the posting sets one"></div>
      <div class="row"><label for="nAskHint">Note</label><input type="text" id="nAskHint" placeholder="Optional: limit, where it goes"></div>
      <div class="row"><label for="nAskOptional">Optional</label><input type="checkbox" id="nAskOptional"></div>
      <div class="actions"><button type="button" id="nAskAdd">Add ask</button></div>
    </details>
    <details class="ask-add"><summary>Paste from the posting</summary>
      <div class="row"><label for="pAskText">Asks</label><textarea id="pAskText" placeholder="One ask per line, as the posting words it. Optional type at the end: {yesno}, {single: A | B}, {multi: A | B}"></textarea></div>
      <div class="actions"><button type="button" id="pAskAdd">Add these</button></div>
    </details>
    </div></section>`;
}
function askEditForm(a) {
  const id = `e${a.id}`;
  return `<form class="ask-edit"><fieldset><legend>Edit ask</legend>
    <div class="row"><label for="${id}L">Question</label><input type="text" id="${id}L" value="${esc(a.label)}" required></div>
    <div class="row"><label for="${id}K">Answer with</label><select id="${id}K">${ASK_KINDS.map(([k, l]) => `<option value="${k}" ${k === a.kind ? "selected" : ""}>${l}</option>`).join("")}</select></div>
    <div class="row" data-for="choice" ${ASK_CHOICE.includes(a.kind) ? "" : "hidden"}><label for="${id}O">Choices</label><textarea id="${id}O" placeholder="One choice per line">${esc(a.options.join("\n"))}</textarea></div>
    <div class="row" data-for="video" ${a.kind === "video" ? "" : "hidden"}><label for="${id}S">Time limit</label><input type="number" id="${id}S" min="10" step="5" value="${esc(a.max_seconds ?? "")}" placeholder="Seconds"></div>
    <div class="row"><label for="${id}H">Note</label><input type="text" id="${id}H" value="${esc(a.hint)}" placeholder="Optional: limit, where it goes"></div>
    ${segmented(`${id}R`, "Needed", [["1", "Required"], ["0", "Optional"]], a.required ? "1" : "0")}
    <div class="actions"><button type="button" data-cancel>Cancel</button><button type="submit">Save</button></div>
  </fieldset></form>`;
}
function bindAsks(owner, asks, reopen) {
  const panel = $("asksPanel"); if (!panel) return;
  const key = owner.app ? "a" + owner.app : "s" + owner.row;
  const byId = Object.fromEntries(asks.map(a => [a.id, a]));
  const mark = (item, text, cls) => { const el = item.querySelector(".status"); el.textContent = text; el.className = "status " + (cls || ""); };
  const recount = () => { const el = $("asksCount"); if (el) { const [txt, all] = asksCount(asks); el.textContent = txt + (all ? " ✓" : ""); el.classList.toggle("done", all); }
    $("asksStill").textContent = asksStill(asks); };
  const changed = async msg => { if (msg) toast(msg); await load(); await reopen(); };
  const read = item => {
    const a = byId[item.dataset.id];
    if (a.kind === "checkbox") return [...item.querySelectorAll("input[data-ask]:checked")].map(i => i.value);
    if (a.kind === "radio") return item.querySelector("input[data-ask]:checked")?.value ?? "";
    const field = item.querySelector("[data-ask]");
    if (field.dataset.file !== undefined && field.value === "__other") return item.querySelector("[data-other]").value;
    return field.value;
  };
  const timers = {};
  const count = item => { const a = byId[item.dataset.id], checks = item.querySelector(".checks");
    if (ASK_WRITTEN.includes(a.kind)) { const n = (String(read(item)).match(/\[CHECK/gi) || []).length;
      checks.hidden = !n; checks.textContent = n ? `${n} [CHECK] left: fill ${n === 1 ? "it" : "them"} in. Until then this ask doesn't count as answered.` : ""; }
    if (a.kind !== "textarea") return;
    const el = item.querySelector(".wc"), m = (a.hint || "").match(/(\d[\d,]*)\s*words?/i), n = wordsOf(read(item));
    el.textContent = n ? `${n} word${n === 1 ? "" : "s"}${m ? ` of ${m[1]}` : ""}` : ""; el.classList.toggle("over", !!m && n > +m[1].replace(/,/g, "")); };
  const save = async (item, said) => {
    const a = byId[item.dataset.id], value = read(item);
    clearTimeout(timers[item.dataset.id]); delete timers[item.dataset.id];
    mark(item, "Saving…");
    try {
      await post("/api/asks", { id: a.id, answer: value });
      a.answer = value;
      // Saved: the fields match the database again, so a board refresh may redraw the panel (to show a suggestion).
      item.querySelectorAll("textarea, input[type=text], input[type=number], input[type=url]").forEach(f => f.defaultValue = f.value);
      mark(item, said || "Saved", "saved"); count(item); recount();
    } catch (err) { mark(item, err.message, "bad"); }
  };
  panel.querySelectorAll(".ask").forEach(item => {
    count(item);
    item.addEventListener("input", ev => { if (ev.target.matches("textarea[data-ask], input[data-ask][type=text], input[data-ask][type=number], input[data-ask][type=url], input[data-other]")) {
      count(item); mark(item, ""); clearTimeout(timers[item.dataset.id]); timers[item.dataset.id] = setTimeout(() => save(item), 900); } });
    item.addEventListener("change", ev => {
      if (ev.target.matches("[data-file]")) { const other = item.querySelector("[data-other]"); other.hidden = ev.target.value !== "__other";
        if (!other.hidden) { other.focus(); return; } }
      if (ev.target.matches("[data-ask], [data-other]")) save(item);
    });
  });
  // Fold
  $("asksFold").onclick = () => { const shown = $("asksBody").hidden;
    $("asksBody").hidden = !shown; $("asksStill").hidden = shown; $("asksFold").setAttribute("aria-expanded", shown);
    $("asksFold").querySelector(".caret").textContent = shown ? "▾" : "▸"; Board.store.set("asksOpen." + key, shown ? "1" : "0"); };
  // Remove, move, edit
  panel.querySelectorAll("button[data-remove]").forEach(b => b.onclick = async () => {
    if (!confirm("Remove this ask and its answer?")) return;
    try { await post("/api/asks", { action: "remove", id: +b.dataset.remove }); await changed(); }
    catch (err) { toast(`Couldn't remove: ${err.message}`, true); }
  });
  panel.querySelectorAll("button[data-move]").forEach(b => b.onclick = async () => {
    try { await post("/api/asks", { action: "move", id: +b.closest(".ask").dataset.id, position: +b.dataset.move }); await changed(); }
    catch (err) { toast(`Couldn't move: ${err.message}`, true); }
  });
  panel.querySelectorAll("button[data-edit]").forEach(b => b.onclick = () => {
    const item = b.closest(".ask"), a = byId[item.dataset.id], id = `e${a.id}`;
    item.innerHTML = askEditForm(a);
    const form = item.querySelector("form"), kind = $(`${id}K`);
    kind.onchange = () => { form.querySelector('[data-for="choice"]').hidden = !ASK_CHOICE.includes(kind.value); form.querySelector('[data-for="video"]').hidden = kind.value !== "video"; };
    form.querySelector("[data-cancel]").onclick = () => reopen();
    $(`${id}L`).focus();
    form.onsubmit = async ev => {
      ev.preventDefault();
      const body = { action: "edit", id: a.id, label: $(`${id}L`).value, kind: kind.value, hint: $(`${id}H`).value,
        required: form.elements[`${id}R`].value === "1", seconds: +$(`${id}S`).value || undefined,
        options: ASK_CHOICE.includes(kind.value) ? $(`${id}O`).value.split("\n").map(x => x.trim()).filter(Boolean) : undefined };
      try { await post("/api/asks", body); }
      catch (err) {
        const misfit = /doesn't fit/.test(err.message);
        if (!misfit) { toast(err.message, true); return; }
        if (!confirm("The current answer doesn't fit the new kind or choices.\n\nSave anyway and clear the answer?")) return;
        try { await post("/api/asks", { ...body, clear: true }); } catch (e2) { toast(e2.message, true); return; }
      }
      await changed("Ask saved");
    };
  });
  // Video: script, takes, recording
  const pace = item => { const a = byId[item.dataset.id], box = item.querySelector("[data-script]"); if (!box) return;
    const n = wordsOf(box.value), secs = Math.round(n / 130 * 60), el = item.querySelector("[data-pace]");
    el.textContent = n ? `${n} words · about ${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")} spoken at a natural pace` + (a.max_seconds ? ` · limit ${Math.floor(a.max_seconds / 60)}:${String(a.max_seconds % 60).padStart(2, "0")}` : "") : "";
    el.classList.toggle("over", !!a.max_seconds && secs > a.max_seconds); };
  panel.querySelectorAll(".ask").forEach(item => {
    pace(item);
    const box = item.querySelector("[data-script]"); if (!box) return;
    const saveScript = async () => { try { await post("/api/asks", { action: "script", id: +item.dataset.id, script: box.value }); box.defaultValue = box.value; mark(item, "Script saved", "saved"); }
      catch (err) { mark(item, err.message, "bad"); } };
    box.addEventListener("input", () => { pace(item); clearTimeout(timers["s" + item.dataset.id]); timers["s" + item.dataset.id] = setTimeout(saveScript, 900); });
    box.addEventListener("change", () => { clearTimeout(timers["s" + item.dataset.id]); saveScript(); });
  });
  panel.querySelectorAll("input[data-take]").forEach(r => r.onchange = async () => {
    const item = r.closest(".ask"), a = byId[item.dataset.id];
    try { await post("/api/asks", { id: a.id, answer: r.value }); a.answer = r.value; a.done = true; mark(item, "Take chosen", "saved"); recount(); }
    catch (err) { mark(item, err.message, "bad"); }
  });
  panel.querySelectorAll("button[data-vrun]").forEach(b => b.onclick = () => runSkill(b.dataset.vrun, key, b, b.dataset.vid));
  panel.querySelectorAll("button[data-record]").forEach(b => b.onclick = async () => {
    b.disabled = true;
    try { const res = await post("/api/asks/record", { id: +b.dataset.record });
      if (res.remote) { toast("Recorder ready. Open " + res.url + " on your phone."); } else { toast(res.message); }
      await changed(); }
    catch (err) { b.disabled = false; toast(err.message, true); }
  });
  panel.querySelectorAll("button[data-doc]").forEach(b => b.onclick = () => Reader.open(b.dataset.doc));
  // Write with Claude (every unanswered ask), Polish with Claude (one answer), and the suggestions
  const writeAll = $("asksWrite");
  if (writeAll) writeAll.onclick = async () => {
    for (const item of panel.querySelectorAll(".ask")) if (timers[item.dataset.id]) await save(item);  // Claude reads answers from the database
    runSkill("asks-write", key, writeAll);
  };
  panel.querySelectorAll("button[data-polish]").forEach(b => b.onclick = async () => {
    const item = b.closest(".ask");
    if (timers[item.dataset.id]) await save(item);  // Claude reads the answer from the database
    runSkill("ask-answer", key, b, b.dataset.polish);
  });
  panel.querySelectorAll("button[data-use]").forEach(b => b.onclick = async () => {
    const id = +b.dataset.use, before = byId[id].answer ?? "";
    b.disabled = true;
    try { await post("/api/asks", { action: "suggestion", id, use: true }); ASK_UNDO[id] = before; await changed("Using Claude's version");
      if (b.dataset.thenEdit) { const f = $("ask" + id); if (f) { f.focus(); f.setSelectionRange?.(f.value.length, f.value.length); } } }
    catch (err) { b.disabled = false; toast(err.message, true); }
  });
  panel.querySelectorAll("button[data-dismiss]").forEach(b => b.onclick = async () => {
    try { await post("/api/asks", { action: "suggestion", id: +b.dataset.dismiss, use: false }); await changed(); }
    catch (err) { toast(err.message, true); }
  });
  const undo = async (item, btn) => {
    const id = item.dataset.id;
    item.querySelector("[data-ask]").value = ASK_UNDO[id]; delete ASK_UNDO[id]; btn.remove();
    await save(item, "Undone");
  };
  panel.querySelectorAll("button[data-undo]").forEach(b => b.onclick = () => undo(b.closest(".ask"), b));
  // Dictation: recorded here, transcribed on the laptop (POST /api/asks/dictate), added where the cursor was
  panel.querySelectorAll("button[data-dictate]").forEach(b => b.onclick = () => dictate(b.closest(".ask"), b));
  async function dictate(item, btn) {
    if (dictating && !dictating.item.isConnected) {  // its card was redrawn away: throw that recording out
      dictating.cancelled = true; if (dictating.recorder.state !== "inactive") dictating.recorder.stop(); dictating = null;
    }
    if (dictating) { if (dictating.item === item) dictating.recorder.stop(); else toast("Finish the other dictation first.", true); return; }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") { toast("This browser can't record here.", true); return; }
    const field = item.querySelector("[data-ask]");
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch (err) { toast(err.name === "NotAllowedError" ? "The microphone is blocked for this page. Allow it from the address bar, then try again." : `No microphone: ${err.message}`, true); return; }
    const type = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"].find(t => MediaRecorder.isTypeSupported(t));
    const recorder = new MediaRecorder(stream, type ? { mimeType: type } : {});
    const chunks = [], at = field.selectionStart ?? field.value.length, end = field.selectionEnd ?? at, started = Date.now();
    const me = dictating = { item, recorder, cancelled: false };
    const tick = () => { const s = Math.floor((Date.now() - started) / 1000);
      btn.textContent = `● ${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")} · click to stop`; if (s >= 180 && recorder.state === "recording") recorder.stop(); };
    btn.classList.add("live"); tick(); const timer = setInterval(tick, 500);
    mark(item, "Listening. Esc throws it away.");
    const onKey = e => { if (e.key === "Escape") { me.cancelled = true; recorder.stop(); } };
    document.addEventListener("keydown", onKey);
    recorder.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
    recorder.onstop = async () => {
      clearInterval(timer); document.removeEventListener("keydown", onKey); stream.getTracks().forEach(t => t.stop());
      btn.classList.remove("live"); dictating = null;
      if (me.cancelled) { btn.textContent = "🎤 Dictate"; mark(item, "Dictation thrown away"); return; }
      btn.textContent = "Transcribing…"; btn.disabled = true; mark(item, "");
      transcribing++;
      try {
        const mime = (recorder.mimeType || "audio/webm").split(";")[0];
        const res = await fetch("/api/asks/dictate", { method: "POST", headers: { ...Board.HEADERS, "Content-Type": mime }, body: new Blob(chunks, { type: mime }) });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.error || res.statusText);
        if (!data.text) { mark(item, data.message, "bad"); return; }
        const before = field.value, left = before.slice(0, at), right = before.slice(end);
        const pre = left && !/\s$/.test(left) ? " " : "", gap = right && !/^\s/.test(right) ? " " : "";
        field.value = left + pre + data.text + gap + right;
        field.focus(); field.setSelectionRange(left.length + pre.length, left.length + pre.length + data.text.length);
        ASK_UNDO[item.dataset.id] = before;
        if (!item.querySelector("[data-undo]")) {
          const u = document.createElement("button"); u.type = "button"; u.dataset.undo = item.dataset.id; u.textContent = "Undo";
          u.onclick = () => undo(item, u);
          item.querySelector(".meta .sp").before(u);
        }
        await save(item, "Added from your voice · Saved");
      } catch (err) { mark(item, `Couldn't transcribe: ${err.message}`, "bad"); }
      finally { transcribing--; btn.disabled = false; btn.textContent = "🎤 Dictate more"; }
    };
    recorder.start();
  }
  // Add, paste
  const kind = $("nAskKind"); kind.onchange = () => { $("nAskSecRow").hidden = kind.value !== "video"; $("nAskOptRow").hidden = !ASK_CHOICE.includes(kind.value); };
  $("nAskAdd").onclick = async () => {
    const options = $("nAskOpts").value.split("\n").map(x => x.trim()).filter(Boolean);
    try { await post("/api/asks", { action: "add", ...owner, label: $("nAskLabel").value, kind: kind.value, options, hint: $("nAskHint").value.trim(),
      optional: $("nAskOptional").checked, seconds: +$("nAskSec").value || undefined }); await changed(); }
    catch (err) { toast(`Couldn't add: ${err.message}`, true); }
  };
  const paste = async text => {
    try { const res = await post("/api/asks", { action: "paste", ...owner, text }); await changed(res.message); }
    catch (err) { toast(`Couldn't add: ${err.message}`, true); }
  };
  $("pAskAdd").onclick = () => paste($("pAskText").value);
  if ($("asksFromText")) $("asksFromText").onclick = () => paste($("asksFromText").dataset.text);
}

function renderShortlistDetail(s) {
  const [co, coExtra] = splitName(s.company), [role, roleExtra] = splitName(s.role);
  const key = "s" + s.id, open = s.lane !== "skipped";
  const laneLabel = LABEL(s.lane);
  setHead(co, role, [coExtra, roleExtra].filter(Boolean).join(" · "),
    `<span class="chip status">${laneLabel}</span><span class="chip">S${s.id}</span>${s.verdict ? `<span class="chip verdict">${esc(s.verdict.toLowerCase())}</span>` : ""}${fitChip(s)}${locChip(s)}${postingChip(s.url)}`);
  // Moves between lanes sit in the body; ending the posting and the next step sit in the action bar.
  const moves = renderActions(key, s.actions);
  const next = s.lane === "vetted" ? "Run <b>/resume-tailor</b> on this posting. It creates the application, which then moves to Tailored."
    : !open ? "Skipped after shortlisting. Re-vet it if something changed, such as the location rules."
    : "Run <b>/job-vet</b> on this posting. An APPLY verdict moves it to Vetted.";
  $("dBody").innerHTML = `
    <section class="next-card ${open ? "" : "quiet"}"><div class="label">Next step</div><p>${next}</p></section>
    ${asksPanel(s.asks, open && s.asks_text_covered ? "" : s.posting_asks, open, key)}
    <div class="row"><span class="rowlabel">Move to</span><div class="card-actions">${moves}</div></div>
    <dl>
      ${dd("Verdict", esc(s.note))}
      ${dd("Status", esc(s.status))}
      ${dd("Comp", esc(s.comp))}
      ${dd("Location", s.location ? esc(s.location) + (s.country ? ` · ${esc(s.country)}` : "") : "")}
      ${dd("Posting", s.url ? linkify(s.url) : "")}
      ${dd("Sweep", `${esc(s.sweep)} (${esc(s.sweep_date)})` + (s.section ? `<br>${esc(s.section)}` : ""))}
      ${s.also_seen.length ? dd("Also seen", s.also_seen.map(x => `${esc(x.kind)} ${esc(x.ref)} · ${esc(x.seen_date)} · ${esc(x.outcome)}`).join("<br>")) : ""}
    </dl>
    ${askForm(key)}`;
  $("drawer").querySelectorAll("button[data-run]").forEach(b => b.onclick = () => runSkill(b.dataset.run, b.dataset.key, b));
  bindAsk(key);
  bindAsks({ row: s.id }, s.asks, () => openDetail("s" + s.id));
  const row = () => state.shortlist.find(x => x.id === s.id);
  bindActions({
    skip: () => row() && openSkipForm(s.id),
    slApply: () => row() && openSlApplyForm(s.id),
    // The posting stopped taking applications before it was tailored: a skip tagged posting-closed, not a fit call.
    "posting-closed": () => row() && openSkipForm(s.id, "posting-closed", `no longer accepting applications (checked ${todayStr()})`),
    move: async (st, b) => {
      b.disabled = true;
      if (row()) { await moveShortlist(row(), st); } else {
        try { await post(`/api/shortlist/${s.id}`, { status: st }); await load(); } catch (err) { toast(err.message, true); }
      }
      openDetail("s" + s.id);
    },
  });
}

// [value, label, status it sets (null = unchanged)]
const MAIL_KINDS = [["reply", "Reply / question", null], ["screening", "Screening invite", "screening"], ["interview", "Interview invite", "interview"],
  ["offer", "Offer", "offer"], ["rejection", "Rejection", "rejected"]];
function renderAppDetail({ app: a, events, interview, files, asks, asks_text_covered, actions }) {
  const key = "a" + a.id, closed = isClosed(a.status);
  const row = state.apps.find(x => x.id === a.id) || {};  // the board row carries location and practice score
  const [co, coExtra] = splitName(a.company), [role, roleExtra] = splitName(a.role);
  setHead(co, role, [coExtra, roleExtra].filter(Boolean).join(" · "),
    `<span class="chip status">${esc(LABEL(a.status))}</span><span class="chip">#${a.id}</span>${practiceChip(row)}${fitChip(row)}${locChip(row)}${postingChip(a.url)}`);
  const statusOpts = APP_STATUSES.map(s => `<option value="${s}" ${s === a.status ? "selected" : ""}>${esc(LABEL(s))}</option>`).join("");
  const typeOpts = state.eventTypes.map(t => `<option ${t === "note" ? "selected" : ""}>${t}</option>`).join("");

  const due = closed ? null : dueInfo(a.next_due);
  const what = closed ? a.status_detail || "This application is closed." : a.next_action || "No next action set. Add one under Update.";
  const nextCard = `<section class="next-card ${closed || !a.next_action ? "quiet" : due?.card || ""}">
    <div class="label">${closed ? "Closed" : "Next step"}${closed ? "" : dueBadge(a.next_due)}</div>
    <p>${linkify(what)}</p>
    ${PRE_APPLY.includes(a.status) ? `<p class="hint"><b>To apply</b> opens a Claude window that fills in the company's form from your tailored materials (on Jobstreet it uses the generic resume with the tailored cover letter). It stops before submitting; you submit, then click <b>Mark applied</b>.</p>` : ""}
  </section>`;

  const details = `${fileList(files)}<dl>
      ${dd("Status", esc(LABEL(a.status)) + (a.status_detail ? `<br>${esc(a.status_detail)}` : ""))}
      ${dd("Comp", esc(a.comp))}
      ${dd("Location", row.location ? esc(row.location) + (row.country ? ` · ${esc(row.country)}` : "") : "")}
      ${dd("Fit", esc(a.fit))}
      ${dd("Applied", a.applied_on ? `${esc(a.applied_on)} · ${daysBetween(a.applied_on, todayStr())}d ago` : "")}
      ${dd("Last touch", esc(a.last_touch))}
      ${dd("Source", esc(a.source))}
      ${dd("Posting", a.url ? linkify(a.url) : "")}
      ${dd("Materials", a.materials ? a.materials.split(/;\s*/).map(esc).join("<br>") : "")}
    </dl>${askForm(key)}`;
  const history = events.map(e => {
    const long = (e.body || "").length > 260 || (e.body || "").split("\n").length > 4;
    return `<div class="ev"><div class="when"><b>${esc(e.event_date)}${e.date_inferred ? "~" : ""}</b><span class="chip">${esc(e.type)}</span></div>
      <div class="body ${long ? "long" : ""} ${expanded.has(e.id) ? "shown" : ""}">${linkify(e.body)}</div>
      ${long ? `<button type="button" class="more" data-ev="${e.id}">${expanded.has(e.id) ? "Show less" : "Show more"}</button>` : ""}</div>`;
  }).join("") || `<div class="empty">No history yet</div>`;
  const update = `${a.status !== "accepted" && !closed ? `<form id="mailForm"><fieldset><legend>Log an email received</legend>
      ${segmented("mType", "What it is", MAIL_KINDS.map(k => [k[0], k[1]]), "reply")}
      <div class="row"><label for="mDate">Received</label><input type="date" id="mDate" value="${todayStr()}" max="${todayStr()}" required></div>
      <div class="row"><label for="mText">Email</label><textarea id="mText" required placeholder="Paste the email here (sender, what they asked, any dates or numbers)"></textarea></div>
      <div class="row"><label for="mNext">Next action</label><input type="text" id="mNext" placeholder="e.g. Reply with rate by Thu; screening call Fri 10am"></div>
      <div class="row"><label for="mDue">Due</label><input type="date" id="mDue"></div>
      <div class="actions"><button type="submit" data-draft="0">Log email</button><button type="submit" data-draft="1" title="Log it, then open Claude to draft the reply (never sent)">Log + ▶ Draft reply</button></div>
    </fieldset></form>` : ""}
    <form id="editForm">
      <fieldset><legend>Change status or add a note</legend>
        <div class="row"><label for="fStatus">Status</label><select id="fStatus">${statusOpts}</select></div>
        <div class="row"><label for="fDetail">Status detail</label><input type="text" id="fDetail" value="${esc(a.status_detail)}"></div>
        <div class="row"><label for="fNext">Next action</label><input type="text" id="fNext" value="${esc(a.next_action)}"></div>
        <div class="row"><label for="fDue">Due</label><input type="date" id="fDue" value="${esc(a.next_due)}"></div>
        <div class="row"><label for="fType">Log as</label><select id="fType">${typeOpts}</select></div>
        <div class="row"><label for="fNote">Note</label><textarea id="fNote" placeholder="Optional: adds a history line"></textarea></div>
        <div class="actions"><button type="submit">Save changes</button></div>
      </fieldset>
    </form>`;
  const asksHtml = asksPanel(asks, !closed && asks_text_covered ? "" : a.posting_asks, !closed, key), interviewHtml = interviewSection(a, interview);
  const left = row.asks_needed && !closed && row.asks_done < row.asks_needed ? ` <span class="n">${row.asks_done}/${row.asks_needed}</span>` : "";
  const TABS = [["details", "Details", nextCard + details],
    ...(asksHtml ? [["asks", `Asks${left}`, asksHtml]] : []),
    ...(interviewHtml ? [["interview", "Interview", interviewHtml]] : []),
    ["history", `History <span class="n">${events.length}</span>`, history], ["update", "Update", update]];
  $("dBody").innerHTML = `<div class="tabs" role="tablist">${TABS.map(([id, label]) => `<button type="button" role="tab" id="tabBtn-${id}" data-tab="${id}" aria-controls="tab-${id}">${label}</button>`).join("")}</div>
    ${TABS.map(([id, , html]) => `<div id="tab-${id}" role="tabpanel" aria-labelledby="tabBtn-${id}">${html}</div>`).join("")}`;
  renderActions(key, actions);  // Close ▾ left; ⋯, one secondary, one primary right (board_model.actions_for)
  const tabs = [...$("dBody").querySelectorAll("button[data-tab]")];
  const showTab = name => {
    detailTab = name;
    tabs.forEach(x => { const on = x.dataset.tab === name; x.setAttribute("aria-selected", on); x.tabIndex = on ? 0 : -1; });
    $("dBody").querySelectorAll("[role=tabpanel]").forEach(p => p.hidden = p.id !== "tab-" + name);
    const logBtn = $("dFoot").querySelector('[data-act="logEmail"]');
    if (logBtn) logBtn.hidden = name === "update";
  };
  tabs.forEach((b, i) => {
    b.onclick = () => showTab(b.dataset.tab);
    b.onkeydown = e => {
      const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
      if (!step) return;
      const next = tabs[(i + step + tabs.length) % tabs.length];
      showTab(next.dataset.tab); next.focus();
    };
  });
  const want = detailTab;
  showTab(TABS.some(t => t[0] === want) ? want : "details");
  detailTab = want;  // a card without that tab shows Details but keeps your choice for the next card
  $("dBody").querySelectorAll("button.more").forEach(b => b.onclick = () => {
    const id = +b.dataset.ev, open = !expanded.has(id);
    open ? expanded.add(id) : expanded.delete(id);
    b.previousElementSibling.classList.toggle("shown", open);
    b.textContent = open ? "Show less" : "Show more";
  });

  bindActions({
    logEmail: () => { showTab("update"); $("mailForm").scrollIntoView({ block: "start" }); $("mText").focus({ preventScroll: true }); },
    replySent: async (_, b) => {
      b.disabled = true;
      try {
        await post(`/api/app/${a.id}`, { note: `Reply sent ${todayStr()}`, event_type: "contact", date: todayStr(),
          next: "Wait for their response; follow up if silent", due: addDays(5) });
        toast(`Logged reply sent on #${a.id} ${a.company}; follow up ${addDays(5)}`);
        await load(); openDetail("a" + a.id);
      } catch (err) { b.disabled = false; toast(`Couldn't log: ${err.message}`, true); }
    },
    apply: () => openApplyForm(a.id),
    close: status => openCloseForm(a.id, status),
    ghost: async (_, b) => {
      b.disabled = true;
      const days = a.stale?.days ?? daysBetween(a.last_touch, todayStr());
      try {
        await post(`/api/app/${a.id}`, { status: "ghosted", date: todayStr(), detail: `no reply in ${days} days` });
        toast(`#${a.id} ${a.company} closed as ghosted. Drag it back to undo.`);
        await load(); openDetail("a" + a.id);
      } catch (err) { b.disabled = false; toast(`Couldn't close: ${err.message}`, true); }
    },
    retry: (id, b) => practiceAction("retry", id, b),
    delete: (id, b) => practiceAction("delete", id, b),
  });
  $("drawer").querySelectorAll("button[data-run]").forEach(b => b.onclick = () => runSkill(b.dataset.run, b.dataset.key, b));
  bindAsk(key);
  bindAsks({ app: a.id }, asks, () => openDetail("a" + a.id));
  $("dBody").querySelectorAll("button[data-doc]").forEach(b => b.onclick = () => Reader.open(b.dataset.doc));
  $("dBody").querySelectorAll("select.reading").forEach(s => s.onchange = () => Reader.setReading(s));
  if ($("mailForm")) {
    $("mailForm").onsubmit = async ev => {
      ev.preventDefault();
      const draft = ev.submitter?.dataset.draft === "1";
      const kind = MAIL_KINDS.find(k => k[0] === $("mailForm").elements.mType.value);
      const text = $("mText").value.trim(); if (!text) return;
      const body = { note: `Email received (${kind[1].toLowerCase()}):
${text}`, event_type: "contact", date: $("mDate").value };
      if (kind[2] && kind[2] !== a.status) body.status = kind[2];
      if ($("mNext").value.trim()) body.next = $("mNext").value.trim();
      if ($("mDue").value) body.due = $("mDue").value;
      if (kind[2] === "rejected") body.detail = `rejection email ${$("mDate").value}`;
      document.querySelectorAll("#mailForm button").forEach(b => b.disabled = true);
      try {
        await post(`/api/app/${a.id}`, body);
        toast(`Logged email on #${a.id} ${a.company}` + (kind[2] && kind[2] !== a.status ? `, now ${kind[2]}` : ""));
        document.activeElement.blur();
        await load();
        if (draft) await runSkill("draft-reply", "a" + a.id);
        openDetail("a" + a.id);
      } catch (err) {
        document.querySelectorAll("#mailForm button").forEach(b => b.disabled = false);
        toast(`Couldn't log the email: ${err.message}`, true);
      }
    };
  }
  $("editForm").onsubmit = async ev => {
    ev.preventDefault();
    const body = {};
    const st = $("fStatus").value, det = $("fDetail").value, nx = $("fNext").value, du = $("fDue").value;
    if (st !== a.status) body.status = st;
    if (det !== (a.status_detail || "")) body.detail = det;
    if (nx !== (a.next_action || "")) body.next = nx;
    if (du !== (a.next_due || "")) body.due = du;
    const note = $("fNote").value.trim();
    if (note) { body.note = note; body.event_type = $("fType").value; }
    if (!Object.keys(body).length) { toast("No changes"); return; }
    try {
      await post(`/api/app/${a.id}`, body);
      toast(`Saved #${a.id} ${a.company}`);
      document.activeElement.blur();
      await load(); openDetail("a" + a.id);
    } catch (err) { toast(`Couldn't save: ${err.message}`, true); }
  };
}

// ---- DB -> UI sync ----
function online(up) {
  $("dot").className = up ? "dot" : "dot off";
  $("sync").title = up ? "Live · synced " + new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "Server offline";
  $("syncText").textContent = up ? "" : "Server offline — run board.py";
}
async function poll() {
  try {
    const { version } = await (await fetch("/api/version", { cache: "no-store" })).json();
    online(true);
    if (!busy && version !== state.version) await load(true);
  } catch {
    online(false);
  }
}
load().then(() => { poll(); setInterval(poll, 2000); }).catch(() => online(false));
