import { initContextPicker } from "./context-picker.js?v=3";
import { createFire } from "./fire.js?v=2";
import { DEFAULT_FLAME, flameStyle, setFlame } from "./flame.js?v=1";
import { createGraph } from "./graph.js?v=1";
import { escapeHtml, renderMarkdown } from "./markdown.js?v=1";
import {
  calm,
  closeOnBackdrop,
  createReveal,
  fullDate,
  glide,
  icon,
  initLitSurfaces,
  initPalette,
  leaveRow,
  relativeTime,
  renderRows,
  rollNumber,
  shortAge,
} from "./ui.js?v=2";

const SLASH_COMMANDS = [
  { cmd: "/help", hint: "List slash commands" },
  { cmd: "/search ", hint: "Search the web" },
  { cmd: "/switch ", hint: "Switch workspace" },
  { cmd: "/new ", hint: "Start a new thread" },
  { cmd: "/remember ", hint: "Save a memory" },
  { cmd: "/idea ", hint: "Add an idea" },
  { cmd: "/remind ", hint: "Create a reminder" },
  { cmd: "/note ", hint: "Append a workspace note" },
  { cmd: "/calc ", hint: "Safe calculator" },
  { cmd: "/tools", hint: "List active tools" },
  { cmd: "/status", hint: "Model and GPU status" },
];
const SEARCH_COMMAND = /^\s*\/(search|web|google)\s+\S/i;

// Openers on an empty chat. They fill the composer and never send by themselves.
const STARTERS = {
  general: ["What should I focus on today?", "/remind tomorrow 09:00 | ", "/calc 2499 * 0.18"],
  health: ["Log two eggs and toast for breakfast", "How much protein have I had today?", "Log a 30 minute walk"],
  philosophy: ["Explain Stoicism in plain words", "Give me the case against free will", "/note "],
  plans: ["Help me plan the next seven days", "Break a big goal into steps", "/idea "],
  finance: ["Add 250 for lunch", "What did I spend this month?", "How much did I save this month?"],
  other: ["What can you help me with here?", "/remember ", "/note "],
};

const state = {
  workspaces: [],
  workspace: "general",
  threads: [],
  threadId: null,
  view: "chat",
  sending: false,
  sendingThread: null, // the thread receiving a reply, even if another one is open
  doomedThread: null, // the thread awaiting delete confirmation
  phase: null, // null | "thinking" | "replying", drives the fire
  abort: null,
  suggestion: null,
  financePeriod: "month",
  lastContext: null,
  status: null,
  statusEpoch: 0, // bumped around a manual load or unload so older polls are ignored
  modelToggle: null, // null | "load" | "unload" while that request runs
  follow: true,
  scrollPending: false,
};

const $ = (id) => document.getElementById(id);
const contextPicker = initContextPicker({ api, toast, refreshStatus, getStatus: () => state.status });
const fire = createFire($("fire"), { still: calm });
const graph = createGraph($("memory-graph"), { still: calm, onSelect: renderMemoryList });
const memory = { scope: "all", data: null, hits: null, query: "", load: 0 };
const entering = new Set(); // views whose list should animate in on the next load

async function api(path, options = {}) {
  const opts = { ...options };
  if (opts.body && typeof opts.body !== "string") {
    opts.headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
    opts.body = JSON.stringify(opts.body);
  }
  const res = await fetch(path, opts);
  if (!res.ok) {
    const raw = await res.text();
    let detail = raw || res.statusText;
    try {
      const data = JSON.parse(raw);
      detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail ?? data);
    } catch {
      /* not JSON, keep the raw text */
    }
    throw Object.assign(new Error(detail), { status: res.status });
  }
  if (res.status === 204) return null;
  const type = res.headers.get("content-type") || "";
  if (type.includes("application/json")) return res.json();
  return res.text();
}

function toast(message, kind = "info") {
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.innerHTML = `${icon(kind === "error" ? "alert" : kind === "reminder" ? "bell" : "check")}<span></span>`;
  el.querySelector("span").textContent = message;
  $("toasts").appendChild(el);
  setTimeout(() => {
    el.classList.add("leaving");
    setTimeout(() => el.remove(), 260);
  }, 4200);
}

// Attach a handler whose failures always reach the user.
function on(id, type, handler) {
  $(id).addEventListener(type, async (event) => {
    if (type === "submit") event.preventDefault();
    try {
      await handler(event);
    } catch (err) {
      toast(err.message, "error");
    }
  });
}

function currentWorkspace() {
  return state.workspaces.find((ws) => ws.slug === state.workspace) || state.workspaces[0];
}

/* ---------- shell ---------- */

function applyAccent() {
  const ws = currentWorkspace();
  const color = ws?.color || DEFAULT_FLAME;
  setFlame(document.documentElement, color);
  fire.setColor(color);
  $("workspace-title").textContent = ws?.name || "General";
  $("composer-input").placeholder = `Message ${ws?.name || "General"}…`;
}

function updatePlace() {
  const thread = state.threads.find((item) => item.id === state.threadId);
  const button = document.querySelector(`.view-btn[data-view="${state.view}"] .view-name`);
  $("place-sub").textContent = state.view === "chat" ? thread?.title || "" : button?.textContent || "";
  $("btn-back-chat").classList.toggle("hidden", state.view === "chat");
}

function refreshMood() {
  const status = state.status;
  let mood = "embers";
  if (state.phase) mood = state.phase === "replying" ? "blazing" : "thinking";
  else if (status && !status.reachable) mood = "out";
  else if (status?.loaded_model) mood = "lit";
  $("stage").dataset.mood = mood;
  fire.setMood(mood);
}

function setSidebar(open) {
  $("sidebar").classList.toggle("open", open);
  $("scrim").classList.toggle("on", open);
}

function setInspector(open) {
  $("inspector").classList.toggle("hidden", !open);
  $("btn-inspector").setAttribute("aria-expanded", String(open));
}

function viewMenuOpen() {
  return !$("view-nav").classList.contains("hidden");
}

function setViewMenu(open, restoreFocus = false) {
  const nav = $("view-nav");
  const toggle = $("btn-view-menu");
  if (open) {
    // The sidebar clips overflow, so keep the menu inside the space above the button.
    const space = toggle.getBoundingClientRect().top - $("sidebar").getBoundingClientRect().top - 14;
    nav.style.maxHeight = `${Math.max(120, space)}px`;
  }
  nav.classList.toggle("hidden", !open);
  toggle.setAttribute("aria-expanded", String(open));
  if (restoreFocus) toggle.focus();
}

const LOADERS = {
  reminders: loadReminders,
  ideas: loadIdeas,
  memory: loadMemory,
  health: loadHealth,
  finance: loadFinance,
  settings: loadSettings,
};

function setView(view) {
  state.view = view;
  document.querySelectorAll(".view").forEach((el) => el.classList.remove("active"));
  $("view-menu-current").textContent = "";
  document.querySelectorAll(".view-btn").forEach((el) => {
    const active = el.dataset.view === view;
    el.classList.toggle("active", active);
    if (active) {
      el.setAttribute("aria-current", "page");
      $("view-menu-current").textContent = el.querySelector(".view-name").textContent;
    } else {
      el.removeAttribute("aria-current");
    }
  });
  setViewMenu(false);
  $(`view-${view}`).classList.add("active");
  setSidebar(false);
  updatePlace();
  fire.setVisible(view === "chat");
  if (view === "chat" && state.scrollPending) {
    state.scrollPending = false;
    $("messages").scrollTop = $("messages").scrollHeight;
  }
  graph.setVisible(view === "memory");
  if (view === "finance") glide($("period-tabs"));
  if (view === "memory") glide($("memory-scope"));
  if (LOADERS[view]) {
    entering.add(view);
    LOADERS[view]().catch((err) => toast(err.message, "error"));
  }
}

// True once per view opening, so refreshes after an edit do not replay the entrance.
const takeEntrance = (view) => entering.delete(view);

function renderWorkspaces() {
  const list = $("workspace-list");
  list.replaceChildren();
  for (const ws of state.workspaces) {
    const li = document.createElement("li");
    const btn = document.createElement("button");
    btn.type = "button";
    const active = ws.slug === state.workspace;
    btn.className = active ? "active" : "";
    if (active) btn.setAttribute("aria-current", "true");
    btn.title = ws.description || ws.name;
    btn.innerHTML = `<span class="ws-dot" style="${flameStyle(ws.color || DEFAULT_FLAME)}"></span><span class="nav-label">${escapeHtml(ws.name)}</span>`;
    btn.addEventListener("click", () => switchWorkspace(ws.slug).catch((err) => toast(err.message, "error")));
    li.appendChild(btn);
    list.appendChild(li);
  }
  glide(list);
}

