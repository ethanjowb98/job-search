"use strict";
// The Profile page: first-run setup (resume drop, check details, rules) and the profile/settings view.
// State is the server's profile (GET /api/profile). Each settings section edits a copy and saves as a whole.
const { $, esc, post, HEADERS } = Board;
const q = (sel, root = document) => root.querySelector(sel);
const qa = (sel, root = document) => [...root.querySelectorAll(sel)];
const MAX_FILE = 5 * 1024 * 1024, MAX_PHOTO = 2 * 1024 * 1024;
const SETUP_LABEL = { remote: "Remote", hybrid: "Hybrid", onsite: "On-site", relocation: "Relocation abroad", any: "Any setup" };
const KIND_LABEL = { min: "Minimum", median: "Market median", none: "No floor" };

let state = null;     // what the server has
let draft = null;     // the section values being edited: {personal, rules, answers, prefs}
let dirty = new Set();

function toast(msg, err = false) {
  const t = $("toast");
  t.innerHTML = `<span class="toast${err ? " err" : ""}">${esc(msg)}</span>`;
  clearTimeout(toast.h); toast.h = setTimeout(() => t.innerHTML = "", err ? 5000 : 2600);
}
const copy = o => JSON.parse(JSON.stringify(o));
const fmt = n => n == null || n === "" ? "" : Number(n).toLocaleString("en-US");

// ---------------------------------------------------------------- binding fields <-> draft

function fill(root) {
  for (const el of qa("[data-k]", root)) {
    const [s, k] = el.dataset.k.split(".");
    const v = draft[s][k];
    if (el.getAttribute("role") === "switch") el.setAttribute("aria-checked", String(!!v));
    else el.value = v ?? "";
  }
}
function read(el) {
  return el.getAttribute("role") === "switch" ? el.getAttribute("aria-checked") === "true" : el.value.trim();
}
document.addEventListener("input", e => {
  const el = e.target.closest("[data-k]"); if (!el) return;
  const [s, k] = el.dataset.k.split("."); draft[s][k] = read(el); mark(s);
});
document.addEventListener("change", e => {
  const el = e.target.closest("select[data-k]"); if (!el) return;
  const [s, k] = el.dataset.k.split("."); draft[s][k] = read(el); mark(s);
});
document.addEventListener("click", e => {
  const el = e.target.closest('[role="switch"][data-k]'); if (!el) return;
  el.setAttribute("aria-checked", String(el.getAttribute("aria-checked") !== "true"));
  const [s, k] = el.dataset.k.split("."); draft[s][k] = read(el); mark(s);
});
function mark(section) { dirty.add(section); }
addEventListener("beforeunload", e => { if (dirty.size) { e.preventDefault(); e.returnValue = ""; } });

// ---------------------------------------------------------------- lists: chips, pay rules, setup order

function chips(box) {
  const key = box.dataset.list, bad = "bad" in box.dataset;
  const items = draft.rules[key];
  box.innerHTML = items.map((t, i) => `<span class="chip${bad ? " bad" : ""}">${esc(t)}<button class="btn ghost icon sm" data-rm="${i}" aria-label="Remove ${esc(t)}"><svg class="i sm"><use href="#x"/></svg></button></span>`).join("")
    + `<input class="input" style="width:170px" placeholder="Add…" aria-label="Add to this list">`;
  const add = box.lastElementChild;
  add.onkeydown = e => {
    if (e.key !== "Enter") return; e.preventDefault();
    const v = add.value.trim(); if (!v) return;
    items.push(v); mark("rules"); chips(box); box.lastElementChild.focus();
  };
  qa("[data-rm]", box).forEach(b => b.onclick = () => { items.splice(+b.dataset.rm, 1); mark("rules"); chips(box); });
}

