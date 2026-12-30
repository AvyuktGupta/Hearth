// Shared interface pieces: icons, dates, motion helpers and the command palette.

import { flameStyle } from "./flame.js?v=1";
import { escapeHtml } from "./markdown.js?v=1";

export const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

export function icon(name) {
  return `<svg class="i" aria-hidden="true"><use href="#i-${name}"/></svg>`;
}

/* ---------- dates ---------- */

const rel = new Intl.RelativeTimeFormat(undefined, { numeric: "auto", style: "short" });

export function relativeTime(iso) {
  const seconds = (new Date(iso) - Date.now()) / 1000;
  if (Number.isNaN(seconds)) return "";
  const abs = Math.abs(seconds);
  if (abs < 60) return "now";
  if (abs < 3600) return rel.format(Math.round(seconds / 60), "minute");
  if (abs < 86400) return rel.format(Math.round(seconds / 3600), "hour");
  if (abs < 86400 * 30) return rel.format(Math.round(seconds / 86400), "day");
  return rel.format(Math.round(seconds / (86400 * 30)), "month");
}

// "5 min. ago" is too long for a sidebar row.
export function shortAge(iso) {
  const s = (Date.now() - new Date(iso)) / 1000;
  if (Number.isNaN(s)) return "";
  if (s < 60) return "now";
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  if (s < 86400) return `${Math.floor(s / 3600)}h`;
  if (s < 86400 * 7) return `${Math.floor(s / 86400)}d`;
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

export function fullDate(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso ?? "");
  return d.toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

/* ---------- motion ---------- */

// Buttons and rows light up dots under the pointer; a press sends out a ring.
const LIT = ".btn, .send, .icon-btn, .pill, .nav-list button, .view-btn, .chip, .slash-menu button, .card, .palette-list button";

export function initLitSurfaces() {
  const place = (el, event) => {
    const box = el.getBoundingClientRect();
    el.style.setProperty("--mx", `${event.clientX - box.left}px`);
    el.style.setProperty("--my", `${event.clientY - box.top}px`);
  };
  document.addEventListener(
    "pointermove",
    (event) => {
      const el = event.target.closest?.(LIT);
      if (el) place(el, event);
    },
    { passive: true }
  );
  if (calm) return;
  document.addEventListener("pointerdown", (event) => {
    const el = event.target.closest?.(LIT);
    if (!el || el.disabled || el.classList.contains("card")) return;
    place(el, event);
    el.classList.remove("struck");
    void el.offsetWidth;
    el.classList.add("struck");
  });
  document.addEventListener("animationend", (event) => {
    if (event.animationName === "strike") event.target.classList.remove("struck");
  });
}

// Slide a list's highlight to its active button.
export function glide(list) {
  const active = list.querySelector("button.active");
  if (!active) {
    list.style.setProperty("--glide-on", "0");
    return;
  }
  const first = !list.style.getPropertyValue("--glide-h");
  if (first) list.classList.add("no-glide");
  const box = active.getBoundingClientRect();
  const frame = list.getBoundingClientRect();
  list.style.setProperty("--glide-y", `${box.top - frame.top + list.scrollTop}px`);
  list.style.setProperty("--glide-x", `${box.left - frame.left + list.scrollLeft}px`);
  list.style.setProperty("--glide-h", `${box.height}px`);
  list.style.setProperty("--glide-w", `${box.width}px`);
  list.style.setProperty("--glide-on", box.height ? "1" : "0");
  if (first) requestAnimationFrame(() => requestAnimationFrame(() => list.classList.remove("no-glide")));
}

// Roll a number to its new value. The final text is always the exact value given.
export function rollNumber(el, value) {
  const text = String(value ?? "");
  const end = Number(text);
  if (text === "" || Number.isNaN(end)) {
    el.textContent = text;
    return;
  }
  const digits = (text.split(".")[1] || "").replace(/0+$/, "") ? 2 : 0;
  const formatter = new Intl.NumberFormat(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits });
  const show = (n) =>
    el.replaceChildren(
      ...formatter.formatToParts(n).reduce((nodes, { type, value }) => {
        if (type === "decimal") {
          nodes.push(Object.assign(document.createElement("span"), { className: "dec", textContent: value }));
        } else if (type === "fraction") nodes.at(-1).textContent += value;
        else nodes.push(value);
        return nodes;
      }, [])
    );
  const start = Number(el.dataset.value || 0);
  el.dataset.value = text;
  if (calm || start === end) {
    show(end);
    return;
  }
  const began = performance.now();
  const tick = (now) => {
    if (el.dataset.value !== text) return;
    const t = Math.min(1, (now - began) / 700);
    show(t === 1 ? end : start + (end - start) * (1 - (1 - t) ** 4));
    if (t < 1) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

// Words arrive glowing and cool to the text colour. Replies reach the page in one
// burst, so pacing happens here. Each word keeps its own start time, which lets the
// markdown be re-rendered mid-stream without restarting the animation.
export function createReveal(onEdge) {
  const starts = [];
  let end = 0;
  let edgeTimer = 0;
  let root = null;

  function track() {
    const now = performance.now();
    if (!root?.isConnected) return;
    const words = root.querySelectorAll(".w");
    let i = words.length - 1;
    while (i > 0 && starts[i] > now) i--;
    if (words[i]) onEdge?.(words[i]);
    if (now < end) edgeTimer = setTimeout(track, 80);
  }

  return {
    paint(el, html) {
      root = el;
      el.innerHTML = html;
      if (calm) {
        onEdge?.(el.lastElementChild || el);
        return;
      }
      const now = performance.now();
      const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      const nodes = [];
      while (walker.nextNode()) if (walker.currentNode.data.trim() && !walker.currentNode.parentElement.closest("button")) nodes.push(walker.currentNode);
      let n = 0;
      for (const node of nodes) {
        const parts = document.createDocumentFragment();
        for (const piece of node.data.split(/(\s+)/)) {
          if (!piece) continue;
          if (!piece.trim()) {
            parts.append(piece);
            continue;
          }
          if (starts[n] === undefined) {
            const previous = n ? starts[n - 1] : now;
            const backlog = Math.max(0, previous - now);
            starts[n] = Math.max(now, previous + 22 / (1 + backlog / 700));
          }
          const word = document.createElement("span");
          word.className = "w";
          word.style.animationDelay = `${Math.round(starts[n] - now)}ms`;
          word.textContent = piece;
          parts.append(word);
          n++;
        }
        node.replaceWith(parts);
      }
      end = n ? starts[n - 1] : now;
      clearTimeout(edgeTimer);
      track();
    },
    remaining: () => Math.max(0, end - performance.now()),
    async settled() {
      while (end > performance.now() && root?.isConnected) await new Promise((r) => setTimeout(r, Math.min(120, end - performance.now() + 10)));
    },
    finish() {
      end = 0;
      clearTimeout(edgeTimer);
      root?.querySelectorAll(".w").forEach((word) => (word.style.animation = "none"));
    },
  };
}

/* ---------- lists ---------- */

// Render rows, animating the whole list when a view opens and only new rows afterwards.
export function renderRows(list, items, build, emptyHtml, entering) {
  const known = list._ids;
  list.replaceChildren();
  list.classList.toggle("enter", !!entering);
  if (!items.length) list.innerHTML = `<div class="empty">${emptyHtml}</div>`;
  items.forEach((item, index) => {
    const row = build(item);
    row.style.setProperty("--n", Math.min(index, 14));
    if (!entering && known && !known.has(item.id)) row.classList.add("is-new");
    list.appendChild(row);
  });
  list._ids = new Set(items.map((item) => item.id));
}

export function leaveRow(row) {
  if (!row || calm) return Promise.resolve();
  const h = row.offsetHeight;
  return row
    .animate(
      [
        { height: `${h}px`, opacity: 1, transform: "none", overflow: "clip" },
        { height: `${h}px`, opacity: 0, transform: "translateX(18px)", overflow: "clip", offset: 0.45 },
        { height: "0px", paddingBlock: "0px", marginBottom: "-8px", borderWidth: "0px", opacity: 0, transform: "translateX(18px)", overflow: "clip" },
      ],
      { duration: 280, easing: "cubic-bezier(.3,0,.2,1)", fill: "forwards" }
    )
    .finished.catch(() => {});
}

/* ---------- command palette ---------- */

export function initPalette({ dialog, input, list, getItems }) {
  let items = [];
  let shown = [];
  let index = 0;

  function score(item, query) {
    const label = item.label.toLowerCase();
    if (!query) return 1;
    const words = query.split(/\s+/);
    const hay = `${label} ${(item.keywords || "").toLowerCase()} ${item.group.toLowerCase()}`;
    if (!words.every((word) => hay.includes(word))) return 0;
    return label.startsWith(query) ? 3 : label.includes(query) ? 2 : 1;
  }

  function select(next, scroll = true) {
    const rows = list.querySelectorAll("button");
    rows[index]?.classList.remove("active");
    rows[index]?.setAttribute("aria-selected", "false");
    index = rows.length ? (next + rows.length) % rows.length : 0;
    const row = rows[index];
    if (!row) return input.removeAttribute("aria-activedescendant");
    row.classList.add("active");
    row.setAttribute("aria-selected", "true");
    input.setAttribute("aria-activedescendant", row.id);
    if (scroll) row.scrollIntoView({ block: "nearest" });
  }

  function render() {
    const query = input.value.trim().toLowerCase();
    shown = items.map((item) => [score(item, query), item]).filter(([s]) => s);
    if (query) shown.sort((a, b) => b[0] - a[0]);
    shown = shown.map(([, item]) => item);
    let group = "";
    list.innerHTML =
      shown
        .map((item, i) => {
          const head = !query && item.group !== group ? `<div class="palette-group" role="presentation">${escapeHtml((group = item.group))}</div>` : "";
          const mark = item.color ? `<span class="ws-dot" style="${flameStyle(item.color)}"></span>` : icon(item.icon || "message");
          return `${head}<button type="button" role="option" id="palette-${i}" data-i="${i}" tabindex="-1">${mark}<span class="palette-label">${escapeHtml(item.label)}</span><span class="palette-side">${escapeHtml(query ? item.group : item.side || "")}</span></button>`;
        })
        .join("") || `<p class="empty">Nothing matches “${escapeHtml(input.value)}”.</p>`;
    index = 0;
    select(0);
    list.scrollTop = 0;
  }

  function run(item) {
    dialog.close();
    item?.run();
  }

  function open() {
    if (dialog.open) return dialog.close();
    if (document.querySelector("dialog[open]")) return;
    items = getItems();
    input.value = "";
    dialog.showModal();
    render();
    input.focus();
  }

  input.addEventListener("input", render);
  input.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      select(index + (event.key === "ArrowDown" ? 1 : -1));
    } else if (event.key === "Enter" && !event.isComposing) {
      event.preventDefault();
      if (shown[index]) run(shown[index]);
    }
  });
  list.addEventListener("pointermove", (event) => {
    const row = event.target.closest("button");
    if (row && Number(row.dataset.i) !== index) select(Number(row.dataset.i), false);
  });
  list.addEventListener("click", (event) => {
    const row = event.target.closest("button");
    if (row) run(shown[Number(row.dataset.i)]);
  });
  closeOnBackdrop(dialog);
  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && !event.shiftKey && !event.altKey && event.key.toLowerCase() === "k") {
      event.preventDefault();
      open();
    }
  });
  return { open };
}

export function closeOnBackdrop(dialog) {
  dialog.addEventListener("pointerdown", (event) => {
    if (event.target !== dialog) return;
    const box = dialog.getBoundingClientRect();
    const inside = event.clientX >= box.left && event.clientX <= box.right && event.clientY >= box.top && event.clientY <= box.bottom;
    if (!inside) dialog.close();
  });
}
