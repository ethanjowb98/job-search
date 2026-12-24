// Comments in the reading window: select text, right-click (on a touch screen the menu just appears), Comment. Each starts a thread: your note or
// question, Claude's answers (features/answers.py) and your follow-ups. The server keeps them beside the document
// (features/comments.py). A comment finds its passage again by the passage's text and its surroundings, and
// is highlighted with the CSS Custom Highlight API, so the document's HTML is never touched. An answer that
// arrives stays folded until you ask to see it, so it doesn't interrupt your reading.
// The same menu highlights a passage in a color, or removes a highlight (features/highlights.py keeps those).
// Highlights never overlap: a new one swallows the ones it runs into. A click on one selects it for the menu.
window.Comments = (() => {
  const { $ } = Board;
  const reader = $("reader"), body = $("rBody"), panel = $("rNotes"), toggle = $("rNotesBtn"), pick = $("rPick"),
    list = $("rList"), composer = $("rCompose"), input = $("rText"), message = $("rNotesMsg");
  const CONTEXT = 40;
  const drafts = new Map();  // document path -> a comment being written, kept while you look elsewhere
  const edits = new Map();   // comment id -> an edit not saved yet
  const followups = new Map();  // comment id -> a follow-up being written
  const FOLDED = "comments.folded";
  let folded = new Set(Board.store.json(FOLDED) || []);  // answers you collapsed, as "comment id:position", remembered in this browser
  let path = null, comments = [], ranges = new Map(), active = null, chosen = null, closed = false, load = 0;
  let changes = 0;  // counts what was sent, so a slower look at the file can't undo it on screen
  const COLORS = ["yellow", "green", "blue", "pink"];
  let marks = null, marked = new Map();  // this document's highlights (null: the board can't keep any) and where they are

  const el = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const button = (text, action, cls) => {
    const b = el("button", cls, text);
    b.type = "button"; b.onclick = action;
    return b;
  };
  const fail = text => { message.textContent = text; };

  async function call(options, url = "/api/comments", key = "comments") {
    let res;
    try { res = await fetch(url, { cache: "no-store", ...options }); }
    catch { throw new Error("Can't reach the board server."); }
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || res.statusText);
    return data[key];
  }
  const fetchFor = p => call({}, "/api/comments?path=" + encodeURIComponent(p));
  const marksFor = p => call({}, "/api/highlights?path=" + encodeURIComponent(p), "highlights");
  const send = (p, change, url, key) => call({ method: "POST", headers: Board.HEADERS,
    body: JSON.stringify({ path: p, ...change }) }, url, key);

  // ---- finding passages ----
  const collapse = s => String(s || "").replace(/\s+/g, " ");
  // The text with runs of whitespace as one space, and where each character came from.
  function flatten(text) {
    let out = "";
    const from = [];
    for (let i = 0; i < text.length; i++) {
      const space = /\s/.test(text[i]);
      if (space && out.endsWith(" ")) continue;
      out += space ? " " : text[i];
      from.push(i);
    }
    return { out, from };
  }
  function locate(c, flat) {
    const quote = collapse(c.quote).trim(), before = collapse(c.prefix), after = collapse(c.suffix);
    let best = null;
    for (let i = quote ? flat.out.indexOf(quote) : -1; i >= 0; i = flat.out.indexOf(quote, i + 1)) {
      let score = 0;
      while (score < before.length && flat.out[i - 1 - score] === before[before.length - 1 - score]) score++;
      for (let k = 0; k < after.length && flat.out[i + quote.length + k] === after[k]; k++) score++;
      const far = Math.abs(flat.from[i] - (c.start || 0));
      if (!best || score > best.score || (score === best.score && far < best.far)) best = { i, score, far };
    }
    return best && { start: flat.from[best.i], end: flat.from[best.i + quote.length - 1] + 1 };
  }
  // A DOM range from character positions in the document's text.
  function rangeAt(start, end) {
    const walk = document.createTreeWalker(body, NodeFilter.SHOW_TEXT), range = document.createRange();
    let seen = 0, begun = false;
    for (let node; (node = walk.nextNode()); seen += node.length) {
      if (!begun && start < seen + node.length) { range.setStart(node, start - seen); begun = true; }
      if (begun && end <= seen + node.length) { range.setEnd(node, end - seen); return range; }
    }
    return null;
  }
  function offsetOf(node, offset) {
    const range = document.createRange();
    range.selectNodeContents(body);
    range.setEnd(node, offset);
    return range.toString().length;
  }
  // The selection as character positions in the document's text, or null.
  function selected() {
    const selection = getSelection();
    if (!path || !selection.rangeCount || selection.isCollapsed) return null;
    const range = selection.getRangeAt(0);
    if (!body.contains(range.commonAncestorContainer)) return null;
    return { start: offsetOf(range.startContainer, range.startOffset), end: offsetOf(range.endContainer, range.endOffset) };
  }
  // A passage, as the data a new comment or highlight stores.
  function describe(start, end) {
    const text = body.textContent;
    while (start < end && /\s/.test(text[start])) start++;
    while (end > start && /\s/.test(text[end - 1])) end--;
    if (start === end) return null;
    const heading = [...body.querySelectorAll("h1, h2, h3, h4, h5, h6")]
      .filter(h => offsetOf(h, 0) <= start).pop();
    return { quote: text.slice(start, end), prefix: text.slice(Math.max(0, start - CONTEXT), start),
      suffix: text.slice(end, end + CONTEXT), start, heading: (heading?.textContent || "").slice(0, 200) };
  }
  function capture() {
    const at = selected();
    return at && describe(at.start, at.end);
  }
  // The highlights that share text with a passage.
  const touching = at => at ? [...marked].filter(([, m]) => m.start < at.end && m.end > at.start) : [];

  // ---- drawing ----
  function highlight() {
    if (!window.Highlight || !CSS.highlights) return;
    const draft = drafts.get(path), found = draft && locate(draft, flatten(body.textContent));
    const sets = { note: [...ranges.values()], "note-on": ranges.has(active) ? [ranges.get(active)] : [],
      "note-draft": found ? [rangeAt(found.start, found.end)].filter(Boolean) : [] };
    for (const color of COLORS) sets["mark-" + color] = [...marked.values()].filter(m => m.color === color).map(m => m.range);
    for (const [name, mine] of Object.entries(sets)) {
      const set = new Highlight(...mine);
      set.priority = name.startsWith("mark-") ? -1 : name === "note" ? 0 : 1;  // comments and the voice show over highlights
      CSS.highlights.set(name, set);
    }
  }
  const answered = c => !!c.unread && c.thread.at(-1)?.from === "claude";  // an answer not looked at yet
  function shown() {
    const open = !!path && !closed, fresh = comments.filter(answered).length;
    panel.hidden = !open;
    reader.classList.toggle("noted", open);
    reader.classList.toggle("composing", !!drafts.get(path));
    toggle.hidden = !path;
    toggle.textContent = (comments.length ? `Comments (${comments.length})` : "Comments") + (fresh ? ` · ${fresh} answered` : "");
    toggle.classList.toggle("fresh", !!fresh);
    toggle.setAttribute("aria-expanded", open);
    window.Focus?.answers(fresh);
  }
  function placeMarks(flat) {
    marked = new Map();
    for (const m of marks || []) {
      const at = m.quote ? locate(m, flat) : null, range = at && rangeAt(at.start, at.end);
      if (range) marked.set(m.id, { ...at, range, color: m.color });
    }
  }
  function render() {
    const flat = flatten(body.textContent);
    placeMarks(flat);
    ranges = new Map();
    const placed = comments.map(c => {
      const at = c.quote ? locate(c, flat) : null, range = at && rangeAt(at.start, at.end);
      if (range) ranges.set(c.id, range);
      return { c, order: !c.quote ? -1 : range ? at.start : Infinity };  // about the whole document: first
    }).sort((a, b) => a.order - b.order);
    const draft = drafts.get(path);
    composer.hidden = !draft;
    $("rAskDoc").hidden = !path || !!draft;
    $("rCheck").hidden = !path || !!draft;
    $("rQuote").textContent = draft?.about ? "About the whole document" : draft?.quote || "";
    if (input.value !== (draft?.note || "")) input.value = draft?.note || "";
    list.replaceChildren(...placed.map(x => card(x.c)));
    if (!placed.length && !draft) list.append(el("p", "empty", "Select text in the document, then right-click and choose Comment."));
    shown();
    highlight();
    fit();
  }
  const field =(id, selector) => list.querySelector(`[data-id="${CSS.escape(id)}"] ${selector}`);
  // A textarea with Cancel and one action, for an edit or a follow-up kept in `store` while you type.
  function writing(c, store, label, action, send) {
    const text = el("textarea");
    text.value = store.get(c.id); text.maxLength = 5000; text.setAttribute("aria-label", label);
    text.oninput = () => store.set(c.id, text.value);
    const cancel = () => { store.delete(c.id); render(); };
    const done = () => send(text.value);
    text.onkeydown = e => keys(e, done, cancel);
    const row = el("div", "note-actions");
    row.append(button("Cancel", cancel), button(action, done, "primary"));
    return [text, row];
  }
  // Claude's name above an answer collapses it to its first line, and opens it again.
  function bubble(m, key) {
    const claude = m.from === "claude", box = el("div", claude ? "reply" : "mine"), shut = claude && folded.has(key);
    if (claude) {
      const head = button("", () => fold(key), "fold");
      head.dataset.fold = key;
      head.title = shut ? "Show this answer" : "Collapse this answer";
      head.setAttribute("aria-expanded", !shut);
      head.append(el("b", "", (shut ? "▸ " : "▾ ") + "Claude"));
      if (shut) head.append(el("span", "preview", String(m.text).replace(/^\s*(?:[-+]|\d+\.) /gm, "").replace(/[*`#>]/g, "").replace(/\s+/g, " ").slice(0, 200)));
      box.append(head);
    } else {
      box.append(el("b", "", "You"));
    }
    if (shut) return box;
    if (m.html) {
      const answer = el("div", "answer");
      answer.innerHTML = m.html;  // sanitised by the server
      box.append(answer);
    } else {
      box.append(el("p", "text", m.text));
    }
    return box;
  }
  function fold(key) {
    if (!folded.delete(key)) folded.add(key);
    Board.store.json(FOLDED, [...folded].slice(-500));
    render();
    list.querySelector(`[data-fold="${CSS.escape(key)}"]`)?.focus({ preventScroll: true });  // for the keyboard
  }
  function card(c) {
    const box = el("div", "note" + (c.id === active ? " on" : ""));
    box.dataset.id = c.id;
    if (c.quote) {
      const quote = button(c.quote, () => select(c.id, "text"), "quote clamp2");
      quote.title = "Show in the document";
      box.append(quote);
      if (!ranges.has(c.id)) box.append(el("p", "lost", "The text this was on has changed."));
    } else {
      box.append(el("p", "whole", "About the whole document"));
    }
    if (edits.has(c.id)) {
      box.append(...writing(c, edits, "Edit comment", "Save",
        note => change({ action: "edit", id: c.id, note }, () => edits.delete(c.id))));
    } else {
      box.append(el("p", "text", c.note));
    }
    c.thread.forEach((m, i) => {
      if (answered(c) && i === c.thread.length - 1) {
        box.append(button("● Answered. Show answer", () => read(c), "unfold"));
      } else {
        box.append(bubble(m, `${c.id}:${i}`));
      }
    });
    if (c.pending) {
      const row = el("div", "waiting");
      row.append(el("span", "", "Claude is answering…"), button("Stop", () => change({ action: "stop", id: c.id })));
      box.append(row);
    }
    if (c.problem) box.append(el("p", "problem", c.problem));
    if (followups.has(c.id) && !c.pending) {
      box.append(...writing(c, followups, "Follow-up question", "Ask Claude", note =>
        change({ action: "followup", id: c.id, note, ask: true }, () => followups.delete(c.id))));
    } else if (!edits.has(c.id)) {
      const row = el("div", "note-actions"), last = c.thread.at(-1);
      row.append(el("span", "when", last?.at || (c.edited ? `Edited ${c.edited}` : c.at || "")));
      if (!c.pending && last?.from !== "claude") {
        row.append(button(c.problem ? "Ask again" : "Ask Claude", () => change({ action: "ask", id: c.id }), "primary"));
      }
      if (!c.pending && !answered(c) && c.thread.some(m => m.from === "claude")) {
        row.append(button("Follow up", () => { followups.set(c.id, ""); render(); field(c.id, "textarea")?.focus(); }));
      }
      row.append(
        button("Edit", () => { edits.set(c.id, c.note); render(); field(c.id, "textarea")?.focus(); }),
        button("Delete", () => {
          window.Focus?.stay();
          if (confirm("Delete this comment" + (c.thread.length ? " and its thread?" : "?"))) change({ action: "delete", id: c.id });
        }, "danger"));
      box.append(row);
    }
    return box;
  }
  function read(c) {
    delete c.unread;
    active = c.id;
    render();
    const said = list.querySelectorAll(`[data-id="${CSS.escape(c.id)}"] .reply`);
    said[said.length - 1]?.scrollIntoView({ block: "nearest" });
    change({ action: "read", id: c.id });
  }
  function select(id, scrollWhat) {
    active = id;
    list.querySelectorAll(".note").forEach(n => n.classList.toggle("on", n.dataset.id === id));
    highlight();
    if (scrollWhat === "text") {
      const range = ranges.get(id);
      if (range && !window.Focus?.reveal(range.startContainer)) body.scrollTop += range.getBoundingClientRect().top - body.getBoundingClientRect().top - body.clientHeight / 3;
    } else {
      list.querySelector(`[data-id="${CSS.escape(id)}"]`)?.scrollIntoView({ block: "nearest" });
    }
  }

  // ---- changes ----
  async function change(what, done) {
    const mine = path, buttons = [...panel.querySelectorAll("button")];
    if (what.note !== undefined && !what.note.trim()) return fail("Write something first.");
    buttons.forEach(b => b.disabled = true);
    changes++;
    try {
      const after = await send(mine, what);
      changes++;
      done?.();
      if (mine !== path) return;  // another document is showing now
      comments = after; fail(""); render();
    } catch (e) {
      fail(`Not saved: ${e.message}`);
    } finally {
      buttons.forEach(b => b.disabled = false);
    }
  }
  function keys(e, save, cancel) {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); save(); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancel(); }  // not the whole window
  }
  const saveDraft = ask => {
    const mine = path, draft = drafts.get(mine);
    if (draft) change({ action: "add", ...draft, ask }, () => drafts.delete(mine));
  };
  const cancelDraft = () => { drafts.delete(path); fail(""); render(); body.focus({ preventScroll: true }); };
  $("rSave").onclick = () => saveDraft(false);
  $("rAsk").onclick = () => saveDraft(true);
  $("rCancel").onclick = cancelDraft;
  input.oninput = () => { const draft = drafts.get(path); if (draft) draft.note = input.value; };
  input.onkeydown = e => keys(e, () => saveDraft(true), cancelDraft);
  $("rAskDoc").onclick = () => {
    drafts.set(path, { about: "document", quote: "", note: "" });
    fail(""); render(); input.focus();
  };
  toggle.onclick = () => { closed = !closed; shown(); };

  // ---- highlights ----
  async function mark(what) {
    const mine = path;
    changes++;
    try {
      const after = await send(mine, what, "/api/highlights", "highlights");
      changes++;
      if (mine !== path) return;
      marks = after; placeMarks(flatten(body.textContent)); highlight(); fail("");
    } catch (e) {
      closed = false; shown(); fail(`Not saved: ${e.message}`);
    }
  }
  $("rColors").onclick = e => {
    const color = e.target.closest("button[data-color]")?.dataset.color, at = color && selected();
    if (!at) return;
    const over = touching(at);
    const passage = describe(Math.min(at.start, ...over.map(([, m]) => m.start)), Math.max(at.end, ...over.map(([, m]) => m.end)));
    if (!passage) return;
    getSelection().removeAllRanges();  // so the color shows
    mark({ action: "add", color, ...passage, replace: over.map(([id]) => id) });
  };
  $("rUnmark").onclick = () => {
    const ids = touching(selected()).map(([id]) => id);
    if (!ids.length) return;
    getSelection().removeAllRanges();
    mark({ action: "delete", ids });
  };

  // ---- the right-click menu on selected text: Comment, Highlight, Read from here (web/js/speech.js), Copy ----
  // Without selected text, or with Shift held, the browser's own menu opens as usual.
  const items = () => [...pick.querySelectorAll("button")].filter(b => !b.closest("[hidden]"));
  const hideMenu = () => { pick.hidden = true; };
  const touch = matchMedia("(pointer: coarse)").matches;
  let kept = null;  // the highlight the menu was opened for
  const highlighted = () => {
    const selection = getSelection();
    return !selection.isCollapsed && body.contains(selection.getRangeAt(0).commonAncestorContainer)
      && !!selection.toString().trim();
  };
  function openMenu(x, y) {
    kept = getSelection().getRangeAt(0).cloneRange();
    chosen = capture();
    $("rAdd").hidden = !chosen;  // only Markdown documents take comments and highlights
    $("rColors").hidden = !chosen || !marks;
    $("rUnmark").hidden = !chosen || !touching(selected()).length;
    pick.hidden = false;
    pick.style.left = Math.max(8, Math.min(x, innerWidth - pick.offsetWidth - 8)) + "px";
    pick.style.top = Math.max(8, Math.min(y, innerHeight - pick.offsetHeight - 8)) + "px";
  }
  body.addEventListener("contextmenu", e => {
    if (touch) return;  // a long press selects text; the menu follows the selection, below
    hideMenu();
    const byMouse = e.button === 2;
    if (byMouse && e.shiftKey || !highlighted()) return;
    e.preventDefault();
    openMenu(e.clientX, e.clientY);
    if (!byMouse) items()[0].focus();  // opened from the keyboard
  });
  // Touch screens: show the menu once the selection settles, under it, clear of the phone's own toolbar.
  if (touch) {
    let settling = 0;
    document.addEventListener("selectionchange", () => {
      clearTimeout(settling);
      settling = setTimeout(() => {
        if (!highlighted()) return hideMenu();
        const box = getSelection().getRangeAt(0).getBoundingClientRect();
        openMenu(box.left, box.bottom + 32);  // below the drag handles
      }, 400);
    });
    // A tap on the menu may clear the highlight before the item runs: put it back first.
    pick.addEventListener("click", () => {
      if (getSelection().isCollapsed && kept) getSelection().addRange(kept);
    }, true);
  }
  pick.addEventListener("pointerdown", e => e.preventDefault());  // keeps the selection
  pick.addEventListener("contextmenu", e => e.preventDefault());
  pick.addEventListener("click", hideMenu);  // after the item's own action
  pick.addEventListener("keydown", e => {
    const step = ["ArrowDown", "ArrowRight"].includes(e.key) ? 1 : ["ArrowUp", "ArrowLeft"].includes(e.key) ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const all = items();
    all[(all.indexOf(document.activeElement) + step + all.length) % all.length].focus();
  });
  document.addEventListener("pointerdown", e => { if (!pick.contains(e.target)) hideMenu(); }, true);
  document.addEventListener("keydown", e => {
    if (e.key !== "Escape" || pick.hidden) return;
    e.preventDefault(); e.stopPropagation();  // closes the menu, not the whole window
    hideMenu();
  }, true);
  document.addEventListener("selectionchange", () => { if (!touch && getSelection().isCollapsed) hideMenu(); });
  body.addEventListener("scroll", hideMenu);
  addEventListener("resize", hideMenu);
  addEventListener("blur", hideMenu);
  $("rCopy").onclick = () => {
    const words = getSelection().toString();
    navigator.clipboard.writeText(words).catch(() => document.execCommand("copy"));
  };
  $("rAdd").onclick = () => {
    if (!chosen) return;
    if (chosen.quote.length > 2000) { closed = false; shown(); return fail("Select a shorter passage (up to 2,000 characters)."); }
    drafts.set(path, { ...chosen, note: "" });  // a new comment starts blank
    closed = false; fail("");
    getSelection().removeAllRanges();
    render();
    input.focus();
  };
  body.addEventListener("click", e => {  // a click on commented text shows its comment; on a highlight, its menu
    if (!path || e.target.closest("a") || !getSelection().isCollapsed) return;
    const under = range => [...range.getClientRects()].some(r =>
      e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom);
    const hit = [...ranges].find(([, range]) => under(range));
    if (!hit) {
      const found = [...marked.values()].find(m => under(m.range));
      if (!found) return;
      getSelection().removeAllRanges();
      getSelection().addRange(found.range.cloneRange());  // on a touch screen the menu follows the selection
      if (!touch) openMenu(e.clientX, e.clientY);
      return;
    }
    closed = false; shown(); select(hit[0], "card");
    const found = comments.find(c => c.id === hit[0]);
    if (found && answered(found)) read(found);
    window.Focus?.peek(true);
  });

  // ---- room for the on-screen keyboard ----
  // A phone's keyboard covers the bottom of the page instead of shrinking it. While a comment is being typed,
  // the window is fitted to what is still visible, and only that comment is kept beside the document.
  const seen = window.visualViewport;
  function fit() {
    const area = document.activeElement;
    const typing = touch && !!seen && panel.contains(area) && area.matches("textarea") && !area.closest("[hidden]");
    reader.classList.toggle("typing", typing);
    panel.querySelectorAll(".writing").forEach(n => n.classList.remove("writing"));
    if (!typing) return;
    area.closest("#rCompose, .note")?.classList.add("writing");
    reader.style.setProperty("--seen-top", seen.offsetTop + "px");
    reader.style.setProperty("--seen-height", seen.height + "px");
    // in full screen the window can't be resized, so the covered part is padded out instead
    reader.style.setProperty("--covered", Math.max(0, $("rFrame").getBoundingClientRect().bottom - seen.offsetTop - seen.height) + "px");
  }
  const reveal = () => {  // the box and its buttons, above the keyboard
    fit();
    if (reader.classList.contains("typing")) (document.activeElement.nextElementSibling || document.activeElement).scrollIntoView({ block: "nearest" });
  };
  panel.addEventListener("focusin", reveal);
  // a moment later: a tap elsewhere must land before the window grows back
  panel.addEventListener("focusout", () => setTimeout(fit, 250));
  // tapping Save or Ask Claude keeps the keyboard up, so the button doesn't move from under the finger
  panel.addEventListener("mousedown", e => {
    if (reader.classList.contains("typing") && e.target.closest("button")) e.preventDefault();
  });
  seen?.addEventListener("resize", reveal);
  seen?.addEventListener("scroll", fit);

  // ---- called by the reading window ----
  function clear() {
    load++;
    path = null; comments = []; ranges = new Map(); active = chosen = null; marks = null; marked = new Map();
    pick.hidden = true; list.replaceChildren(); composer.hidden = true; $("rAskDoc").hidden = true; fail("");
    shown(); highlight(); fit();
  }
  async function show(docPath) {
    clear();
    const mine = load;
    let found = [], kept = null, problem = "";
    await Promise.all([
      fetchFor(docPath).then(f => { found = f; }, e => { problem = `Couldn't load comments: ${e.message}`; }),
      // "not found": a board started before highlights were added, which leaves them out of the menu
      marksFor(docPath).then(m => { kept = m; },
        e => { if (e.message !== "not found") problem = `Couldn't load highlights: ${e.message}`; }),
    ]);
    if (mine !== load) return;
    path = docPath; comments = found; marks = kept;
    closed = !comments.length && !drafts.has(path) && !problem;  // opens by itself only when there's something in it
    render();
    fail(problem);
  }
  // Picks up highlights made on another screen.
  async function refreshMarks() {
    if (!path || !marks) return;
    const mine = load, before = changes;
    let kept;
    try { kept = await marksFor(path); } catch { return; }
    if (mine !== load || before !== changes || JSON.stringify(kept) === JSON.stringify(marks)) return;
    marks = kept; placeMarks(flatten(body.textContent)); highlight();
  }
  // Picks up answers that arrive while the document is open.
  // `manual` (the Check for replies button) also redraws while you type, and reports what it found.
  async function refresh(manual) {
    await refreshMarks();
    // redrawing the list would take the cursor out of an edit or follow-up being typed
    if (!path || !manual && list.contains(document.activeElement) && document.activeElement.matches("textarea")) return false;
    const mine = load, before = changes;
    let found;
    try { found = await fetchFor(path); } catch (e) { if (manual) fail(e.message); return false; }
    if (mine !== load || before !== changes || JSON.stringify(found) === JSON.stringify(comments)) return false;
    comments = found; render();
    return true;
  }
  $("rCheck").onclick = async e => {
    const b = e.currentTarget, text = b.textContent;
    b.disabled = true; b.textContent = "Checking…"; fail("");
    const changed = await refresh(true);
    b.textContent = changed ? "Updated" : "Nothing new";
    setTimeout(() => { b.textContent = text; b.disabled = false; }, 1500);
  };
  const open = () => { closed = false; if (path) shown(); };
  return { show, clear, refresh, open };
})();