function renderThreads() {
  const list = $("thread-list");
  const scroll = list.scrollTop;
  list.replaceChildren();
  if (!state.threads.length) {
    const li = document.createElement("li");
    li.innerHTML = `<p class="muted nav-empty">No threads yet.</p>`;
    list.appendChild(li);
  }
  for (const thread of state.threads) {
    const li = document.createElement("li");
    const btn = document.createElement("button");
    btn.type = "button";
    const active = thread.id === state.threadId;
    btn.className = active ? "active" : "";
    if (active) btn.setAttribute("aria-current", "true");
    const title = thread.title || `Chat ${thread.id}`;
    btn.title = title;
    btn.innerHTML = `<span class="nav-label">${escapeHtml(title)}</span><span class="age">${escapeHtml(shortAge(thread.updated_at))}</span>`;
    btn.addEventListener("click", () => goToThread(thread.id));
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "icon-btn thread-delete";
    remove.title = "Delete chat";
    remove.setAttribute("aria-label", `Delete chat: ${title}`);
    remove.innerHTML = icon("trash");
    remove.addEventListener("click", () => confirmDeleteThread(thread));
    li.className = "thread-row";
    li.append(btn, remove);
    list.appendChild(li);
  }
  list.scrollTop = scroll;
  glide(list);
  updatePlace();
}

function goToThread(id) {
  // Show the chat first so the loaded messages can scroll to the latest one.
  setView("chat");
  openThread(id).catch((err) => toast(err.message, "error"));
}

/* ---------- messages ---------- */

function greeting() {
  const hour = new Date().getHours();
  if (hour >= 5 && hour < 12) return "Good morning";
  if (hour >= 12 && hour < 17) return "Good afternoon";
  if (hour >= 17 && hour < 22) return "Good evening";
  return "Still up?";
}

function homeEl() {
  const el = document.createElement("div");
  el.className = "empty-state";
  el.id = "chat-empty";
  const text = greeting();
  let n = 0;
  const letters = text
    .split(" ")
    .map((word) => `<span class="word">${[...word].map((ch) => `<span class="ch" style="--n:${n++}">${escapeHtml(ch)}</span>`).join("")}</span>`)
    .join(" ");
  el.innerHTML = `
    <h1 aria-label="${escapeHtml(text)}"><span aria-hidden="true">${letters}</span></h1>
    <p class="when-local">Messages stay on this machine. Commands that start with <code>/</code> are answered without the model.</p>
    <p class="when-web">The model runs on this machine. Use <code>/search</code> to look something up online, or just ask and it will search when needed.</p>
    <div class="starters"></div>`;
  for (const text of STARTERS[state.workspace] || STARTERS.other) {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "chip";
    chip.textContent = text.trim().replace(/\s*\|$/, "");
    chip.addEventListener("click", () => fillComposer(text));
    el.querySelector(".starters").appendChild(chip);
  }
  return el;
}

function renderMessages(items) {
  const box = $("messages");
  box.replaceChildren();
  const visible = (items || []).filter((msg) => msg.role !== "tool");
  fire.setHome(!visible.length);
  $("stage").classList.toggle("home", !visible.length);
  if (!visible.length) {
    box.appendChild(homeEl());
    return;
  }
  let pendingCalls = [];
  let pendingTools = [];
  let trace = [];
  const lastAssistant = visible.filter((msg) => msg.role === "assistant" && !msg.tool_calls_json).pop();
  const column = document.createElement("div");
  column.className = "thread-column enter";
  for (const msg of items) {
    if (msg.role === "tool") {
      pendingTools.push(msg);
      continue;
    }
    trace.push(...decorateToolTrace(pendingTools, pendingCalls));
    pendingTools = [];
    pendingCalls = [];
    if (msg.role === "assistant" && msg.tool_calls_json) {
      pendingCalls = parseToolCalls(msg.tool_calls_json);
      continue;
    }
    column.appendChild(messageEl(msg, msg.role === "assistant" ? trace : [], msg === lastAssistant));
    trace = [];
  }
  box.appendChild(column);
  box.scrollTop = box.scrollHeight;
  state.scrollPending = state.view !== "chat"; // a hidden list cannot scroll yet
}

// The column new turns are added to; clears the empty state on the first message.
function threadColumn() {
  const box = $("messages");
  let column = box.querySelector(".thread-column");
  if (!column) {
    column = document.createElement("div");
    column.className = "thread-column";
    box.replaceChildren(column);
  }
  fire.setHome(false);
  $("stage").classList.remove("home");
  return column;
}

function thinkingLabel(item) {
  if (item.kind === "interim") return item.label || "Before calling a tool";
  if (item.kind === "other") return `Other output · ${item.label || "unknown"}`;
  if (item.kind === "note") return "Note";
  return "Thinking";
}

function thinkingPanel(open = true) {
  const details = document.createElement("details");
  details.className = "thinking-panel";
  details.open = open;
  details.innerHTML = `<summary>${icon("chevron-down")}<span class="summary-text">Thinking</span></summary><div class="thinking-body"></div>`;
  return details;
}

function setPanelTitle(panel, text) {
  panel.querySelector(".summary-text").textContent = text;
}

function fillThinkingPanel(panel, blocks) {
  const body = panel.querySelector(".thinking-body");
  body.replaceChildren();
  const onlyThinking = blocks.every((item) => item.kind === "thinking");
  setPanelTitle(panel, onlyThinking ? "Thinking" : "Thinking and other output");
  const rounds = blocks.filter((item) => item.kind === "thinking").length;
  let round = 0;
  for (const item of blocks) {
    if (item.kind === "thinking") round += 1;
    if (blocks.length > 1 || item.kind !== "thinking") {
      const label = document.createElement("div");
      label.className = "thinking-label";
      label.textContent = item.kind === "thinking" && rounds > 1 ? `Step ${round}` : thinkingLabel(item);
      body.appendChild(label);
    }
    const text = document.createElement("div");
    text.className = `thinking-text ${item.kind === "note" ? "note" : ""}`.trim();
    text.textContent = item.text || "";
    body.appendChild(text);
  }
}

function userEl(text) {
  const wrap = document.createElement("article");
  wrap.className = "msg user";
  wrap.innerHTML = `<span class="sr-only">You</span><div class="bubble"></div>`;
  wrap.querySelector(".bubble").textContent = text;
  return wrap;
}

function assistantEl(role = "assistant") {
  const wrap = document.createElement("article");
  wrap.className = `msg ${role === "system" ? "system" : "assistant"}`;
  wrap.innerHTML = `<svg class="flame" aria-hidden="true"><use href="#i-flame"/></svg><div class="msg-body"><span class="sr-only">${role === "system" ? "System" : "Hearth"}</span><div class="bubble"></div></div>`;
  return wrap;
}

function addCopyAction(wrap, source) {
  if (!source || wrap.querySelector(".msg-actions")) return;
  const row = document.createElement("div");
  row.className = "msg-actions";
  row.innerHTML = `<button class="copy-reply" type="button">${icon("copy")}<span>Copy</span></button>`;
  row.firstChild.addEventListener("click", (event) => copyText(event.currentTarget, source));
  wrap.querySelector(".msg-body").appendChild(row);
}

async function copyText(button, text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    toast("Copy failed", "error");
    return;
  }
  button.innerHTML = `${icon("check")}<span>Copied</span>`;
  button.classList.add("done");
  setTimeout(() => {
    button.innerHTML = `${icon("copy")}<span>Copy</span>`;
    button.classList.remove("done");
  }, 1400);
}

function messageEl(msg, toolMessages = [], openThinking = false) {
  if (msg.role === "user") return userEl(msg.content || "");
  const wrap = assistantEl(msg.role);
  const bubble = wrap.querySelector(".bubble");
  bubble.innerHTML = renderMarkdown(msg.content || "");
  if (msg.role === "assistant" && Array.isArray(msg.thinking) && msg.thinking.length) {
    const panel = thinkingPanel(openThinking);
    fillThinkingPanel(panel, msg.thinking);
    bubble.before(panel);
  }
  if (toolMessages.length) bubble.after(...toolOutput(toolMessages));
  addCopyAction(wrap, msg.content);
  return wrap;
}

