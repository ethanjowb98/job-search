// Read aloud in the reading window. The board turns one sentence at a time into audio with a Kokoro voice
// (features/speech.py); the page plays it, highlights the sentence and prepares the next ones meanwhile.
// "Prepare audio" has the board generate the whole document in advance, so it later plays without waiting.
window.Speech = (() => {
  const { $ } = Board;
  const body = $("rBody"), play = $("rPlay"), stopButton = $("rStop"), from = $("rFrom"), rate = $("rRate"),
    voice = $("rVoice"), message = $("rSpeechMsg"), whole = $("rPrepare");
  const BLOCKS = "h1, h2, h3, h4, h5, h6, p, li, td, th, pre, blockquote";
  const LONGEST = 180;  // longer sentences are split: a long one takes several seconds to generate
  const AHEAD = 3;      // sentences prepared before they are needed
  const audio = new Audio();
  let queue = [], at = 0, state = "off", turn = 0, readable = false;  // state: off | playing | paused
  let clips = new Map(), listed = null, problem = null, loaded = false, marked = null;
  let later = [];  // focus mode: the next section's first sentences, prepared so that it starts without a wait
  let doc = null, prepared = null, asking = 0, timer = 0;  // the document, and how far its audio is prepared

  const saved = (key, value) => value === undefined ? Board.store.get("speech." + key) : (Board.store.set("speech." + key, value), null);
  const say = (text, error = false) => { message.textContent = text; message.classList.toggle("err", error); };

  async function call(url, options) {
    let res;
    try { res = await fetch(url, { cache: "no-store", ...options }); }
    catch { throw new Error("Can't reach the board server."); }
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || res.statusText);
    return data;
  }
  function listVoices() {
    listed ||= call("/api/speech").then(info => {
      problem = info.problem;
      voice.replaceChildren(...info.voices.map(v => new Option(v.name, v.id)));
      if (info.voices.some(v => v.id === saved("voice"))) voice.value = saved("voice");
    }).catch(e => { listed = null; throw e; });
    return listed;
  }

  // ---- what to read ----
  // Where to cut a long sentence: after punctuation if possible, else between words.
  function cut(text, start) {
    const part = text.slice(start, start + LONGEST);
    const mark = Math.max(...[", ", "; ", ": "].map(m => part.lastIndexOf(m)));
    const space = part.lastIndexOf(" ");
    return start + (mark > LONGEST / 3 ? mark + 2 : space > 0 ? space + 1 : LONGEST);
  }
  function sentences(text) {
    const flat = text.replace(/\s/g, " ");  // same length; a line break in the source isn't a new sentence
    const parts = window.Intl?.Segmenter
      ? [...new Intl.Segmenter("en", { granularity: "sentence" }).segment(flat)].map(s => [s.index, s.index + s.segment.length])
      : [[0, flat.length]];
    const out = [];
    for (let [start, end] of parts) {
      while (end - start > LONGEST) { const middle = cut(flat, start); out.push([start, middle]); start = middle; }
      out.push([start, end]);
    }
    return out;
  }
  const sayable = text => text.replace(/https?:\/\/\S+/g, "link").replace(/[☐☑▶›|]/g, " ")
    .replace(/→/g, " to ").replace(/\s+/g, " ").trim();
  const spoken = text => /[\p{L}\p{N}]/u.test(text);
  // The document as a list of sentences, each with the DOM range it covers. Code blocks are left out.
  function collect(wanted = block => !block.closest(".away")) {  // .away: another section, in focus mode
    const walk = document.createTreeWalker(body, NodeFilter.SHOW_TEXT), blocks = [];
    for (let node; (node = walk.nextNode());) {
      const block = node.parentElement.closest(BLOCKS) || body;
      if (block.matches("pre:not(.plain)") || block.closest("thead:not(:has(th:not(:empty)))") || !wanted(block)) continue;
      if (blocks[blocks.length - 1]?.block !== block) blocks.push({ block, nodes: [] });
      blocks[blocks.length - 1].nodes.push(node);
    }
    const out = [];
    for (const { nodes } of blocks) {
      const text = nodes.map(n => n.data).join("");
      const point = (offset, end) => {
        for (const node of nodes) {
          if (offset < node.length || (end && offset === node.length)) return [node, offset];
          offset -= node.length;
        }
        return [nodes[nodes.length - 1], nodes[nodes.length - 1].length];
      };
      for (const [start, end] of sentences(text)) {
        const words = sayable(text.slice(start, end));
        if (!spoken(words)) continue;
        const range = document.createRange();
        range.setStart(...point(start, false));
        range.setEnd(...point(end, true));
        out.push({ words, range });
      }
    }
    return out;
  }
  // The highlighted text in the document, if any.
  function selected() {
    const selection = getSelection();
    if (!selection.rangeCount || selection.isCollapsed) return null;
    const range = selection.getRangeAt(0);
    return body.contains(range.startContainer) ? range : null;
  }
  // Which sentence to begin with: where the highlight begins (that sentence is shortened to start at that
  // word), or else the first one in view.
  function begin() {
    const picked = selected();
    if (!picked) {
      const lit = window.Focus?.current(), within = lit ? queue.findIndex(s => lit.contains(s.range.startContainer)) : -1;
      if (within >= 0) return within;
      const top = body.getBoundingClientRect().top;
      return Math.max(0, queue.findIndex(s => s.range.getBoundingClientRect().bottom > top + 4));
    }
    const start = picked.startContainer;
    let offset = picked.startOffset;
    if (start.nodeType === Node.TEXT_NODE) {  // a highlight begun mid-word starts at the word
      while (offset > 0 && /[\p{L}\p{N}'’]/u.test(start.data[offset - 1]) && /[\p{L}\p{N}'’]/u.test(start.data[offset] || "")) offset--;
    }
    const point = document.createRange();
    point.setStart(start, offset);
    const i = queue.findIndex(s => s.range.compareBoundaryPoints(Range.START_TO_END, point) > 0);
    if (i < 0) return queue.length;
    if (point.compareBoundaryPoints(Range.START_TO_START, queue[i].range) > 0) {
      const range = queue[i].range.cloneRange();
      range.setStart(start, offset);
      const words = sayable(range.toString());
      if (!spoken(words)) return i + 1;
      queue[i] = { words, range };
    }
    return i;
  }

  // ---- speaking ----
  // Highlights the sentence and scrolls to it, unless you have scrolled away or are highlighting something.
  function mark(range) {
    const last = marked;
    marked = range;
    if (!window.Highlight || !CSS.highlights) return;
    if (!range) return CSS.highlights.delete("speaking");
    const set = new Highlight(range);
    set.priority = 2;
    CSS.highlights.set("speaking", set);
    const view = body.getBoundingClientRect(), box = range.getBoundingClientRect();
    const before = last?.getBoundingClientRect();
    if (selected() || before && (before.bottom < view.top || before.top > view.bottom)) return;
    if (window.Focus?.follow(range)) return;
    if (box.top < view.top || box.bottom > view.bottom) body.scrollTop += box.top - view.top - body.clientHeight / 4;
  }
  function draw() {
    play.textContent = state === "playing" ? "❚❚ Pause" : state === "paused" ? "▶ Resume" : "▶ Listen";
    stopButton.hidden = state === "off";
  }
  const generate = words => call("/api/speech", { method: "POST", headers: Board.HEADERS,
    body: JSON.stringify({ text: words, voice: voice.value }) }).then(data => data.url);
  // The address of a sentence's audio, asked for once.
  function clip(i) {
    const sentence = queue[i] || later[i - queue.length], store = clips;
    if (!sentence) return Promise.resolve(null);
    if (!store.has(i)) {
      const asked = generate(sentence.words);
      asked.catch(() => store.delete(i));  // asked again when its turn comes
      store.set(i, asked);
    }
    return store.get(i);
  }
  // Prepares the sentences after the current one, one at a time, while this turn lasts.
  async function prepare(mine) {
    for (let i = at + 1; i <= at + AHEAD && mine === turn && state !== "off"; i++) {
      try { await clip(i); } catch { return; }
    }
  }
  // At the end of a section: finishes preparing the next one, until something else is asked for. The board
  // keeps what it generated, so Listen there starts with these.
  async function ahead(sentences) {
    const mine = turn;
    for (const { words } of sentences) {
      if (mine !== turn) return;
      try { await generate(words); } catch { return; }
    }
  }
  async function speak() {
    const mine = ++turn;
    audio.pause();
    loaded = false;
    const sentence = queue[at];
    if (!sentence) { const next = later; stop(); return ahead(next); }
    mark(sentence.range);
    const slow = setTimeout(() => { if (mine === turn) say("Preparing the voice…"); }, 400);
    try {
      const url = await clip(at);
      if (mine !== turn) return;
      audio.src = url;
      audio.defaultPlaybackRate = audio.playbackRate = +rate.value;
      loaded = true;
      say("");
      if (state === "playing") await audio.play();
      prepare(mine);
    } catch (e) {
      if (mine === turn && e.name !== "AbortError") fail(`Couldn't read aloud: ${e.message}`);
    } finally {
      clearTimeout(slow);
    }
  }
  function fail(text) { stop(); say(text, true); }
  function stop() {
    turn++;
    audio.pause();
    state = "off"; queue = []; later = []; at = 0; clips = new Map(); loaded = false;
    mark(null); say(""); draw();
  }
  async function start() {
    stop();
    const mine = turn;
    try { await listVoices(); }
    catch (e) { return fail(`Couldn't read aloud: ${e.message}`); }
    if (mine !== turn || !readable) return;  // stopped or another document meanwhile
    if (problem) return fail(problem);
    queue = collect();
    const next = window.Focus?.upcoming();
    later = next ? collect(block => next.some(e => e.contains(block))).slice(0, AHEAD) : [];
    at = begin();
    if (!queue[at]) return fail("There is nothing to read from there.");
    getSelection().removeAllRanges();
    state = "playing"; draw(); speak();
  }
  audio.onended = () => { if (state === "playing") { at++; speak(); } };
  play.onclick = () => {
    if (state === "off" || selected()) return start();  // a new highlight moves the reading there
    state = state === "playing" ? "paused" : "playing";
    draw();
    if (state === "paused") audio.pause();
    else if (loaded) audio.play().catch(e => { if (e.name !== "AbortError") fail(`Couldn't read aloud: ${e.message}`); });
  };
  from.onclick = start;

  // ---- preparing the whole document ----
  const everything = () => [...new Set(collect(() => true).map(s => s.words))];
  const busy = () => ["queued", "preparing"].includes(prepared?.state);
  const minutes = seconds => seconds < 60 ? "under a minute left" : `about ${Math.round(seconds / 60)} min left`;
  function drawPrepare() {
    whole.hidden = !prepared;
    $("rAudio").classList.toggle("busy", !!prepared && busy());  // the button is in a closed menu: show it's working
    if (!prepared) return;
    const { state, done, total, left } = prepared, name = voice.selectedOptions[0]?.text || "chosen";
    whole.disabled = state === "ready";
    whole.textContent = state === "ready" ? "✓ Audio ready"
      : state === "queued" ? "Waiting its turn · Cancel"
      : state === "preparing" ? `Stop preparing · ${done} of ${total}${left === null ? "" : " · " + minutes(left)}`
      : done ? `Prepare audio (${done} of ${total} ready)` : "Prepare audio";
    whole.title = state === "ready" ? `The whole document is ready in the ${name} voice`
      : busy() ? "It carries on if you close the document or the tab, while the board is running"
      : `Generate the whole document in the ${name} voice now, so it later plays without waiting`;
  }
  // "check" looks at what is there, "start" and "stop" change it, "status" asks how a running one is going.
  async function preparation(action) {
    clearTimeout(timer);
    const mine = ++asking;
    try {
      await listVoices();
      if (mine !== asking || !readable || problem) return;
      const texts = action === "check" || action === "start" ? everything() : undefined;
      if (texts && !texts.length) return;
      const info = await call("/api/speech/prepare", { method: "POST",
        headers: Board.HEADERS,
        body: JSON.stringify({ action, doc, voice: voice.value, texts }) });
      if (mine !== asking) return;
      if (action === "stop" || action === "status" && info.state === "idle") return preparation("check");  // finished or stopped
      prepared = info;
      if (info.state === "failed") say(`Couldn't prepare the audio: ${info.error}`, true);
      drawPrepare();
      if (busy()) timer = setTimeout(() => preparation("status"), 2000);
    } catch (e) {
      if (mine !== asking) return;
      if (action === "start") say(`Couldn't prepare the audio: ${e.message}`, true);
      if (action === "status") timer = setTimeout(() => preparation("status"), 5000);
    }
  }
  whole.onclick = () => { say(""); whole.disabled = true; preparation(busy() ? "stop" : "start"); };
  for (const button of [play, from]) button.addEventListener("pointerdown", e => e.preventDefault());  // keeps the highlight
  stopButton.onclick = stop;
  rate.onchange = () => { saved("rate", rate.value); audio.defaultPlaybackRate = audio.playbackRate = +rate.value; };
  voice.onchange = () => {
    saved("voice", voice.value);
    clips = new Map();
    prepared = null; drawPrepare(); preparation("check");
    if (state !== "off") speak();  // the current sentence again, in the new voice
  };
  if (saved("rate")) rate.value = saved("rate");

  // ---- called by the reading window ----
  function clear() {
    readable = false; stop(); play.hidden = from.hidden = true;
    clearTimeout(timer); asking++; doc = prepared = null; drawPrepare();
  }
  function show(path) {
    readable = true; play.hidden = from.hidden = false;
    doc = path; preparation("check");
  }
  const halt = () => { if (state !== "off") stop(); };
  return { show, clear, halt };
})();
