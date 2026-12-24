// The Recorder in the side panel: the list of scripts ("r0") and one script with its takes ("r<id>").
// Which buttons show comes from the server (jobboard/model.py studio_actions, take_actions). Uses app.js's
// panel helpers, which exist by the time any of this runs.
const Studio = (() => {
  const PURPOSE = { intro: "Intro", rehearsal: "Rehearsal", other: "Other" };
  const timers = {};      // field -> pending autosave
  const pending = {};     // field -> the save it will make
  let renaming = null;    // the take whose name is being typed

  const api = body => post("/api/studio", body);
  const words = text => (text.trim().match(/\S+/g) || []).length;
  const clock = s => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;
  const when = t => (t.date ? shortDate(t.date) : t.id) + (t.time ? ", " + t.time : "");

  async function show(key, refresh) {
    const id = +key.slice(1);
    if (shownKey !== key) {
      panelForm = false; shownKey = null; goneKey = null; renaming = null;
      setHead("Recorder", "");
      $("dBody").innerHTML = `<p class="loading" role="status">Loading…</p>`;
      $("drawer").classList.add("open");
      markSelected();
      paintPanel();
    }
    let res, data;
    try {
      res = await fetch(id ? `/api/studio/${id}` : "/api/studio", { cache: "no-store" });
      data = await res.json();
    } catch {
      if (openKey === key && !refresh) $("dBody").innerHTML = `<p class="loading" role="alert">Couldn't load the Recorder: can't reach the board.</p>`;
      return;
    }
    if (openKey !== key) return;
    if (!res.ok) {
      if (id && res.status === 404) return openDetail("r0");
      $("dBody").innerHTML = `<p class="loading" role="alert">${esc(data.error === "not found" ? "Restart the board to use the Recorder." : data.error || "Couldn't load the Recorder.")}</p>`;
      return;
    }
    const scroll = shownKey === key ? $("dBody").scrollTop : 0;
    shownKey = key;
    id ? drawScript(key, data) : drawList(data);
    $("dBody").scrollTop = scroll;
    paintPanel();
  }

  // ---------------------------------------------------------------- the list
  function scriptRow(s) {
    const best = s.takes.find(t => t.best);
    const waiting = s.takes.filter(t => t.needs_review).length;
    const bits = [PURPOSE[s.purpose] || s.purpose, s.takes.length ? `${s.takes.length} take${s.takes.length === 1 ? "" : "s"}` : "no takes yet",
      best ? `best: ${when(best)}` : "", waiting ? `${waiting} not reviewed` : ""].filter(Boolean).join(" · ");
    return `<div class="doc-row"><button type="button" class="doc st-row" data-open="r${s.id}"><span><b>${esc(s.title)}</b><small>${esc(bits)}</small></span></button>${runChip("r" + s.id)}</div>`;
  }
  function askRow(a) {
    const bits = [a.seconds ? `${a.seconds} s limit` : "", a.video?.recorded ? "recorded" : "",
      a.has_script ? "" : "no script yet: write it on the card"].filter(Boolean).join(" · ");
    return `<div class="st-ask"><span><b>${esc(splitName(a.company)[0])} · "${esc(a.label)}"</b><small>${esc(bits)}</small></span>
      ${a.has_script ? `<button type="button" class="primary" data-ask-record="${a.id}">● Record</button>` : ""}
      <button type="button" data-open="${esc(a.card)}">Card</button></div>`;
  }
  function drawList({ scripts, asks }) {
    setHead("Recorder", "Scripts, takes and posting videos");
    $("dBody").innerHTML = `
      <button type="button" class="primary" id="stNew">+ New script</button>
      <h3 class="st-head">My scripts</h3>
      ${scripts.length ? `<div class="docs">${scripts.map(scriptRow).join("")}</div>`
        : `<div class="empty">No scripts yet. Write one, or give a few points and let Claude draft it.<br>It scrolls over your camera while you record.</div>`}
      ${asks.length ? `<h3 class="st-head">Posting video asks</h3>${asks.map(askRow).join("")}` : ""}
      <div data-phone-slot></div>`;
    $("stNew").onclick = async () => {
      try { const res = await api({ action: "add", title: "New script" }); await openDetail("r" + res.id); $("stTitle")?.select(); }
      catch (err) { toast(`Couldn't add a script: ${err.message}`, true); }
    };
    $("dBody").querySelectorAll("[data-open]").forEach(b => b.onclick = () => openDetail(b.dataset.open));
    $("dBody").querySelectorAll("[data-ask-record]").forEach(b => b.onclick = () => record(b, "/api/asks/record", +b.dataset.askRecord));
  }

  // ---------------------------------------------------------------- one script
  async function record(button, url, id) {
    button.disabled = true;
    try {
      await flush();
      const res = await post(url, { id });
      if (res.remote) {
        const slot = $("dBody").querySelector("[data-phone-slot]");
        slot.innerHTML = `<div class="session"><span class="info"><span>Practice page ready</span></span>
          <span class="links"><a class="take" href="${esc(res.url)}" target="_blank" rel="noopener">Open recorder ↗</a></span></div>`;
        slot.scrollIntoView({ block: "nearest" });
      } else toast(res.message);
    } catch (err) { toast(err.message, true); }
    button.disabled = false;
  }

  function takeCard(t) {
    const sum = t.summary || {};
    const result = !t.video ? "Recording deleted"
      : t.needs_review ? (t.review ? "recorded again, not re-reviewed" : t.interrupted ? "interrupted · not reviewed yet" : "not reviewed yet")
      : [sum.content != null ? `Content ${sum.content}/5` : "", sum.voice ? `Delivery: ${sum.voice}` : "", sum.camera ? `Quality: ${sum.camera}` : ""].filter(Boolean).join(" · ") || "Reviewed";
    const name = renaming === t.id
      ? `<input type="text" class="st-name" data-name="${esc(t.id)}" value="${esc(t.name)}" placeholder="${esc(when(t))}" maxlength="120" aria-label="Take name">`
      : `<b>${t.best ? "★ " : ""}${esc(t.name || when(t))}</b>`;
    const meta = [t.name ? when(t) : "", t.seconds != null ? clock(t.seconds) : "", result].filter(Boolean).join(" · ");
    const links = [t.video ? `<a class="take" href="${esc(fileUrl(t.video))}" target="_blank" rel="noopener">▶ Play</a>` : "",
      t.video && !t.interrupted ? `<a class="take" href="/api/studio/take/${encodeURIComponent(t.id)}/download" download title="The speaking part only: the calibration seconds are cut off">Download</a>` : "",
      t.review ? `<button type="button" class="doc" data-doc="${esc(t.review)}">Review report</button>` : ""].join("");
    return `<div class="st-take ${t.best ? "best" : ""}">
      <div class="st-take-head">${name}<small>${esc(meta)}</small></div>
      <div class="card-actions">${links}${t.actions.map(a => a.skill
        ? `<button type="button" class="run ${a.style}" data-review="${esc(a.question)}" title="${esc(a.title)}">▶ ${esc(a.label)}</button>`
        : actionBtn("r0", a)).join("")}</div></div>`;
  }

  function drawScript(key, { script: s, takes, running, purposes, actions }) {
    const writing = running === "studio-script";
    setHead(s.title, "Recorder", "", runChip(key));
    const write = actions.write.map(a => a.running ? runChip(key)
      : `<button type="button" class="run" data-write title="${esc(a.title)}">▶ ${esc(a.label)}</button>`).join("");
    $("dBody").innerHTML = `
      <button type="button" class="more" data-open="r0">‹ All scripts</button>
      <label class="st-field">Title<input type="text" id="stTitle" data-field="title" value="${esc(s.title)}" maxlength="120"></label>
      <div class="st-line">
        ${segmented("stPurpose", "Purpose", purposes.map(p => [p, PURPOSE[p] || p]), s.purpose)}
        <label class="st-limit">Limit <input type="number" id="stSeconds" data-field="seconds" value="${esc(s.seconds)}" min="10" max="1800" step="5"> s</label>
      </div>
      <label class="st-field">What it should cover
        <span class="st-line"><input type="text" id="stBrief" data-field="brief" value="${esc(s.brief)}" maxlength="2000" placeholder="e.g. QA automation, leading a small team, what I want next">${write}</span></label>
      <label class="st-field"><span>Script <span id="stSaved" role="status"></span></span>
        <textarea id="stText" data-field="text" ${writing ? "readonly" : ""} placeholder="${writing ? "Claude is writing the script. It appears here when it's saved." : "Write it as you would say it: short sentences."}">${esc(s.text)}</textarea></label>
      <div class="st-line"><span id="stPace" class="st-pace"></span>
        <button type="button" class="primary" id="stRecord" title="${esc(actions.record.title)}" ${writing ? "disabled" : ""}>${esc(actions.record.label)}</button></div>
      <div data-phone-slot></div>
      <h3 class="st-head">Takes</h3>
      ${takes.length ? takes.map(takeCard).join("") + `<p class="st-note">Download sends only the speaking part: the "Get ready" and calibration seconds are cut off.</p>`
        : `<div class="empty">No takes yet</div>`}
      ${takes.length ? "" : `<button type="button" class="danger" id="stDelete">Delete script</button>`}`;

    const pace = () => {
      const n = words($("stText").value), secs = Math.round(n / 130 * 60), limit = +$("stSeconds").value || 60;
      $("stPace").textContent = n ? `${n} words · about ${clock(secs)} of ${clock(limit)}` : "About 130 words make a minute";
      $("stPace").classList.toggle("over", secs > limit);
    };
    pace();
    $("dBody").querySelectorAll("[data-field]").forEach(el => {
      el.oninput = () => { pace(); if (el.dataset.field === "seconds") return; queue(s.id, el, 900); };
      el.onchange = () => { pace(); queue(s.id, el, 0); };
    });
    $("dBody").querySelectorAll("input[name=stPurpose]").forEach(r => r.onchange = async () => {
      try { await api({ action: "save", id: s.id, purpose: r.value }); } catch (err) { toast(`Couldn't save: ${err.message}`, true); }
    });
    $("dBody").querySelector("[data-open]").onclick = async () => { await flush(); openDetail("r0"); };
    $("stRecord").onclick = e => record(e.currentTarget, "/api/studio/record", s.id);
    const writeBtn = $("dBody").querySelector("[data-write]");
    if (writeBtn) writeBtn.onclick = async () => {
      if ($("stText").value.trim() && !confirm("Replace this script with a new draft from Claude?")) return;
      writeBtn.disabled = true;
      await flush();
      await runSkill("studio-script", key, writeBtn);
    };
    if ($("stDelete")) $("stDelete").onclick = async () => {
      if (!confirm("Delete this script?")) return;
      try { await flush(); await api({ action: "delete", id: s.id }); await openDetail("r0"); }
      catch (err) { toast(`Couldn't delete: ${err.message}`, true); }
    };
    $("dBody").querySelectorAll("button[data-review]").forEach(b => b.onclick = () => runSkill("studio-review", key, b, b.dataset.review));
    $("dBody").querySelectorAll("button[data-doc]").forEach(b => b.onclick = () => Reader.open(b.dataset.doc));
    const again = () => openDetail(key);
    const mark = async body => { try { await api({ action: "take", ...body }); again(); } catch (err) { toast(err.message, true); } };
    bindActions({
      best: folder => mark({ folder, best: !takes.find(t => t.id === folder).best }),
      rename: folder => { renaming = folder; again().then(() => $("dBody").querySelector("[data-name]")?.focus()); },
      delete: (folder, b) => practiceAction("delete", folder, b),
    });
    const box = $("dBody").querySelector("[data-name]");
    if (box) {
      const done = keep => { if (renaming !== box.dataset.name) return; renaming = null; const name = box.value; box.defaultValue = name; box.blur(); keep ? mark({ folder: box.dataset.name, name }) : again(); };
      box.onkeydown = e => { if (e.key === "Enter") done(true); else if (e.key === "Escape") { e.preventDefault(); done(false); } };
      box.onblur = () => done(true);
    }
  }

  // ---------------------------------------------------------------- autosave
  function queue(id, el, delay) {
    const field = el.dataset.field;
    clearTimeout(timers[field]);
    pending[field] = async () => {
      delete pending[field];
      const value = el.value;
      try {
        await api({ action: "save", id, [field]: value });
        el.defaultValue = value;  // saved: the board may refresh the panel again
        if (field === "title" && $("dTitle") && openKey === "r" + id) $("dTitle").textContent = value;
        if ($("stSaved")) $("stSaved").textContent = "· saved";
      } catch (err) { toast(`Couldn't save: ${err.message}`, true); }
    };
    if (!delay) return pending[field]();
    if ($("stSaved")) $("stSaved").textContent = "";
    timers[field] = setTimeout(() => pending[field]?.(), delay);
  }
  async function flush() {
    Object.values(timers).forEach(clearTimeout);
    await Promise.all(Object.values(pending).map(save => save()));
  }

  return { show };
})();