function parseToolCalls(raw) {
  try {
    const parsed = JSON.parse(raw || "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function parseMaybeJson(raw) {
  if (raw && typeof raw === "object") return raw;
  try {
    return JSON.parse(raw);
  } catch {
    return raw || "";
  }
}

function decorateToolTrace(toolMessages, toolCalls) {
  return (toolMessages || []).map((item, index) => {
    const call = toolCalls[index] || {};
    const args = call.function?.arguments ?? call.arguments ?? {};
    return {
      tool_name: item.tool_name || call.function?.name || call.name || "tool",
      content: JSON.stringify({ arguments: args, result: parseMaybeJson(item.content) }, null, 2),
    };
  });
}

// Clickable links for every web result behind a reply, numbered like the model's citations.
function sourcesList(toolMessages) {
  const list = document.createElement("ol");
  list.className = "sources";
  list.setAttribute("aria-label", "Sources");
  for (const item of toolMessages) {
    if (item.tool_name !== "web_search") continue;
    const results = parseMaybeJson(item.content)?.result?.results;
    for (const source of Array.isArray(results) ? results : []) {
      let url;
      try {
        url = new URL(source.url);
      } catch {
        continue;
      }
      if (url.protocol !== "http:" && url.protocol !== "https:") continue;
      const li = document.createElement("li");
      const link = document.createElement("a");
      link.href = url.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.title = source.title || url.href;
      link.innerHTML = `<b>${escapeHtml(source.n)}</b><span>${escapeHtml(url.hostname.replace(/^www\./, ""))}</span>`;
      li.appendChild(link);
      list.appendChild(li);
    }
  }
  return list.childElementCount ? list : null;
}

function toolOutput(toolMessages) {
  const sources = sourcesList(toolMessages);
  return sources ? [sources, toolsPill(toolMessages)] : [toolsPill(toolMessages)];
}

function toolsPill(toolMessages) {
  const details = document.createElement("details");
  details.className = "tools-pill";
  const names = toolMessages.map((item) => item.tool_name || "tool").join(", ");
  details.innerHTML = `<summary>${icon("wrench")}<span>Tools Used · ${escapeHtml(names)}</span>${icon("chevron-down")}</summary>`;
  const body = document.createElement("div");
  for (const item of toolMessages) {
    const pre = document.createElement("pre");
    pre.textContent = `${item.tool_name || "tool"}\n${item.content || ""}`;
    body.appendChild(pre);
  }
  details.appendChild(body);
  return details;
}

function showSuggestion(suggestion) {
  state.suggestion = suggestion;
  const banner = $("suggest-banner");
  if (!suggestion || suggestion.auto_switched) {
    banner.classList.add("hidden");
    return;
  }
  const ws = state.workspaces.find((item) => item.slug === suggestion.suggested_workspace);
  $("suggest-text").innerHTML = `This looks like <strong>${escapeHtml(ws?.name || suggestion.suggested_workspace)}</strong>. Switch workspace?`;
  banner.classList.remove("hidden");
}

/* ---------- inspector and status ---------- */

function updateContextPill() {
  const used = state.lastContext?.total_est_tok || 0;
  const cap = state.status?.num_ctx || state.lastContext?.num_ctx || 4096;
  $("ctx-label").textContent = `${used.toLocaleString()} / ${cap.toLocaleString()} tok`;
  $("ctx-ring").style.setProperty("--p", `${Math.min(100, (used / cap) * 100)}%`);
}

function updateInspector(debug) {
  state.lastContext = debug;
  if (!debug) return;
  updateContextPill();
  const parts = [
    ["System", debug.system_tok],
    ["Profile", debug.profile_tok],
    ["Workspace notes", debug.workspace_tok],
    ["Memories", debug.memory_tok],
    ["Reminders", debug.reminders_tok],
    ["History", debug.history_tok],
    ["Tools", debug.tools_tok],
  ].map(([label, value]) => [label, Number(value) || 0]);
  const largest = Math.max(1, ...parts.map(([, value]) => value));
  const memories =
    (debug.injected_memories || []).map((item) => `<li>${escapeHtml(item.content || "")}</li>`).join("") || "<li class='muted'>None</li>";
  const tools = (debug.injected_tools || []).map((name) => `<code>${escapeHtml(name)}</code>`).join(" ") || "None";
  $("inspector-body").innerHTML = `
    <div class="budget-total"><span class="numeral">${Number(debug.total_est_tok || 0).toLocaleString()}</span>
      <span class="muted">estimated tokens of NUM_CTX ${Number(debug.num_ctx || 0).toLocaleString()}</span></div>
    <dl class="budget">${parts
      .map(
        ([label, value], i) =>
          `<div style="--n:${i};--w:${(value / largest) * 100}%"><dt>${label}</dt><dd>${value.toLocaleString()}</dd><span class="bar" aria-hidden="true"></span></div>`
      )
      .join("")}</dl>
    <h3>Injected memories</h3>
    <ul>${memories}</ul>
    <h3>Active tools</h3>
    <p class="tool-names">${tools}</p>
  `;
}

function updateStatusPills(status) {
  state.status = status;
  if (typeof status.show_thinking === "boolean") {
    document.body.classList.toggle("hide-thinking", !status.show_thinking);
  }
  document.body.classList.toggle("web-on", !!status.enable_web_search);
  $("model-label").textContent = status.model || "Model unset";
  $("model-dot").className = `dot ${status.model_configured && status.reachable ? "good" : "amber"}`;
  updateGpuPill(status);
  updateContextPill();
  contextPicker.updateTitle(status);
  refreshMood();

  const banner = $("setup-banner");
  if (status.needs_setup) {
    banner.classList.remove("hidden");
    const select = $("setup-model");
    const chosen = select.value;
    select.replaceChildren();
    const models = status.installed_models || [];
    if (!models.length) {
      $("setup-copy").textContent = status.reachable
        ? "No Ollama tags are installed. Pull a model yourself, then refresh. This app never downloads models automatically."
        : "Ollama is unreachable. Start Ollama, then pick an installed tag. This app never downloads models automatically.";
    } else {
      $("setup-copy").textContent = "OLLAMA_MODEL is unset. Pick an installed tag and save it.";
    }
    for (const tag of models) select.add(new Option(tag, tag, false, tag === chosen));
  } else {
    banner.classList.add("hidden");
  }
}

// What a click on the GPU pill does, or null when the pill is only a readout.
function gpuAction(status) {
  if (!status?.can_toggle_model) return null;
  if (!status.reachable) return "recheck";
  if (status.loaded_model) return "unload";
  return status.model_configured ? "load" : "setup";
}

function updateGpuPill(status) {
  const gpu = $("gpu-label");
  const gpuDot = $("gpu-dot");
  const pill = $("gpu-pill");
  const action = gpuAction(status);
  const busy = state.modelToggle;
  pill.disabled = !action && !busy;
  pill.setAttribute("aria-busy", String(!!busy));
  pill.setAttribute("aria-disabled", String(!!busy));
  $("gpu-power").classList.toggle("hidden", !!busy || (action !== "load" && action !== "unload"));

  const hint = {
    recheck: "Click to check again.",
    setup: "Click to choose a model.",
    load: `Click to load ${status.model} now.`,
    unload: `Click to unload ${status.loaded_model} and free its memory.`,
  }[action];
  if (busy) {
    gpu.textContent = busy === "load" ? "Loading model…" : "Unloading model…";
    gpuDot.className = "dot amber";
    pill.title = gpu.textContent;
    $("gpu-action").textContent = "";
    return;
  }
  pill.title = hint ? `GPU offload. ${hint}` : "GPU offload";
  $("gpu-action").textContent = hint ? `. ${hint}` : "";

  if (!status.reachable) {
    gpu.textContent = "Ollama offline";
    gpuDot.className = "dot bad";
  } else if (status.gpu_percent == null) {
    gpu.textContent = status.loaded_model ? "GPU unknown" : "Model idle";
    gpuDot.className = "dot amber";
  } else {
    const gb = status.size_vram ? (status.size_vram / 1024 ** 3).toFixed(1) : "?";
    gpu.textContent = `${status.gpu_percent}% GPU · ${gb} GB`;
    gpuDot.className = `dot ${status.partial_cpu ? "bad" : "good"}`;
    if (status.partial_cpu) gpu.textContent += " · CPU offload";
  }
}

async function toggleModel() {
  const status = state.status;
  const action = gpuAction(status);
  if (!action || state.modelToggle) return;
  if (action === "setup") {
    setView("settings");
    return;
  }
  if (action === "recheck") {
    await refreshStatus();
    if (!state.status?.reachable) toast(state.status?.error || "Ollama is still unreachable.", "error");
    return;
  }
  if (state.sending) {
    toast(`Wait for the reply to finish, or stop it, before you ${action} the model.`, "error");
    return;
  }

  const model = action === "load" ? status.model : status.loaded_model;
  state.modelToggle = action;
  state.statusEpoch += 1;
  updateGpuPill(status);
  let next;
  try {
    next = await api(`/api/system/model/${action}`, {
      method: "POST",
      body: action === "unload" ? { model } : undefined,
    });
    toast(action === "load" ? `${model} is loaded and ready` : `Unloaded ${model}`);
  } catch (err) {
    toast(err.message, "error");
  } finally {
    state.modelToggle = null;
    state.statusEpoch += 1;
  }
  if (next) updateStatusPills(next);
  else {
    updateGpuPill(state.status);
    await refreshStatus();
  }
}

async function refreshStatus() {
  const epoch = state.statusEpoch;
  let status;
  try {
    status = await api("/api/system/status");
  } catch {
    status = { reachable: false, model_configured: false, num_ctx: 4096, installed_models: [] };
  }
  if (epoch === state.statusEpoch) updateStatusPills(status);
}

/* ---------- workspaces and threads ---------- */

async function loadWorkspaces() {
  const data = await api("/api/workspaces");
  state.workspaces = data.items || [];
  if (!state.workspaces.some((ws) => ws.slug === state.workspace)) {
    state.workspace = state.workspaces[0]?.slug || "general";
  }
  renderWorkspaces();
  applyAccent();
}

async function loadThreads() {
  const data = await api(`/api/threads?workspace=${encodeURIComponent(state.workspace)}`);
  state.threads = data.items || [];
  if (!state.threadId || !state.threads.some((thread) => thread.id === state.threadId)) {
    state.threadId = state.threads[0]?.id || null;
  }
  renderThreads();
}

async function openThread(threadId) {
  state.threadId = threadId;
  renderThreads();
  if (!threadId) {
    renderMessages([]);
    return;
  }
  const data = await api(`/api/threads/${threadId}/messages`);
  if (state.threadId !== threadId) return;
  renderMessages(data.items || []);
}

async function switchWorkspace(slug) {
  const changed = slug !== state.workspace;
  state.workspace = slug;
  state.threadId = null;
  applyAccent();
  renderWorkspaces();
  if (changed && state.view === "chat") fire.flare(0.7);
  await loadThreads();
  await openThread(state.threadId);
  if (state.view !== "chat") setView(state.view);
}

async function newThread() {
  const thread = await api("/api/threads", {
    method: "POST",
    body: { workspace_slug: state.workspace, title: "New chat" },
  });
  await loadThreads();
  setView("chat");
  await openThread(thread.id);
  $("composer-input").focus();
}

// Deleting mid-reply would leave the server writing to a thread that is gone.
function threadBusy(threadId) {
  if (!state.sending || state.sendingThread !== threadId) return false;
  toast("Wait for the reply to finish, or stop it, before deleting this chat.", "error");
  return true;
}

function confirmDeleteThread(thread) {
  if (threadBusy(thread.id)) return;
  state.doomedThread = thread;
  $("delete-thread-name").textContent = `“${thread.title || `Chat ${thread.id}`}”`;
  $("delete-thread-modal").showModal();
}

async function deleteThread() {
  const thread = state.doomedThread;
  state.doomedThread = null;
  $("delete-thread-modal").close(); // toasts cannot show above an open dialog
  if (!thread || threadBusy(thread.id)) return;
  try {
    await api(`/api/threads/${thread.id}`, { method: "DELETE" });
  } catch (err) {
    if (err.status !== 404) throw err; // 404 means it was already deleted elsewhere
  }
  toast("Chat deleted");
  state.threads = state.threads.filter((item) => item.id !== thread.id);
  if (state.threadId === thread.id) {
    showSuggestion(null);
    await openThread(state.threads[0]?.id || null).catch((err) => {
      renderMessages([]); // never leave the deleted chat on screen
      throw err;
    });
  } else {
    renderThreads();
  }
  ($("thread-list").querySelector("button.active") || $("btn-new-thread")).focus({ preventScroll: true });
}

/* ---------- sending ---------- */

function keepInView(el) {
  if (!state.follow) return;
  const box = $("messages");
  const gap = el.getBoundingClientRect().bottom - (box.getBoundingClientRect().bottom - 64);
  if (gap > 2) box.scrollTo({ top: box.scrollTop + gap, behavior: calm ? "auto" : "smooth" });
}

// The line shown until the first output arrives, with a clock for slow replies.
function waitingLine(live, slash) {
  const started = performance.now();
  live.innerHTML = `<p class="waiting"><span class="kindling" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></span><span class="waiting-text"></span></p>`;
  const text = live.querySelector(".waiting-text");
  const paint = () => {
    const seconds = Math.floor((performance.now() - started) / 1000);
    if (slash) return;
    if (live.dataset.status) {
      text.textContent = seconds >= 3 ? `${live.dataset.status}, ${seconds}s` : live.dataset.status;
      return;
    }
    // Once thinking streams in, its panel says what is happening; keep only the clock.
    if (live.previousElementSibling?.matches(".thinking-panel")) text.textContent = `${seconds}s`;
    else {
      const label = state.status?.reachable && !state.status.loaded_model ? "Loading the model" : "Working";
      text.textContent = seconds >= 3 ? `${label}, ${seconds}s` : label;
    }
  };
  paint();
  const timer = setInterval(paint, 1000);
  const stop = () => clearInterval(timer);
  stop.paint = paint;
  return stop;
}

function setSending(on) {
  state.sending = on;
  $("btn-send").classList.toggle("hidden", on);
  $("btn-stop").classList.toggle("hidden", !on);
}

async function sendMessage(text) {
  if (!text.trim() || state.sending) return;
  const slash = text.trimStart().startsWith("/") && !SEARCH_COMMAND.test(text);
  setSending(true);
  state.follow = true;
  $("slash-menu").classList.add("hidden");

  const column = threadColumn();
  column.classList.remove("enter");
  const mine = userEl(text);
  mine.classList.add("sent");
  const wrap = assistantEl();
  wrap.classList.add("live");
  const live = wrap.querySelector(".bubble");
  column.append(mine, wrap);
  let stopWaiting = waitingLine(live, slash);
  const endWait = () => {
    stopWaiting?.();
    stopWaiting = null;
  };
  $("messages").scrollTo({ top: $("messages").scrollHeight, behavior: calm ? "auto" : "smooth" });

  fire.flare(slash ? 0.45 : 0.9);
  if (!slash) state.phase = "thinking";
  refreshMood();

  const controller = new AbortController();
  state.abort = controller;
  const startedIn = state.threadId;
  state.sendingThread = startedIn;
  const body = { message: text, workspace_slug: state.workspace, thread_id: state.threadId };
  // If the user opens another thread mid-reply, leave them there.
  const here = () => wrap.isConnected;

  const reveal = createReveal(keepInView);
  let assembled = "";
  let streamAccepted = false;
  let livePanel = null;
  let liveThought = null;
  const ensurePanel = () => {
    if (!livePanel) {
      livePanel = thinkingPanel(true);
      live.before(livePanel);
      if (!state.status?.loaded_model) refreshStatus(); // the model has just loaded
    }
    return livePanel;
  };
  const adopt = (payload) => {
    if (payload.thread_id && state.abort === controller) state.sendingThread = payload.thread_id;
    if (!here()) return;
    if (payload.thread_id) state.threadId = payload.thread_id;
    if (payload.workspace_slug) state.workspace = payload.workspace_slug;
  };

  try {
    const res = await fetch("/api/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: controller.signal,
    });
    if (!res.ok || !res.body) throw new Error("stream failed");
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let donePayload = null;
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split("\n\n");
      buffer = parts.pop() || "";
      let fresh = false;
      for (const part of parts) {
        const line = part.split("\n").find((item) => item.startsWith("data: "));
        if (!line) continue;
        const event = JSON.parse(line.slice(6));
        if (event.type === "meta") {
          streamAccepted = true;
          adopt(event);
          if (event.context_debug) updateInspector(event.context_debug);
          if (event.suggestion) showSuggestion(event.suggestion);
        } else if (event.type === "status") {
          streamAccepted = true;
          live.dataset.status = event.content || "";
          stopWaiting?.paint();
        } else if (event.type === "thinking") {
          streamAccepted = true;
          const panel = ensurePanel();
          const panelBody = panel.querySelector(".thinking-body");
          if (!liveThought) {
            if (panelBody.childElementCount) {
              const label = document.createElement("div");
              label.className = "thinking-label";
              label.textContent = "Thinking";
              panelBody.appendChild(label);
            }
            liveThought = document.createElement("div");
            liveThought.className = "thinking-text";
            panelBody.appendChild(liveThought);
            setPanelTitle(panel, "Thinking…");
            panel.classList.add("running");
          }
          liveThought.textContent += event.content || "";
          panelBody.scrollTop = panelBody.scrollHeight;
          keepInView(wrap);
        } else if (event.type === "thinking_sync") {
          liveThought = null;
          livePanel?.classList.remove("running");
          if ((event.thinking || []).length) fillThinkingPanel(ensurePanel(), event.thinking);
        } else if (event.type === "tools") {
          live.after(
            ...toolOutput(
              (event.tool_trace || []).map((item) => ({
                tool_name: item.name,
                content: JSON.stringify({ arguments: item.arguments, result: item.result }, null, 2),
              }))
            )
          );
        } else if (event.type === "token") {
          assembled += event.content || "";
          fresh = true;
        } else if (event.type === "done") {
          donePayload = event;
        }
      }
      if (fresh) {
        if (stopWaiting) {
          endWait();
          if (!slash) state.phase = "replying";
          refreshMood();
        }
        reveal.paint(live, renderMarkdown(assembled));
      }
    }
    endWait();
    if (donePayload) {
      adopt(donePayload);
      if (donePayload.suggestion) showSuggestion(donePayload.suggestion);
      if (donePayload.context_debug) updateInspector(donePayload.context_debug);
    }
    if (!assembled && live.querySelector(".waiting")) live.textContent = "No reply arrived. Try sending it again.";
    addCopyAction(wrap, assembled);
    setSending(false);

    // The live turn already matches what was saved, so only a move to another
    // thread (/new, /switch, auto-switch) needs the messages reloaded.
    const elsewhere =
      donePayload &&
      (donePayload.switched ||
        donePayload.new_thread ||
        (donePayload.workspace_slug && donePayload.workspace_slug !== body.workspace_slug) ||
        (startedIn && donePayload.thread_id !== startedIn));
    if (elsewhere && here()) {
      await reveal.settled();
      if (!here()) return;
      const target = state.threadId;
      await loadWorkspaces();
      state.threadId = target;
      await loadThreads();
      await openThread(state.threadId);
      fire.flare(0.7);
    } else {
      await loadThreads();
    }
    if (state.view === "memory") loadMemoryGraph().catch(() => {}); // the reply may have saved one
    await refreshStatus();
    await refreshReminderBadge();
    await reveal.settled();
  } catch (err) {
    endWait();
    if (livePanel) {
      livePanel.classList.remove("running");
      setPanelTitle(livePanel, "Thinking");
    }
    if (err.name === "AbortError") {
      if (assembled) reveal.finish();
      else live.innerHTML = `<p class="muted">Stopped.</p>`;
    } else if (streamAccepted) {
      // The turn already reached the server. Reloading avoids a duplicate POST.
      live.textContent = assembled || err.message || "Stream interrupted.";
      if (here()) {
        await loadThreads().catch(() => {});
        await openThread(state.threadId).catch(() => {});
      }
    } else {
      try {
        const fallback = await api("/api/chat", { method: "POST", body });
        reveal.paint(live, renderMarkdown(fallback.reply || ""));
        adopt(fallback);
        if (fallback.suggestion) showSuggestion(fallback.suggestion);
        if (fallback.context_debug) updateInspector(fallback.context_debug);
        await reveal.settled();
        if (here()) {
          await loadThreads();
          await openThread(state.threadId);
        }
      } catch (fallbackErr) {
        live.textContent = fallbackErr.message || err.message;
        toast(fallbackErr.message || err.message, "error");
      }
    }
  } finally {
    endWait();
    wrap.classList.remove("live");
    if (state.abort === controller) {
      state.abort = null;
      state.phase = null;
      setSending(false);
      refreshMood();
    }
  }
}

