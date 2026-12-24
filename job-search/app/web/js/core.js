"use strict";
// What every script on the board and quiz pages shares. Loaded first; the others use `Board`.
//   Board.$(id)                    an element by its id
//   Board.esc(text)                text made safe to put in HTML
//   Board.store.get(k) / set(k, v) this browser's saved settings, as text, under "board.<k>" (never throws)
//   Board.store.json(k) / json(k, v)  the same, as JSON
//   Board.HEADERS                  what every request to the board sends (the server refuses writes without X-Board)
//   Board.post(url, body)          POST JSON; resolves to the answer, or throws Error(the server's message)
window.Board = (() => {
  const $ = id => document.getElementById(id);
  const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ESC[c]);
  const store = {
    get(k) { try { return localStorage.getItem("board." + k); } catch { return null; } },
    set(k, v) { try { localStorage.setItem("board." + k, v); } catch {} },
    json(k, v) {
      if (v === undefined) { try { return JSON.parse(store.get(k)); } catch { return null; } }
      store.set(k, JSON.stringify(v));
    },
  };
  // Only the board's own page carries the terminal token; the quiz page has none and needs none.
  const token = document.querySelector('meta[name="term-token"]')?.content || "";
  const HEADERS = { "Content-Type": "application/json", "X-Board": "1", ...(token ? { "X-Term-Token": token } : {}) };
  async function post(url, body) {
    const res = await fetch(url, { method: "POST", headers: HEADERS, body: JSON.stringify(body ?? {}) });
    let data = {};
    try { data = await res.json(); } catch {}
    if (!res.ok) throw new Error(data.error || res.statusText);
    return data;
  }
  return { $, esc, store, HEADERS, token, post };
})();
