// Focus mode in the reading window: full screen, one section at a time, and everything dimmed except the
// paragraph you are on, which follows your scrolling, the arrow keys, a click, or the voice reading aloud.
// The document's text is never changed: other sections are hidden with a class, and the dimming is two
// panes laid over the window.
// Full screen is the plain version: the whole document, nothing dimmed, every control kept. It works on
// PDFs too, and focus can be entered from it and left again without leaving full screen.
window.Focus = (() => {
  const { $ } = Board;
  const reader = $("reader"), screen = $("rFrame"), body = $("rBody"), frame = body.parentElement, toggle = $("rFocus"), nav = $("rSections"),
    count = $("rSection"), title = $("rSectionName"), previous = $("rPrev"), following = $("rNext"),
    answered = $("rAnswered"), above = $("rShadeTop"), below = $("rShadeBottom"), widener = $("rFull");
  const BLOCKS = "h1, h2, h3, h4, h5, h6, p, li, pre, table, blockquote";
  const LINE = 0.38;     // how far down the window the paragraph you are on sits
  const PREAMBLE = 400;  // characters before the first section heading that make a section of their own
  let on = false, wide = false, ready = false, full = false, level = null, sections = [], at = 0, current = null, held = -1, waiting = 0, fresh = 0;

  // ---- the paragraph you are on ----
  const blocks = () => [...body.querySelectorAll(BLOCKS)]
    .filter(b => !b.parentElement.closest("pre, table, blockquote") && b.getClientRects().length);
  const line = () => body.getBoundingClientRect().top + body.clientHeight * LINE;
  const holder = node => blocks().filter(b => b.contains(node)).pop();
  const onLine = () => { const all = blocks(), y = line(); return all.filter(b => b.getBoundingClientRect().top <= y).pop() || all[0]; };

  function draw() {
    // a text file is one long block, so there is nothing to dim
    const lit = on && ready && current?.isConnected && !current.matches("pre.plain");
    above.hidden = below.hidden = !lit;
    if (!lit) return;
    const outer = frame.getBoundingClientRect(), view = body.getBoundingClientRect(), box = current.getBoundingClientRect();
    let end = box.bottom;
    if (/^H\d$/.test(current.tagName)) {  // a heading is lit together with what it introduces
      const all = blocks(), after = all[all.indexOf(current) + 1];
      if (after) end = after.getBoundingClientRect().bottom;
    }
    const inside = y => Math.min(view.bottom, Math.max(view.top, y));
    const from = inside(box.top - 6), to = inside(end + 6);
    const across = { left: view.left - outer.left + "px", width: body.clientWidth + "px" };
    Object.assign(above.style, across, { top: view.top - outer.top + "px", height: from - view.top + "px" });
    Object.assign(below.style, across, { top: to - outer.top + "px", height: view.bottom - to + "px" });
  }
  function light(block) {  // stays on this block until you scroll
    current = block || null;
    held = body.scrollTop;
    draw();
  }
  function go(block) {
    if (block) body.scrollTop += block.getBoundingClientRect().top - line() + 12;
    light(block);
  }
  function step(by) {
    const all = blocks(), i = all.indexOf(current?.isConnected ? current : onLine());
    go(all[Math.max(0, Math.min(all.length - 1, i + by))]);
  }

  // ---- sections ----
  function split() {
    const top = [...body.children];
    level = ["H2", "H1", "H3"].find(tag => top.filter(e => e.tagName === tag).length > 1);
    const out = [[]];
    let headed = false;
    for (const e of top) {
      if (e.tagName === level) {
        const long = out[0].map(x => x.textContent).join("").length > PREAMBLE;
        if (headed || long) out.push([]);
        headed = true;
      }
      out[out.length - 1].push(e);
    }
    return out;
  }
  function section(i, block) {
    at = Math.max(0, Math.min(sections.length - 1, i));
    sections.forEach((mine, k) => mine.forEach(e => e.classList.toggle("away", k !== at)));
    count.textContent = `${at + 1} of ${sections.length}`;
    const heading = sections[at].find(e => e.tagName === level) || sections[at].find(e => /^H\d$/.test(e.tagName));
    title.textContent = title.title = heading?.textContent || "";
    previous.disabled = at === 0;
    following.disabled = at === sections.length - 1;
    if (block) return go(block);
    body.scrollTop = 0;
    light(blocks()[0]);
  }
  function turn(by) {
    if (!ready || at + by < 0 || at + by >= sections.length) return;
    window.Speech?.halt();
    section(at + by);
    body.focus({ preventScroll: true });
  }
  const sectionOf = node => Math.max(0, sections.findIndex(mine => mine.some(e => e.contains(node))));

  // ---- on and off ----
  function controls() {
    reader.classList.toggle("focus", on);
    toggle.hidden = !ready && !on;
    toggle.textContent = on ? "Exit focus" : "Focus";
    toggle.setAttribute("aria-pressed", on);
    nav.hidden = !on || !ready;
    if (!on) reader.classList.remove("peek");
    answers(fresh);
  }
  function apply(here) {
    window.Speech?.halt();
    controls();
    sections = split();
    section(here ? sectionOf(here) : 0, here);
  }
  const leaveScreen = () => { full = false; if (document.fullscreenElement) document.exitFullscreen().catch(() => {}); };
  // The browser's full screen is a bonus: where it refuses, the window still fills the page. It is asked for the
  // window's contents, since the page in full screen would be painted over the window.
  function fillScreen() {
    screen.requestFullscreen?.().then(() => { full = true; if (!on && !wide) leaveScreen(); }).catch(() => {});
  }
  function widen(show) {
    wide = show;
    reader.classList.toggle("wide", wide);
    widener.textContent = wide ? "Exit full screen" : "Full screen";
    widener.setAttribute("aria-pressed", wide);
    if (wide) fillScreen();
    else if (!on) leaveScreen();
  }
  function enter() {
    if (on || !ready) return;
    const top = body.getBoundingClientRect().top;
    const here = blocks().find(b => b.getBoundingClientRect().bottom > top + 4);
    on = true;
    apply(here);
    body.focus({ preventScroll: true });
    fillScreen();
  }
  function exit() {
    if (!on) return;
    const here = current;
    on = false;
    for (const e of body.children) e.classList.remove("away");
    sections = [];
    controls();
    draw();
    if (here?.isConnected) body.scrollTop += here.getBoundingClientRect().top - body.getBoundingClientRect().top - body.clientHeight / 5;
    if (!wide) leaveScreen();
  }
  function shut() { widen(false); exit(); }

  // ---- answers, kept out of sight until asked for ----
  function answers(n) {
    fresh = n;
    const peeking = reader.classList.contains("peek");
    answered.hidden = !on || (!n && !peeking);
    answered.textContent = peeking ? "Hide comments" : `${n} answered`;
  }
  function peek(show) {
    if (!on) return;
    reader.classList.toggle("peek", show);
    if (show) window.Comments?.open();
    else body.focus({ preventScroll: true });
    answers(fresh);
  }

  // ---- events ----
  toggle.onclick = () => on ? exit() : enter();
  widener.onclick = () => { widen(!wide); body.focus({ preventScroll: true }); };
  previous.onclick = () => turn(-1);
  following.onclick = () => turn(1);
  answered.onclick = () => peek(!reader.classList.contains("peek"));
  body.addEventListener("scroll", () => {
    if (!on || waiting) return;
    waiting = requestAnimationFrame(() => {
      waiting = 0;
      if (Math.abs(body.scrollTop - held) > 2) { current = onLine(); held = -1; }
      draw();
    });
  });
  body.addEventListener("click", e => {
    if (!on || e.target.closest("a") || !getSelection().isCollapsed) return;
    const block = holder(e.target);
    if (block) light(block);
  });
  // on the document: when a focused button disappears or is disabled, keys no longer pass through the window
  document.addEventListener("keydown", e => {
    if (!(on || wide) || e.defaultPrevented || e.ctrlKey || e.altKey || e.metaKey || e.shiftKey
      || e.target.closest("textarea, select, input, #rPick")) return;
    const act = on ? { ArrowDown: () => step(1), ArrowUp: () => step(-1), ArrowRight: () => turn(1), ArrowLeft: () => turn(-1),
      Escape: exit }[e.key] : e.key === "Escape" && (() => widen(false));  // Esc leaves before it closes the window
    if (!act) return;
    e.preventDefault();
    act();
  });
  document.addEventListener("fullscreenchange", () => { if (full && !document.fullscreenElement) { full = false; shut(); } });
  reader.addEventListener("close", shut);
  new ResizeObserver(() => { if (on && ready && current?.isConnected) go(current); }).observe(body);

  // ---- called by the reading window and read aloud ----
  function clear() {
    ready = false; sections = []; current = null;
    controls();
    draw();
  }
  function show() {
    ready = true;
    if (!on) return controls();
    const top = body.getBoundingClientRect().top;  // where the window scrolled to: an anchor, or where you were
    apply(body.scrollTop ? blocks().find(b => b.getBoundingClientRect().bottom > top + 4) : null);
  }
  // Brings a place in the document into the light, in whichever section it is. False when focus is off.
  function reveal(node) {
    if (!on || !ready) return false;
    const k = sectionOf(node);
    if (k !== at) { window.Speech?.halt(); section(k); }
    go(holder(node) || blocks()[0]);
    return true;
  }
  function follow(range) {  // the sentence being read aloud
    if (!on || !ready) return false;
    const block = holder(range.startContainer);
    if (block && block !== current) go(block);
    return true;
  }
  // A browser dialog (confirm) ends full screen by itself, which must not end focus or the filled window.
  const stay = () => { full = false; };
  const upcoming = () => on && ready && sections[at + 1] || null;  // the next section's elements
  return { show, clear, reveal, follow, answers, peek, stay, upcoming, current: () => on && ready ? current : null };
})();
