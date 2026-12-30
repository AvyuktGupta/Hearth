const SLASH_COMMANDS = [
  { cmd: "/help", hint: "List slash commands" },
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

const state = {
  workspaces: [],
  workspace: "general",
  threads: [],
  threadId: null,
  view: "chat",
  sending: false,
  abort: null,
  suggestion: null,
  financePeriod: "month",
  lastContext: null,
  status: null,
};

const $ = (id) => document.getElementById(id);

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function renderMarkdown(src) {
  const escaped = escapeHtml(src || "");
  const fences = [];
  let text = escaped.replace(/```([\s\S]*?)```/g, (_, code) => {
    const idx = fences.length;
    fences.push(code.replace(/^\w*\n/, ""));
    return `\u0000FENCE${idx}\u0000`;
  });

  text = text.replace(/`([^`]+)`/g, "<code>$1</code>");
  text = text.replace(/^### (.*)$/gm, "<h3>$1</h3>");
  text = text.replace(/^## (.*)$/gm, "<h2>$1</h2>");
  text = text.replace(/^# (.*)$/gm, "<h1>$1</h1>");
  text = text.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  text = text.replace(/\*([^*]+)\*/g, "<em>$1</em>");
  text = text.replace(/^\s*[-*] (.*)$/gm, "<li>$1</li>");
  text = text.replace(/(<li>.*<\/li>\n?)+/g, (block) => `<ul>${block}</ul>`);
  text = text.replace(/^\s*\d+\. (.*)$/gm, "<li>$1</li>");

  text = text.replace(/((?:^\|.+\|\s*$\n?)+)/gm, (table) => {
    const rows = table.trim().split("\n").filter((line) => !/^\|\s*-+/.test(line));
    const html = rows
      .map((line, i) => {
        const cells = line.split("|").slice(1, -1).map((cell) => cell.trim());
        const tag = i === 0 ? "th" : "td";
        return `<tr>${cells.map((cell) => `<${tag}>${cell}</${tag}>`).join("")}</tr>`;
      })
      .join("");
    return `<table>${html}</table>`;
  });

  text = text
    .split(/\n{2,}/)
    .map((block) => {
      if (/^<(h\d|ul|table|pre)/.test(block.trim())) return block;
      return `<p>${block.replaceAll("\n", "<br>")}</p>`;
    })
    .join("");

  text = text.replace(/\u0000FENCE(\d+)\u0000/g, (_, idx) => {
    const code = fences[Number(idx)] || "";
    return `<pre><button class="copy-btn" type="button" data-copy="${escapeHtml(code)}">Copy</button><code>${code}</code></pre>`;
  });
  return text;
}

async function api(path, options = {}) {
  const opts = { ...options };
  if (opts.body && typeof opts.body !== "string") {
    opts.headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
    opts.body = JSON.stringify(opts.body);
  }
  const res = await fetch(path, opts);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      detail = data.detail || JSON.stringify(data);
    } catch {
      detail = await res.text();
    }
    throw new Error(detail);
  }
  if (res.status === 204) return null;
  const type = res.headers.get("content-type") || "";
  if (type.includes("application/json")) return res.json();
  return res.text();
}

function toast(message, kind = "info") {
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = message;
  if (kind === "error") el.style.borderLeftColor = "var(--bad)";
  $("toasts").appendChild(el);
  setTimeout(() => el.remove(), 4200);
}

function currentWorkspace() {
  return state.workspaces.find((ws) => ws.slug === state.workspace) || state.workspaces[0];
}

function applyAccent() {
  const ws = currentWorkspace();
  const color = ws?.color || "#6ea8fe";
  document.documentElement.style.setProperty("--accent", color);
  $("workspace-dot").style.background = color;
  $("workspace-title").textContent = ws?.name || "General";
}

function setView(view) {
  state.view = view;
  document.querySelectorAll(".view").forEach((el) => el.classList.remove("active"));
  document.querySelectorAll(".view-btn").forEach((el) => {
    el.classList.toggle("active", el.dataset.view === view);
  });
  $(`view-${view}`).classList.add("active");
  $("sidebar").classList.remove("open");
  if (view === "reminders") loadReminders();
  if (view === "ideas") loadIdeas();
  if (view === "memory") loadMemory();
  if (view === "health") loadHealth();
  if (view === "finance") loadFinance();
  if (view === "settings") loadSettings();
}

function renderWorkspaces() {
  const list = $("workspace-list");
  list.innerHTML = "";
  for (const ws of state.workspaces) {
    const li = document.createElement("li");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = ws.slug === state.workspace ? "active" : "";
    btn.innerHTML = `<span class="ws-item"><span class="ws-dot" style="background:${escapeHtml(ws.color || "#6ea8fe")}"></span>${escapeHtml(ws.name)}</span>`;
    btn.addEventListener("click", () => switchWorkspace(ws.slug));
    li.appendChild(btn);
    list.appendChild(li);
  }
}

