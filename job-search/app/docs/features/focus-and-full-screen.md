# Focus and full screen

## What it does

- **Focus** goes full screen and shows one section at a time (**3 of 8**). Everything is dimmed except the
  paragraph you're on. The light follows scrolling, a click, **↑ ↓**, or the voice while reading aloud. **← →** or
  **‹ ›** change section. The comments panel is hidden: it appears only while you write a comment, or when you press
  **answered**.
- **Full screen** fills the screen with the whole document or PDF. Nothing is dimmed or split. It stays on as you
  follow links. **Focus** works from inside it, and **Exit focus** returns to full screen.
- **Esc** leaves either mode.

## How it works

Everything runs in the browser, in `web/js/focus.js` (`Focus`), with no server side.

- `split()` cuts the rendered document into sections at its headings. `section(i)` shows one section and
  `light(block)` lights one paragraph.
- **Hooks used by the other modules:**
  - **Read aloud:** `Focus.follow(range)` keeps the light on the sentence being read, `current()` tells it where to
    start, and `upcoming()` lets it prepare the next section.
  - **Comments:** `Focus.reveal(node)` jumps to the section holding a comment's passage, `answers(n)` shows the
    answered count, and `peek()` / `stay()` show the comments panel.
  - **Reader:** calls `Focus.show()` and `Focus.clear()` when a document opens.
- Changing section stops read aloud (`Speech.halt()`).

## Where it lives

| Part | File |
|---|---|
| Page | `web/js/focus.js`; styles in `web/css/reader.css` |

## Rules and limits

- Focus works on rendered documents only. Full screen also works on PDFs.
- Reading status and Prepare audio are hidden in focus mode.

## Tests

None automated. Check by hand in the reading window: enter Focus, change sections, read aloud across a section end,
and open a comment.

## Changing it

Keep the cross-module calls optional (`window.Focus?.`), because the reader also loads on pages that don't include
every module.