/* ---------- composer ---------- */

function fillComposer(text) {
  const input = $("composer-input");
  input.value = text;
  input.focus();
  input.setSelectionRange(text.length, text.length);
  updateSlashMenu();
  stokeAtCaret(9);
}

const measure = document.createElement("canvas").getContext("2d");

function stokeAtCaret(amount) {
  const input = $("composer-input");
  const style = getComputedStyle(input);
  measure.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
  const line = input.value.slice(0, input.selectionStart).split("\n").pop();
  const pad = parseFloat(style.paddingLeft);
  const box = input.getBoundingClientRect();
  const width = Math.max(1, box.width - pad * 2);
  fire.stoke(box.left + pad + (measure.measureText(line).width % width), amount);
}

function closeSlashMenu() {
  $("slash-menu").classList.add("hidden");
}

function updateSlashMenu() {
  const input = $("composer-input");
  const menu = $("slash-menu");
  const value = input.value;
  if (!value.startsWith("/") || value.includes("\n")) {
    closeSlashMenu();
    return;
  }
  const q = value.toLowerCase();
  const matches = SLASH_COMMANDS.filter((item) => item.cmd.startsWith(q) || item.cmd.trim() === q);
  if (!matches.length) {
    closeSlashMenu();
    return;
  }
  menu.replaceChildren();
  matches.forEach((item, index) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.tabIndex = -1;
    btn.setAttribute("role", "option");
    btn.className = index === 0 ? "active" : "";
    btn.setAttribute("aria-selected", String(index === 0));
    btn.innerHTML = `<code>${escapeHtml(item.cmd.trim())}</code><span>${escapeHtml(item.hint)}</span>`;
    btn.addEventListener("click", () => {
      fillComposer(item.cmd);
      closeSlashMenu();
    });
    menu.appendChild(btn);
  });
  menu.classList.remove("hidden");
}