function renderThreads() {
  const list = $("thread-list");
  list.innerHTML = "";
  if (!state.threads.length) {
    const li = document.createElement("li");
    li.innerHTML = `<p class="muted">No threads yet.</p>`;
    list.appendChild(li);
    return;
  }
  for (const thread of state.threads) {
    const li = document.createElement("li");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = thread.id === state.threadId ? "active" : "";
    btn.textContent = thread.title || `Chat ${thread.id}`;
    btn.addEventListener("click", () => openThread(thread.id));
    li.appendChild(btn);
    list.appendChild(li);
  }
}

function renderMessages(items) {
  const box = $("messages");
  box.innerHTML = "";
  const visible = (items || []).filter((msg) => msg.role !== "tool");
  if (!visible.length) {
    box.innerHTML = `<div class="empty-state" id="chat-empty"><h3>Start a local conversation</h3><p>Messages stay on this machine. Use slash commands like <code>/help</code>, <code>/remind</code>, or <code>/calc</code> for instant answers with no model call.</p></div>`;
    return;
  }
  let pendingCalls = [];
  let pendingTools = [];
  for (const msg of items) {
    if (msg.role === "tool") {
      pendingTools.push(msg);
      continue;
    }
    if (msg.role === "assistant" && msg.tool_calls_json) {
      pendingCalls = parseToolCalls(msg.tool_calls_json);
      pendingTools = [];
      continue;
    }
    box.appendChild(messageEl(msg, msg.role === "assistant" ? decorateToolTrace(pendingTools, pendingCalls) : []));
    pendingCalls = [];
    pendingTools = [];
  }
  box.scrollTop = box.scrollHeight;
}

function messageEl(msg, toolMessages = []) {
  const wrap = document.createElement("article");
  wrap.className = `msg ${msg.role}`;
  const role = document.createElement("div");
  role.className = "role";
  role.textContent = msg.role;
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  if (msg.role === "user") bubble.textContent = msg.content || "";
  else bubble.innerHTML = renderMarkdown(msg.content || "");
  wrap.appendChild(role);
  wrap.appendChild(bubble);
  if (toolMessages.length) {
    wrap.appendChild(toolsPill(toolMessages));
  }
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
      content: JSON.stringify(
        { arguments: args, result: parseMaybeJson(item.content) },
        null,
        2
      ),
    };
  });
}

function toolsPill(toolMessages) {
  const details = document.createElement("details");
  details.className = "tools-pill";
  const names = toolMessages.map((item) => item.tool_name || "tool").join(", ");
  details.innerHTML = `<summary>Tools Used · ${escapeHtml(names)}</summary>`;
  for (const item of toolMessages) {
    const pre = document.createElement("pre");
    pre.textContent = `${item.tool_name || "tool"}\n${item.content || ""}`;
    details.appendChild(pre);
  }
  return details;
}

function appendLiveAssistant() {
  $("chat-empty")?.remove();
  const wrap = document.createElement("article");
  wrap.className = "msg assistant";
  wrap.id = "live-assistant";
  wrap.innerHTML = `<div class="role">assistant</div><div class="bubble"></div>`;
  $("messages").appendChild(wrap);
  return wrap.querySelector(".bubble");
}

