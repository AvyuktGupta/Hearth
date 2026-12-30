// Turns one workspace color into a whole flame.
//
// A real flame is never one hue: it is dark and saturated at the tips, vivid in
// the body, and close to white where it is hottest. The fire, the buttons and
// the headlines all take their colors from the same ramp built here.

export const DEFAULT_FLAME = "#ff5314";
const LUT_SIZE = 64;

const clamp = (n, lo, hi) => (n < lo ? lo : n > hi ? hi : n);
const lerp = (a, b, t) => a + (b - a) * t;

function parseHex(hex) {
  const m = /^#?([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(String(hex).trim());
  if (!m) return parseHex(DEFAULT_FLAME);
  const s = m[1].length === 3 ? [...m[1]].map((c) => c + c).join("") : m[1];
  return [0, 2, 4].map((i) => parseInt(s.slice(i, i + 2), 16));
}

function rgbToOklch(rgb) {
  const [r, g, b] = rgb.map((v) => {
    const c = v / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  const A = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
  const B = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
  return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, Math.hypot(A, B), ((Math.atan2(B, A) * 180) / Math.PI + 360) % 360];
}

function oklchToLinear(L, C, H) {
  const rad = (H * Math.PI) / 180;
  const a = C * Math.cos(rad);
  const b = C * Math.sin(rad);
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ];
}

// The most saturated displayable color up to C. Plain clipping would shift the
// hue, which is how oranges turn salmon and violets turn grey-blue.
function vivid(L, C, H) {
  const fits = (c) => oklchToLinear(L, c, H).every((v) => v > -0.0005 && v < 1.0005);
  let lo = 0;
  let hi = C;
  if (fits(C)) lo = C;
  else {
    for (let i = 0; i < 14; i++) {
      const mid = (lo + hi) / 2;
      if (fits(mid)) lo = mid;
      else hi = mid;
    }
  }
  return oklchToLinear(L, lo, H).map((v) => {
    const c = clamp(v, 0, 1);
    return Math.round(255 * (c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055));
  });
}

// Which hues a flame passes through, from its cool tip to its hot core.
function travel(h) {
  if (h < 32) return { tip: h - 26, core: 78 }; // red: crimson to amber
  if (h < 112) return { tip: Math.max(20, h - 46), core: 98 }; // orange and gold: red to yellow
  if (h < 178) return { tip: 172, core: 112 }; // green: teal to lime
  if (h < 278) return { tip: 288, core: 192 }; // blue: violet to cyan
  if (h < 338) return { tip: 282, core: 412 }; // violet: indigo through pink to peach
  return { tip: h - 34, core: 430 }; // pink: magenta to amber
}

const cache = new Map();

export function flame(hex) {
  const key = String(hex).toLowerCase();
  if (cache.has(key)) return cache.get(key);
  const [light, chroma, hue] = rgbToOklch(parseHex(hex));
  const { tip, core } = travel(hue);
  const body = clamp(light, 0.64, 0.82); // golds need a lighter body than violets or they turn to mud
  const strength = clamp(chroma / 0.12, 0, 1); // a grey color still gives a grey flame
  // where: -1 is the tip hue, 0 the chosen hue, 1 the core hue
  const at = (L, C, where) => vivid(L, C * strength, where < 0 ? lerp(hue, tip, -where) : lerp(hue, core, where));

  const stops = [
    [0, 0.2, 0.12, -1, 0],
    [0.1, 0.38, 0.2, -1, 0.72],
    [0.24, 0.56, 0.27, -0.62, 0.96],
    [0.41, body, 0.27, 0, 1],
    [0.6, lerp(body, 0.91, 0.5), 0.22, 0.5, 1],
    [0.79, 0.91, 0.18, 1, 1],
    [1, 0.985, 0.05, 1, 1],
  ];
  const ramp = new Float32Array(LUT_SIZE * 4);
  for (let i = 0; i < LUT_SIZE; i++) {
    const t = i / (LUT_SIZE - 1);
    let k = 0;
    while (k < stops.length - 2 && t > stops[k + 1][0]) k++;
    const [t0, ...a] = stops[k];
    const [t1, ...b] = stops[k + 1];
    const [L, C, where, alpha] = a.map((v, j) => lerp(v, b[j], (t - t0) / (t1 - t0)));
    ramp.set([...at(L, C, where), alpha * 255], i * 4);
  }

  const css = (...args) => `rgb(${at(...args).join(" ")})`;
  const made = {
    ramp,
    vars: {
      "--accent": css(body, 0.27, 0),
      "--ember": css(0.5, 0.25, -0.75),
      "--bed": css(0.515, 0.25, -0.3), // the hottest color white text stays readable on
      "--hot": css(lerp(body, 0.87, 0.35), 0.24, 0.25),
      "--gold": css(0.88, 0.19, 0.85),
      "--glowing": css(0.945, 0.1, 1),
    },
  };
  cache.set(key, made);
  return made;
}

// Light an element, and everything inside it, with a flame.
export function setFlame(el, hex) {
  for (const [name, value] of Object.entries(flame(hex).vars)) el.style.setProperty(name, value);
}

// The same colors as an inline style, for markup built as a string.
export const flameStyle = (hex) =>
  Object.entries(flame(hex).vars)
    .map(([name, value]) => `${name}:${value}`)
    .join(";");
