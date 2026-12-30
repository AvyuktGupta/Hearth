// Per-model context size picker, used in Settings and in the top-bar popover.

const SLIDER_STEPS = 1000;
const fmt = (n) => Number(n).toLocaleString();

function shortLabel(n) {
  if (n >= 1048576 && n % 1048576 === 0) return `${n / 1048576}M`;
  if (n >= 1024 && n % 1024 === 0) return `${n / 1024}K`;
  return fmt(n);
}

function snapStep(n) {
  if (n < 4096) return 128;
  if (n < 16384) return 512;
  if (n < 65536) return 1024;
  return 4096;
}

function presetsFor(min, max) {
  const values = [];
  for (let n = max <= 4096 ? 1024 : 2048; n < max; n *= 2) if (n > min) values.push(n);
  const stride = values.length > 7 ? 2 : 1;
  return [...values.filter((_, i) => i % stride === 0), max];
}

function createPicker(root, inputId) {
  root.classList.add("ctx-picker");
  root.innerHTML = `
    <div class="ctx-head">
      <label for="${inputId}">Context size (tokens)</label>
      <input id="${inputId}" class="ctx-number" type="number" step="1" required />
    </div>
    <input class="ctx-slider" type="range" min="0" max="${SLIDER_STEPS}" step="1" aria-label="Context size slider" />
    <div class="ctx-bounds">
      <button type="button" class="ctx-bound" data-end="min"></button>
      <button type="button" class="ctx-bound" data-end="max"></button>
    </div>
    <div class="ctx-presets"></div>
    <p class="ctx-hint muted" aria-live="polite"></p>`;

  const number = root.querySelector(".ctx-number");
  const slider = root.querySelector(".ctx-slider");
  const [minBtn, maxBtn] = root.querySelectorAll(".ctx-bound");
  const presets = root.querySelector(".ctx-presets");
  const hint = root.querySelector(".ctx-hint");
  let range = { model: "", min: 512, max: 131072, known: false, num_ctx: 4096 };
  let value = 4096;
  let ready = false;

  const clamp = (n) => Math.min(range.max, Math.max(range.min, Math.round(n)));
  const span = () => Math.log(range.max / range.min);
  const toPos = (n) => (range.max > range.min ? Math.round((Math.log(n / range.min) / span()) * SLIDER_STEPS) : SLIDER_STEPS);
  const fromPos = (pos) => {
    if (pos <= 0) return range.min;
    if (pos >= SLIDER_STEPS) return range.max;
    const raw = range.min * Math.exp((pos / SLIDER_STEPS) * span());
    const step = snapStep(raw);
    return clamp(Math.round(raw / step) * step);
  };

  function renderHint() {
    const who = range.model || "this model";
    let text;
    if (range.unavailable) text = "Could not load model limits. Restart Hearth with .\\run.ps1 and refresh this page.";
    else if (range.known) text = `${who} supports up to ${fmt(range.max)} tokens. Your choice is remembered for this model.`;
    else if (range.model) text = `The maximum for ${who} is unavailable, so the range stops at ${fmt(range.max)}.`;
    else text = "Select a model to see its context range.";
    if (value < 2048 && range.max >= 2048) text += " Below 2,048, instructions and tools may not fit.";
    else if (value > 8192) text += " Larger sizes use more VRAM; check the GPU pill after your next message.";
    hint.textContent = text;
  }

  function sync(moveSlider = true) {
    if (moveSlider) slider.value = toPos(value);
    slider.style.setProperty("--fill", `${(toPos(value) / SLIDER_STEPS) * 100}%`);
    slider.style.setProperty("--f", toPos(value) / SLIDER_STEPS);
    slider.setAttribute("aria-valuetext", `${fmt(value)} tokens`);
    for (const btn of presets.children) {
      const on = Number(btn.dataset.value) === value;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", String(on));
    }
    renderHint();
  }

  function set(n, moveSlider = true) {
    value = clamp(n);
    number.value = value;
    sync(moveSlider);
  }

  function disable(flag) {
    for (const el of root.querySelectorAll("input, button")) el.disabled = flag;
  }

  slider.addEventListener("input", () => set(fromPos(Number(slider.value)), false));
  slider.addEventListener("keydown", (event) => {
    const dir = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[event.key];
    if (!dir) return;
    event.preventDefault();
    const step = snapStep(dir > 0 ? value : value - 1);
    set(dir > 0 ? (Math.floor(value / step) + 1) * step : (Math.ceil(value / step) - 1) * step);
  });
  number.addEventListener("input", () => {
    const n = Number(number.value);
    if (number.value !== "" && n >= range.min && n <= range.max) {
      value = Math.round(n);
      sync();
    }
  });
  number.addEventListener("change", () => set(number.value === "" ? value : Number(number.value)));
  minBtn.addEventListener("click", () => set(range.min));
  maxBtn.addEventListener("click", () => set(range.max));
  presets.addEventListener("click", (event) => {
    const btn = event.target.closest("button");
    if (btn) set(Number(btn.dataset.value));
  });

  return {
    loading() {
      ready = false;
      disable(true);
      hint.textContent = "Checking the model's context limit…";
    },
    load(next) {
      range = next;
      ready = true;
      number.min = range.min;
      number.max = range.max;
      minBtn.textContent = `Min ${fmt(range.min)}`;
      maxBtn.textContent = `Max ${fmt(range.max)}`;
      presets.replaceChildren(
        ...presetsFor(range.min, range.max).map((n) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "btn tiny";
          btn.dataset.value = n;
          btn.textContent = shortLabel(n);
          btn.title = `${fmt(n)} tokens`;
          return btn;
        })
      );
      disable(false);
      slider.disabled = range.max <= range.min;
      set(range.num_ctx);
    },
    // null while loading, so the server applies the model's own saved size.
    value: () => (ready ? clamp(number.value === "" ? value : Number(number.value)) : null),
    get range() {
      return range;
    },
  };
}