function showSuggestion(suggestion) {
  state.suggestion = suggestion;
  const banner = $("suggest-banner");
  if (!suggestion || suggestion.auto_switched) {
    banner.classList.add("hidden");
    return;
  }
  const ws = state.workspaces.find((item) => item.slug === suggestion.suggested_workspace);
  $("suggest-text").innerHTML = `Looks like <strong>${escapeHtml(ws?.name || suggestion.suggested_workspace)}</strong> — Switch workspace?`;
  banner.classList.remove("hidden");
}

function updateInspector(debug) {
  state.lastContext = debug;
  if (!debug) return;
  const used = debug.total_est_tok || 0;
  const cap = debug.num_ctx || 4096;
  $("ctx-label").textContent = `${used.toLocaleString()} / ${cap.toLocaleString()} tok`;
  const memories = (debug.injected_memories || [])
    .map((item) => `<li>${escapeHtml(item.content || "")}</li>`)
    .join("") || "<li class='muted'>None</li>";
  const tools = (debug.injected_tools || []).map((name) => `<code>${escapeHtml(name)}</code>`).join(" ") || "None";
  $("inspector-body").innerHTML = `
    <dl>
      <dt>System</dt><dd>${debug.system_tok ?? 0}</dd>
      <dt>Profile</dt><dd>${debug.profile_tok ?? 0}</dd>
      <dt>Workspace notes</dt><dd>${debug.workspace_tok ?? 0}</dd>
      <dt>Memories</dt><dd>${debug.memory_tok ?? 0}</dd>
      <dt>Reminders</dt><dd>${debug.reminders_tok ?? 0}</dd>
      <dt>History</dt><dd>${debug.history_tok ?? 0}</dd>
      <dt>Tools</dt><dd>${debug.tools_tok ?? 0}</dd>
      <dt>Total estimate</dt><dd>${debug.total_est_tok ?? 0}</dd>
      <dt>NUM_CTX</dt><dd>${debug.num_ctx ?? 0}</dd>
    </dl>
    <h3>Injected memories</h3>
    <ul>${memories}</ul>
    <h3>Active tools</h3>
    <p>${tools}</p>
  `;
}

function updateStatusPills(status) {
  state.status = status;
  const model = status.model || "Model unset";
  $("model-label").textContent = model;
  $("model-dot").className = `dot ${status.model_configured && status.reachable ? "good" : "amber"}`;
  const gpu = $("gpu-label");
  const gpuDot = $("gpu-dot");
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
  $("ctx-label").textContent = `${(state.lastContext?.total_est_tok || 0).toLocaleString()} / ${(status.num_ctx || 4096).toLocaleString()} tok`;

  const banner = $("setup-banner");
  if (status.needs_setup) {
    banner.classList.remove("hidden");
    const select = $("setup-model");
    select.innerHTML = "";
    const models = status.installed_models || [];
    if (!models.length) {
      $("setup-copy").textContent = status.reachable
        ? "No Ollama tags are installed. Pull a model yourself, then refresh. This app never downloads models automatically."
        : "Ollama is unreachable. Start Ollama, then pick an installed tag. This app never downloads models automatically.";
    } else {
      $("setup-copy").textContent = "OLLAMA_MODEL is unset. Pick an installed tag and save it.";
    }
    for (const tag of models) {
      const opt = document.createElement("option");
      opt.value = tag;
      opt.textContent = tag;
      select.appendChild(opt);
    }
  } else {
    banner.classList.add("hidden");
  }
}

async function refreshStatus() {
  try {
    const status = await api("/api/system/status");
    updateStatusPills(status);
  } catch (err) {
    updateStatusPills({ reachable: false, model_configured: false, num_ctx: 4096, installed_models: [] });
  }
}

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
  renderMessages(data.items || []);
}

async function switchWorkspace(slug) {
  state.workspace = slug;
  state.threadId = null;
  applyAccent();
  renderWorkspaces();
  await loadThreads();
  await openThread(state.threadId);
  if (state.view !== "chat") setView(state.view);
}

