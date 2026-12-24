"use strict";
// The Claude sessions that run inside the board. Uses xterm.js (vendor/) for the screen. One terminal at a
// time is on show, in the side panel's #termBody; the page decides which (board.html).
// Only that one is streamed: browsers allow few open connections per site.
const Sessions = (() => {
  const { token, HEADERS: headers, store } = Board;
  const LABEL = { working: "working", waiting: "needs you", idle: "your turn", ended: "ended" };
  const terms = new Map();  // id -> session known to this page
  const el = Board.$;
  let shown = null, refit = 0;

  async function post(t, action, body = {}) {
    const res = await fetch(`/api/term/${t.info.id}/${action}`, { method: "POST", headers, body: JSON.stringify(body) });
    if (res.status === 403) restarted();
    return res.ok;
  }
  // A new board has a new token: the page must be reloaded to talk to it.
  function restarted() {
    const unsaved = [...document.querySelectorAll("textarea, input[type=text]")].some(e => e.value !== e.defaultValue);
    if (!unsaved) location.reload();
    else el("termNote").textContent = "Board restarted: reload the page";
  }

  // Keystrokes are sent in order, joining whatever is typed while a request is on its way.
  async function send(t, data) {
    if (!t.info.alive) return;
    t.pending += data;
    if (t.sending) return;
    t.sending = true;
    while (t.pending) {
      const chunk = t.pending; t.pending = "";
      try { await post(t, "input", { data: chunk }); } catch { break; }
    }
    t.sending = false;
  }

  // Claude draws full screen and scrolls its own history on mouse-wheel input, which xterm.js doesn't
  // produce from a finger. So an up or down swipe is passed on as wheel steps, one per two lines of travel.
  // Without mouse reporting, xterm.js scrolls by touch itself and this stays out of the way.
  function swipeScrolls(box, term) {
    const STEP = 32;  // pixels of finger travel per wheel step
    let last = null;
    box.addEventListener("touchstart", e => {
      last = e.touches.length === 1 ? { x: e.touches[0].clientX, y: e.touches[0].clientY } : null;
    }, { passive: true });
    box.addEventListener("touchmove", e => {
      if (!last || e.touches.length !== 1 || term.modes.mouseTrackingMode === "none") return;
      const { clientX, clientY } = e.touches[0];
      const dx = clientX - last.x, dy = clientY - last.y;
      if (Math.abs(dy) < STEP || Math.abs(dy) < Math.abs(dx)) return;
      const screen = box.querySelector(".xterm-screen");
      for (let n = Math.floor(Math.abs(dy) / STEP); n > 0; n--)
        screen.dispatchEvent(new WheelEvent("wheel", {  // a finger moving down brings back earlier text
          deltaY: dy > 0 ? -1 : 1, deltaMode: WheelEvent.DOM_DELTA_LINE, clientX, clientY, bubbles: true, cancelable: true,
        }));
      last = { x: clientX, y: last.y + Math.trunc(dy / STEP) * STEP };
    }, { passive: true });
  }

  function create(info) {
    const box = document.createElement("div");
    box.className = "t-box"; box.hidden = true;
    el("termBody").append(box);
    const term = new Terminal({
      fontFamily: '"Cascadia Mono", Consolas, "Courier New", monospace', fontSize: 13, cursorBlink: true,
      scrollback: 5000, theme: { background: "#0f1217" },
    });
    const fit = new FitAddon.FitAddon();
    term.loadAddon(fit);
    swipeScrolls(box, term);
    const t = { info, box, term, fit, seq: 0, replaying: 0, stream: null, pending: "", sending: false, size: "", opened: false };
    // While old output is replayed, the terminal's automatic replies to it must not reach Claude again.
    term.onData(data => { if (!t.replaying) send(t, data); });
    term.attachCustomKeyEventHandler(e => {
      if (e.type !== "keydown") return true;
      const key = e.key.toLowerCase();
      if (e.key === "Enter" && e.shiftKey) { e.preventDefault(); send(t, "\x1b\r"); return false; }  // new line
      if (e.ctrlKey && key === "v") return false;  // let the browser paste
      if (e.ctrlKey && key === "c" && term.hasSelection()) { navigator.clipboard?.writeText(term.getSelection()); term.clearSelection(); return false; }
      return true;
    });
    return t;
  }

  async function attach(t) {
    if (t.stream) return;
    const stream = t.stream = new AbortController();
    try {
      const res = await fetch(`/api/term/${t.info.id}/stream`, { headers: { ...headers, "X-Term-From": String(t.seq) }, signal: stream.signal });
      if (res.status === 403) return restarted();
      if (!res.ok) return;
      const reader = res.body.getReader(), decoder = new TextDecoder();
      let rest = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        const lines = (rest + decoder.decode(value, { stream: true })).split("\n");
        rest = lines.pop();
        for (const line of lines) {
          const msg = JSON.parse(line);
          if (msg.end) { t.ended = true; return; }
          if (msg.d === undefined || msg.n <= t.seq) continue;
          t.seq = msg.n;
          if (msg.old) { t.replaying++; t.term.write(msg.d, () => t.replaying--); }
          else t.term.write(msg.d);
        }
      }
    } catch { /* aborted, or the board went away */ } finally {
      if (t.stream === stream) {
        t.stream = null;
        if (!t.ended && shown === t.info.id && terms.has(t.info.id)) setTimeout(() => shown === t.info.id && attach(t), 1000);
      }
    }
  }
  function detach(t) { const s = t.stream; t.stream = null; s?.abort(); }

  function fitShown(force = false) {
    const t = terms.get(shown);
    if (!t || !t.opened || !el("termBody").offsetHeight) return;
    t.fit.fit();
    const size = `${t.term.cols}x${t.term.rows}`;
    if ((size !== t.size || force) && t.info.alive) { t.size = size; post(t, "resize", { cols: t.term.cols, rows: t.term.rows }).catch(() => {}); }
  }

  // Puts a session's terminal on screen. #termBody must already be visible.
  function show(id, focus = false) {
    const t = terms.get(String(id));
    if (!t) return;
    if (shown !== t.info.id) {
      shown = t.info.id;
      terms.forEach(other => { other.box.hidden = other !== t; if (other !== t) detach(other); });
      el("termNote").textContent = "";
      if (!t.opened) { t.term.open(t.box); t.opened = true; }
      const first = t.seq === 0;
      fitShown(true);
      attach(t);
      // A page that joins late replays the history; a size change makes Claude redraw cleanly.
      if (first && t.info.alive) setTimeout(() => {
        if (shown !== t.info.id) return;
        post(t, "resize", { cols: t.term.cols, rows: t.term.rows - 1 }).then(() => fitShown(true)).catch(() => {});
      }, 600);
    }
    // On a phone, focusing would raise the keyboard over the session; a tap on the terminal still does.
    if (focus && !matchMedia("(pointer: coarse)").matches)
      requestAnimationFrame(() => t.term.focus());  // the panel may only just have become visible
  }
  function hide() { shown = null; terms.forEach(detach); }

  function drop(id) {
    const t = terms.get(id);
    if (!t) return;
    detach(t); t.term.dispose(); t.box.remove(); terms.delete(id);
    if (shown === id) shown = null;
  }

  // Ends the session, and everything it started, and forgets it. Returns whether it went.
  async function close(id) {
    const t = terms.get(id);
    if (!t || t.closing) return false;
    t.closing = true;
    el("termNote").textContent = "";
    try {
      if (!await post(t, "close")) { t.closing = false; return false; }
    } catch {
      t.closing = false;
      el("termNote").textContent = "Couldn't end it: can't reach the board";
      return false;
    }
    drop(id);
    return true;
  }

  // Called with the board's list of sessions whenever it changes.
  function sync(list, available) {
    el("inBoard").disabled = !available;
    if (!available) el("inBoard").parentElement.title = "Needs pywinpty: python -m pip install pywinpty";
    const ids = new Set(list.map(s => s.id));
    [...terms.keys()].filter(id => !ids.has(id)).forEach(drop);
    list.forEach(info => { const t = terms.get(info.id); if (t) t.info = info; else terms.set(info.id, create(info)); });
    const waiting = list.filter(s => s.state === "waiting").length;
    document.title = (waiting ? `(${waiting}) ` : "") + "Job Board";
  }

  el("inBoard").checked = store.get("inBoard") !== "0";
  el("inBoard").onchange = e => store.set("inBoard", e.target.checked ? "1" : "0");
  new ResizeObserver(() => { clearTimeout(refit); refit = setTimeout(fitShown, 60); }).observe(el("termBody"));

  return { token, LABEL, sync, show, hide, close, inBoard: () => el("inBoard").checked && !el("inBoard").disabled, _terms: terms };
})();