export function initContextPicker({ api, toast, refreshStatus, getStatus }) {
  const $ = (id) => document.getElementById(id);
  const settingsPicker = createPicker($("set-ctx-picker"), "set-num-ctx");
  const popPicker = createPicker($("pop-ctx-picker"), "pop-num-ctx");
  const pill = $("ctx-pill");
  const pop = $("ctx-popover");
  let settingsSeq = 0;
  let popSeq = 0;

  async function fetchRange(model, fallback) {
    const query = model == null ? "" : `?model=${encodeURIComponent(model)}`;
    try {
      return await api(`/api/context/limits${query}`);
    } catch {
      const status = getStatus() || {};
      const current = fallback || status.num_ctx || 4096;
      return { model: model ?? status.model ?? "", min: 512, max: Math.max(131072, current), known: false, unavailable: true, num_ctx: current };
    }
  }

  async function loadSettings(model, fallback) {
    const seq = ++settingsSeq;
    settingsPicker.loading();
    const range = await fetchRange(model, fallback);
    if (seq === settingsSeq) settingsPicker.load(range);
  }

  function close(focus = false) {
    popSeq++;
    pop.classList.add("hidden");
    pill.setAttribute("aria-expanded", "false");
    if (focus) pill.focus();
  }

  function place() {
    const rect = pill.getBoundingClientRect();
    const width = pop.offsetWidth;
    pop.style.top = `${rect.bottom + 8}px`;
    pop.style.left = `${Math.max(8, Math.min(rect.right - width, window.innerWidth - width - 8))}px`;
  }

  async function open() {
    const seq = ++popSeq;
    pop.classList.remove("hidden");
    pill.setAttribute("aria-expanded", "true");
    popPicker.loading();
    place();
    const range = await fetchRange(null);
    if (seq !== popSeq) return;
    popPicker.load(range);
    place();
    pop.querySelector(".ctx-slider").focus();
  }

  $("set-model").addEventListener("change", (event) => loadSettings(event.target.value));
  pill.addEventListener("click", () => (pop.classList.contains("hidden") ? open() : close()));
  $("ctx-cancel").addEventListener("click", () => close(true));
  document.addEventListener("pointerdown", (event) => {
    if (!pop.classList.contains("hidden") && !pop.contains(event.target) && !pill.contains(event.target)) close();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !pop.classList.contains("hidden")) close(true);
  });
  window.addEventListener("resize", () => {
    if (!pop.classList.contains("hidden")) place();
  });
  pop.addEventListener("submit", async (event) => {
    event.preventDefault();
    const num_ctx = popPicker.value();
    if (num_ctx == null) return;
    try {
      const saved = await api("/api/settings", { method: "POST", body: { num_ctx } });
      close(true);
      await refreshStatus();
      if ($("view-settings").classList.contains("active") && settingsPicker.range.model === popPicker.range.model) {
        await loadSettings($("set-model").value, saved.num_ctx);
      }
      toast(`Context size set to ${fmt(saved.num_ctx)} tokens`);
    } catch (err) {
      toast(err.message, "error");
    }
  });

  return {
    loadSettings,
    settingsValue: () => settingsPicker.value(),
    updateTitle(status) {
      const limit = status.ctx_max_known ? ` (model max ${fmt(status.ctx_max)})` : "";
      pill.title = `Estimated context for the last turn${limit}. Click to change the context size.`;
    },
  };
}