async function sendMessage(text) {
  if (!text.trim() || state.sending) return;
  state.sending = true;
  $("btn-send").disabled = true;
  $("btn-stop").classList.remove("hidden");
  $("slash-menu").classList.add("hidden");

  const userWrap = document.createElement("article");
  userWrap.className = "msg user";
  userWrap.innerHTML = `<div class="role">user</div><div class="bubble"></div>`;
  userWrap.querySelector(".bubble").textContent = text;
  $("chat-empty")?.remove();
  $("messages").appendChild(userWrap);
  const live = appendLiveAssistant();
  live.textContent = "…";

  const controller = new AbortController();
  state.abort = controller;
  const body = {
    message: text,
    workspace_slug: state.workspace,
    thread_id: state.threadId,
  };

  let assembled = "";
  let streamAccepted = false;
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
      for (const part of parts) {
        const line = part.split("\n").find((item) => item.startsWith("data: "));
        if (!line) continue;
        const event = JSON.parse(line.slice(6));
        if (event.type === "meta") {
          streamAccepted = true;
          if (event.thread_id) state.threadId = event.thread_id;
          if (event.workspace_slug) state.workspace = event.workspace_slug;
          if (event.context_debug) updateInspector(event.context_debug);
          if (event.suggestion) showSuggestion(event.suggestion);
        } else if (event.type === "tools") {
          const details = toolsPill(
            (event.tool_trace || []).map((item) => ({
              tool_name: item.name,
              content: JSON.stringify({ arguments: item.arguments, result: item.result }, null, 2),
            }))
          );
          $("live-assistant")?.appendChild(details);
        } else if (event.type === "token") {
          assembled += event.content || "";
          live.innerHTML = renderMarkdown(assembled);
          $("messages").scrollTop = $("messages").scrollHeight;
        } else if (event.type === "done") {
          donePayload = event;
        }
      }
    }
    if (donePayload) {
      if (donePayload.workspace_slug && donePayload.workspace_slug !== state.workspace) {
        state.workspace = donePayload.workspace_slug;
      }
      if (donePayload.thread_id) state.threadId = donePayload.thread_id;
      if (donePayload.suggestion) showSuggestion(donePayload.suggestion);
      if (donePayload.context_debug) updateInspector(donePayload.context_debug);
      if (donePayload.gpu_status) {
        /* status poll will refresh pills */
      }
    }
    await loadWorkspaces();
    await loadThreads();
    await openThread(state.threadId);
    await refreshStatus();
    await refreshReminderBadge();
  } catch (err) {
    if (err.name === "AbortError") {
      live.textContent = "Stopped.";
    } else if (streamAccepted) {
      // The turn already reached the server. Reloading avoids a duplicate POST.
      live.textContent = assembled || err.message || "Stream interrupted.";
      await loadThreads();
      await openThread(state.threadId);
    } else {
      try {
        const fallback = await api("/api/chat", { method: "POST", body });
        live.innerHTML = renderMarkdown(fallback.reply || "");
        state.threadId = fallback.thread_id;
        if (fallback.suggestion) showSuggestion(fallback.suggestion);
        if (fallback.context_debug) updateInspector(fallback.context_debug);
        await loadThreads();
        await openThread(state.threadId);
      } catch (fallbackErr) {
        live.textContent = fallbackErr.message || err.message;
        toast(fallbackErr.message || err.message, "error");
      }
    }
  } finally {
    state.sending = false;
    state.abort = null;
    $("btn-send").disabled = false;
    $("btn-stop").classList.add("hidden");
    $("live-assistant")?.removeAttribute("id");
  }
}