function ruleRow(r, i) {
  const opts = (map, sel) => Object.entries(map).map(([v, l]) => `<option value="${v}"${v === sel ? " selected" : ""}>${l}</option>`).join("");
  const amount = r.kind === "min"
    ? `<input class="input num" inputmode="numeric" value="${fmt(r.amount)}" data-f="amount" aria-label="Amount">`
    : `<span class="muted">${r.kind === "median" ? "Local median" : "Waived"}</span>`;
  const tol = r.kind === "none" ? `<span class="muted">n/a</span>`
    : `<input class="input num" inputmode="numeric" value="${fmt(r.tolerance)}" data-f="tolerance" aria-label="Tolerance">`;
  return `<div class="trow rule" role="row" data-i="${i}">
    <span role="cell"><button class="grip" title="Drag, or focus and press ↑ ↓" aria-label="Reorder rule ${i + 1}">⠿</button>
      <select class="select" data-f="setup" aria-label="Work setup">${opts(SETUP_LABEL, r.setup)}</select>
      <input class="input" data-f="detail" value="${esc(r.detail)}" placeholder="Narrow it down (optional)" aria-label="Narrow by shift, place or role type"></span>
    <span role="cell" data-label="Rule"><select class="select" data-f="kind" aria-label="Rule type">${opts(KIND_LABEL, r.kind)}</select></span>
    <span role="cell" data-label="Amount (PHP/month)">${amount}</span>
    <span role="cell" data-label="Tolerance (PHP)">${tol}</span>
    <span role="cell"><button class="btn danger icon sm" data-del aria-label="Delete rule ${i + 1}"><svg class="i"><use href="#x"/></svg></button></span></div>`;
}
function rules() {
  const box = $("rules");
  box.innerHTML = `<div class="trow thead" role="row"><span role="columnheader">When the job is…</span><span role="columnheader">Rule</span><span role="columnheader">Amount (PHP/month)</span><span role="columnheader">Tolerance (PHP)</span><span role="columnheader"><span class="visually-hidden">Actions</span></span></div>`
    + draft.rules.comp.map(ruleRow).join("");
}
$("rules").addEventListener("input", e => {
  const el = e.target.closest("[data-f]"); if (!el) return;
  const r = draft.rules.comp[+el.closest(".rule").dataset.i];
  r[el.dataset.f] = el.dataset.f === "amount" || el.dataset.f === "tolerance" ? el.value.replace(/[^\d.]/g, "") : el.value;
  mark("rules");
});
$("rules").addEventListener("change", e => {
  const el = e.target.closest("select[data-f]"); if (!el) return;
  const r = draft.rules.comp[+el.closest(".rule").dataset.i];
  r[el.dataset.f] = el.value;
  if (el.dataset.f === "kind") { if (r.kind !== "min") r.amount = null; if (r.kind === "none") r.tolerance = 0; rules(); }
  mark("rules");
});
$("rules").addEventListener("click", e => {
  const del = e.target.closest("[data-del]"); if (!del) return;
  draft.rules.comp.splice(+del.closest(".rule").dataset.i, 1); mark("rules"); rules();
});
$("addRule").onclick = () => {
  draft.rules.comp.push({ setup: "remote", detail: "", kind: "min", amount: null, tolerance: 0 });
  mark("rules"); rules(); q(".rule:last-child [data-f=setup]", $("rules")).focus();
};

const SETUP_ORDER = { remote: "Remote", hybrid: "Hybrid, in the Philippines", onsite: "On-site, in the Philippines" };
function prefs() {
  $("prefs").innerHTML = draft.rules.setups.map((s, i) => `<li class="rule" data-i="${i}"><span class="row"><button class="grip" title="Drag, or focus and press ↑ ↓" aria-label="Reorder ${esc(SETUP_ORDER[s])}">⠿</button><span>${i + 1}. ${esc(SETUP_ORDER[s])}</span></span></li>`).join("");
}

