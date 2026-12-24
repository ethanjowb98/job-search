"use strict";
// The header's one bar for narrowing the board: typed text searches the cards, and the list under it holds
// the filters (collapsible groups; typing also finds options). Picked options show as chips in the bar.
// Choices within a group widen the results; different groups narrow them.
const Finder = (() => {
  const { $ } = Board;
  const store = { get: k => Board.store.json(k), set: (k, v) => Board.store.json(k, v) };
  const CHIPS = 2;  // more picks than this collapse into "+N", so the header stays on one row
  const NONE = "Not stated";
  const SETUP_LABEL = { remote: "Remote", hybrid: "Hybrid", "on-site": "On-site" };
  // How long a shortlist card has been listed (days since its sweep). Applications have no listing date, so this filter skips them.
  const AGE_BUCKETS = ["Today", "1–3 days", "4–7 days", "8–14 days", "15+ days"];
  function ageBucket(x) {
    if (!x.sweep_date) return NONE;
    const d = daysBetween(x.sweep_date, todayStr());
    return d <= 0 ? AGE_BUCKETS[0] : d <= 3 ? AGE_BUCKETS[1] : d <= 7 ? AGE_BUCKETS[2] : d <= 14 ? AGE_BUCKETS[3] : AGE_BUCKETS[4];
  }
  // Follow-up: applications in a watched status (model.STALE) by how quiet they've gone. Everything else is "Not in flight".
  const FOLLOW = { stale: "Stale", ghost: "Likely ghosted", fresh: "Active" }, IDLE = "Not in flight";
  const follow = x => "lane" in x || !STALE_STATUSES.includes(x.status) ? IDLE : x.stale ? FOLLOW[x.stale.level] : FOLLOW.fresh;
  const GROUPS = {
    fLoc: { label: "Location", values: x => x.countries?.length ? x.countries : [NONE] },
    fSetup: { label: "Work setup", values: x => x.setup?.length ? x.setup : [NONE], order: ["remote", "hybrid", "on-site", NONE], name: v => SETUP_LABEL[v] || v },
    fFollow: { label: "Follow-up", values: x => [follow(x)], order: [FOLLOW.ghost, FOLLOW.stale, FOLLOW.fresh, IDLE] },
    fAge: { label: "Listed", values: x => [ageBucket(x)], order: [...AGE_BUCKETS, NONE], skip: x => !("lane" in x) },
  };
  for (const id in GROUPS) GROUPS[id].picked = new Set(store.get(id) || []);
  const nameOf = (g, v) => g.name ? g.name(v) : v;

  const input = $("q"), pop = $("fPop"), chips = $("fChips"), toggle = $("fToggle");
  let showClosed = Board.store.get("showClosed") === "1", unfolded = new Set(store.get("filterOpen") || ["fLoc"]);
  let rows = [], items = [], at = -1, drawn = "", changed = () => {};

  const query = () => input.value.trim().toLowerCase();
  const passGroup = (g, x) => !g.picked.size || g.skip?.(x) || g.values(x).some(v => g.picked.has(v));
  const pass = x => Object.values(GROUPS).every(g => passGroup(g, x));
  const narrowed = () => !!query() || Object.values(GROUPS).some(g => g.picked.size);

  // A group's options, each with how many cards it would show given the other groups' picks.
  function options(id) {
    const g = GROUPS[id], counts = new Map();
    for (const x of rows) {
      if (g.skip?.(x)) continue;
      const others = Object.values(GROUPS).every(o => o === g || passGroup(o, x));
      g.values(x).forEach(v => counts.set(v, (counts.get(v) || 0) + (others ? 1 : 0)));
    }
    g.picked.forEach(v => counts.has(v) || counts.set(v, 0));  // keep a picked value listed even at 0
    return [...counts.keys()].sort((a, b) => g.order
      ? g.order.indexOf(a) - g.order.indexOf(b)
      : (a === NONE) - (b === NONE) || counts.get(b) - counts.get(a) || a.localeCompare(b))
      .map(v => ({ type: "option", group: id, value: v, label: nameOf(g, v), count: counts.get(v) }));
  }

  // The list's rows, top to bottom.
  function build() {
    const q = query(), list = [];
    if (q) {
      list.push({ type: "text" });
      let found = 0;
      for (const id in GROUPS) {
        const hits = options(id).filter(o => o.label.toLowerCase().includes(q));
        if (hits.length) list.push({ type: "title", group: id }, ...hits);
        found += hits.length;
      }
      if (!found) list.push({ type: "none" });
    } else {
      for (const id in GROUPS) {
        list.push({ type: "group", group: id });
        if (unfolded.has(id)) list.push(...options(id));
      }
      list.push({ type: "closed" });
    }
    return list;
  }

  const PICKABLE = new Set(["text", "group", "option", "closed"]);
  const keyOf = item => item ? [item.type, item.group, item.value].join("|") : "";
  const box = on => `<span class="f-box" aria-hidden="true">${on ? "☑" : "☐"}</span>`;
  function html(item, i) {
    const g = GROUPS[item.group];
    if (item.type === "title") return `<div class="f-title" role="presentation">${esc(g.label)}</div>`;
    if (item.type === "none") return `<div class="empty" role="presentation">No filters match</div>`;
    const on = item.type === "option" ? g.picked.has(item.value) : item.type === "closed" ? showClosed : false;
    const body = item.type === "text" ? `Search cards for “${esc(input.value.trim())}”<span class="n">⏎</span>`
      : item.type === "group" ? `<span class="f-box" aria-hidden="true">${unfolded.has(item.group) ? "▾" : "▸"}</span>${esc(g.label)}${g.picked.size ? ` <span class="f-count">(${g.picked.size})</span>` : ""}`
      : item.type === "closed" ? `${box(on)}Show closed`
      : `${box(on)}${esc(item.label)}<span class="n">${item.count}</span>`;
    const state = item.type === "group" ? `aria-expanded="${unfolded.has(item.group)}"` : `aria-selected="${on}"`;
    return `<div class="f-item f-${item.type}${i === at ? " at" : ""}${item.count === 0 ? " zero" : ""}" id="fItem${i}" data-i="${i}" role="option" ${state}>${body}</div>`;
  }

  function drawList() {
    if (pop.hidden) return;
    const was = keyOf(items[at]);
    items = build();
    at = was ? items.findIndex(item => keyOf(item) === was) : -1;
    const next = items.map(html).join("");
    if (next !== drawn) pop.innerHTML = drawn = next;  // don't rebuild under the cursor
    point(at);
  }
  function point(i) {
    at = i;
    pop.querySelectorAll(".f-item.at").forEach(e => e.classList.remove("at"));
    const row = at >= 0 ? $("fItem" + at) : null;
    row?.classList.add("at");
    row ? input.setAttribute("aria-activedescendant", row.id) : input.removeAttribute("aria-activedescendant");
  }
  function move(step) {
    let i = at;
    for (let n = 0; n < items.length; n++) {
      i = (i + step + items.length) % items.length;
      if (i < 0) i = items.length - 1;
      if (PICKABLE.has(items[i].type)) { point(i); $("fItem" + i).scrollIntoView({ block: "nearest" }); return; }
    }
  }

  function drawChips() {
    const picks = Object.entries(GROUPS).flatMap(([id, g]) => [...g.picked].map(v => ({ id, v,
      label: v === NONE ? `${g.label}: ${NONE}` : nameOf(g, v) })));
    chips.innerHTML = picks.slice(0, CHIPS).map(p => `<span class="f-chip"><span>${esc(p.label)}</span><button type="button" data-group="${p.id}" data-value="${esc(p.v)}" aria-label="Remove filter ${esc(p.label)}">✕</button></span>`).join("")
      + (picks.length > CHIPS ? `<button type="button" class="f-more" title="${esc(picks.slice(CHIPS).map(p => p.label).join(", "))}">+${picks.length - CHIPS}</button>` : "");
    input.placeholder = picks.length ? "Search or filter…" : "Search or filter company, role, note…  ( / )";
  }

  function open() {
    if (!pop.hidden) return;
    pop.hidden = false; at = -1; drawn = "";
    input.setAttribute("aria-expanded", "true");
    drawList();
  }
  function shut() {
    pop.hidden = true; at = -1;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }
  // Redraws the board, which calls update() with the rows again.
  function apply() { drawChips(); changed(); drawList(); }
  function setPick(id, value, on) {
    const g = GROUPS[id];
    on ? g.picked.add(value) : g.picked.delete(value);
    store.set(id, [...g.picked]);
  }
  function choose(item) {
    if (item.type === "text") return shut();
    if (item.type === "group") {
      unfolded.has(item.group) ? unfolded.delete(item.group) : unfolded.add(item.group);
      store.set("filterOpen", [...unfolded]);
      return drawList();
    }
    if (item.type === "closed") {
      showClosed = !showClosed;
      Board.store.set("showClosed", showClosed ? "1" : "0");
      return apply();
    }
    if (item.type !== "option") return;
    setPick(item.group, item.value, !GROUPS[item.group].picked.has(item.value));
    // Picked from a search: the typed text was for finding the option, so it goes.
    if (query()) { input.value = ""; at = -1; }
    apply();
  }
  function clear() {
    input.value = "";
    for (const id in GROUPS) { GROUPS[id].picked.clear(); store.set(id, []); }
    at = -1;
    apply();
  }

  input.addEventListener("input", () => { open(); at = -1; changed(); drawList(); });
  input.addEventListener("click", open);
  input.addEventListener("keydown", e => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (pop.hidden) open(); else move(e.key === "ArrowDown" ? 1 : -1);
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (pop.hidden) open(); else at >= 0 ? choose(items[at]) : shut();
    } else if (e.key === "Escape") {
      e.preventDefault();  // keeps the side panel open
      pop.hidden ? input.blur() : shut();
    } else if (e.key === "Backspace" && !input.value) {
      const last = Object.entries(GROUPS).flatMap(([id, g]) => [...g.picked].map(v => [id, v])).at(-1);
      if (last) { setPick(...last, false); apply(); }
    }
  });
  toggle.onclick = () => { if (pop.hidden) { input.focus(); open(); } else shut(); };
  // Clicks inside the finder keep the cursor in the box.
  $("finder").addEventListener("mousedown", e => { if (e.target !== input) e.preventDefault(); });
  pop.addEventListener("click", e => {
    const row = e.target.closest(".f-item");
    if (row) { input.focus(); choose(items[+row.dataset.i]); }
  });
  chips.addEventListener("click", e => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.classList.contains("f-more")) { input.focus(); return open(); }
    setPick(b.dataset.group, b.dataset.value, false);
    apply();
  });
  $("finder").addEventListener("focusout", e => { if (!$("finder").contains(e.relatedTarget)) shut(); });
  document.addEventListener("pointerdown", e => { if (!$("finder").contains(e.target)) shut(); });
  $("fClear").onclick = clear;
  // "/" jumps to the bar from anywhere that isn't a place to type.
  document.addEventListener("keydown", e => {
    if (e.key !== "/" || e.ctrlKey || e.altKey || e.metaKey || e.defaultPrevented || $("reader").open
      || e.target.closest?.("input, textarea, select, #termBody")) return;
    e.preventDefault();
    input.focus(); open();
  });

  return {
    // Called once by the page's script, whose helpers (esc, the date ones) the bar uses from then on.
    onChange(fn) { changed = fn; drawChips(); },
    text: query,
    showClosed: () => showClosed,
    pass,
    // The rows the counts cover (closed applications only when shown), and how many cards the bar leaves.
    update(visible, matching) {
      rows = visible;
      $("fMatches").hidden = $("fClear").hidden = !narrowed();
      $("fMatches").textContent = `${matching} match`;
      drawList();
    },
  };
})();