function updateSlashMenu() {
  const input = $("composer-input");
  const menu = $("slash-menu");
  const value = input.value;
  if (!value.startsWith("/") || value.includes("\n")) {
    menu.classList.add("hidden");
    return;
  }
  const q = value.toLowerCase();
  const matches = SLASH_COMMANDS.filter((item) => item.cmd.startsWith(q) || item.cmd.trim() === q);
  if (!matches.length) {
    menu.classList.add("hidden");
    return;
  }
  menu.innerHTML = "";
  matches.forEach((item, index) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = index === 0 ? "active" : "";
    btn.innerHTML = `<strong>${escapeHtml(item.cmd.trim())}</strong> <span class="muted">${escapeHtml(item.hint)}</span>`;
    btn.addEventListener("click", () => {
      input.value = item.cmd;
      input.focus();
      menu.classList.add("hidden");
    });
    menu.appendChild(btn);
  });
  menu.classList.remove("hidden");
}

async function loadReminders() {
  const data = await api("/api/reminders");
  const list = $("reminder-list");
  list.innerHTML = "";
  const items = data.items || [];
  if (!items.length) {
    list.innerHTML = `<div class="card"><p>No reminders yet. Add one above or use <code>/remind tomorrow 09:00 | Title</code>.</p></div>`;
  }
  for (const item of items) {
    const card = document.createElement("div");
    card.className = "card";
    card.innerHTML = `<div><h4>${escapeHtml(item.title)}</h4><p>${escapeHtml(item.due_at)} · ${escapeHtml(item.status)} · ${escapeHtml(item.recurrence || "none")}</p></div>`;
    const actions = document.createElement("div");
    actions.className = "row-actions";
    if (item.status !== "done") {
      actions.appendChild(actionBtn("Done", () => api(`/api/reminders/${item.id}/done`, { method: "POST" }).then(loadReminders)));
      actions.appendChild(actionBtn("+15m", () => api(`/api/reminders/${item.id}/snooze`, { method: "POST", body: { duration: "+15m" } }).then(loadReminders)));
      actions.appendChild(actionBtn("+1h", () => api(`/api/reminders/${item.id}/snooze`, { method: "POST", body: { duration: "+1h" } }).then(loadReminders)));
    }
    actions.appendChild(actionBtn("Delete", () => api(`/api/reminders/${item.id}`, { method: "DELETE" }).then(loadReminders)));
    card.appendChild(actions);
    list.appendChild(card);
  }
  await refreshReminderBadge();
}

async function refreshReminderBadge() {
  try {
    const data = await api("/api/reminders");
    const count = data.pending_count || 0;
    const badge = $("reminder-badge");
    badge.textContent = String(count);
    badge.classList.toggle("hidden", count === 0);
  } catch {
    /* ignore */
  }
}

function actionBtn(label, onClick) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "btn tiny";
  btn.textContent = label;
  btn.addEventListener("click", () => onClick().catch((err) => toast(err.message, "error")));
  return btn;
}

async function loadIdeas() {
  const data = await api(`/api/ideas?workspace=${encodeURIComponent(state.workspace)}`);
  const list = $("idea-list");
  list.innerHTML = "";
  const items = data.items || [];
  if (!items.length) {
    list.innerHTML = `<div class="card"><p>Inbox is empty. Capture an idea here or with <code>/idea</code>.</p></div>`;
    return;
  }
  for (const item of items) {
    const card = document.createElement("div");
    card.className = "card";
    card.innerHTML = `<div><h4>${escapeHtml(item.title)}</h4><p>${escapeHtml(item.status)} · ${escapeHtml(item.details || "No details")}</p></div>`;
    const actions = document.createElement("div");
    actions.className = "row-actions";
    actions.appendChild(actionBtn("Active", () => api(`/api/ideas/${item.id}`, { method: "PATCH", body: { status: "active" } }).then(loadIdeas)));
    actions.appendChild(actionBtn("Archive", () => api(`/api/ideas/${item.id}`, { method: "PATCH", body: { status: "archived" } }).then(loadIdeas)));
    actions.appendChild(actionBtn("Delete", () => api(`/api/ideas/${item.id}`, { method: "DELETE" }).then(loadIdeas)));
    card.appendChild(actions);
    list.appendChild(card);
  }
}