// Reordering: drag by the grip, or focus the grip and press ↑ ↓. The same code serves both lists.
function reorder(list, items, rerender, label) {
  const apply = (from, to) => {
    const [x] = items.splice(from, 1); items.splice(to, 0, x); mark("rules"); rerender();
    const g = qa(".rule .grip", list)[to]; g && g.focus();
    $("live").textContent = `${label(x)} moved to position ${to + 1} of ${items.length}`;
  };
  list.addEventListener("keydown", e => {
    const g = e.target.closest(".grip"); if (!g || !/^Arrow(Up|Down)$/.test(e.key)) return;
    e.preventDefault();
    const i = +g.closest(".rule").dataset.i, j = i + (e.key === "ArrowUp" ? -1 : 1);
    if (j >= 0 && j < items.length) apply(i, j);
  });
  let from = null;
  list.addEventListener("pointerdown", e => { const r = e.target.closest(".rule"); if (r) r.draggable = !!e.target.closest(".grip"); });
  list.addEventListener("dragstart", e => { from = +e.target.closest(".rule").dataset.i; e.target.closest(".rule").classList.add("dragging"); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", ""); });
  list.addEventListener("dragover", e => {
    const r = e.target.closest(".rule"); if (from === null || !r) return; e.preventDefault();
    qa(".over-top,.over-bot", list).forEach(x => x.classList.remove("over-top", "over-bot"));
    r.classList.add(e.offsetY < r.offsetHeight / 2 ? "over-top" : "over-bot");
  });
  list.addEventListener("drop", e => {
    const r = e.target.closest(".rule"); if (from === null || !r) return; e.preventDefault();
    let to = +r.dataset.i + (e.offsetY < r.offsetHeight / 2 ? 0 : 1);
    if (from < to) to--;
    if (to !== from) apply(from, to);
  });
  list.addEventListener("dragend", () => { from = null; qa(".dragging,.over-top,.over-bot", list).forEach(x => x.classList.remove("dragging", "over-top", "over-bot")); qa(".rule", list).forEach(x => x.draggable = false); });
}
reorder($("rules"), { get length() { return draft.rules.comp.length; }, splice: (...a) => draft.rules.comp.splice(...a) }, rules, r => SETUP_LABEL[r.setup]);
reorder($("prefs"), { get length() { return draft.rules.setups.length; }, splice: (...a) => draft.rules.setups.splice(...a) }, prefs, s => SETUP_ORDER[s]);

// ---------------------------------------------------------------- upload with progress

function upload(url, file, headers, onProgress) {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("POST", url);
    for (const [k, v] of Object.entries({ "X-Board": "1", ...headers })) x.setRequestHeader(k, v);
    x.upload.onprogress = e => e.lengthComputable && onProgress(Math.round(100 * e.loaded / e.total));
    x.onload = () => { let d = {}; try { d = JSON.parse(x.responseText); } catch {} x.status < 300 ? resolve(d) : reject(new Error(d.error || x.statusText)); };
    x.onerror = () => reject(new Error("Couldn't reach the board. Is it running?"));
    x.send(file);
  });
}
const sendResume = (file, onProgress) => upload("/api/profile/resume", file, { "X-Filename": encodeURIComponent(file.name), "Content-Type": "application/octet-stream" }, onProgress);

// ---------------------------------------------------------------- onboarding

let found = null;
function obStep(n, focus = true) {
  [1, 2, 3].forEach(i => {
    $("step" + i).hidden = i !== n;
    const li = $("st" + i); li.classList.toggle("done", i < n);
    i === n ? li.setAttribute("aria-current", "step") : li.removeAttribute("aria-current");
  });
  if (focus) q("h1", $("step" + n)).focus();
}
function obFail(msg) { const e = $("drop-err"); e.hidden = !msg; q("span", e).textContent = msg || ""; $("go1").disabled = true; }
async function obTake(file) {
  obFail("");
  if (!file) return;
  if (!/\.(pdf|docx|md|txt)$/i.test(file.name)) return obFail("That file type isn't supported. Use PDF, DOCX, Markdown or text.");
  if (file.size > MAX_FILE) return obFail("That file is over 5 MB. Export a smaller copy and try again.");
  $("filecard").hidden = false; $("fname").textContent = file.name; $("go1").disabled = true; $("fstat").textContent = "Uploading…";
  const bar = q("[role=progressbar]", $("filecard"));
  try {
    const r = await sendResume(file, p => { $("fbar").style.width = p + "%"; bar.setAttribute("aria-valuenow", p); });
    $("fbar").style.width = "100%"; found = r; state = r.profile;
    const names = Object.keys(r.fields);
    $("fstat").textContent = names.length ? `Done. Found: ${names.join(", ")}.` : "Saved, but nothing could be read from it.";
    $("go1").disabled = false;
  } catch (err) { $("filecard").hidden = true; obFail(err.message); }
}
const drop = $("drop");
["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", e => obTake(e.dataTransfer.files[0]));
$("file").onchange = e => obTake(e.target.files[0]);
$("fremove").onclick = async () => {
  $("filecard").hidden = true; $("file").value = ""; $("go1").disabled = true; $("fbar").style.width = 0; found = null;
  try { state = await post("/api/profile/resume/remove"); } catch {}
};
function toReview() {
  if (found) {
    Object.assign(draft.personal, found.fields);
    qa("[data-check]", $("step2")).forEach(el => el.hidden = !found.check.includes(el.dataset.check));
    const n = $("ob-note"); n.hidden = !found.note; n.textContent = found.note;
  }
  fill($("onboard")); obStep(2);
}
$("go1").onclick = toReview; $("skip").onclick = toReview;
$("back2").onclick = () => obStep(1);
$("go2").onclick = () => obStep(3);
$("back3").onclick = () => obStep(2);
$("go3").onclick = async () => {
  try {
    state = await post("/api/profile", { finish: true, sections: { personal: draft.personal, rules: { roles: draft.rules.roles, home: draft.rules.home }, answers: { start: draft.answers.start } } });
    dirty.clear(); location.hash = ""; start();
  } catch (err) {
    const msg = err.message, onStep2 = /^(Email|Years)/.test(msg);
    if (onStep2) obStep(2);
    const e = $(onStep2 ? "ob-err" : "ob-err3"); e.hidden = false; e.textContent = msg;
  }
};

