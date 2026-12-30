// The hearth: a dot-matrix fire whose size follows what the model is doing.
//
// One canvas pixel is one dot. CSS scales the canvas up and a mask cuts it into
// dots, so a frame is a few thousand cells of arithmetic on the CPU. The canvas
// is kept in software (willReadFrequently) to leave VRAM to the language model.

import { DEFAULT_FLAME, flame } from "./flame.js?v=1";

const CELL = 8;
const STEPS = flame(DEFAULT_FLAME).ramp.length / 4;

// height: share of the canvas the flames reach. speed: how fast they rise.
const MOODS = {
  out: { height: 0.02, speed: 0.12, sparks: 0, fps: 8 },
  embers: { height: 0.11, speed: 0.4, sparks: 0.01, fps: 16 },
  lit: { height: 0.2, speed: 0.75, sparks: 0.03, fps: 20 },
  thinking: { height: 0.46, speed: 1.15, sparks: 0.16, fps: 24 },
  blazing: { height: 1.05, speed: 1.55, sparks: 0.5, fps: 26 },
};

const clamp = (n, lo, hi) => (n < lo ? lo : n > hi ? hi : n);
const smooth = (n) => n * n * (3 - 2 * n);
const lerp = (a, b, t) => a + (b - a) * t;

/* ---------- noise ---------- */

const PERM = new Uint8Array(512);
const VALUE = new Float32Array(256);
for (let i = 0; i < 256; i++) {
  PERM[i] = i;
  VALUE[i] = Math.random();
}
for (let i = 255; i > 0; i--) {
  const j = Math.floor(Math.random() * (i + 1));
  [PERM[i], PERM[j]] = [PERM[j], PERM[i]];
}
PERM.copyWithin(256, 0, 256);

function noise(x, y) {
  const xi = Math.floor(x);
  const yi = Math.floor(y);
  const u = smooth(x - xi);
  const v = smooth(y - yi);
  const a = PERM[xi & 255];
  const b = PERM[(xi + 1) & 255];
  const y0 = yi & 255;
  const y1 = (yi + 1) & 255;
  const top = lerp(VALUE[PERM[a + y0]], VALUE[PERM[b + y0]], u);
  const bottom = lerp(VALUE[PERM[a + y1]], VALUE[PERM[b + y1]], u);
  return lerp(top, bottom, v);
}

/* ---------- fire ---------- */