// Arrow keys move, Tab completes, Enter completes a partial command. A command
// that is already fully typed is sent instead. Returns true when the key is used.
function slashMenuKey(event) {
  const menu = $("slash-menu");
  if (menu.classList.contains("hidden")) return false;
  const rows = [...menu.children];
  const index = Math.max(0, rows.findIndex((row) => row.classList.contains("active")));
  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    const next = (index + (event.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length;
    rows.forEach((row, i) => {
      row.classList.toggle("active", i === next);
      row.setAttribute("aria-selected", String(i === next));
    });
    rows[next].scrollIntoView({ block: "nearest" });
    return true;
  }
  const typed = $("composer-input").value.trim().toLowerCase();
  const command = rows[index].querySelector("code").textContent;
  if ((event.key === "Tab" && !event.shiftKey) || (event.key === "Enter" && !event.shiftKey && typed !== command)) {
    rows[index].click();
    return true;
  }
  return false;
}

/* ---------- rows ---------- */

function actionBtn(label, onClick, { glyph = "", quiet = false } = {}) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = quiet ? "icon-btn" : "btn tiny";
  if (quiet) {
    btn.innerHTML = icon(glyph);
    btn.setAttribute("aria-label", label);
    btn.title = label;
  } else btn.textContent = label;
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    try {
      await onClick();
    } catch (err) {
      toast(err.message, "error");
      btn.disabled = false;
    }
  });
  return btn;
}

function rowEl({ title, meta, lead = "", tag = "", className = "" }) {
  const card = document.createElement("article");
  card.className = `card ${className}`.trim();
  card.innerHTML = `${lead}<div class="card-main"><h4>${escapeHtml(title)}</h4>${meta ? `<p>${meta}</p>` : ""}</div>${tag}`;
  const actions = document.createElement("div");
  actions.className = "row-actions";
  card.appendChild(actions);
  return { card, actions };
}

const joinMeta = (...parts) => parts.filter(Boolean).map(escapeHtml).join(`<span class="sep"></span>`);

function deleteAction(card, path, reload) {
  return actionBtn(
    "Delete",
    async () => {
      await api(path, { method: "DELETE" });
      await leaveRow(card);
      await reload();
    },
    { glyph: "trash", quiet: true }
  );
}

/* ---------- reminders ---------- */

// 24 dots, one per hour left. The fuse burns down as the reminder gets close.
function fuse(item) {
  const hours = (new Date(item.due_at) - Date.now()) / 3600000;
  const live = item.status !== "done" && hours > 0;
  const lit = live ? Math.min(24, Math.ceil(hours)) : 0;
  const dots = Array.from({ length: 24 }, (_, i) => `<i class="${i < lit ? (i === lit - 1 && hours < 24 ? "tip" : "on") : ""}"></i>`).join("");
  return `<div class="fuse" aria-hidden="true" title="Hours left, up to 24">${dots}</div>`;
}

async function loadReminders() {
  const data = await api("/api/reminders");
  const items = (data.items || []).slice().sort((a, b) => (a.status === "done") - (b.status === "done"));
  renderRows(
    $("reminder-list"),
    items,
    (item) => {
      const done = item.status === "done";
      const due = !done && (item.status === "fired" || new Date(item.due_at) <= new Date());
      const when = done ? "Done" : due ? "Due now" : relativeTime(item.due_at);
      const { card, actions } = rowEl({
        title: item.title,
        meta: joinMeta(fullDate(item.due_at), item.recurrence && item.recurrence !== "none" ? `Repeats ${item.recurrence}` : ""),
        className: done ? "done" : due ? "due" : "",
        tag: `<div class="when"><span>${escapeHtml(when)}</span>${done ? "" : fuse(item)}</div>`,
      });
      if (!done) {
        const snooze = (duration) => () => api(`/api/reminders/${item.id}/snooze`, { method: "POST", body: { duration } }).then(loadReminders);
        actions.append(
          actionBtn("Done", () => api(`/api/reminders/${item.id}/done`, { method: "POST" }).then(loadReminders)),
          actionBtn("+15m", snooze("+15m")),
          actionBtn("+1h", snooze("+1h"))
        );
      }
      actions.append(deleteAction(card, `/api/reminders/${item.id}`, loadReminders));
      return card;
    },
    "No reminders yet. Add one above, or type <code>/remind tomorrow 09:00 | Title</code> in chat.",
    takeEntrance("reminders")
  );
  setReminderBadge(data.pending_count || 0);
}

