// The reading window for prep docs, review reports and the files they link to, shared by the board and the
// quiz page. The board puts its markup (web/reader.html) into both pages. This file opens documents, keeps
// the way back and sets reading status; comments, read aloud and focus mode are web/js/comments.js,
// web/js/speech.js and web/js/focus.js, loaded before it.
window.Reader = (() => {
  const { $, esc } = Board;
  // What the page around the window wants to do after a reading status is saved, and how it reports a failure.
  const hooks = {
    saved: async () => {},
    failed: message => { $("rSpeechMsg").textContent = message; $("rSpeechMsg").classList.add("err"); },
  };

  let trail = [];  // documents visited, newest last: { path, anchor, scroll, title, blocked }
  let loads = 0;
  function open(path, anchor = "", blocked = false) {
    if (trail.length) trail[trail.length - 1].scroll = $("rBody").scrollTop;
    trail.push({ path, anchor, blocked, title: path.split("/").pop(), scroll: null });
    if (!$("reader").open) $("reader").showModal();
    showDoc();
  }
  function scrollToAnchor(anchor) {
    const el = $("rBody").querySelector("#" + CSS.escape("doc-" + anchor));
    if (el && !window.Focus?.reveal(el)) el.scrollIntoView();
  }
  async function showDoc() {
    const entry = trail[trail.length - 1], mine = ++loads;
    const crumb = file => {  // file: the address of a PDF on show, for the chip beside its name
      const prev = trail[trail.length - 2];
      $("rCrumb").innerHTML = `<span title="${esc(entry.title)}"><b>${esc(entry.title)}</b></span>`
        + (file ? `<a class="chip" href="${esc(file)}" target="_blank" rel="noopener">New tab ↗</a>` : "");
      $("rBack").disabled = trail.length < 2;
      $("rBack").title = prev ? `Back to ${prev.title}` : "Back";
    };
    const problem = (message, path) => $("rBody").innerHTML = `<div class="next-step neg missing">${esc(message)}<br><code>${esc(path)}</code></div>`;
    crumb();
    $("rReading").hidden = true;
    window.Comments?.clear();  // both are absent until a board started before they were added is restarted
    window.Speech?.clear();
    window.Focus?.clear();
    $("rBody").classList.remove("pdf");
    $("rBody").innerHTML = `<div class="empty">Loading…</div>`;
    if (entry.blocked) return problem("The board only opens documents, text files, PDFs and recordings inside job-search.", entry.path);
    let data;
    try {
      data = await (await fetch("/api/doc?path=" + encodeURIComponent(entry.path), { cache: "no-store" })).json();
    } catch {
      data = { error: "Can't reach the board server.", path: entry.path };
    }
    if (mine !== loads) return;  // a newer click won
    if (data.error) return problem(data.error, data.path || entry.path);
    entry.title = data.title; crumb();
    if (data.reading) {  // absent for non-Markdown files, and from a board not restarted since this was added
      const pick = $("rReading");
      pick.innerHTML = readingOptions(data.reading);
      pick.dataset.status = data.reading; pick.dataset.path = data.path; pick.hidden = false;
    }
    if (data.html !== undefined) $("rBody").innerHTML = data.html;  // sanitised by the server
    else if (data.file && /\.pdf$/i.test(data.path)) {
      $("rBody").classList.add("pdf");
      crumb(data.file);
      $("rBody").innerHTML = `<iframe src="${esc(data.file)}" title="${esc(data.title)}"></iframe>`;
    }
    else if (data.file) $("rBody").innerHTML = `<p class="missing"><a href="${esc(data.file)}" target="_blank" rel="noopener">Open ${esc(data.title)} in a new tab</a></p>`;
    else { const pre = document.createElement("pre"); pre.className = "plain"; pre.textContent = data.text; $("rBody").replaceChildren(pre); }
    if (/\.md$/i.test(data.path || "")) await window.Comments?.show(data.path);  // before scrolling: the panel changes the width
    if (mine !== loads) return;
    if (!data.file) window.Speech?.show(data.path);
    $("rBody").scrollTop = 0;
    if (entry.scroll !== null) $("rBody").scrollTop = entry.scroll;
    else if (entry.anchor) scrollToAnchor(entry.anchor);
    if (!data.file) window.Focus?.show();
    $("rBody").focus({ preventScroll: true });
  }
  $("rBack").onclick = () => { if (trail.length > 1) { trail.pop(); showDoc(); } };
  $("rClose").onclick = () => $("reader").close();
  document.addEventListener("keydown", e => {  // Esc closes the audio menu first, not the document or focus mode
    if (e.key !== "Escape" || !$("rAudio").open) return;
    e.preventDefault(); $("rAudio").open = false; $("rAudio").querySelector("summary").focus();
  }, true);
  document.addEventListener("pointerdown", e => { if (!$("rAudio").contains(e.target)) $("rAudio").open = false; });
  $("reader").addEventListener("close", () => { $("rAudio").open = false; trail = []; loads++; window.Comments?.clear(); window.Speech?.clear(); $("rBody").innerHTML = ""; });
  let pressedBackdrop = false;  // a text selection dragged past the window's edge must not close it
  $("reader").addEventListener("pointerdown", e => { pressedBackdrop = e.target === $("reader"); });
  $("reader").addEventListener("click", e => { if (pressedBackdrop && e.target === $("reader")) $("reader").close(); });  // backdrop
  for (const id of ["rBody", "rNotes"]) $(id).addEventListener("click", e => {  // answers link to documents too
    const a = e.target.closest("a"); if (!a) return;
    if (a.dataset.blocked !== undefined) { e.preventDefault(); open(a.dataset.blocked, "", true); }
    else if (a.dataset.doc !== undefined) { e.preventDefault(); open(a.dataset.doc, a.dataset.anchor || ""); }
    else if (a.dataset.anchor !== undefined) { e.preventDefault(); scrollToAnchor(a.dataset.anchor); }
  });
  // answers and highlights made meanwhile, here or on another screen
  setInterval(() => { if ($("reader").open) window.Comments?.refresh(); }, 2000);

  // ---- reading status of a document: in the window, and in the board panel's lists ----
  const READING = { todo: "To read", reading: "Reading", read: "Read" };
  const readingOptions = status => Object.entries(READING).map(([value, label]) =>
    `<option value="${value}" ${value === status ? "selected" : ""}>${label}</option>`).join("");
  async function setReading(select) {
    const was = select.dataset.status, status = select.value;
    select.disabled = true;
    try {
      const res = await fetch("/api/reading", { method: "POST", headers: Board.HEADERS,
        body: JSON.stringify({ path: select.dataset.path, status }) });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || res.statusText);
      select.dataset.status = status;
      select.blur();  // a focused field would stop the board's panel refreshing
      await hooks.saved();
    } catch (err) {
      select.value = was;
      hooks.failed(`Couldn't save the reading status: ${err.message}`);
    } finally { select.disabled = false; }
  }
  $("rReading").onchange = e => setReading(e.target);

  return { open, readingOptions, setReading, hooks };
})();
