// The memory graph: workspaces, memories and the topics they share, held apart
// by a small force simulation.
//
// Like the fire, the canvas stays in software (willReadFrequently) so VRAM is
// left to the language model, and the loop stops once nothing is moving.

import { DEFAULT_FLAME, flame } from "./flame.js?v=1";

const TEXT = "#f3eee8";
const MUTED = "#b9aea6";
const HALO = "#080606";
const FONT = `"Hanken Grotesk", "Segoe UI", system-ui, sans-serif`;
const RADIUS = { workspace: 13, memory: 7, topic: 4.5 };
const LINK = { workspace: { length: 74, pull: 0.2 }, topic: { length: 96, pull: 0.07 } };
const MIN_ZOOM = 0.25;
const MAX_ZOOM = 3;

const clamp = (n, lo, hi) => (n < lo ? lo : n > hi ? hi : n);
const shorten = (text, max) => {
  const line = text.replace(/\s+/g, " ").trim();
  return line.length > max ? `${line.slice(0, max - 1).trimEnd()}…` : line;
};

export function createGraph(canvas, { still = false, onSelect } = {}) {
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  const nodes = new Map();
  let links = [];
  let near = new Map(); // node id -> ids it is linked to
  let width = 0;
  let height = 0;

  const view = { k: 1, x: 0, y: 0 };
  let following = true; // keep everything in frame until the user pans or zooms
  let energy = 0;
  let visible = false;
  let running = false;
  let last = 0;

  let selected = null;
  let hovered = null;
  let hits = null; // memory node ids matching a search
  let lit = null; // ids to keep bright, or null when nothing is singled out
  let press = null;
  let pointer = null; // where the mouse rests on the canvas

  /* ---------- data ---------- */

  function setData(data) {
    const first = !nodes.size;
    const incoming = new Set(data.nodes.map((node) => node.id));
    let changed = false;

    links = data.links.map((link) => ({ ...link }));
    near = new Map(data.nodes.map((node) => [node.id, new Set()]));
    for (const link of links) {
      near.get(link.source).add(link.target);
      near.get(link.target).add(link.source);
    }
    for (const node of nodes.values()) {
      if (!incoming.has(node.id) && !node.leaving) {
        node.leaving = true;
        changed = true;
      }
    }
    data.nodes.forEach((item, i) => {
      let node = nodes.get(item.id);
      if (!node) {
        // Arrive beside something already on screen, otherwise on a loose spiral.
        const beside = [...near.get(item.id)].map((id) => nodes.get(id)).find(Boolean);
        const angle = i * 2.4;
        const reach = beside ? 26 : 16 * Math.sqrt(i + 1);
        node = {
          x: (beside?.x || 0) + Math.cos(angle) * reach,
          y: (beside?.y || 0) + Math.sin(angle) * reach,
          vx: 0,
          vy: 0,
          show: 0,
          bright: 1,
          labelled: 0,
          born: first ? 0 : performance.now(),
        };
        nodes.set(item.id, node);
        changed = true;
      }
      const degree = near.get(item.id).size;
      const grow = item.kind === "memory" ? 0 : Math.min(item.kind === "topic" ? 5 : 9, Math.sqrt(degree) * 1.4);
      Object.assign(node, item, {
        leaving: false,
        degree,
        r: RADIUS[item.kind] + grow,
        tint: flame(item.color || DEFAULT_FLAME).vars,
      });
    });
    for (const link of links) {
      link.a = nodes.get(link.source);
      link.b = nodes.get(link.target);
    }
    if (selected && !incoming.has(selected)) selected = null;
    if (hovered && !incoming.has(hovered)) hovered = null;
    if (changed) energy = Math.max(energy, first ? 1 : 0.6);
    relight();
  }

  // A memory lights its topics and, through them, the memories it is related to.
  function around(id) {
    const out = new Set([id, ...(near.get(id) || [])]);
    if (nodes.get(id)?.kind === "memory") {
      for (const next of near.get(id)) if (nodes.get(next).kind === "topic") for (const other of near.get(next)) out.add(other);
    }
    return out;
  }

  function relight() {
    const focus = hovered || selected;
    lit = focus ? around(focus) : hits;
    wake();
  }

  function select(id) {
    selected = id;
    relight();
    onSelect?.();
  }

  // The selected node and the memories around it, closest first.
  function selection() {
    const node = nodes.get(selected);
    if (!node) return null;
    const ids = [...around(selected)].filter((id) => nodes.get(id).kind === "memory");
    return { node, memories: ids.map((id) => nodes.get(id).memory) };
  }

  /* ---------- simulation ---------- */

  function step() {
    const all = [...nodes.values()];
    for (let i = 0; i < all.length; i++) {
      const a = all[i];
      for (let j = i + 1; j < all.length; j++) {
        const b = all[j];
        let dx = b.x - a.x;
        let dy = b.y - a.y;
        if (!dx && !dy) dx = 0.1 + i * 0.01;
        const d2 = Math.max(60, dx * dx + dy * dy);
        const d = Math.sqrt(d2);
        const gap = a.r + b.r + 16 - d;
        // Falling off with distance, not its square, keeps spacing even at any size.
        const push = (13 / d2) * energy + (gap > 0 ? (gap * 0.05) / d : 0);
        const weightA = b.kind === "workspace" ? 2.2 : 1;
        const weightB = a.kind === "workspace" ? 2.2 : 1;
        a.vx -= dx * push * weightA;
        a.vy -= dy * push * weightA;
        b.vx += dx * push * weightB;
        b.vy += dy * push * weightB;
      }
    }
    for (const { a, b, kind } of links) {
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const d = Math.hypot(dx, dy) || 1;
      const { length, pull } = LINK[kind];
      const force = ((d - length) / d) * pull * energy;
      const share = a.degree / (a.degree + b.degree); // the busier end moves less
      a.vx += dx * force * (1 - share);
      a.vy += dy * force * (1 - share);
      b.vx -= dx * force * share;
      b.vy -= dy * force * share;
    }
    // Wide frames get a wide layout: gravity is weaker along the long side.
    const wide = clamp(width / (height || 1), 0.5, 2.5);
    for (const node of all) {
      node.vx -= (node.x * 0.009 * energy) / wide;
      node.vy -= node.y * 0.009 * energy * wide;
      node.vx = clamp(node.vx * 0.62, -40, 40);
      node.vy = clamp(node.vy * 0.62, -40, 40);
      if (node === press?.node && press.moved) continue;
      node.x += node.vx;
      node.y += node.vy;
    }
    const floor = press?.node && press.moved ? 0.3 : 0;
    energy += (floor - energy) * 0.022;
    if (energy < 0.004) energy = 0;
  }

  function fitted() {
    let [left, right, top, bottom] = [Infinity, -Infinity, Infinity, -Infinity];
    for (const node of nodes.values()) {
      if (node.leaving) continue;
      left = Math.min(left, node.x - node.r);
      right = Math.max(right, node.x + node.r);
      top = Math.min(top, node.y - node.r);
      bottom = Math.max(bottom, node.y + node.r);
    }
    if (left > right) return { k: 1, x: width / 2, y: height / 2 };
    const k = clamp(Math.min((width - Math.min(150, width * 0.22)) / (right - left), (height - 116) / (bottom - top)), MIN_ZOOM, 1.5);
    return { k, x: width / 2 - ((left + right) / 2) * k, y: height / 2 - ((top + bottom) / 2) * k };
  }

  // Ease the frame and every fade. Returns true while something still moves.
  function settle(dt, now) {
    const quick = still ? 1 : 1 - Math.exp(-dt * 10);
    let moving = false;
    if (following && !press) {
      const target = fitted();
      for (const key of ["k", "x", "y"]) {
        const gap = target[key] - view[key];
        if (Math.abs(gap) > (key === "k" ? 0.001 : 0.2)) moving = true;
        view[key] += gap * (still ? 1 : 1 - Math.exp(-dt * 5));
      }
    }
    const ease = (node, key, target) => {
      const gap = target - node[key];
      if (Math.abs(gap) < 0.01) node[key] = target;
      else {
        node[key] += gap * quick;
        moving = true;
      }
    };
    const named = placeLabels();
    for (const node of nodes.values()) {
      ease(node, "show", node.leaving ? 0 : 1);
      ease(node, "bright", !lit || lit.has(node.id) ? 1 : 0.22);
      ease(node, "labelled", named.has(node) ? 1 : 0);
      if (node.leaving && !node.show) nodes.delete(node.id);
      if (now - node.born < 1100) moving = true;
    }
    return moving;
  }

  /* ---------- drawing ---------- */

  const at = (node) => [node.x * view.k + view.x, node.y * view.k + view.y];
  const size = (node) => node.r * clamp(Math.sqrt(view.k), 0.6, 1.5) * node.show;

  function labelOf(node) {
    if (node.kind === "workspace") return { text: shorten(node.label, 28), font: `650 14px ${FONT}`, color: TEXT };
    if (node.kind === "topic") return { text: shorten(node.label, 24), font: `500 13px ${FONT}`, color: MUTED };
    return { text: shorten(node.label, node.id === (hovered || selected) ? 60 : 26), font: `400 12.5px ${FONT}`, color: TEXT };
  }

  // Give out label space by importance; whatever would overlap goes unnamed.
  function placeLabels() {
    const focus = hovered || selected;
    const crowded = nodes.size > 40;
    const rank = (node) => {
      if (node.id === focus) return 0;
      if (node.kind === "workspace") return lit && !lit.has(node.id) ? 9 : 1;
      if (lit) return lit.has(node.id) ? (node.kind === "topic" ? 2 : 3) : 9;
      if (node.kind === "topic") return 4 - Math.min(1, node.degree / 50);
      return crowded && view.k < 1.3 ? 9 : 5;
    };
    const order = [...nodes.values()].map((node) => [rank(node), node]).filter(([n, node]) => n < 9 && !node.leaving);
    order.sort((a, b) => a[0] - b[0]);
    // Labels may cross small points but never a workspace.
    const hubs = [...nodes.values()].filter((node) => node.kind === "workspace");
    const taken = hubs.map((node) => {
      const [x, y] = at(node);
      const r = size(node);
      return [x - r, y - r, x + r, y + r];
    });
    const named = new Set();
    for (const [n, node] of order) {
      const { text, font } = labelOf(node);
      const [x, y] = at(node);
      ctx.font = font;
      const half = ctx.measureText(text).width / 2 + 4;
      const box = [x - half, y + size(node) + 3, x + half, y + size(node) + 21];
      if (n && taken.some((t) => box[0] < t[2] && box[2] > t[0] && box[1] < t[3] && box[3] > t[1])) continue;
      taken.push(box);
      named.add(node);
    }
    return named;
  }

  function disc(x, y, r, color) {
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(x, y, Math.max(0, r), 0, Math.PI * 2);
    ctx.fill();
  }

  function draw(now) {
    if (!width) return;
    const ratio = Math.min(2, devicePixelRatio || 1);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    ctx.lineCap = "round";
    const focus = hovered || selected;

    for (const { a, b, kind } of links) {
      const strong = focus && lit?.has(a.id) && lit.has(b.id) && (kind === "topic" || a.id === focus || b.id === focus);
      const [ax, ay] = at(a);
      const [bx, by] = at(b);
      ctx.globalAlpha = Math.min(a.show, b.show) * (strong ? 0.9 : 0.42 * Math.min(a.bright, b.bright));
      ctx.strokeStyle = strong ? a.tint["--hot"] : a.tint["--accent"];
      ctx.lineWidth = kind === "topic" ? 2 : 1.2;
      ctx.setLineDash(kind === "topic" ? [0.1, 5] : []);
      ctx.beginPath();
      ctx.moveTo(ax, ay);
      ctx.lineTo(bx, by);
      ctx.stroke();
      if (strong && !still) {
        // Sparks run outward from whatever is singled out.
        const outward = b.id === focus || (a.id !== focus && a.kind === "memory");
        const t = (now / 1300 + (a.degree * 0.37 + b.degree * 0.19)) % 1;
        const p = outward ? 1 - t : t;
        ctx.globalAlpha = Math.sin(t * Math.PI);
        disc(ax + (bx - ax) * p, ay + (by - ay) * p, 2.4, a.tint["--glowing"]);
      }
    }
    ctx.setLineDash([]);

    for (const node of nodes.values()) {
      const [x, y] = at(node);
      const r = size(node);
      const alpha = node.show * node.bright;
      const age = now - node.born;
      if (node.born && age < 1100 && !still) {
        ctx.globalAlpha = (1 - age / 1100) * 0.8;
        ctx.strokeStyle = node.tint["--glowing"];
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(x, y, r + (age / 1100) * 34, 0, Math.PI * 2);
        ctx.stroke();
      }
      // An opaque base stops links showing through a dimmed node.
      ctx.globalAlpha = node.show;
      disc(x, y, r + 1.5, HALO);
      ctx.globalAlpha = alpha;
      if (node.kind === "workspace") {
        disc(x, y, r, node.tint["--ember"]);
        disc(x, y, r * 0.72, node.tint["--accent"]);
        disc(x, y, r * 0.4, node.tint["--gold"]);
      } else if (node.kind === "memory") {
        disc(x, y, r, node.tint["--accent"]);
        if (node.memory.pinned) disc(x, y, r * 0.5, node.tint["--glowing"]);
      } else {
        ctx.strokeStyle = MUTED;
        ctx.lineWidth = 1.8;
        ctx.beginPath();
        ctx.arc(x, y, Math.max(0, r - 1), 0, Math.PI * 2);
        ctx.stroke();
      }
      if (node.id === selected) {
        ctx.globalAlpha = node.show;
        ctx.strokeStyle = TEXT;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(x, y, r + 5, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    ctx.lineJoin = "round";
    ctx.strokeStyle = HALO;
    ctx.lineWidth = 4;
    for (const node of nodes.values()) {
      if (node.labelled < 0.02) continue;
      const { text, font, color } = labelOf(node);
      const [x, y] = at(node);
      ctx.font = font;
      ctx.globalAlpha = node.labelled * node.show * node.bright;
      ctx.strokeText(text, x, y + size(node) + 5);
      ctx.fillStyle = color;
      ctx.fillText(text, x, y + size(node) + 5);
    }
    ctx.globalAlpha = 1;
  }

  /* ---------- loop ---------- */

  let turn = 0; // a stopped loop's last callback must not revive beside a new one

  function frame(now, mine) {
    if (!running || mine !== turn) return;
    const dt = Math.min(0.05, Math.max(0, now - last) / 1000 || 0.016);
    last = now;
    if (energy) step();
    // A node can drift out from under a resting mouse.
    if (pointer && hovered && !press && nodeAt(...pointer, 6)?.id !== hovered) hover(null);
    const moving = settle(dt, now);
    draw(now);
    const next = () => requestAnimationFrame((time) => frame(time, mine));
    if (energy || moving || press) next();
    else if (hovered || selected) setTimeout(next, 27); // only sparks are moving
    else running = false;
  }

  function wake() {
    if (!visible || !width || document.hidden) return;
    if (still) {
      for (let i = 0; !press && energy && i < 400; i++) step();
      settle(1, performance.now());
      settle(1, performance.now()); // labels are placed against the settled frame
      draw(performance.now());
    } else if (!running) {
      running = true;
      last = performance.now();
      const mine = ++turn;
      requestAnimationFrame((time) => frame(time, mine));
    }
  }

  function resize() {
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    if (!w || !h) {
      width = 0;
      running = false;
      return;
    }
    const ratio = Math.min(2, devicePixelRatio || 1);
    if (!width) Object.assign(view, { x: w / 2, y: h / 2 });
    width = w;
    height = h;
    canvas.width = Math.round(w * ratio);
    canvas.height = Math.round(h * ratio);
    draw(performance.now());
    wake();
  }

  /* ---------- pointer ---------- */

  function place(event) {
    const box = canvas.getBoundingClientRect();
    return [event.clientX - box.left, event.clientY - box.top];
  }

  function nodeAt(px, py, slack) {
    let best = null;
    let closest = Infinity;
    for (const node of nodes.values()) {
      if (node.leaving) continue;
      const [x, y] = at(node);
      const d = Math.hypot(px - x, py - y) - size(node);
      if (d < slack && d < closest) {
        best = node;
        closest = d;
      }
    }
    return best;
  }

  function hover(id) {
    if (id === hovered) return;
    hovered = id;
    relight();
  }

  function zoom(factor, px = width / 2, py = height / 2) {
    const k = clamp(view.k * factor, MIN_ZOOM, MAX_ZOOM);
    view.x = px - ((px - view.x) / view.k) * k;
    view.y = py - ((py - view.y) / view.k) * k;
    view.k = k;
    following = false;
    wake();
  }

  canvas.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || press) return;
    const [x, y] = place(event);
    press = { id: event.pointerId, x, y, node: nodeAt(x, y, event.pointerType === "mouse" ? 6 : 14), moved: false };
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener("pointermove", (event) => {
    const [x, y] = place(event);
    if (!press) {
      if (event.pointerType !== "mouse") return;
      pointer = [x, y];
      const node = nodeAt(x, y, 6);
      canvas.style.cursor = node ? "pointer" : "";
      hover(node?.id || null);
      return;
    }
    if (event.pointerId !== press.id) return;
    if (!press.moved && Math.hypot(x - press.x, y - press.y) < 4) return;
    if (!press.moved) canvas.style.cursor = "grabbing";
    press.moved = true;
    if (press.node) {
      press.node.x = (x - view.x) / view.k;
      press.node.y = (y - view.y) / view.k;
      press.node.vx = press.node.vy = 0;
      energy = Math.max(energy, 0.3);
    } else {
      view.x += x - press.x;
      view.y += y - press.y;
      press.x = x;
      press.y = y;
      following = false;
    }
    wake();
  });
  const release = (event) => {
    if (!press || event.pointerId !== press.id) return;
    const { node, moved } = press;
    press = null;
    canvas.style.cursor = "";
    if (event.type === "pointerup" && !moved) select(node && node.id !== selected ? node.id : null);
    else wake();
  };
  canvas.addEventListener("pointerup", release);
  canvas.addEventListener("pointercancel", release);
  canvas.addEventListener("pointerleave", () => {
    pointer = null;
    if (!press) hover(null);
  });
  // Plain scrolling belongs to the page; Ctrl or a trackpad pinch zooms.
  canvas.addEventListener(
    "wheel",
    (event) => {
      if (!event.ctrlKey && !event.metaKey) return;
      event.preventDefault();
      zoom(Math.exp(-clamp(event.deltaY, -120, 120) * 0.0025), ...place(event));
    },
    { passive: false }
  );
  new ResizeObserver(resize).observe(canvas);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) running = false;
    else wake();
  });

  return {
    setData,
    select,
    selection,
    zoom,
    fit() {
      following = true;
      wake();
    },
    // Memory ids that match a search, or null for no search.
    setHits(ids) {
      hits = ids && new Set(ids.map((id) => `m:${id}`));
      relight();
    },
    // Lets a card in the list point at its node.
    point(memoryId) {
      const id = memoryId == null ? null : `m:${memoryId}`;
      hover(id && nodes.has(id) ? id : null);
    },
    setVisible(on) {
      visible = on;
      if (on) wake();
      else {
        running = false;
        hovered = null;
        press = null;
      }
    },
  };
}