function setReminderBadge(count) {
  for (const badge of [$("reminder-badge"), $("menu-reminder-badge")]) {
    badge.textContent = String(count);
    badge.classList.toggle("hidden", count === 0);
  }
}

async function refreshReminderBadge() {
  try {
    setReminderBadge((await api("/api/reminders")).pending_count || 0);
  } catch {
    /* ignore */
  }
}

/* ---------- ideas and memory ---------- */

async function loadIdeas() {
  const data = await api(`/api/ideas?workspace=${encodeURIComponent(state.workspace)}`);
  renderRows(
    $("idea-list"),
    data.items || [],
    (item) => {
      const { card, actions } = rowEl({
        title: item.title,
        meta: item.details ? escapeHtml(item.details) : "",
        className: item.status === "archived" ? "done" : "",
        tag: `<span class="tag ${escapeHtml(item.status)}">${escapeHtml(item.status)}</span>`,
      });
      const move = (status) => () => api(`/api/ideas/${item.id}`, { method: "PATCH", body: { status } }).then(loadIdeas);
      if (item.status !== "active") actions.append(actionBtn("Active", move("active")));
      if (item.status !== "archived") actions.append(actionBtn("Archive", move("archived")));
      actions.append(deleteAction(card, `/api/ideas/${item.id}`, loadIdeas));
      return card;
    },
    "The inbox is empty. Capture an idea above, or type <code>/idea</code> in chat.",
    takeEntrance("ideas")
  );
}

const count = (n, one, many) => `${n.toLocaleString()} ${n === 1 ? one : many}`;

// The graph and the list under it always show the same thing: a selected point
// and its neighbors, else the search hits, else every memory in scope.
async function loadMemoryGraph() {
  const load = ++memory.load;
  const query = $("memory-query").value.trim();
  const scope = memory.scope === "workspace" ? `workspace=${encodeURIComponent(state.workspace)}` : "";
  const [data, found] = await Promise.all([
    api(`/api/memories/graph?${scope}`),
    query ? api(`/api/memories/search?q=${encodeURIComponent(query)}&${scope}`) : null,
  ]);
  if (load !== memory.load) return;
  Object.assign(memory, { data, query, hits: found?.items || null });
  $("memory-graph-box").classList.toggle("hidden", !data.shown);
  graph.setData(data);
  graph.setHits(memory.hits?.map((item) => item.id) || null);
  renderMemoryList();
}

function memoryCaption(picked, items) {
  const { data, hits, query } = memory;
  if (picked) {
    const { kind, label } = picked.node;
    if (kind === "workspace") return `${count(items.length, "memory", "memories")} in ${label}`;
    if (kind === "topic") return `${count(items.length, "memory mentions", "memories mention")} “${label}”`;
    return items.length > 1 ? `This memory and ${count(items.length - 1, "related one", "related ones")}` : "This memory shares no topics with others yet";
  }
  if (hits) return `${count(hits.length, "match", "matches")} for “${query}”`;
  if (!data.shown) return "";
  const shown = data.total > data.shown ? `Showing ${data.shown} of ${count(data.total, "memory", "memories")}` : count(data.shown, "memory", "memories");
  return `${shown}, ${data.topics ? count(data.topics, "topic", "topics") : "no shared topics yet"}`;
}

function renderMemoryList() {
  if (!memory.data) return;
  const picked = graph.selection();
  const everything = memory.data.nodes.filter((node) => node.kind === "memory").map((node) => node.memory);
  const items = picked?.memories || memory.hits || everything;
  const caption = memoryCaption(picked, items);
  $("memory-caption").textContent = caption;
  $("memory-graph").setAttribute("aria-label", `Memory graph. ${caption}. The list below shows the same memories.`);
  $("memory-clear").classList.toggle("hidden", !picked && !memory.hits);
  renderRows(
    $("memory-list"),
    items,
    (item) => {
      const slug = item.workspace_slug;
      const name = state.workspaces.find((ws) => ws.slug === slug)?.name || slug || "All workspaces";
      const { card, actions } = rowEl({ title: item.content, meta: joinMeta(name, item.tags, item.pinned ? "Pinned" : ""), className: "fact" });
      actions.append(deleteAction(card, `/api/memories/${item.id}`, loadMemoryGraph));
      for (const type of ["pointerenter", "focusin"]) card.addEventListener(type, () => graph.point(item.id));
      for (const type of ["pointerleave", "focusout"]) card.addEventListener(type, () => graph.point(null));
      return card;
    },
    memory.hits ? `Nothing saved matches “${escapeHtml(memory.query)}”.` : "No memories yet. Save one above, or type <code>/remember</code> in chat.",
    takeEntrance("memory")
  );
}

async function loadMemory() {
  await loadMemoryGraph();
  const slug = state.workspace;
  const [profile, notes] = await Promise.all([
    api("/api/memory-files/PROFILE.md"),
    api(`/api/memory-files/${encodeURIComponent(slug)}.md`),
  ]);
  if (slug !== state.workspace) return;
  $("profile-editor").value = profile.content || "";
  $("workspace-editor").value = notes.content || "";
}

/* ---------- health and finance ---------- */

function setStats(root, stats) {
  if (root.childElementCount !== stats.length) {
    root.innerHTML = stats.map(([label]) => `<div class="stat"><div class="k">${escapeHtml(label)}</div><div class="v numeral"></div></div>`).join("");
  }
  stats.forEach(([, value], i) => rollNumber(root.children[i].querySelector(".v"), value));
}

async function loadHealth() {
  const [summary, data] = await Promise.all([api("/api/health-logs/summary"), api("/api/health-logs")]);
  setStats($("health-summary"), [
    ["Entries", summary.entries],
    ["Meals", summary.meals],
    ["kcal", summary.kcal],
    ["Protein g", summary.protein_g],
    ["Minutes", summary.duration_min],
    ["Drink qty", summary.drink_qty],
  ]);
  renderRows(
    $("health-list"),
    data.items || [],
    (item) => {
      const { card, actions } = rowEl({
        title: item.label,
        meta: joinMeta(
          item.unit || Number(item.qty) !== 1 ? `${item.qty} ${item.unit || ""}`.trim() : "",
          Number(item.value_kcal) ? `${item.value_kcal} kcal` : "",
          Number(item.protein_g) ? `${item.protein_g} g protein` : "",
          Number(item.duration_min) ? `${item.duration_min} min` : ""
        ),
        tag: `<span class="tag">${escapeHtml(item.category)}</span>`,
      });
      actions.append(deleteAction(card, `/api/health-logs/${item.id}`, loadHealth));
      return card;
    },
    "Nothing logged today. Add a meal, a drink or a walk above.",
    takeEntrance("health")
  );
}

const PERIOD_LABEL = { day: "Net today", month: "Net this month", all: "Net, all time" };

// 100 dots stand for all income (or all outflow when it is larger).
function renderLedger(summary, period) {
  const root = $("finance-summary");
  if (!root.childElementCount) {
    root.innerHTML = `
      <div class="net"><div class="k"></div><div class="v"><span class="numeral" data-k="net"></span><span class="unit"></span></div></div>
      <div class="flows">${["income", "expense", "saving", "planned"]
        .map((key) => `<div class="flow ${key}"><span class="k">${key}</span><span data-k="${key}"></span></div>`)
        .join("")}</div>
      <div class="split" aria-hidden="true">${Array.from({ length: 100 }, (_, i) => `<i style="--n:${i}"></i>`).join("")}</div>`;
  }
  root.querySelector(".net .k").textContent = PERIOD_LABEL[period] || "Net";
  root.querySelector(".unit").textContent = summary.currency || "";
  root.querySelectorAll("[data-k]").forEach((el) => rollNumber(el, summary[el.dataset.k]));
  const [income, expense, saving] = ["income", "expense", "saving"].map((key) => Math.max(0, Number(summary[key]) || 0));
  const base = Math.max(income, expense + saving);
  const spent = base ? Math.round((expense / base) * 100) : 0;
  const saved = base ? Math.round(((expense + saving) / base) * 100) : 0;
  root.querySelectorAll(".split i").forEach((dot, i) => {
    dot.className = !base ? "" : i < spent ? "expense" : i < saved ? "saving" : "left";
  });
}