async function loadMemory() {
  const q = $("memory-query").value.trim();
  const data = q
    ? await api(`/api/memories/search?q=${encodeURIComponent(q)}&workspace=${encodeURIComponent(state.workspace)}`)
    : await api(`/api/memories?workspace=${encodeURIComponent(state.workspace)}`);
  const list = $("memory-list");
  list.innerHTML = "";
  const items = data.items || [];
  if (!items.length) {
    list.innerHTML = `<div class="card"><p>No memories yet. Save one here or with <code>/remember</code>.</p></div>`;
  }
  for (const item of items) {
    const card = document.createElement("div");
    card.className = "card";
    card.innerHTML = `<div><h4>${escapeHtml(item.workspace_slug || "global")}</h4><p>${escapeHtml(item.content)}</p></div>`;
    const actions = document.createElement("div");
    actions.className = "row-actions";
    actions.appendChild(actionBtn("Delete", () => api(`/api/memories/${item.id}`, { method: "DELETE" }).then(loadMemory)));
    card.appendChild(actions);
    list.appendChild(card);
  }
  const profile = await api("/api/memory-files/PROFILE.md");
  $("profile-editor").value = profile.content || "";
  const notes = await api(`/api/memory-files/${encodeURIComponent(state.workspace)}.md`);
  $("workspace-editor").value = notes.content || "";
}

async function loadHealth() {
  const summary = await api("/api/health-logs/summary");
  $("health-summary").innerHTML = [
    ["Entries", summary.entries],
    ["Meals", summary.meals],
    ["kcal", summary.kcal],
    ["Protein g", summary.protein_g],
    ["Minutes", summary.duration_min],
    ["Drink qty", summary.drink_qty],
  ]
    .map(([k, v]) => `<div class="stat"><div class="k">${k}</div><div class="v">${escapeHtml(v)}</div></div>`)
    .join("");
  const data = await api("/api/health-logs");
  const list = $("health-list");
  list.innerHTML = "";
  if (!(data.items || []).length) {
    list.innerHTML = `<div class="card"><p>No health entries for today.</p></div>`;
    return;
  }
  for (const item of data.items) {
    const card = document.createElement("div");
    card.className = "card";
    card.innerHTML = `<div><h4>${escapeHtml(item.label)}</h4><p>${escapeHtml(item.category)} · ${escapeHtml(item.qty)} ${escapeHtml(item.unit || "")} · ${escapeHtml(item.value_kcal)} kcal</p></div>`;
    const actions = document.createElement("div");
    actions.appendChild(actionBtn("Delete", () => api(`/api/health-logs/${item.id}`, { method: "DELETE" }).then(loadHealth)));
    card.appendChild(actions);
    list.appendChild(card);
  }
}

async function loadFinance() {
  const period = state.financePeriod;
  const summary = await api(`/api/finance-logs/summary?period=${period}`);
  $("finance-summary").innerHTML = [
    ["Income", summary.income],
    ["Expense", summary.expense],
    ["Saving", summary.saving],
    ["Planned", summary.planned],
    ["Net", summary.net],
    ["Currency", summary.currency],
  ]
    .map(([k, v]) => `<div class="stat"><div class="k">${k}</div><div class="v">${escapeHtml(v)}</div></div>`)
    .join("");
  const data = await api(`/api/finance-logs?period=${period}`);
  const list = $("finance-list");
  list.innerHTML = "";
  if (!(data.items || []).length) {
    list.innerHTML = `<div class="card"><p>No finance entries for this period.</p></div>`;
    return;
  }
  for (const item of data.items) {
    const card = document.createElement("div");
    card.className = "card";
    card.innerHTML = `<div><h4>${escapeHtml(item.kind)} · ${escapeHtml(item.amount)} ${escapeHtml(item.currency)}</h4><p>${escapeHtml(item.category || "uncategorized")} · ${escapeHtml(item.note || "")}</p></div>`;
    const actions = document.createElement("div");
    actions.appendChild(actionBtn("Delete", () => api(`/api/finance-logs/${item.id}`, { method: "DELETE" }).then(loadFinance)));
    card.appendChild(actions);
    list.appendChild(card);
  }
}