// ---------------------------------------------------------------- profile and settings

function head() {
  const p = state.personal;
  $("pf-title").textContent = p.name || "Your profile";
  $("pf-sub").textContent = [p.headline, p.location].filter(Boolean).join(" · ") || "Add your details under Personal details";
  $("initials").textContent = (p.name || "?").split(/\s+/).map(w => w[0]).slice(0, 2).join("").toUpperCase();
  $("pf-pct").textContent = `Profile ${state.completeness}% complete`;
  $("pf-bar").style.width = state.completeness + "%";
  q("[role=progressbar]", q(".meter")).setAttribute("aria-valuenow", state.completeness);
  const has = !!state.meta.photo;
  $("pimg").hidden = !has; $("initials").hidden = has; $("premove").hidden = !has;
  if (has) $("pimg").src = "/api/profile/photo?v=" + Date.now();
}
function resumeCard() {
  const r = state.meta.resume;
  $("r-name").textContent = r ? r.name : "No resume yet";
  $("r-sub").textContent = r ? `Saved ${r.saved} · ${Math.max(1, Math.round(r.size / 1024))} KB` : "PDF, DOCX, Markdown or text · up to 5 MB";
  $("r-replace").textContent = r ? "Replace" : "Upload"; $("r-remove").hidden = !r;
}
function showSection(name) {
  qa(".snav button").forEach(b => b.setAttribute("aria-selected", String(b.dataset.g === name)));
  qa(".sgroup").forEach(g => g.hidden = g.id !== "g-" + name);
}
qa(".snav button").forEach(b => {
  b.onclick = () => showSection(b.dataset.g);
  b.onkeydown = e => { // arrow keys move between tabs
    if (!/^Arrow(Up|Down|Left|Right)$/.test(e.key)) return;
    const tabs = qa(".snav button"), j = (tabs.indexOf(b) + (/Up|Left/.test(e.key) ? -1 : 1) + tabs.length) % tabs.length;
    e.preventDefault(); tabs[j].focus(); showSection(tabs[j].dataset.g);
  };
});

function sectionError(s, msg) { const e = q(`[data-err=${s}]`); e.hidden = !msg; e.textContent = msg || ""; }
qa("[data-save]").forEach(b => b.onclick = async () => {
  const s = b.dataset.save; sectionError(s, "");
  try {
    state = await post("/api/profile", { sections: { [s]: draft[s] } });
    draft[s] = copy(state[s]); dirty.delete(s); render(); applyPrefs();
    toast(`Saved: ${{ personal: "personal details", rules: "search rules", answers: "application answers", prefs: "app preferences" }[s]}`);
  } catch (err) { sectionError(s, err.message); toast("Couldn't save: " + err.message, true); }
});
qa("[data-discard]").forEach(b => b.onclick = () => {
  const s = b.dataset.discard; draft[s] = copy(state[s]); dirty.delete(s); sectionError(s, ""); render();
});