export function createFire(canvas, { still = false } = {}) {
  const host = canvas.parentElement;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  let cols = 0;
  let rows = 0;
  let image = null;
  let boost = new Float32Array(0); // extra height per column, from typing and sending
  let sparks = [];

  let mood = MOODS.embers;
  let home = 1; // 1 = open hearth on an empty chat, 0 = low line under a conversation
  let homeTarget = 1;
  let height = 0;
  let hearth = 0; // the open fire on an empty chat, on top of the mood
  let speed = 0.5;
  let spread = still ? 1 : 0;
  let clock = Math.random() * 100;

  let ramp = flame(DEFAULT_FLAME).ramp;
  let rampTarget = ramp;

  const pointer = { x: -99, y: -99, wind: 0, active: false };
  let visible = true;
  let running = false;
  let last = 0;
  let busyUntil = 0;

  function resize() {
    const w = Math.ceil(host.clientWidth / CELL);
    const h = Math.floor((host.clientHeight * 0.74) / CELL);
    if (!w || !h || (w === cols && h === rows)) return;
    cols = w;
    rows = h;
    canvas.width = cols;
    canvas.height = rows;
    canvas.style.width = `${cols * CELL}px`;
    canvas.style.height = `${rows * CELL}px`;
    image = ctx.createImageData(cols, rows);
    boost = new Float32Array(cols);
    sparks = [];
    if (still) draw(0);
  }

  function addSpark(x, y, power = 1) {
    if (sparks.length > 90) return;
    sparks.push({
      x,
      y,
      vx: (Math.random() - 0.5) * 7 * power,
      vy: 9 + Math.random() * 16 * power,
      life: 1,
      fade: 0.45 + Math.random() * 0.7,
      seed: Math.random() * 50,
    });
  }

  function step(dt) {
    clock += dt * speed;
    height = lerp(height, mood.height, 1 - Math.exp(-dt * (mood.height > height ? 4 : 1.8)));
    speed = lerp(speed, mood === MOODS.out ? mood.speed : Math.max(mood.speed, home * 0.85), 1 - Math.exp(-dt * 2));
    home = lerp(home, homeTarget, 1 - Math.exp(-dt * 3.2));
    hearth = lerp(hearth, mood === MOODS.out ? 0 : 0.5, 1 - Math.exp(-dt * 1.7));
    spread = Math.min(1, spread + dt * 0.62);
    pointer.wind *= Math.exp(-dt * 3.5);

    if (ramp !== rampTarget) {
      const k = 1 - Math.exp(-dt * 4);
      let gap = 0;
      for (let i = 0; i < ramp.length; i++) {
        const d = rampTarget[i] - ramp[i];
        ramp[i] += d * k;
        gap = Math.max(gap, Math.abs(d));
      }
      if (gap < 1) ramp = rampTarget;
    }

    // Boosted columns cool down and bleed into their neighbours.
    const cool = Math.exp(-dt * 2.4);
    let previous = boost[0] || 0;
    for (let x = 0; x < cols; x++) {
      const here = boost[x];
      const next = x + 1 < cols ? boost[x + 1] : here;
      boost[x] = lerp(here, (previous + next) / 2, 0.22) * cool;
      previous = here;
    }

    if (Math.random() < Math.max(mood.sparks, hearth * home * 0.3) * dt * 24) {
      const x = home > 0.5 ? cols * (0.5 + (Math.random() - 0.5) * 0.55) : Math.random() * cols;
      addSpark(x, rows * Math.max(height, hearth * home) * (0.3 + Math.random() * 0.5));
    }
    sparks = sparks.filter((s) => {
      s.life -= s.fade * dt;
      s.vx += (noise(s.seed + clock, s.y * 0.1) - 0.5) * 46 * dt + pointer.wind * dt * 6;
      s.vy *= Math.exp(-dt * 0.55);
      s.x += s.vx * dt;
      s.y += s.vy * dt;
      return s.life > 0 && s.y < rows && s.x > -1 && s.x < cols;
    });
  }

  function put(data, x, y, heat, alpha = 1) {
    const i = ((rows - 1 - y) * cols + x) * 4;
    const k = Math.min(STEPS - 1, (heat * STEPS) | 0) * 4;
    data[i] = ramp[k];
    data[i + 1] = ramp[k + 1];
    data[i + 2] = ramp[k + 2];
    data[i + 3] = Math.max(data[i + 3], ramp[k + 3] * alpha);
  }

  function draw() {
    if (!image) return;
    const data = image.data;
    data.fill(0);
    const mid = cols / 2;
    const ceiling = rows * lerp(0.6, 0.66, home);
    const lit = smooth(clamp(spread, 0, 1)) * (mid + 14);
    const reachUp = Math.max(height, hearth * home);
    const ash = reachUp < 0.05;

    for (let x = 0; x < cols; x++) {
      const off = Math.abs(x - mid) / mid;
      const reach = clamp((lit - Math.abs(x - mid)) / 14, 0, 1);
      if (!reach) continue;
      const hump = 0.16 + 1.12 * Math.exp(-off * off * 4.6);
      const profile = lerp(0.46, hump, home);
      const body = rows * reachUp * profile;
      const limit = Math.min(rows, Math.ceil((body * 2 + boost[x]) * 1.5) + 3);

      for (let y = 0; y < limit; y++) {
        // The higher the dot, the older the air: shapes set at the base travel up,
        // which makes tongues lean and curl instead of bouncing like bars.
        const past = clock - y * 0.026;
        const drift = pointer.wind * y * 0.05 + Math.sin(y * 0.11 - clock * 1.9 + x * 0.05) * Math.min(3.2, y * 0.12);
        const sx = x - drift;
        const swell = noise(sx * 0.045, past * 0.55);
        const tongue = noise(sx * 0.13 + 90, past * 1.3);
        const raw = (body * (0.56 + 0.5 * swell + 1.05 * tongue * tongue) + boost[x]) * reach + 0.6;
        // Ease towards a ceiling instead of hitting it, so no flame is cut off flat.
        const top = ceiling * (1 - Math.exp(-raw / ceiling));
        const rise = y / top;
        if (rise > 1.75) continue;
        const big = noise(sx * 0.115, y * 0.07 - clock * 2.4);
        const small = noise(sx * 0.24 + 40, y * 0.17 - clock * 4.6);
        let heat = 1.0 - rise * 0.98 + (big * 0.6 + small * 0.4 - 0.5) * (0.5 + rise * 1.05);
        if (y > rows - 12) heat -= (y - rows + 12) * 0.09;
        if (pointer.active) {
          const dx = x - pointer.x;
          const dy = y - pointer.y;
          const d2 = dx * dx + dy * dy;
          if (d2 < 220) heat -= 1.25 * Math.exp(-d2 / 34);
        }
        if (heat <= 0.05) continue;
        if (ash) put(data, x, y, 0.1 + small * 0.12, 0.5 * small);
        else put(data, x, y, clamp(heat, 0, 1) * (0.62 + 0.38 * Math.min(1, reachUp * 3 + boost[x] * 0.08)));
      }
    }

    for (const s of sparks) {
      const x = s.x | 0;
      const y = s.y | 0;
      if (x >= 0 && x < cols && y >= 0 && y < rows) put(data, x, y, 0.35 + s.life * 0.6, Math.min(1, s.life * 1.8));
    }
    ctx.putImageData(image, 0, 0);
  }

  function frame(now) {
    if (!running) return;
    const dt = Math.min(0.08, (now - last) / 1000 || 0.03);
    last = now;
    step(dt);
    draw();
    const fps = now < busyUntil ? 30 : mood.fps;
    setTimeout(() => requestAnimationFrame(frame), 1000 / fps - 6);
  }

  function update() {
    const should = visible && !document.hidden && !still;
    if (should && !running) {
      running = true;
      last = performance.now();
      requestAnimationFrame(frame);
    } else if (!should) {
      running = false;
    }
  }

  const busy = (ms) => {
    busyUntil = performance.now() + ms;
  };

  new ResizeObserver(resize).observe(host);
  document.addEventListener("visibilitychange", update);
  if (!still) {
    host.addEventListener("pointermove", (event) => {
      const box = canvas.getBoundingClientRect();
      const x = (event.clientX - box.left) / CELL;
      const y = (box.bottom - event.clientY) / CELL;
      if (pointer.active) pointer.wind = clamp(pointer.wind + (x - pointer.x) * 0.12, -5, 5);
      pointer.x = x;
      pointer.y = y;
      pointer.active = event.pointerType === "mouse";
      busy(700);
    });
    host.addEventListener("pointerleave", () => {
      pointer.active = false;
    });
  }
  resize();
  update();

  return {
    setMood(name) {
      mood = MOODS[name] || MOODS.embers;
      if (still) {
        height = mood.height;
        hearth = mood === MOODS.out ? 0 : 0.5;
        draw();
      }
    },
    setHome(on) {
      homeTarget = on ? 1 : 0;
      if (still) {
        home = homeTarget;
        draw();
      }
    },
    setColor(hex) {
      rampTarget = flame(hex).ramp;
      if (still) {
        ramp = rampTarget;
        draw();
      } else {
        ramp = Float32Array.from(ramp);
      }
    },
    setVisible(on) {
      visible = on;
      update();
    },
    // Feed the fire at a screen position; every keystroke does this.
    stoke(clientX, amount = 5) {
      if (still || !cols) return;
      const x = Math.round((clientX - canvas.getBoundingClientRect().left) / CELL);
      for (let d = -5; d <= 5; d++) {
        const at = x + d;
        if (at >= 0 && at < cols) boost[at] = Math.min(rows * 0.5, boost[at] + amount * Math.exp((-d * d) / 7));
      }
      if (Math.random() < 0.6) addSpark(x, 2 + rows * height * 0.4);
      busy(900);
    },
    // One rolling flare across the whole hearth.
    flare(power = 1) {
      if (still || !cols) return;
      for (let x = 0; x < cols; x++) {
        const off = (x - cols / 2) / (cols / 2);
        boost[x] += rows * 0.42 * power * Math.exp(-off * off * 3);
      }
      for (let i = 0; i < 34 * power; i++) addSpark(cols * (0.5 + (Math.random() - 0.5) * 0.7), Math.random() * rows * 0.25, 1.5);
      busy(1600);
    },
  };
}