async function loadSettings() {
  const settings = await api("/api/settings");
  const status = await api("/api/system/status");
  $("set-ollama-url").value = settings.ollama_base_url || "";
  $("set-num-ctx").value = settings.num_ctx;
  $("set-auto-switch").checked = !!settings.auto_switch_workspace;
  $("set-disable-think").checked = !!settings.ollama_disable_think;
  $("set-show-thinking").checked = !!settings.show_thinking;
  const select = $("set-model");
  select.innerHTML = `<option value="">Select an installed tag</option>`;
  for (const tag of status.installed_models || []) {
    const opt = document.createElement("option");
    opt.value = tag;
    opt.textContent = tag;
    if (tag === settings.ollama_model) opt.selected = true;
    select.appendChild(opt);
  }
  if (settings.ollama_model && ![...select.options].some((opt) => opt.value === settings.ollama_model)) {
    const opt = document.createElement("option");
    opt.value = settings.ollama_model;
    opt.textContent = `${settings.ollama_model} (saved, not currently listed)`;
    opt.selected = true;
    select.appendChild(opt);
  }
  const audit = await api("/api/audit-logs?limit=50");
  const box = $("audit-log");
  box.innerHTML = "";
  if (!(audit.items || []).length) {
    box.innerHTML = `<p class="muted">No tool calls recorded yet.</p>`;
    return;
  }
  for (const item of audit.items) {
    const pre = document.createElement("pre");
    pre.textContent = `${item.ts} · ${item.tool_name} · ${item.success ? "ok" : "fail"} · ${item.latency_ms} ms\n${item.args_json}\n${item.result_json}`;
    box.appendChild(pre);
  }
}

function connectEvents() {
  const source = new EventSource("/api/events");
  source.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data);
      if (data.type === "reminder") {
        toast(`Reminder: ${data.title}`);
        refreshReminderBadge();
        if (state.view === "reminders") loadReminders();
        if (window.Notification && Notification.permission === "granted") {
          new Notification(data.title, { body: data.body || data.due_at });
        }
      }
    } catch {
      /* ignore malformed events */
    }
  };
}

