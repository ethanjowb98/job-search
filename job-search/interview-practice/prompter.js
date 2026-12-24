// The practice page's teleprompter: scrolls a video's script over the camera while it records, either at a
// steady speed or following your voice.
//
//   Prompter.preview(script)                  fill without scrolling (the count-in)
//   Prompter.start(script, seconds, stream)   fill and start scrolling
//   Prompter.stop() / toggle() / top()        end, pause or resume, back to the first line
//   Prompter.follow(on)                       follow your voice instead of the timer
//   Prompter.onjump = fn                      told when following moves more than a few words at once
//
// The word matching (tokens, matcher) has no page in it, so it can be tested with node.
const Prompter = (() => {
  const WINDOW = 14;   // how far ahead of the current word speech is looked for
  const norm = word => word.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");
  const tokens = text => String(text).split(/\s+/).map(norm).filter(Boolean);

  // How many of the last words heard line up with the script ending at index j (one skip allowed each side).
  function lined(script, j, heard) {
    let score = 0, s = j, h = heard.length - 1;
    while (h >= 0 && s >= 0 && score < 4) {
      if (script[s] === heard[h]) { score++; s--; h--; }
      else if (s > 0 && script[s - 1] === heard[h]) s--;
      else if (h > 0 && script[s] === heard[h - 1]) h--;
      else if (s > 0 && h > 0 && script[s - 1] === heard[h - 1]) { s--; h--; }  // one word misheard
      else break;
    }
    return score;
  }

  // Where you are in the script: `pos` is the next word to say. It only moves forward, so reading a phrase
  // twice or ad-libbing never jumps back, and silence holds it.
  function matcher(script) {
    let pos = 0;
    return {
      get pos() { return pos; },
      reset() { pos = 0; },
      hear(said) {
        const heard = tokens(said).slice(-6);
        if (!heard.length) return pos;
        const last = heard[heard.length - 1];
        let best = -1, bestScore = 0;
        const consider = (from, to, least) => {
          for (let j = from; j < to && j < script.length; j++) {
            if (script[j] !== last) continue;
            const score = lined(script, j, heard);
            // one word alone counts only when it is long and right where you are
            const enough = score >= least || (score === 1 && least === 2 && j >= pos && j <= pos + 2 && last.length >= 4)
              || (score === 1 && j === pos);
            if (enough && score > bestScore) { best = j; bestScore = score; }
          }
        };
        consider(pos, pos + WINDOW, 2);
        if (best < 0) consider(pos + WINDOW, script.length, 3);  // you skipped ahead
        if (best >= 0) pos = best + 1;
        return pos;
      },
    };
  }

  // ---------------------------------------------------------------- the page
  const $ = id => document.getElementById(id);
  const Speech = typeof window === "undefined" ? null : window.SpeechRecognition || window.webkitSpeechRecognition;
  const LANG = "en-US";
  const NO_SCRIPT = "(No script written for this video. Speak from the title above.)";
  let words = [], spans = [], match = null, stream = null;
  let raf = 0, pos = 0, base = 0, paused = false, running = false, following = false, recognition = null;

  const status = text => { document.querySelectorAll(".pStatus").forEach(el => el.textContent = text || ""); };

  // "local": recognition runs in this browser. "install": it can, after a download. "cloud": the browser
  // sends the audio away to do it. "none": no speech recognition.
  async function engine() {
    if (!Speech) return "none";
    try {
      if (Speech.available) {
        const found = await Speech.available({ langs: [LANG], processLocally: true });
        if (found === "available") return "local";
        if (found === "downloadable" || found === "downloading") return "install";
      }
    } catch {}
    return "cloud";
  }
  async function install() {
    try { return await Speech.install({ langs: [LANG], processLocally: true }); } catch { return false; }
  }

  function fill(script) {
    const box = $("pText");
    box.textContent = "";
    words = []; spans = [];
    for (const part of String(script).split(/(\s+)/)) {
      if (!norm(part)) { box.append(part); continue; }
      const span = document.createElement("span");
      span.textContent = part;
      box.append(span);
      spans.push(span);
      words.push(norm(part));
    }
    match = matcher(words);
  }

  function mark() {
    spans.forEach((span, i) => {
      span.classList.toggle("said", following && i < match.pos);
      span.classList.toggle("now", following && i === match.pos);
    });
  }

  function listen() {
    if (!running || !following || recognition) return;
    const r = new Speech();
    r.lang = LANG; r.continuous = true; r.interimResults = true;
    engine().then(kind => {
      if (recognition !== r) return;
      if (kind === "local") r.processLocally = true;
      const track = stream?.getAudioTracks()[0];
      try { track && kind === "local" ? r.start(track) : r.start(); }
      catch { try { r.start(); } catch (e) { stopFollowing(`Voice following isn't available (${e.message}). Scrolling on the timer.`); } }
      status(kind === "local" ? "Following your voice on this computer. Pause or ad-lib and the script waits."
        : "Following your voice (the browser sends the audio to Google). Pause or ad-lib and the script waits.");
    });
    r.onresult = e => {
      let said = "";
      for (let i = Math.max(0, e.results.length - 3); i < e.results.length; i++) said += " " + e.results[i][0].transcript;
      const from = match.pos;
      match.hear(said);
      if (match.pos - from > 3 && api.onjump)
        api.onjump({ from, to: match.pos, word: words[match.pos - 1], heard: said.trim().split(/\s+/).slice(-8).join(" ") });
      mark();
    };
    r.onerror = e => {
      if (e.error !== "no-speech" && e.error !== "aborted")
        stopFollowing(`Voice following stopped (${e.error}). Scrolling on the timer.`);
    };
    r.onend = () => { if (recognition === r) { recognition = null; if (following && running) setTimeout(listen, 250); } };
    recognition = r;
  }
  function deafen() {
    const r = recognition;
    recognition = null;
    if (r) try { r.abort(); } catch {}
  }
  function stopFollowing(why) {
    following = false;
    deafen();
    pos = $("pBox").scrollTop;
    mark();
    status(why);
    document.querySelectorAll(".pFollow").forEach(box => box.checked = false);
  }

  function follow(on) {
    if (following === on) return;
    following = on;
    if (!on) { deafen(); pos = $("pBox").scrollTop; status(""); }
    if (match) mark();
    if (on) listen();
  }

  function start(script, seconds, media) {
    stream = media;
    fill(script || NO_SCRIPT);
    const box = $("pBox");
    box.scrollTop = 0;
    base = Math.max(6, (box.scrollHeight - box.clientHeight) / Math.max(10, seconds));  // done in the time limit
    pos = 0; paused = false; running = true;
    $("pPlay").textContent = "Pause";
    let last = performance.now();
    cancelAnimationFrame(raf);
    const tick = now => {
      const dt = (now - last) / 1000;
      last = now;
      if (paused) pos = box.scrollTop;
      else if (following) {  // glide the word you're on to the cue line
        const span = spans[Math.min(match.pos, spans.length - 1)];
        if (span) {
          const target = span.offsetTop - box.clientHeight * 0.35;
          pos += (Math.max(0, target) - pos) * Math.min(1, dt * 4);
          box.scrollTop = pos;
        }
      } else {
        pos += base * (+$("pSpeed").value / 100) * dt;
        box.scrollTop = pos;
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    mark();
    listen();
  }
  function preview(script) {
    fill(script || NO_SCRIPT);
    $("pBox").scrollTop = 0;
    mark();
  }
  function stop() { running = false; cancelAnimationFrame(raf); deafen(); }
  function toggle() { paused = !paused; $("pPlay").textContent = paused ? "Resume" : "Pause"; }
  function top() { pos = 0; $("pBox").scrollTop = 0; match?.reset(); if (match) mark(); }

  const api = { tokens, matcher, engine, install, preview, start, stop, toggle, top, follow, onjump: null,
                get following() { return following; } };
  return api;
})();
if (typeof module !== "undefined") module.exports = Prompter;