// resume tab
$("r-replace").onclick = () => $("rfile").click();
$("rfile").onchange = async e => {
  const f = e.target.files[0]; if (!f) return;
  const err = $("r-err"); err.hidden = true; $("r-found").hidden = true;
  if (!/\.(pdf|docx|md|txt)$/i.test(f.name)) { err.hidden = false; err.textContent = "That file type isn't supported. Use PDF, DOCX, Markdown or text."; return; }
  if (f.size > MAX_FILE) { err.hidden = false; err.textContent = "That file is over 5 MB."; return; }
  $("r-barwrap").hidden = false;
  try {
    found = await sendResume(f, p => { $("r-bar").style.width = p + "%"; $("r-barwrap").setAttribute("aria-valuenow", p); });
    state = found.profile; head(); resumeCard();
    const names = Object.keys(found.fields);
    $("r-found").hidden = !(names.length || found.note);
    $("r-found-text").textContent = names.length ? `Found: ${names.join(", ")}. Nothing in your profile has changed yet.` : found.note;
    $("r-fill").hidden = !names.length;
    toast("Resume saved");
  } catch (e2) { err.hidden = false; err.textContent = e2.message; }
  $("r-barwrap").hidden = true; $("r-bar").style.width = 0; e.target.value = "";
};
$("r-fill").onclick = () => { Object.assign(draft.personal, found.fields); mark("personal"); fill($("profile")); showSection("personal"); toast("Filled in. Review it, then Save changes."); };
$("r-remove").onclick = async () => { state = await post("/api/profile/resume/remove"); head(); resumeCard(); $("r-found").hidden = true; toast("Resume removed"); };

// photo
$("avatar").onclick = () => $("pfile").click();
$("pfile").onchange = async e => {
  const f = e.target.files[0], err = $("perr"); err.hidden = true; if (!f) return;
  const fail = m => { err.textContent = m; err.hidden = false; };
  if (!/^image\/(png|jpeg|webp)$/.test(f.type)) return fail("Use a PNG, JPG or WebP image.");
  if (f.size > MAX_PHOTO) return fail("That image is over 2 MB.");
  try { state = await upload("/api/profile/photo", f, { "Content-Type": f.type }, () => {}); head(); } catch (x) { fail(x.message); }
  e.target.value = "";
};
$("premove").onclick = async () => { state = await post("/api/profile/photo/remove"); head(); $("avatar").focus(); };

// preferences, data
function applyPrefs() { document.documentElement.toggleAttribute("data-reduce", !!state.prefs.reduce_motion); }
qa("#theme button").forEach(b => b.onclick = () => {
  const v = b.dataset.theme; Board.store.set("theme", v);
  v ? document.documentElement.dataset.theme = v : delete document.documentElement.dataset.theme;
  qa("#theme button").forEach(x => x.setAttribute("aria-pressed", String(x === b)));
});
$("reset").onclick = () => { $("reset-confirm").hidden = false; $("reset-no").focus(); };
$("reset-no").onclick = () => { $("reset-confirm").hidden = true; $("reset").focus(); };
$("reset-yes").onclick = async () => {
  state = await post("/api/profile/reset"); dirty.clear(); $("reset-confirm").hidden = true; start();
};

function render() {
  fill($("profile")); chips_all(); rules(); prefs(); head(); resumeCard();
}
function chips_all() { qa("[data-list]").forEach(chips); }

function start() {
  draft = { personal: copy(state.personal), rules: copy(state.rules), answers: copy(state.answers), prefs: copy(state.prefs) };
  const t = Board.store.get("theme") || "";
  qa("#theme button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.theme === t)));
  applyPrefs();
  $("onboard").hidden = state.meta.onboarded; $("profile").hidden = !state.meta.onboarded;
  if (state.meta.onboarded) { render(); showSection(qa(".snav button").some(b => b.dataset.g === location.hash.slice(1)) ? location.hash.slice(1) : "resume"); }
  else { fill($("onboard")); obStep(1, false); }
}

fetch("/api/profile", { cache: "no-store" }).then(r => r.json()).then(p => { state = p; start(); })
  .catch(() => toast("Couldn't load the profile. Is the board running?", true));