function bindEvents() {
  $("btn-sidebar").addEventListener("click", () => $("sidebar").classList.toggle("open"));
  $("btn-inspector").addEventListener("click", async () => {
    $("inspector").classList.toggle("hidden");
    if (!$("inspector").classList.contains("hidden") && !state.lastContext) {
      try {
        const debug = await api("/api/context/last");
        if (debug && debug.num_ctx) updateInspector(debug);
      } catch {
        /* inspector stays on the empty hint */
      }
    }
  });
  $("btn-close-inspector").addEventListener("click", () => $("inspector").classList.add("hidden"));
  $("view-nav").addEventListener("click", (event) => {
    const btn = event.target.closest(".view-btn");
    if (btn) setView(btn.dataset.view);
  });
  $("btn-new-thread").addEventListener("click", async () => {
    const thread = await api("/api/threads", {
      method: "POST",
      body: { workspace_slug: state.workspace, title: "New chat" },
    });
    await loadThreads();
    await openThread(thread.id);
    setView("chat");
  });
  $("btn-new-workspace").addEventListener("click", () => $("workspace-modal").classList.remove("hidden"));
  $("ws-cancel").addEventListener("click", () => $("workspace-modal").classList.add("hidden"));
  $("ws-name").addEventListener("input", () => {
    $("ws-slug").value = $("ws-name").value.toLowerCase().replace(/[^a-z0-9_-]+/g, "-").replace(/^-|-$/g, "").slice(0, 40);
  });
  $("workspace-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await api("/api/workspaces", {
        method: "POST",
        body: {
          slug: $("ws-slug").value.trim(),
          name: $("ws-name").value.trim(),
          description: $("ws-desc").value.trim(),
          color: $("ws-color").value,
          tool_packs: ["core_memory"],
        },
      });
      $("workspace-modal").classList.add("hidden");
      await loadWorkspaces();
      await switchWorkspace($("ws-slug").value.trim());
    } catch (err) {
      toast(err.message, "error");
    }
  });
  $("composer").addEventListener("submit", (event) => {
    event.preventDefault();
    const input = $("composer-input");
    const text = input.value;
    input.value = "";
    sendMessage(text);
  });
  $("composer-input").addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      $("slash-menu").classList.add("hidden");
      return;
    }
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      $("composer").requestSubmit();
    }
  });
  $("composer-input").addEventListener("input", updateSlashMenu);
  $("btn-stop").addEventListener("click", () => state.abort?.abort());
  $("suggest-dismiss").addEventListener("click", () => $("suggest-banner").classList.add("hidden"));
  $("suggest-switch").addEventListener("click", async () => {
    if (state.suggestion?.suggested_workspace) {
      await switchWorkspace(state.suggestion.suggested_workspace);
      $("suggest-banner").classList.add("hidden");
    }
  });
  $("setup-save").addEventListener("click", async () => {
    const tag = $("setup-model").value;
    if (!tag) return toast("No installed tag to save.", "error");
    await api("/api/settings", { method: "POST", body: { ollama_model: tag } });
    await refreshStatus();
    toast(`Saved model ${tag}`);
  });
  $("model-pill").addEventListener("click", () => setView("settings"));
  $("messages").addEventListener("click", async (event) => {
    const btn = event.target.closest(".copy-btn");
    if (!btn) return;
    try {
      await navigator.clipboard.writeText(btn.parentElement?.innerText.replace(/^Copy/, "").trim() || "");
      btn.textContent = "Copied";
      setTimeout(() => { btn.textContent = "Copy"; }, 1200);
    } catch {
      toast("Copy failed", "error");
    }
  });
  $("reminder-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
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
    } catch (err) {
      toast(err.message, "error");
    }
  });
  $("idea-form").addEventListener("submit", async (event) => {
    event.preventDefault();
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
  $("note-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const text = $("note-text").value.trim();
    await sendMessage(`/note ${text}`);
    $("note-text").value = "";
    setView("ideas");
  });
  $("memory-search-form").addEventListener("submit", (event) => {
    event.preventDefault();
    loadMemory();
  });
  $("memory-add-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    await api("/api/memories", {
      method: "POST",
      body: { content: $("memory-content").value.trim(), workspace_slug: state.workspace },
    });
    $("memory-content").value = "";
    await loadMemory();
  });
  $("btn-save-profile").addEventListener("click", async () => {
    await api("/api/memory-files/PROFILE.md", { method: "PUT", body: { content: $("profile-editor").value } });
    toast("Profile saved");
  });
  $("btn-save-workspace-md").addEventListener("click", async () => {
    await api(`/api/memory-files/${encodeURIComponent(state.workspace)}.md`, {
      method: "PUT",
      body: { content: $("workspace-editor").value },
    });
    toast("Workspace notes saved");
  });
  $("health-form").addEventListener("submit", async (event) => {
    event.preventDefault();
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
  $("finance-form").addEventListener("submit", async (event) => {
    event.preventDefault();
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
  document.querySelectorAll("[data-period]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.financePeriod = btn.dataset.period;
      document.querySelectorAll("[data-period]").forEach((el) => el.classList.toggle("active", el === btn));
      loadFinance();
    });
  });
  $("settings-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await api("/api/settings", {
        method: "POST",
        body: {
          ollama_base_url: $("set-ollama-url").value.trim(),
          ollama_model: $("set-model").value,
          num_ctx: Number($("set-num-ctx").value),
          auto_switch_workspace: $("set-auto-switch").checked,
          ollama_disable_think: $("set-disable-think").checked,
          show_thinking: $("set-show-thinking").checked,
        },
      });
      await refreshStatus();
      toast("Settings saved");
    } catch (err) {
      toast(err.message, "error");
    }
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
    await refreshStatus();
    await refreshReminderBadge();
    connectEvents();
    setInterval(refreshStatus, 15000);
  } catch (err) {
    toast(err.message, "error");
  }
}

boot();