async function loadFinance() {
  const period = state.financePeriod;
  const [summary, data] = await Promise.all([api(`/api/finance-logs/summary?period=${period}`), api(`/api/finance-logs?period=${period}`)]);
  if (period !== state.financePeriod) return;
  renderLedger(summary, period);
  renderRows(
    $("finance-list"),
    data.items || [],
    (item) => {
      const amount = Number(item.amount).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
      const sign = item.kind === "income" ? "+" : item.kind === "planned" ? "" : "−";
      const { card, actions } = rowEl({
        title: item.category || "Uncategorized",
        meta: joinMeta(item.kind, item.note, item.day && new Date(`${item.day}T00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" })),
        tag: `<span class="amount ${escapeHtml(item.kind)}">${sign}${escapeHtml(amount)} <small>${escapeHtml(item.currency)}</small></span>`,
      });
      actions.append(deleteAction(card, `/api/finance-logs/${item.id}`, loadFinance));
      return card;
    },
    "No entries for this period. Add one above.",
    takeEntrance("finance")
  );
}

/* ---------- settings ---------- */

async function loadSettings() {
  const [settings, status] = await Promise.all([api("/api/settings"), api("/api/system/status")]);
  $("set-ollama-url").value = settings.ollama_base_url || "";
  contextPicker.loadSettings(settings.ollama_model || "", settings.num_ctx);
  $("set-auto-switch").checked = !!settings.auto_switch_workspace;
  $("set-enable-think").checked = !settings.ollama_disable_think;
  $("set-show-thinking").checked = !!settings.show_thinking;
  $("set-web-search").checked = !!settings.enable_web_search;
  const select = $("set-model");
  select.replaceChildren(new Option("Select an installed tag", ""));
  for (const tag of status.installed_models || []) select.add(new Option(tag, tag, false, tag === settings.ollama_model));
  if (settings.ollama_model && ![...select.options].some((opt) => opt.value === settings.ollama_model)) {
    select.add(new Option(`${settings.ollama_model} (saved, not currently listed)`, settings.ollama_model, false, true));
  }
  const audit = await api("/api/audit-logs?limit=50");
  const box = $("audit-log");
  box.replaceChildren();
  if (!(audit.items || []).length) {
    box.innerHTML = `<p class="muted">No tool calls recorded yet.</p>`;
    return;
  }
  for (const item of audit.items) {
    const row = document.createElement("details");
    row.innerHTML = `<summary><span class="dot ${item.success ? "good" : "bad"}"></span><code>${escapeHtml(item.tool_name)}</code><span class="muted">${item.success ? "ok" : "fail"} in ${escapeHtml(item.latency_ms)} ms</span><span class="age">${escapeHtml(fullDate(item.ts))}</span></summary><pre></pre>`;
    row.querySelector("pre").textContent = `${item.args_json}\n${item.result_json}`;
    box.appendChild(row);
  }
}

/* ---------- wiring ---------- */

function connectEvents() {
  const source = new EventSource("/api/events");
  source.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data);
      if (data.type === "reminder") {
        toast(`Reminder: ${data.title}`, "reminder");
        refreshReminderBadge();
        if (state.view === "reminders") loadReminders().catch(() => {});
        if (window.Notification && Notification.permission === "granted") {
          new Notification(data.title, { body: data.body || data.due_at });
        }
      }
    } catch {
      /* ignore malformed events */
    }
  };
}

function openWorkspaceModal() {
  $("workspace-form").reset();
  markSwatch();
  $("workspace-modal").showModal();
}

function markSwatch() {
  const color = $("ws-color").value.toLowerCase();
  setFlame($("workspace-modal"), color);
  document.querySelectorAll("#ws-swatches button").forEach((el) => {
    setFlame(el, el.dataset.color);
    el.setAttribute("aria-pressed", String(el.dataset.color === color));
  });
}

async function toggleInspector() {
  const open = $("inspector").classList.contains("hidden");
  setInspector(open);
  if (open && !state.lastContext) {
    try {
      const debug = await api("/api/context/last");
      if (debug && debug.num_ctx) updateInspector(debug);
    } catch {
      /* inspector stays on the empty hint */
    }
  }
}

function paletteItems() {
  const report = (promise) => promise?.catch?.((err) => toast(err.message, "error"));
  return [
    { group: "Actions", icon: "plus", label: "New chat", run: () => report(newThread()) },
    { group: "Actions", icon: "plus", label: "New workspace", run: openWorkspaceModal },
    { group: "Actions", icon: "panel-right", label: "Context Inspector", keywords: "tokens budget", run: () => report(toggleInspector()) },
    ...(state.view === "chat" ? [] : [{ group: "Views", icon: "message", label: "Chat", run: () => setView("chat") }]),
    ...[...document.querySelectorAll(".view-btn")].map((btn) => ({
      group: "Views",
      icon: btn.querySelector("use").getAttribute("href").slice(3),
      label: btn.querySelector(".view-name").textContent,
      run: () => setView(btn.dataset.view),
    })),
    ...state.workspaces.map((ws) => ({
      group: "Workspaces",
      color: ws.color || DEFAULT_FLAME,
      label: ws.name,
      side: ws.slug === state.workspace ? "Current" : "",
      run: () => report(switchWorkspace(ws.slug)),
    })),
    ...state.threads.map((thread) => ({
      group: "Threads",
      icon: "message",
      label: thread.title || `Chat ${thread.id}`,
      side: shortAge(thread.updated_at),
      run: () => goToThread(thread.id),
    })),
    ...SLASH_COMMANDS.map((item) => ({
      group: "Commands",
      icon: "slash",
      label: item.cmd.trim(),
      keywords: item.hint,
      side: item.hint,
      run: () => {
        setView("chat");
        fillComposer(item.cmd);
      },
    })),
  ];
}

function bindEvents() {
  initLitSurfaces();
  const palette = initPalette({ dialog: $("palette"), input: $("palette-input"), list: $("palette-list"), getItems: paletteItems });
  $("btn-palette").addEventListener("click", palette.open);
  $("btn-sidebar").addEventListener("click", () => setSidebar(!$("sidebar").classList.contains("open")));
  $("scrim").addEventListener("click", () => setSidebar(false));
  $("btn-back-chat").addEventListener("click", () => setView("chat"));
  on("btn-inspector", "click", toggleInspector);
  $("btn-close-inspector").addEventListener("click", () => {
    setInspector(false);
    $("btn-inspector").focus();
  });

  $("btn-view-menu").addEventListener("click", () => setViewMenu(!viewMenuOpen()));
  $("view-nav").addEventListener("click", (event) => {
    const btn = event.target.closest(".view-btn");
    if (!btn) return;
    setView(btn.dataset.view);
    const mobileToggle = $("btn-sidebar");
    (mobileToggle.offsetParent ? mobileToggle : $("btn-view-menu")).focus();
  });
  document.addEventListener("pointerdown", (event) => {
    if (viewMenuOpen() && !$("view-menu").contains(event.target)) setViewMenu(false);
    if (!$("composer").contains(event.target)) closeSlashMenu();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || event.defaultPrevented) return;
    if ($("delete-thread-modal").open) return; // Escape only dismisses the dialog
    if (viewMenuOpen()) setViewMenu(false, true);
    else if ($("sidebar").classList.contains("open")) setSidebar(false);
    else if (!document.querySelector("dialog[open]") && $("ctx-popover").classList.contains("hidden") && $("slash-menu").classList.contains("hidden")) setInspector(false);
  });
  $("view-menu").addEventListener("focusout", (event) => {
    if (event.relatedTarget && !$("view-menu").contains(event.relatedTarget)) setViewMenu(false);
  });
  $("view-menu").addEventListener("keydown", (event) => {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    const items = [...$("view-nav").querySelectorAll(".view-btn")];
    const step = event.key === "ArrowDown" ? 1 : -1;
    if (!viewMenuOpen()) {
      setViewMenu(true);
      const current = $("view-nav").querySelector(".view-btn.active");
      (current || (step === 1 ? items[0] : items[items.length - 1])).focus();
      return;
    }
    const index = items.indexOf(document.activeElement);
    const next = index === -1 ? (step === 1 ? 0 : items.length - 1) : (index + step + items.length) % items.length;
    items[next].focus();
  });
  window.addEventListener("resize", () => {
    if (viewMenuOpen()) setViewMenu(true);
    for (const id of ["workspace-list", "thread-list", "period-tabs", "memory-scope"]) glide($(id));
  });

  on("btn-new-thread", "click", newThread);
  on("delete-thread-form", "submit", deleteThread);
  $("delete-thread-cancel").addEventListener("click", () => $("delete-thread-modal").close());
  closeOnBackdrop($("delete-thread-modal"));
  $("btn-new-workspace").addEventListener("click", openWorkspaceModal);
  $("ws-cancel").addEventListener("click", () => $("workspace-modal").close());
  closeOnBackdrop($("workspace-modal"));
  $("ws-name").addEventListener("input", () => {
    $("ws-slug").value = $("ws-name").value.toLowerCase().replace(/[^a-z0-9_-]+/g, "-").replace(/^-|-$/g, "").slice(0, 40);
  });
  $("ws-swatches").addEventListener("click", (event) => {
    const swatch = event.target.closest("[data-color]");
    if (!swatch) return;
    $("ws-color").value = swatch.dataset.color;
    markSwatch();
  });
  $("ws-color").addEventListener("input", markSwatch);
  on("workspace-form", "submit", async () => {
    const slug = $("ws-slug").value.trim();
    await api("/api/workspaces", {
      method: "POST",
      body: {
        slug,
        name: $("ws-name").value.trim(),
        description: $("ws-desc").value.trim(),
        color: $("ws-color").value,
        tool_packs: ["core_memory"],
      },
    });
    $("workspace-modal").close();
    await loadWorkspaces();
    await switchWorkspace(slug);
  });

  const input = $("composer-input");
  $("composer").addEventListener("submit", (event) => {
    event.preventDefault();
    if (state.sending) return;
    const text = input.value;
    if (!text.trim()) return;
    input.value = "";
    closeSlashMenu();
    sendMessage(text);
  });
  input.addEventListener("keydown", (event) => {
    if (event.isComposing) return;
    if (slashMenuKey(event)) {
      event.preventDefault();
      return;
    }
    if (event.key === "Escape" && !$("slash-menu").classList.contains("hidden")) {
      event.preventDefault();
      closeSlashMenu();
    } else if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      $("composer").requestSubmit();
    }
  });
  input.addEventListener("input", (event) => {
    updateSlashMenu();
    if (!event.inputType?.startsWith("delete")) stokeAtCaret(4);
  });
  $("btn-slash").addEventListener("click", () => fillComposer("/"));
  $("btn-web").addEventListener("click", () => {
    // Whatever is already typed becomes the query.
    const typed = $("composer-input").value.trim();
    if (SEARCH_COMMAND.test(typed)) fillComposer(typed);
    else fillComposer(`/search ${typed.startsWith("/") ? "" : typed}`);
    closeSlashMenu();
  });
  $("btn-stop").addEventListener("click", () => state.abort?.abort());

  // Scrolling up means the user is reading; stop following the reply.
  const box = $("messages");
  box.addEventListener("wheel", (event) => event.deltaY < 0 && (state.follow = false), { passive: true });
  box.addEventListener("touchmove", () => (state.follow = false), { passive: true });
  box.addEventListener("keydown", (event) => ["PageUp", "ArrowUp", "Home"].includes(event.key) && (state.follow = false));
  box.addEventListener("click", (event) => {
    const btn = event.target.closest(".copy-btn");
    if (btn) copyText(btn, btn.closest(".code").querySelector("pre code").textContent);
  });

  $("suggest-dismiss").addEventListener("click", () => $("suggest-banner").classList.add("hidden"));
  on("suggest-switch", "click", async () => {
    if (!state.suggestion?.suggested_workspace) return;
    await switchWorkspace(state.suggestion.suggested_workspace);
    $("suggest-banner").classList.add("hidden");
  });
  on("setup-save", "click", async () => {
    const tag = $("setup-model").value;
    if (!tag) throw new Error("No installed tag to save.");
    await api("/api/settings", { method: "POST", body: { ollama_model: tag } });
    await refreshStatus();
    toast(`Saved model ${tag}`);
  });
  $("model-pill").addEventListener("click", () => setView("settings"));
  // The second half of a double click would undo the first.
  on("gpu-pill", "click", (event) => (event.detail > 1 ? undefined : toggleModel()));

  on("reminder-form", "submit", async () => {
    await api("/api/reminders", {
      method: "POST",
      body: {
        title: $("reminder-title").value.trim(),
        when: $("reminder-when").value.trim(),
        recurrence: $("reminder-recurrence").value,
        workspace_slug: state.workspace,
      },
    });
    $("reminder-title").value = "";
    $("reminder-when").value = "";
    await loadReminders();
  });
  on("idea-form", "submit", async () => {
    await api("/api/ideas", {
      method: "POST",
      body: {
        title: $("idea-title").value.trim(),
        details: $("idea-details").value.trim(),
        workspace_slug: state.workspace,
      },
    });
    $("idea-title").value = "";
    $("idea-details").value = "";
    await loadIdeas();
  });
  on("note-form", "submit", async () => {
    const text = $("note-text").value.trim();
    if (!text) return;
    if (state.sending) throw new Error("Wait for the current reply to finish, then save the note.");
    await sendMessage(`/note ${text}`);
    $("note-text").value = "";
    setView("ideas");
    toast("Note saved");
  });
  on("memory-search-form", "submit", async () => {
    graph.select(null);
    await loadMemoryGraph();
  });
  on("memory-query", "input", async () => {
    if (!$("memory-query").value && memory.hits) await loadMemoryGraph();
  });
  on("memory-clear", "click", async () => {
    $("memory-query").value = "";
    graph.select(null);
    if (memory.hits) await loadMemoryGraph();
  });
  on("memory-scope", "click", async (event) => {
    const btn = event.target.closest("[data-scope]");
    if (!btn || btn.dataset.scope === memory.scope) return;
    memory.scope = btn.dataset.scope;
    for (const el of $("memory-scope").children) {
      el.classList.toggle("active", el === btn);
      el.setAttribute("aria-pressed", String(el === btn));
    }
    glide($("memory-scope"));
    await loadMemoryGraph();
  });
  $("graph-in").addEventListener("click", () => graph.zoom(1.35));
  $("graph-out").addEventListener("click", () => graph.zoom(1 / 1.35));
  $("graph-fit").addEventListener("click", () => graph.fit());
  on("memory-add-form", "submit", async () => {
    await api("/api/memories", {
      method: "POST",
      body: { content: $("memory-content").value.trim(), workspace_slug: state.workspace },
    });
    $("memory-content").value = "";
    await loadMemoryGraph();
  });
  on("btn-save-profile", "click", async () => {
    await api("/api/memory-files/PROFILE.md", { method: "PUT", body: { content: $("profile-editor").value } });
    toast("Profile saved");
  });
  on("btn-save-workspace-md", "click", async () => {
    await api(`/api/memory-files/${encodeURIComponent(state.workspace)}.md`, {
      method: "PUT",
      body: { content: $("workspace-editor").value },
    });
    toast("Workspace notes saved");
  });
  on("health-form", "submit", async () => {
    await api("/api/health-logs", {
      method: "POST",
      body: {
        category: $("health-category").value,
        label: $("health-label").value.trim(),
        qty: Number($("health-qty").value || 1),
        unit: $("health-unit").value.trim(),
        value_kcal: Number($("health-kcal").value || 0),
        protein_g: Number($("health-protein").value || 0),
        duration_min: Number($("health-duration").value || 0),
      },
    });
    $("health-label").value = "";
    await loadHealth();
  });
  on("finance-form", "submit", async () => {
    await api("/api/finance-logs", {
      method: "POST",
      body: {
        kind: $("finance-kind").value,
        amount: Number($("finance-amount").value),
        category: $("finance-category").value.trim(),
        note: $("finance-note").value.trim(),
      },
    });
    $("finance-amount").value = "";
    await loadFinance();
  });
  on("period-tabs", "click", async (event) => {
    const btn = event.target.closest("[data-period]");
    if (!btn) return;
    state.financePeriod = btn.dataset.period;
    for (const el of $("period-tabs").children) el.classList.toggle("active", el === btn);
    glide($("period-tabs"));
    entering.add("finance");
    await loadFinance();
  });
  on("settings-form", "submit", async () => {
    await api("/api/settings", {
      method: "POST",
      body: {
        ollama_base_url: $("set-ollama-url").value.trim(),
        ollama_model: $("set-model").value,
        num_ctx: contextPicker.settingsValue(),
        auto_switch_workspace: $("set-auto-switch").checked,
        ollama_disable_think: !$("set-enable-think").checked,
        show_thinking: $("set-show-thinking").checked,
        enable_web_search: $("set-web-search").checked,
      },
    });
    await refreshStatus();
    toast("Settings saved");
  });
}

async function boot() {
  bindEvents();
  if (window.Notification && Notification.permission === "default") {
    Notification.requestPermission().catch(() => {});
  }
  try {
    await loadWorkspaces();
    await loadThreads();
    await openThread(state.threadId);
    if (matchMedia("(pointer: fine)").matches) $("composer-input").focus();
    connectEvents();
    await refreshStatus();
    await refreshReminderBadge();
    setInterval(refreshStatus, 15000);
  } catch (err) {
    toast(err.message, "error");
  }
}

boot();
